# nds-traducao-tools

Ferramentas em Python puro (sem dependências) para tradução de jogos de Nintendo DS.

## nds_tool.py
- `info jogo.nds` — lista arquivos da ROM
- `extract jogo.nds out` — extrai sistema de arquivos (data/), arm9/arm7/overlays (sys/) e manifest.json
- `rebuild jogo.nds out novo.nds` — remonta a ROM com os arquivos alterados (reescreve FAT, tamanho e CRC do cabeçalho)
- `strings arquivo_ou_pasta [--min 4] [--enc latin-1|shift_jis|utf-16le]` — procura textos com offset

## Status (Devil Survivor 2, código TDVE)
- Extração da ROM: funciona (378 arquivos, 29 overlays). `rebuild` ainda não testado em emulador.
- `Data/target.ndx`: árvore de nomes decifrada — bloco = u16 contagem, depois entradas (u16 tamanho do nome, nome, u32). u32 != 0 → offset de subpasta; 0 → arquivo (índice em ordem de percurso). 24.523 arquivos.
- `Data/target.idx`: formato ainda NÃO decifrado (offset/tamanho de cada arquivo em `target.bin`). Começa com `00 08 00 00 00 00 00 00`, seguido de entradas de 6 bytes (aparentemente 3+3 bytes); mais adiante o padrão muda.
- `.cmp`: compressão desconhecida.

## Próximos passos
1. Decifrar `target.idx` → extrair `target.bin`
2. Descomprimir `.cmp`
3. Exportar/reinserir textos de `Event/*.cmp` e `tbl/`

ROMs e arquivos extraídos não fazem parte deste repositório.
