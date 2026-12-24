#!/usr/bin/env python3
"""Gera a amostra fictícia (dois resultados + relatório HTML offline).

Usa o simulador local; os resultados ficam marcados com fonte "simulacao" e o
relatório mostra «medições reais por fazer».
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from bancada.comparacao import comparar, resumo_texto  # noqa: E402
from bancada.relatorio import gerar_html  # noqa: E402
from simulador.cenarios import cenario_fluentia, medir_simulado  # noqa: E402

PASTA = Path(__file__).resolve().parent


def main() -> int:
    roteiro_caminho = BASE / "roteiros" / "fluentia-world.json"
    res_a, adb_a, _ = medir_simulado(
        cenario_fluentia("A"),
        roteiro_caminho=roteiro_caminho,
        etiqueta="A — 1.0.0 (amostra)",
        gerado_em="2026-12-24T08:30:00+00:00",
        logger=lambda m: print("A:", m),
    )
    res_b, adb_b, _ = medir_simulado(
        cenario_fluentia("B"),
        roteiro_caminho=roteiro_caminho,
        etiqueta="B — 1.1.0 (amostra)",
        gerado_em="2026-12-24T08:35:00+00:00",
        logger=lambda m: print("B:", m),
    )
    for nome, dados in (("fluentia_a.json", res_a), ("fluentia_b.json", res_b)):
        (PASTA / nome).write_text(
            json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    comp = comparar(res_a, res_b)
    gerar_html(comp, res_a, res_b, PASTA / "relatorio_fluentia.html")
    print()
    print(resumo_texto(comp))
    print()
    print("Amostra escrita em:", PASTA)
    print("Comandos usados pelo simulador A:", len(adb_a.comandos), "· B:", len(adb_b.comandos))
    return 0


if __name__ == "__main__":
    sys.exit(main())
