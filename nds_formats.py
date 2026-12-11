"""Formatos comuns de jogos de Nintendo DS (Python puro).

- LZ10 / LZ11: compressão da BIOS da Nintendo (1º byte 0x10 ou 0x11)
- NARC: pacote de arquivos ("NARC")
- BMG: mensagens/diálogos ("MESGbmg1")
"""
import json
import os
import struct


# ---------------------------------------------------------------- LZ10/LZ11

def lz_type(data):
    if len(data) >= 4 and data[0] in (0x10, 0x11):
        size = int.from_bytes(data[1:4], 'little')
        return data[0] if size or len(data) >= 8 else None
    return None


def lz_decompress(data):
    kind = data[0]
    size = int.from_bytes(data[1:4], 'little')
    p = 4
    if size == 0:
        if len(data) < 8:
            return b''
        size = struct.unpack_from('<I', data, 4)[0]
        p = 8
    out = bytearray()
    while len(out) < size:
        flags = data[p]; p += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if not flags & (0x80 >> bit):
                out.append(data[p]); p += 1
                continue
            b0 = data[p]
            if kind == 0x10:
                b1 = data[p + 1]; p += 2
                length = (b0 >> 4) + 3
                disp = ((b0 & 0xF) << 8 | b1) + 1
            else:
                ind = b0 >> 4
                if ind == 0:
                    b1, b2 = data[p + 1], data[p + 2]; p += 3
                    length = ((b0 & 0xF) << 4 | b1 >> 4) + 0x11
                    disp = ((b1 & 0xF) << 8 | b2) + 1
                elif ind == 1:
                    b1, b2, b3 = data[p + 1], data[p + 2], data[p + 3]; p += 4
                    length = ((b0 & 0xF) << 12 | b1 << 4 | b2 >> 4) + 0x111
                    disp = ((b2 & 0xF) << 8 | b3) + 1
                else:
                    b1 = data[p + 1]; p += 2
                    length = ind + 1
                    disp = ((b0 & 0xF) << 8 | b1) + 1
            start = len(out) - disp
            for k in range(length):
                out.append(out[start + k])
    return bytes(out)


def _find_match(data, i, table, max_len, min_disp=2):
    best_len, best_disp = 0, 0
    key = data[i:i + 3]
    if len(key) < 3:
        return 0, 0
    n = len(data)
    for j in reversed(table.get(key, ())):
        disp = i - j
        if disp > 0x1000:
            break
        if disp < min_disp:
            continue
        L = 3
        while L < max_len and i + L < n and data[j + L] == data[i + L]:
            L += 1
        if L > best_len:
            best_len, best_disp = L, disp
            if L == max_len:
                break
    return best_len, best_disp


def lz_compress(data, kind=0x10):
    """Compressor guloso. min_disp=2 deixa o resultado seguro para VRAM."""
    data = bytes(data)
    n = len(data)
    max_len = 18 if kind == 0x10 else 0x10110
    out = bytearray([kind]) + n.to_bytes(3, 'little') if n < 0x1000000 else \
        bytearray([kind, 0, 0, 0]) + struct.pack('<I', n)
    table = {}
    i = 0

    def add(pos):
        k = data[pos:pos + 3]
        lst = table.setdefault(k, [])
        lst.append(pos)
        if len(lst) > 64:
            del lst[0]

    while i < n:
        flag_pos = len(out); out.append(0)
        flags = 0
        for bit in range(8):
            if i >= n:
                break
            L, d = _find_match(data, i, table, max_len)
            if L >= 3:
                flags |= 0x80 >> bit
                d -= 1
                if kind == 0x10:
                    out += bytes([(L - 3) << 4 | d >> 8, d & 0xFF])
                elif L <= 0x10:
                    out += bytes([(L - 1) << 4 | d >> 8, d & 0xFF])
                elif L <= 0x110:
                    l = L - 0x11
                    out += bytes([l >> 4, (l & 0xF) << 4 | d >> 8, d & 0xFF])
                else:
                    l = L - 0x111
                    out += bytes([0x10 | l >> 12, (l >> 4) & 0xFF, (l & 0xF) << 4 | d >> 8, d & 0xFF])
                for k in range(L):
                    add(i + k)
                i += L
            else:
                out.append(data[i]); add(i); i += 1
        out[flag_pos] = flags
    while len(out) % 4:
        out.append(0)
    return bytes(out)


