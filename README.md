# nds-traducao-tools

Ferramentas em Python puro (sem dependências) para tradução de jogos de Nintendo DS.

## nds_tool.py
- `info jogo.nds` — lista arquivos da ROM
- `extract jogo.nds out` — extrai sistema de arquivos (data/), arm9/arm7/overlays (sys/) e manifest.json
- `rebuild jogo.nds out novo.nds` — remonta a ROM com os arquivos alterados (reescreve FAT, tamanho e CRC do cabeçalho)
- `strings arquivo_ou_pasta [--min 4] [--enc latin-1|shift_jis|utf-16le]` — procura textos com offset

- `scan pasta` — identifica arquivos NARC, BMG e comprimidos LZ10/LZ11 (inclusive o que há dentro)
- `lz-d entrada saida` / `lz-c entrada saida [11]` — descomprime / comprime LZ10 ou LZ11 (compressor seguro para VRAM)
- `narc-x arquivo.narc pasta` / `narc-p pasta novo.narc` — abre / remonta pacotes NARC (guarda ordem e nomes)
- `bmg-export arquivo.bmg textos.json` / `bmg-import arquivo.bmg textos.json novo.bmg` — exporta diálogos BMG para JSON (`original` / `traducao`) e reinsere. Códigos de controle aparecem como `{1a ..}` em hex e devem ser mantidos; `{`, `}` e `\\` literais vêm escapados com `\\`.

## Fluxo de tradução
1. `extract` a ROM
2. `scan` na pasta extraída para ver o que é NARC/BMG/LZ
3. `lz-d` e `narc-x` até chegar nos arquivos de texto
4. `bmg-export`, traduzir o campo `traducao`, `bmg-import`
5. Remontar na ordem inversa (`narc-p`, `lz-c` com o mesmo tipo LZ do original)
6. `rebuild` da ROM e testar no emulador

Jogos com formato próprio (como o abaixo) precisam de engenharia reversa específica; `strings` ajuda a localizar texto não comprimido.

## Testes
LZ10/LZ11, NARC e BMG testados com ida e volta (dados reais e sintéticos). `rebuild` testado em ROM real: arquivo alterado e aumentado foi gravado e lido corretamente, demais arquivos idênticos. Ainda não testado em emulador.

## Status (Devil Survivor 2, código TDVE)
- Extração da ROM: funciona (378 arquivos, 29 overlays).
- `Data/target.ndx`: árvore de nomes decifrada — bloco = u16 contagem, depois entradas (u16 tamanho do nome, nome, u32). u32 != 0 → offset de subpasta; 0 → arquivo (índice em ordem de percurso). 24.523 arquivos.
- `Data/target.idx`: formato ainda NÃO decifrado (offset/tamanho de cada arquivo em `target.bin`). Começa com `00 08 00 00 00 00 00 00`, seguido de entradas de 6 bytes (aparentemente 3+3 bytes); mais adiante o padrão muda.
- `.cmp`: compressão desconhecida.

## Próximos passos
1. Decifrar `target.idx` → extrair `target.bin`
2. Descomprimir `.cmp`
3. Exportar/reinserir textos de `Event/*.cmp` e `tbl/`

ROMs e arquivos extraídos não fazem parte deste repositório.
