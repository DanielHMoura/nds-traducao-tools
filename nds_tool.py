"""Ferramenta para ROMs de Nintendo DS (sem dependências).

Uso:
  python nds_tool.py info    jogo.nds
  python nds_tool.py extract jogo.nds pasta_saida
  python nds_tool.py rebuild jogo.nds pasta_saida novo.nds
  python nds_tool.py strings arquivo_ou_pasta [--min 4] [--enc shift_jis|latin-1|utf-16le]
  python nds_tool.py scan       pasta                 (identifica NARC/BMG/LZ em cada arquivo)
  python nds_tool.py lz-d       entrada saida         (descomprime LZ10/LZ11)
  python nds_tool.py lz-c       entrada saida [11]    (comprime; padrão LZ10)
  python nds_tool.py narc-x     arquivo.narc pasta
  python nds_tool.py narc-p     pasta novo.narc
  python nds_tool.py bmg-export arquivo.bmg textos.json
  python nds_tool.py bmg-import arquivo.bmg textos.json novo.bmg

O "rebuild" usa a ROM original como base e substitui cada arquivo pelo da
pasta (mesmo que tenha mudado de tamanho), reescrevendo a FAT.
"""
import os
import struct
import sys
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nds_formats as F  # noqa: E402


def crc16(data, crc=0xFFFF):
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


class NDS:
    def __init__(self, path):
        self.data = bytearray(open(path, 'rb').read())
        h = self.data
        self.title = h[0:12].rstrip(b'\0').decode('ascii', 'replace')
        self.code = h[12:16].decode('ascii', 'replace')
        self.fnt_off, self.fnt_size, self.fat_off, self.fat_size = struct.unpack_from('<4I', h, 0x40)
        self.files = {}  # id -> caminho
        self._walk(0xF000, '')
        n = self.fat_size // 8
        self.fat = [struct.unpack_from('<2I', h, self.fat_off + i * 8) for i in range(n)]

    def _walk(self, dir_id, prefix):
        base = self.fnt_off
        sub_off, first_id, _ = struct.unpack_from('<IHH', self.data, base + (dir_id & 0xFFF) * 8)
        p = base + sub_off
        fid = first_id
        while True:
            t = self.data[p]; p += 1
            if t == 0:
                break
            name = self.data[p:p + (t & 0x7F)].decode('latin-1'); p += t & 0x7F
            if t & 0x80:
                sub = struct.unpack_from('<H', self.data, p)[0]; p += 2
                self._walk(sub, prefix + name + '/')
            else:
                self.files[fid] = prefix + name
                fid += 1

    def get(self, fid):
        s, e = self.fat[fid]
        return bytes(self.data[s:e])

    def extract(self, out):
        for fid, path in self.files.items():
            dst = os.path.join(out, 'data', path)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'wb').write(self.get(fid))
        # arm9/arm7 e overlays (ids fora da FNT)
        named = set(self.files)
        os.makedirs(os.path.join(out, 'sys'), exist_ok=True)
        a9o, a9s = struct.unpack_from('<I8xI', self.data, 0x20)
        a7o, a7s = struct.unpack_from('<I8xI', self.data, 0x30)
        open(os.path.join(out, 'sys', 'arm9.bin'), 'wb').write(self.data[a9o:a9o + a9s])
        open(os.path.join(out, 'sys', 'arm7.bin'), 'wb').write(self.data[a7o:a7o + a7s])
        for fid in range(len(self.fat)):
            if fid not in named:
                open(os.path.join(out, 'sys', f'overlay_{fid:04d}.bin'), 'wb').write(self.get(fid))
        json.dump({'title': self.title, 'code': self.code, 'files': self.files},
                  open(os.path.join(out, 'manifest.json'), 'w', encoding='utf-8'), indent=1)
        print(f'{len(self.files)} arquivos + {len(self.fat) - len(named)} overlays extraídos em {out}')

    def rebuild(self, folder, out_path):
        named = set(self.files)
        new = {}
        for fid in range(len(self.fat)):
            p = (os.path.join(folder, 'data', self.files[fid]) if fid in named
                 else os.path.join(folder, 'sys', f'overlay_{fid:04d}.bin'))
            new[fid] = open(p, 'rb').read() if os.path.exists(p) else self.get(fid)
        rom = self.data
        # arm9 (pode crescer? aqui mantemos o tamanho original)
        changed = [fid for fid in new if new[fid] != self.get(fid)]
        # arquivos que cabem no lugar: escreve no lugar; os demais vão para o fim
        end = max(e for _, e in self.fat)
        end = (end + 0x1FF) & ~0x1FF
        rom = rom[:max(end, len(rom))]
        for fid in changed:
            d = new[fid]
            s, e = self.fat[fid]
            if len(d) <= e - s:
                rom[s:s + len(d)] = d
                rom[s + len(d):e] = b'\xFF' * (e - s - len(d))
                self.fat[fid] = (s, s + len(d))
            else:
                start = (len(rom) + 0x1FF) & ~0x1FF
                rom += b'\xFF' * (start - len(rom)) + d
                self.fat[fid] = (start, start + len(d))
        for i, (s, e) in enumerate(self.fat):
            struct.pack_into('<2I', rom, self.fat_off + i * 8, s, e)
        size = len(rom)
        struct.pack_into('<I', rom, 0x80, size)  # tamanho usado
        cap = 0
        while (0x20000 << cap) < size:
            cap += 1
        rom[0x14] = cap
        struct.pack_into('<H', rom, 0x15E, crc16(rom[:0x15E]))
        open(out_path, 'wb').write(rom)
        print(f'{len(changed)} arquivos alterados -> {out_path} ({size} bytes)')