# ---------------------------------------------------------------- NARC

def _parse_fnt(fnt, count):
    names = {}
    if len(fnt) < 8:
        return names

    def walk(dir_id, prefix):
        sub_off, first_id, _ = struct.unpack_from('<IHH', fnt, (dir_id & 0xFFF) * 8)
        p, fid = sub_off, first_id
        while p < len(fnt):
            t = fnt[p]; p += 1
            if t == 0:
                break
            name = fnt[p:p + (t & 0x7F)].decode('latin-1'); p += t & 0x7F
            if t & 0x80:
                sub = struct.unpack_from('<H', fnt, p)[0]; p += 2
                walk(sub, prefix + name + '/')
            else:
                names[fid] = prefix + name
                fid += 1
    walk(0xF000, '')
    return names


def narc_read(data):
    """Retorna (lista de (nome, bytes), bloco BTNF original)."""
    assert data[:4] == b'NARC', 'não é NARC'
    p = struct.unpack_from('<H', data, 0xC)[0]
    sections = {}
    while p + 8 <= len(data):
        magic, size = data[p:p + 4], struct.unpack_from('<I', data, p + 4)[0]
        sections[magic] = (p, size)
        p += size
    fp, _ = sections[b'BTAF']
    count = struct.unpack_from('<H', data, fp + 8)[0]
    fat = [struct.unpack_from('<2I', data, fp + 12 + i * 8) for i in range(count)]
    np_, nsize = sections[b'BTNF']
    btnf = data[np_:np_ + nsize]
    names = _parse_fnt(btnf[8:], count)
    gp, _ = sections[b'GMIF']
    files = [(names.get(i, f'{i:04d}.bin'), data[gp + 8 + s:gp + 8 + e]) for i, (s, e) in enumerate(fat)]
    return files, btnf


def narc_build(files, btnf):
    """files: lista de bytes na ordem original; btnf: bloco de nomes original."""
    gmif = bytearray()
    fat = []
    for d in files:
        s = len(gmif)
        gmif += d
        fat.append((s, len(gmif)))
        while len(gmif) % 4:
            gmif += b'\xFF'
    btaf = b'BTAF' + struct.pack('<IHH', 12 + 8 * len(fat), len(fat), 0) + \
        b''.join(struct.pack('<2I', s, e) for s, e in fat)
    gm = b'GMIF' + struct.pack('<I', 8 + len(gmif)) + gmif
    body = btaf + btnf + gm
    return b'NARC' + struct.pack('<HHIHH', 0xFFFE, 0x0100, 16 + len(body), 16, 3) + body


def narc_extract(path, out_dir):
    files, btnf = narc_read(open(path, 'rb').read())
    os.makedirs(out_dir, exist_ok=True)
    order = []
    for name, d in files:
        dst = os.path.join(out_dir, name)
        os.makedirs(os.path.dirname(dst) or out_dir, exist_ok=True)
        open(dst, 'wb').write(d)
        order.append(name)
    open(os.path.join(out_dir, '_narc_btnf.bin'), 'wb').write(btnf)
    json.dump(order, open(os.path.join(out_dir, '_narc_order.json'), 'w', encoding='utf-8'), indent=1)
    return len(files)


def narc_pack(in_dir, out_path):
    order = json.load(open(os.path.join(in_dir, '_narc_order.json'), encoding='utf-8'))
    btnf = open(os.path.join(in_dir, '_narc_btnf.bin'), 'rb').read()
    files = [open(os.path.join(in_dir, n), 'rb').read() for n in order]
    open(out_path, 'wb').write(narc_build(files, btnf))
    return len(files)


# ---------------------------------------------------------------- BMG

BMG_ENC = {1: 'cp1252', 2: 'utf-16-le', 3: 'shift_jis', 4: 'utf-8'}


def _bmg_sections(data):
    p = 0x20
    out = []
    while p + 8 <= len(data):
        magic, size = data[p:p + 4], struct.unpack_from('<I', data, p + 4)[0]
        if size == 0:
            break
        out.append((magic, p, size))
        p += size
    return out


