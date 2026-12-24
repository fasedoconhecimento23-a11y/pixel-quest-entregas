"""Cálculos estatísticos simples, sem dependências externas."""

from __future__ import annotations

import math


def mediana(valores):
    vals = sorted(float(v) for v in valores)
    n = len(vals)
    if n == 0:
        return None
    meio = n // 2
    if n % 2:
        return vals[meio]
    return (vals[meio - 1] + vals[meio]) / 2.0


def mad(valores, med=None):
    """Desvio absoluto mediano."""
    vals = [float(v) for v in valores]
    if not vals:
        return None
    if med is None:
        med = mediana(vals)
    return mediana([abs(v - med) for v in vals])


def percentil(valores, p):
    vals = sorted(float(v) for v in valores)
    n = len(vals)
    if n == 0:
        return None
    if n == 1:
        return vals[0]
    k = (n - 1) * (p / 100.0)
    inf = math.floor(k)
    sup = math.ceil(k)
    if inf == sup:
        return vals[int(k)]
    return vals[inf] + (vals[sup] - vals[inf]) * (k - inf)


def resumo(valores):
    """Devolve mediana, mínimo, máximo, amplitude e MAD. Ignora None."""
    vals = [float(v) for v in valores if v is not None]
    if not vals:
        return None
    med = mediana(vals)
    return {
        "n": len(vals),
        "mediana": med,
        "minimo": min(vals),
        "maximo": max(vals),
        "amplitude": max(vals) - min(vals),
        "mad": mad(vals, med),
    }


def detetar_atipicos(valores):
    """Devolve os índices (0-based, na ordem recebida) de valores anormalmente altos.

    Regra conservadora: só com 3 ou mais medições; valor > 2 × mediana e
    valor > mediana + 3 × 1,4826 × MAD. Serve para avisar «execução
    anormalmente lenta», sem apagar a medição.
    """
    vals = [None if v is None else float(v) for v in valores]
    validos = [v for v in vals if v is not None]
    if len(validos) < 3:
        return []
    med = mediana(validos)
    md = mad(validos, med)
    if med is None or md is None:
        return []
    limiar = med + 3.0 * 1.4826 * md
    indices = []
    for i, v in enumerate(vals):
        if v is None:
            continue
        if v > max(2.0 * med, 0.0) and v > limiar:
            indices.append(i)
    return indices


def comparar_series(valores_a, valores_b):
    """Compara as séries de valores da versão A e da versão B.

    Todos os indicadores da bancada são «quanto menor, melhor»:
    tempo até o menu, memória PSS, tempo de fotograma, % de fotogramas acima
    do limiar, contagem de bloqueios e contagem de encerramentos.

    Regra: há regressão só quando a mediana de B é maior do que a mediana de
    A e a diferença é MAIOR do que o ruído observado, onde ruído observado =
    maior amplitude (máximo - mínimo) das duas versões. Sem pelo menos 2
    medições válidas por versão, não se conclui.
    """
    a = [float(v) for v in valores_a if v is not None]
    b = [float(v) for v in valores_b if v is not None]
    res = {
        "n_a": len(a),
        "n_b": len(b),
        "resumo_a": resumo(a),
        "resumo_b": resumo(b),
        "diferenca": None,
        "diferenca_pct": None,
        "ruido": None,
        "veredicto": "nao_medido",
        "motivo": None,
    }
    if not a and not b:
        res["motivo"] = "Sem medições válidas em A nem em B."
        return res
    if not a:
        res["motivo"] = "Sem medições válidas em A."
        return res
    if not b:
        res["motivo"] = "Sem medições válidas em B."
        return res
    if len(a) < 2 or len(b) < 2:
        res["motivo"] = (
            "São precisas pelo menos 2 medições válidas por versão para "
            "estimar o ruído observado."
        )
        res["veredicto"] = "insuficiente"
        return res

    ra = res["resumo_a"]
    rb = res["resumo_b"]
    dif = rb["mediana"] - ra["mediana"]
    ruido = max(ra["amplitude"], rb["amplitude"])
    res["diferenca"] = dif
    res["ruido"] = ruido
    if ra["mediana"] != 0:
        res["diferenca_pct"] = 100.0 * dif / ra["mediana"]

    if dif > ruido:
        res["veredicto"] = "regressao"
    elif dif < -ruido:
        res["veredicto"] = "melhoria"
    else:
        res["veredicto"] = "sem_diferenca"
    return res
