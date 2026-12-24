"""Carregar, validar e resumir roteiros de medição por jogo."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .erros import RoteiroInvalido

ACOES_VALIDAS = ("esperar", "tocar", "tocar_texto", "deslizar", "tecla")
METODOS_MENU = ("uiautomator", "logcat", "manual")


def _inteiro_nao_negativo(valor, campo: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        raise RoteiroInvalido(f"O campo «{campo}» tem de ser um inteiro >= 0.")
    return valor


def _numero_positivo(valor, campo: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or float(valor) <= 0:
        raise RoteiroInvalido(f"O campo «{campo}» tem de ser um número > 0.")
    return float(valor)


def _validar_seletor(seletor, campo: str) -> dict:
    if not isinstance(seletor, dict) or not seletor:
        raise RoteiroInvalido(
            f"O campo «{campo}» tem de ser um objeto com pelo menos um de: texto, resource_id, descricao."
        )
    permitidos = {"texto", "resource_id", "descricao"}
    desconhecidos = set(seletor) - permitidos
    if desconhecidos:
        raise RoteiroInvalido(
            f"O campo «{campo}» tem chaves desconhecidas: {', '.join(sorted(desconhecidos))}."
        )
    for chave, valor in seletor.items():
        if not isinstance(valor, str) or not valor.strip():
            raise RoteiroInvalido(f"«{campo}.{chave}» tem de ser texto não vazio.")
    return dict(seletor)


def validar_roteiro(roteiro) -> dict:
    if not isinstance(roteiro, dict):
        raise RoteiroInvalido("O roteiro tem de ser um objeto JSON.")
    jogo = roteiro.get("jogo")
    if not isinstance(jogo, str) or not jogo.strip():
        raise RoteiroInvalido("O roteiro precisa de «jogo» (texto não vazio).")

    menu = roteiro.get("menu")
    if not isinstance(menu, dict):
        raise RoteiroInvalido("O roteiro precisa de «menu» (objeto).")
    metodo = menu.get("metodo")
    if metodo not in METODOS_MENU:
        raise RoteiroInvalido(
            "«menu.metodo» tem de ser um de: " + ", ".join(METODOS_MENU) + "."
        )
    tempo_maximo = _numero_positivo(menu.get("tempo_maximo_s", 60), "menu.tempo_maximo_s")
    intervalo = _numero_positivo(menu.get("intervalo_s", 0.5), "menu.intervalo_s")
    menu_limpo = {
        "metodo": metodo,
        "tempo_maximo_s": tempo_maximo,
        "intervalo_s": intervalo,
    }
    if metodo == "uiautomator":
        menu_limpo["seletor"] = _validar_seletor(menu.get("seletor"), "menu.seletor")
    elif metodo == "logcat":
        padrao = menu.get("regex")
        if not isinstance(padrao, str) or not padrao:
            raise RoteiroInvalido("Com «menu.metodo = logcat», «menu.regex» é obrigatório.")
        try:
            re.compile(padrao)
        except re.error as exc:
            raise RoteiroInvalido(f"«menu.regex» não é uma expressão regular válida: {exc}")
        menu_limpo["regex"] = padrao
    if "nota" in menu:
        menu_limpo["nota"] = str(menu["nota"])

    etapas = roteiro.get("etapas")
    if not isinstance(etapas, list) or not etapas:
        raise RoteiroInvalido("O roteiro precisa de «etapas» (lista com pelo menos uma etapa).")
    nomes_vistos = set()
    etapas_limpas = []
    for i, etapa in enumerate(etapas, start=1):
        if not isinstance(etapa, dict):
            raise RoteiroInvalido(f"A etapa {i} tem de ser um objeto.")
        nome = etapa.get("nome")
        if not isinstance(nome, str) or not nome.strip():
            raise RoteiroInvalido(f"A etapa {i} precisa de «nome» (texto não vazio).")
        if nome in nomes_vistos:
            raise RoteiroInvalido(f"O nome de etapa «{nome}» está repetido.")
        nomes_vistos.add(nome)
        acao = etapa.get("acao")
        if acao not in ACOES_VALIDAS:
            raise RoteiroInvalido(
                f"A etapa «{nome}» tem «acao» inválida. Use: " + ", ".join(ACOES_VALIDAS) + "."
            )
        limpa = {
            "nome": nome.strip(),
            "acao": acao,
            "amostrar_memoria": bool(etapa.get("amostrar_memoria", True)),
        }
        if acao == "esperar":
            limpa["segundos"] = _numero_positivo(etapa.get("segundos"), f"etapas[{i}].segundos")
        elif acao == "tocar":
            limpa["x"] = _inteiro_nao_negativo(etapa.get("x"), f"etapas[{i}].x")
            limpa["y"] = _inteiro_nao_negativo(etapa.get("y"), f"etapas[{i}].y")
        elif acao == "tocar_texto":
            limpa["seletor"] = _validar_seletor(etapa.get("seletor"), f"etapas[{i}].seletor")
            limpa["tempo_maximo_s"] = _numero_positivo(
                etapa.get("tempo_maximo_s", 10), f"etapas[{i}].tempo_maximo_s"
            )
        elif acao == "deslizar":
            for chave in ("x1", "y1", "x2", "y2"):
                limpa[chave] = _inteiro_nao_negativo(etapa.get(chave), f"etapas[{i}].{chave}")
            limpa["duracao_ms"] = _inteiro_nao_negativo(
                etapa.get("duracao_ms", 300), f"etapas[{i}].duracao_ms"
            )
        elif acao == "tecla":
            tecla = etapa.get("tecla")
            if not isinstance(tecla, str) or not tecla.strip():
                raise RoteiroInvalido(f"A etapa «{nome}» precisa de «tecla» (ex.: HOME ou 4).")
            limpa["tecla"] = tecla.strip()
        etapas_limpas.append(limpa)

    def _opcional_positivo(chave, omissao):
        return _numero_positivo(roteiro.get(chave, omissao), chave)

    minimo = roteiro.get("minimo_fotogramas", 30)
    if isinstance(minimo, bool) or not isinstance(minimo, int) or minimo < 1:
        raise RoteiroInvalido("O campo «minimo_fotogramas» tem de ser um inteiro >= 1.")

    saida = {
        "jogo": jogo.strip(),
        "menu": menu_limpo,
        "assentar_menu_s": _opcional_positivo("assentar_menu_s", 1.0),
        "minimo_fotogramas": minimo,
        "limiar_fotograma_ms": _opcional_positivo("limiar_fotograma_ms", 16.7),
        "etapas": etapas_limpas,
    }
    if "descricao" in roteiro:
        saida["descricao"] = str(roteiro["descricao"])
    if "notas" in roteiro:
        saida["notas"] = str(roteiro["notas"])
    return saida


def carregar_roteiro(caminho: str | Path) -> dict:
    caminho = Path(caminho)
    if not caminho.is_file():
        raise RoteiroInvalido(f"Roteiro não encontrado: {caminho}")
    try:
        bruto = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RoteiroInvalido(f"Não foi possível ler o roteiro {caminho}: {exc}")
    return validar_roteiro(bruto)


def hash_roteiro(roteiro: dict) -> str:
    canonico = json.dumps(roteiro, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()