def _decode_bmg_string(dat, off, enc):
    """Converte para texto; códigos de controle viram {1A xx ..} em hex."""
    wide = enc == 'utf-16-le'
    unit = 2 if wide else 1
    p, buf, parts = off, bytearray(), []

    def flush():
        if buf:
            parts.append(bytes(buf).decode(enc, 'replace')
                         .replace('\\', '\\\\').replace('{', '\\{').replace('}', '\\}'))
            buf.clear()
    while p < len(dat):
        c = int.from_bytes(dat[p:p + unit], 'little')
        if c == 0:
            break
        if c == 0x1A:
            ln = dat[p + unit]
            flush()
            parts.append('{' + dat[p:p + ln].hex(' ') + '}')
            p += ln
            continue
        buf += dat[p:p + unit]; p += unit
    flush()
    return ''.join(parts)


def _encode_bmg_string(text, enc):
    out = bytearray()
    i = 0
    plain = ''
    while i < len(text):
        ch = text[i]
        if ch == '\\' and i + 1 < len(text):
            plain += text[i + 1]; i += 2; continue
        if ch == '{':
            j = text.index('}', i)
            out += plain.encode(enc); plain = ''
            out += bytes.fromhex(text[i + 1:j])
            i = j + 1; continue
        plain += ch; i += 1
    out += plain.encode(enc)
    out += b'\0\0' if enc == 'utf-16-le' else b'\0'
    return bytes(out)


def bmg_read(data):
    assert data[:8] == b'MESGbmg1', 'não é BMG'
    enc = BMG_ENC.get(data[0x10], 'utf-16-le')
    secs = {m: (p, s) for m, p, s in _bmg_sections(data)}
    ip, _ = secs[b'INF1']
    dp, dsize = secs[b'DAT1']
    count, esize = struct.unpack_from('<HH', data, ip + 8)
    dat = data[dp + 8:dp + dsize]
    msgs = []
    for i in range(count):
        off = struct.unpack_from('<I', data, ip + 16 + i * esize)[0]
        msgs.append(_decode_bmg_string(dat, off, enc))
    return msgs, enc


def bmg_write(data, texts):
    """Reconstrói o BMG original trocando os textos (mesma quantidade)."""
    enc = BMG_ENC.get(data[0x10], 'utf-16-le')
    secs = _bmg_sections(data)
    out_secs = []
    inf = None
    for magic, p, size in secs:
        if magic == b'INF1':
            inf = bytearray(data[p:p + size])
    count, esize = struct.unpack_from('<HH', inf, 8)
    assert len(texts) == count, f'esperado {count} textos, veio {len(texts)}'
    unit0 = b'\0\0' if enc == 'utf-16-le' else b'\0'
    dat = bytearray(unit0)  # offset 0 = texto vazio
    cache = {}
    for i, t in enumerate(texts):
        if t == '':
            off = 0
        elif t in cache:
            off = cache[t]
        else:
            off = len(dat); cache[t] = off
            dat += _encode_bmg_string(t, enc)
        struct.pack_into('<I', inf, 16 + i * esize, off)
    while (len(dat) + 8) % 32:
        dat.append(0)
    dat_sec = b'DAT1' + struct.pack('<I', len(dat) + 8) + dat
    for magic, p, size in secs:
        out_secs.append(bytes(inf) if magic == b'INF1' else dat_sec if magic == b'DAT1' else data[p:p + size])
    body = b''.join(out_secs)
    head = bytearray(data[:0x20])
    struct.pack_into('<I', head, 8, 0x20 + len(body))
    return bytes(head) + body


def bmg_export(path, json_path):
    msgs, enc = bmg_read(open(path, 'rb').read())
    rows = [{'id': i, 'original': m, 'traducao': ''} for i, m in enumerate(msgs)]
    json.dump(rows, open(json_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return len(rows), enc


def bmg_import(path, json_path, out_path):
    rows = json.load(open(json_path, encoding='utf-8'))
    texts = [r['traducao'] or r['original'] for r in sorted(rows, key=lambda r: r['id'])]
    open(out_path, 'wb').write(bmg_write(open(path, 'rb').read(), texts))
    return len(texts)


# ---------------------------------------------------------------- detecção

def identify(data):
    if data[:4] == b'NARC':
        return 'narc'
    if data[:8] == b'MESGbmg1':
        return 'bmg'
    t = lz_type(data)
    if t:
        try:
            dec = lz_decompress(data)
            return f'lz{t:x}:' + (identify(dec) or 'bin')
        except Exception:
            return None
    return None
