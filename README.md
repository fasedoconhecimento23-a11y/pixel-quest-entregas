# Pixel Quest — Entregas

ZIPs prontos a descarregar na pasta `entregas/`.

| Ficheiro | Conteudo | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| `entregas/Pixel_Quest_Comandos_Tateis.zip` | Modulo de comandos tateis, demonstracao offline, testes e README | 19645 | `9784c892dcb1a7fece801f382a3a8e2a20def3c877c00a7fcc5b5f62acaec6ae` |
| `entregas/Pixel_Oficina_de_Duelos.zip` | Oficina de duelos sem disparos (completa) | 107549 | `c205a61f735e0cf0ef5c03757db0071a738f0fb7899dd8f4bcffd84df55e7e34` |

Verificacao: `sha256sum -c SHA256SUMS.txt` dentro da pasta `entregas/`.

## Bancada de Desempenho Android

Ferramenta local (Python 3, sem dependencias externas) para comparar duas versoes instaladas do mesmo jogo num Android fisico por USB: Fluentia World, MathBrave, Pixel Quest, GrandMaster World e Dragon Duel privado. Sem codigo dos projetos, sem GitHub Actions e sem compilacoes remotas.

- Pasta: `bancada-desempenho-android/` — abrir em https://github.com/fasedoconhecimento23-a11y/pixel-quest-entregas/tree/main/bancada-desempenho-android
- Documentacao: https://github.com/fasedoconhecimento23-a11y/pixel-quest-entregas/blob/main/bancada-desempenho-android/README.md
- ZIP de toda a entrega (descarregar): https://github.com/fasedoconhecimento23-a11y/pixel-quest-entregas/archive/refs/heads/main.zip

Inclui o comando `bancada.py` (`medir`, `comparar`, `instalar`, `aparelho`), cinco roteiros adaptaveis, gerador de relatorio HTML offline, simulador local e 49 testes automaticos.

**Estado: validada com dados ficticios e 49 testes; medicoes reais por fazer** (nao houve acesso a um Android fisico).
