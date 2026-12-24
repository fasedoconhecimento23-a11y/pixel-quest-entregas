"""Formatação de números para português europeu (texto simples e HTML)."""

from __future__ import annotations


def _com_separador(valor: float, casas: int) -> str:
    texto = f"{float(valor):,.{casas}f}"
    texto = texto.replace(",", "\u00a0").replace(".", ",")
    return texto.replace("\u00a0", " ")


def fmt_valor(valor, unidade: str = "", com_unidade: bool = False) -> str:
    if valor is None:
        return "não medido"
    if unidade == "contagem":
        texto = str(int(round(float(valor))))
    elif unidade == "ms":
        casas = 0 if float(valor).is_integer() else 1
        texto = _com_separador(valor, casas)
    elif unidade in ("MB", "%"):
        texto = _com_separador(valor, 1)
    else:
        casas = 0 if float(valor).is_integer() else 2
        texto = _com_separador(valor, casas)
    if com_unidade and unidade and unidade != "contagem":
        return f"{texto} {unidade}"
    return texto


def fmt_diferenca(valor, unidade: str = "") -> str:
    if valor is None:
        return "—"
    if abs(float(valor)) < 1e-9:
        texto = "0"
    else:
        sinal = "+" if valor > 0 else "-"
        texto = sinal + fmt_valor(abs(valor), unidade)
    if unidade and unidade != "contagem":
        texto += " " + unidade
    return texto


def fmt_percentagem(valor) -> str:
    if valor is None:
        return "—"
    if abs(float(valor)) < 0.05:
        return "0,0 %"
    sinal = "+" if valor > 0 else "-"
    return sinal + _com_separador(abs(valor), 1) + " %"


def fmt_condicao(valor) -> str:
    if valor is None:
        return "não disponível"
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, str) and valor == "":
        return "—"
    return str(valor)


def texto_veredicto(veredicto: str) -> str:
    return {
        "regressao": "Regressão",
        "melhoria": "Melhoria",
        "sem_diferenca": "Sem diferença acima do ruído",
        "insuficiente": "Sem repetições suficientes",
        "nao_medido": "Não medido",
    }.get(veredicto, veredicto)