def strings(path, min_len=4, enc='shift_jis'):
    """Lista trechos de texto legíveis com o offset (útil para achar onde fica o script)."""
    data = open(path, 'rb').read()
    out, i, n = [], 0, len(data)
    if enc == 'utf-16le':
        txt = data.decode('utf-16le', 'replace')
        cur, start = '', 0
        for k, ch in enumerate(txt):
            if ch.isprintable() and ch != '�':
                if not cur: start = k * 2
                cur += ch
            else:
                if len(cur) >= min_len: out.append((start, cur))
                cur = ''
        return out
    while i < n:
        j = i
        while j < n and (0x20 <= data[j] < 0x7F or data[j] >= 0xC0 or data[j] == 0x0A):
            j += 1
        if j - i >= min_len:
            out.append((i, data[i:j].decode(enc, 'replace')))
        i = j + 1
    return out


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__); return
    cmd = a[0]
    if cmd == 'info':
        r = NDS(a[1])
        print(r.title, r.code, f'{len(r.files)} arquivos, {len(r.fat)} entradas FAT')
        for fid, p in sorted(r.files.items(), key=lambda x: x[1]):
            s, e = r.fat[fid]
            print(f'{fid:5d} {e - s:9d}  {p}')
    elif cmd == 'extract':
        NDS(a[1]).extract(a[2])
    elif cmd == 'rebuild':
        NDS(a[1]).rebuild(a[2], a[3])
    elif cmd == 'scan':
        for d, _, fs in os.walk(a[1]):
            for f in fs:
                p = os.path.join(d, f)
                kind = F.identify(open(p, 'rb').read())
                if kind:
                    print(f'{kind:14s} {p}')
    elif cmd == 'lz-d':
        open(a[2], 'wb').write(F.lz_decompress(open(a[1], 'rb').read()))
    elif cmd == 'lz-c':
        kind = 0x11 if len(a) > 3 and a[3] == '11' else 0x10
        open(a[2], 'wb').write(F.lz_compress(open(a[1], 'rb').read(), kind))
    elif cmd == 'narc-x':
        print(F.narc_extract(a[1], a[2]), 'arquivos extraídos')
    elif cmd == 'narc-p':
        print(F.narc_pack(a[1], a[2]), 'arquivos empacotados')
    elif cmd == 'bmg-export':
        n, enc = F.bmg_export(a[1], a[2])
        print(f'{n} textos ({enc}) -> {a[2]}; preencha o campo "traducao"')
    elif cmd == 'bmg-import':
        print(F.bmg_import(a[1], a[2], a[3]), 'textos inseridos')
    elif cmd == 'strings':
        min_len = int(a[a.index('--min') + 1]) if '--min' in a else 4
        enc = a[a.index('--enc') + 1] if '--enc' in a else 'latin-1'
        targets = [a[1]] if os.path.isfile(a[1]) else [
            os.path.join(d, f) for d, _, fs in os.walk(a[1]) for f in fs]
        for t in targets:
            for off, s in strings(t, min_len, enc):
                print(f'{t}\t0x{off:06X}\t{s}')


if __name__ == '__main__':
    main()
