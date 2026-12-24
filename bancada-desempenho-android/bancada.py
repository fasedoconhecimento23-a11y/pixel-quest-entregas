#!/usr/bin/env python3
"""Bancada de Desempenho Android — comando local.

Uso típico:
  python3 bancada.py medir --app com.exemplo.jogo --roteiro roteiros/fluentia-world.json \\
      --etiqueta "A - 1.0.0" --repeticoes 3 --saida resultados/a.json
  # instalar a versão B fora da bancada, ou com: python3 bancada.py instalar --apk b.apk --confirmo
  python3 bancada.py medir --app com.exemplo.jogo --roteiro roteiros/fluentia-world.json \\
      --etiqueta "B - 1.1.0" --repeticoes 3 --saida resultados/b.json
  python3 bancada.py comparar --a resultados/a.json --b resultados/b.json --saida relatorio.html

Códigos de saída: 0 = ok / sem regressão; 1 = comparação com regressão;
2 = erro de entrada, aparelho ou dados; 130 = interrompido pelo operador.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from bancada import VERSAO
from bancada.adb import selecionar_aparelho
from bancada.comparacao import carregar_resultado, comparar, resumo_texto
from bancada.erros import BancadaErro
from bancada.motor import (
    medir,
    obter_info_app,
    recolher_aparelho,
    recolher_condicoes,
)
from bancada.relatorio import gerar_html
from bancada.roteiros import carregar_roteiro

_RE_APP = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+$")


def _slug(texto: str) -> str:
    limpo = re.sub(r"[^A-Za-z0-9]+", "-", texto or "").strip("-").lower()
    return limpo or "versao"


def _escrever_json(caminho: Path, dados: dict) -> None:
    if str(caminho.parent) not in ("", "."):
        caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(
        json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _validar_app(app: str) -> str:
    app = (app or "").strip()
    if not _RE_APP.match(app):
        raise BancadaErro(
            f"Identificador de app inválido: {app!r}. Use o package id, por exemplo "
            "com.exemplo.fluentiaworld."
        )
    return app


def cmd_medir(args) -> int:
    app = _validar_app(args.app)
    roteiro = carregar_roteiro(args.roteiro)
    if args.repeticoes < 2:
        raise BancadaErro("Use pelo menos 2 repetições (--repeticoes 2 ou mais).")
    if args.pausa < 0:
        raise BancadaErro("--pausa tem de ser >= 0.")
    adb, info = selecionar_aparelho(args.adb, args.serial)

    etiqueta = args.etiqueta or ""
    if args.saida:
        caminho_saida = Path(args.saida)
    else:
        carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
        caminho_saida = Path("resultados") / f"{app}_{_slug(etiqueta)}_{carimbo}.json"

    print(
        f"A medir {roteiro['jogo']} — app {app} — etiqueta {etiqueta or '(sem etiqueta)'}"
    )
    print(
        f"Roteiro: {args.roteiro} · repetições: {args.repeticoes} · "
        f"menu: {'manual (forçado)' if args.menu_manual else roteiro['menu']['metodo']}"
    )

    resultado = medir(
        adb,
        app,
        roteiro,
        etiqueta=etiqueta,
        repeticoes=args.repeticoes,
        roteiro_caminho=str(args.roteiro),
        pausa_entre_repeticoes_s=args.pausa,
        menu_manual=args.menu_manual,
        notas=args.notas or "",
        logger=lambda msg: print(msg, flush=True),
        info_aparelho=info,
    )
    _escrever_json(caminho_saida, resultado)

    info_app = resultado.get("app_info") or {}
    validas = [
        r for r in resultado["repeticoes"] if r.get("estado") == "ok"
    ]
    print(
        f"Versão instalada lida do aparelho: {info_app.get('version_name')} "
        f"(código {info_app.get('version_code')})."
    )
    print(f"Repetições válidas: {len(validas)}/{resultado.get('repeticoes_pedidas', args.repeticoes)}.")
    print(f"Resultado guardado em: {caminho_saida}")
    if resultado.get("interrompido"):
        print(
            "Medição interrompida: " + str(resultado["interrompido"].get("motivo")),
            file=sys.stderr,
        )
        return 2
    if not validas:
        print(
            "Aviso: nenhuma repetição ficou válida. O resultado não tem valores medidos; "
            "não será possível concluir uma comparação.",
            file=sys.stderr,
        )
    return 0


def cmd_comparar(args) -> int:
    resultado_a = carregar_resultado(args.a)
    resultado_b = carregar_resultado(args.b)
    comparacao = comparar(resultado_a, resultado_b)
    caminho = gerar_html(comparacao, resultado_a, resultado_b, args.saida)
    print(resumo_texto(comparacao))
    print(f"\nRelatório HTML offline: {caminho}")
    if comparacao.get("fonte") != "dispositivo":
        print("Nota: amostra com dados fictícios — medições reais por fazer.")
    if comparacao.get("pioraram"):
        return 1
    return 0


def cmd_instalar(args) -> int:
    if not args.confirmo:
        print(
            "Instalação cancelada. Para instalar expressamente uma versão de teste, "
            "indique o APK e volte a correr com --confirmo.",
            file=sys.stderr,
        )
        return 2
    apk = Path(args.apk)
    if not apk.is_file():
        raise BancadaErro(f"APK não encontrado: {apk}")
    app = _validar_app(args.app) if args.app else None
    adb, _ = selecionar_aparelho(args.adb, args.serial)
    antes = obter_info_app(adb, app, exigir=False) if app else None
    try:
        saida = adb.executar(["install", "-r", str(apk)], timeout=300)
    except BancadaErro:
        raise
    if "Success" not in saida:
        raise BancadaErro(
            "A instalação falhou (adb install -r não devolveu Success). "
            f"Detalhe: {saida.strip()[:300]}"
        )
    print(
        "APK instalado com «adb install -r»: a versão anterior foi substituída e os "
        "dados da app foram preservados. Nada foi desinstalado nem apagado."
    )
    depois = obter_info_app(adb, app, exigir=False) if app else None
    if app:
        print(
            f"App {app}: antes {antes.get('version_name') if antes else 'não instalada'} "
            f"→ agora {depois.get('version_name') if depois else 'não foi possível ler'}"
        )
    return 0


def cmd_aparelho(args) -> int:
    adb, info = selecionar_aparelho(args.adb, args.serial)
    aparelho = recolher_aparelho(adb, info)
    condicoes = recolher_condicoes(adb)
    print(
        f"Aparelho ligado: {aparelho.get('fabricante') or '?'} {aparelho.get('modelo') or '?'} · "
        f"Android {aparelho.get('android') or '?'} (SDK {aparelho.get('sdk') or '?'})"
    )
    print(
        f"Bateria: {condicoes.get('bateria_pct')}% · carregando: {condicoes.get('carregando')} · "
        f"temperatura: {condicoes.get('temperatura_c')} °C · brilho: {condicoes.get('brilho')}"
    )
    print(f"Identificador de série (hash): {aparelho.get('serie_hash')}")
    return 0


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bancada.py",
        description=(
            "Bancada de Desempenho Android — mede arranque até ao menu utilizável, "
            "memória, bloqueios, encerramentos e (quando fiável) fluidez de duas "
            "versões instaladas do mesmo jogo num Android físico ligado por USB."
        ),
        epilog=(
            "Fluxo: medir a versão A → instalar a versão B (fora da bancada ou com "
            "«instalar --apk ... --confirmo») → medir a versão B → comparar. "
            "A bancada nunca desinstala a app nem apaga dados."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"bancada-desempenho-android {VERSAO}",
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    p_medir = sub.add_parser("medir", help="medir uma versão instalada")
    p_medir.add_argument("--app", required=True, help="identificador da app (package id)")
    p_medir.add_argument("--roteiro", required=True, help="ficheiro JSON do roteiro do jogo")
    p_medir.add_argument("--etiqueta", default="", help="nome curto desta versão (ex.: A - 1.0.0)")
    p_medir.add_argument("--repeticoes", type=int, default=3, help="número de repetições (mínimo 2; omissão 3)")
    p_medir.add_argument("--saida", default="", help="ficheiro JSON de resultado (omissão: resultados/…)")
    p_medir.add_argument("--serial", default="", help="identificador do aparelho (adb devices)")
    p_medir.add_argument("--adb", default="adb", help="caminho ou nome do executável adb (omissão: adb)")
    p_medir.add_argument(
        "--menu-manual",
        action="store_true",
        help="ignora o método do roteiro e espera que o operador carregue Enter quando o menu estiver utilizável",
    )
    p_medir.add_argument("--pausa", type=float, default=2.0, help="segundos entre repetições (omissão: 2)")
    p_medir.add_argument("--notas", default="", help="notas das condições (ex.: modo avião, ventoinha)")
    p_medir.set_defaults(funcao=cmd_medir)

    p_comparar = sub.add_parser("comparar", help="comparar duas medições e gerar relatório HTML")
    p_comparar.add_argument("--a", required=True, help="resultado JSON da versão A (referência)")
    p_comparar.add_argument("--b", required=True, help="resultado JSON da versão B (candidata)")
    p_comparar.add_argument("--saida", required=True, help="ficheiro HTML de saída")
    p_comparar.set_defaults(funcao=cmd_comparar)

    p_instalar = sub.add_parser(
        "instalar", help="instalar expressamente um APK de teste com adb install -r (preserva dados)"
    )
    p_instalar.add_argument("--apk", required=True, help="caminho do APK de teste")
    p_instalar.add_argument("--app", default="", help="identificador da app (para mostrar a versão antes/depois)")
    p_instalar.add_argument(
        "--confirmo",
        action="store_true",
        help="confirma que o operador escolheu expressamente esta versão de teste",
    )
    p_instalar.add_argument("--serial", default="")
    p_instalar.add_argument("--adb", default="adb")
    p_instalar.set_defaults(funcao=cmd_instalar)

    p_aparelho = sub.add_parser("aparelho", help="mostrar modelo, versão Android e condições do aparelho ligado")
    p_aparelho.add_argument("--serial", default="")
    p_aparelho.add_argument("--adb", default="adb")
    p_aparelho.set_defaults(funcao=cmd_aparelho)

    return parser


def main(argv=None) -> int:
    parser = construir_parser()
    args = parser.parse_args(argv)
    try:
        return args.funcao(args)
    except BancadaErro as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrompido pelo operador. Nenhum valor foi inventado.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
