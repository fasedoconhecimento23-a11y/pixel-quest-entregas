"""Comparação de duas medições (versão A de referência e versão B candidata)."""

from __future__ import annotations

import json
from pathlib import Path

from . import FORMATO
from .erros import DadosInvalidos
from .estatistica import comparar_series, detetar_atipicos
from .formato import fmt_condicao, fmt_diferenca, fmt_percentagem, fmt_valor

CONDICOES_A_COMPARAR = (
    ("bateria_pct", "Bateria (%)"),
    ("carregando", "A carregar"),
    ("temperatura_c", "Temperatura (°C)"),
    ("brilho", "Brilho (valor do sistema)"),
    ("ecra_aceso", "Ecrã aceso"),
    ("notas", "Notas do operador"),
)


def carregar_resultado(caminho: str | Path) -> dict:
    caminho = Path(caminho)
    if not caminho.is_file():
        raise DadosInvalidos(f"Resultado não encontrado: {caminho}")
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DadosInvalidos(f"Não foi possível ler o resultado {caminho}: {exc}")
    if not isinstance(dados, dict) or dados.get("formato") != FORMATO:
        raise DadosInvalidos(
            f"O ficheiro {caminho} não é um resultado desta bancada (formato esperado: {FORMATO})."
        )
    for campo in ("app", "jogo", "aparelho", "condicoes", "roteiro", "repeticoes", "fonte"):
        if campo not in dados:
            raise DadosInvalidos(f"O resultado {caminho} não tem o campo obrigatório «{campo}».")
    return dados


def _identidade_aparelho(resultado: dict):
    ap = resultado.get("aparelho") or {}
    if ap.get("serie_hash"):
        return ("serie", ap.get("serie_hash"))
    return (
        "dados",
        ap.get("fabricante"),
        ap.get("modelo"),
        ap.get("android"),
        ap.get("sdk"),
    )


def _descricao_aparelho(resultado: dict) -> str:
    ap = resultado.get("aparelho") or {}
    fabricante = ap.get("fabricante") or "?"
    modelo = ap.get("modelo") or "?"
    android = ap.get("android") or "?"
    serie = ap.get("serie_hash") or "?"
    return f"{fabricante} {modelo}, Android {android}, série {serie}"


def _etapas_definidas(roteiro: dict) -> list[dict]:
    limiar = roteiro.get("limiar_fotograma_ms", 16.7)
    etapas = [
        {
            "chave": "arranque_ate_menu_ms",
            "nome": "Arranque a frio até menu utilizável",
            "unidade": "ms",
            "grupo": "Arranque",
        },
        {
            "chave": "memoria_menu_mb",
            "nome": "Memória no menu (PSS)",
            "unidade": "MB",
            "grupo": "Memória",
        },
    ]
    for i, etapa in enumerate(roteiro.get("etapas") or [], start=1):
        etapas.append(
            {
                "chave": f"memoria_etapa_{i}",
                "nome": f"Memória na sessão — {etapa.get('nome', f'etapa {i}')}",
                "unidade": "MB",
                "grupo": "Memória",
            }
        )
    etapas += [
        {
            "chave": "fluidez_p90_ms",
            "nome": "Fluidez — fotograma P90",
            "unidade": "ms",
            "grupo": "Fluidez",
        },
        {
            "chave": "fluidez_acima_limiar_pct",
            "nome": f"Fluidez — fotogramas acima de {fmt_valor(limiar, 'ms')} ms",
            "unidade": "%",
            "grupo": "Fluidez",
        },
        {
            "chave": "bloqueios_anr",
            "nome": "Bloqueios (ANR)",
            "unidade": "contagem",
            "grupo": "Estabilidade",
        },
        {
            "chave": "encerramentos_crash",
            "nome": "Encerramentos (falhas)",
            "unidade": "contagem",
            "grupo": "Estabilidade",
        },
    ]
    return etapas


def _recolher(resultado: dict, chave: str) -> tuple[list, list, list]:
    valores = []
    motivos = []
    indices = []
    for rep in resultado.get("repeticoes") or []:
        metrica = (rep.get("metricas") or {}).get(chave)
        if metrica is None:
            continue
        if metrica.get("valor") is None:
            motivo = metrica.get("motivo") or "não medido"
            if motivo not in motivos:
                motivos.append(motivo)
        else:
            valores.append(metrica["valor"])
            indices.append(rep.get("indice"))
    if not valores:
        for rep in resultado.get("repeticoes") or []:
            if rep.get("estado") != "ok" and rep.get("erro"):
                motivo = f"repetição {rep.get('indice')} falhou: {rep.get('erro')}"
                if motivo not in motivos:
                    motivos.append(motivo)
    return valores, motivos, indices


def comparar(resultado_a: dict, resultado_b: dict) -> dict:
    if resultado_a.get("app") != resultado_b.get("app"):
        raise DadosInvalidos(
            "As duas medições são de apps diferentes "
            f"({resultado_a.get('app')} vs {resultado_b.get('app')}). Não é possível comparar."
        )
    if resultado_a.get("fonte") != resultado_b.get("fonte"):
        raise DadosInvalidos(
            "Uma medição é de um aparelho real e a outra é uma amostra fictícia. "
            "Não misture dados reais com dados de simulação."
        )
    if resultado_a.get("roteiro_hash") != resultado_b.get("roteiro_hash"):
        raise DadosInvalidos(
            "Os roteiros usados nas duas medições são diferentes. "
            "Use exatamente o mesmo roteiro para A e para B."
        )
    modo_a = (resultado_a.get("condicoes") or {}).get("menu_modo")
    modo_b = (resultado_b.get("condicoes") or {}).get("menu_modo")
    if modo_a != modo_b:
        raise DadosInvalidos(
            "O método de deteção do menu é diferente entre A e B "
            f"({modo_a} vs {modo_b}). Use o mesmo método nas duas versões "
            "(mesmo roteiro e a mesma opção --menu-manual)."
        )
    if _identidade_aparelho(resultado_a) != _identidade_aparelho(resultado_b):
        raise DadosInvalidos(
            "As medições foram feitas em aparelhos diferentes: "
            f"A = {_descricao_aparelho(resultado_a)}; "
            f"B = {_descricao_aparelho(resultado_b)}. "
            "Use o mesmo aparelho para as duas versões."
        )

    roteiro = resultado_a["roteiro"]
    etapas = []
    for definicao in _etapas_definidas(roteiro):
        chave = definicao["chave"]
        va, ma, ia = _recolher(resultado_a, chave)
        vb, mb, ib = _recolher(resultado_b, chave)
        base = comparar_series(va, vb)
        if not va and not ma:
            ma = ["sem repetições válidas em A"]
        if not vb and not mb:
            mb = ["sem repetições válidas em B"]
        atipicos_a = []
        atipicos_b = []
        if chave == "arranque_ate_menu_ms":
            for pos in detetar_atipicos(va):
                atipicos_a.append(
                    {"repeticao": ia[pos] if pos < len(ia) else pos + 1, "valor": va[pos]}
                )
            for pos in detetar_atipicos(vb):
                atipicos_b.append(
                    {"repeticao": ib[pos] if pos < len(ib) else pos + 1, "valor": vb[pos]}
                )
        mediana_a = (base.get("resumo_a") or {}).get("mediana")
        mediana_b = (base.get("resumo_b") or {}).get("mediana")
        if atipicos_a:
            med = fmt_valor(mediana_a, definicao["unidade"], True)
            for at in atipicos_a:
                at["aviso"] = (
                    f"Execução anormalmente lenta em A: repetição {at['repeticao']} "
                    f"com {fmt_valor(at['valor'], definicao['unidade'], True)} "
                    f"(mediana {med}). A medição foi mantida nos cálculos."
                )
        if atipicos_b:
            med = fmt_valor(mediana_b, definicao["unidade"], True)
            for at in atipicos_b:
                at["aviso"] = (
                    f"Execução anormalmente lenta em B: repetição {at['repeticao']} "
                    f"com {fmt_valor(at['valor'], definicao['unidade'], True)} "
                    f"(mediana {med}). A medição foi mantida nos cálculos."
                )
        etapas.append(
            {
                **definicao,
                "valores_a": va,
                "valores_b": vb,
                "indices_a": ia,
                "indices_b": ib,
                "motivos_a": ma,
                "motivos_b": mb,
                "comparacao": base,
                "atipicos_a": atipicos_a,
                "atipicos_b": atipicos_b,
            }
        )

    condicoes_a = resultado_a.get("condicoes") or {}
    condicoes_b = resultado_b.get("condicoes") or {}
    avisos_condicoes = []
    for campo, rotulo in CONDICOES_A_COMPARAR:
        va = condicoes_a.get(campo)
        vb = condicoes_b.get(campo)
        if va != vb:
            avisos_condicoes.append(
                f"Condição diferente entre A e B — {rotulo}: A = {fmt_condicao(va)}; "
                f"B = {fmt_condicao(vb)}."
            )

    avisos = list(avisos_condicoes)
    for etapa in etapas:
        for at in etapa.get("atipicos_a", []) + etapa.get("atipicos_b", []):
            if at.get("aviso"):
                avisos.append(at["aviso"])

    pioraram = [e for e in etapas if e["comparacao"]["veredicto"] == "regressao"]
    melhoraram = [e for e in etapas if e["comparacao"]["veredicto"] == "melhoria"]
    nao_medidos = [e for e in etapas if e["comparacao"]["veredicto"] == "nao_medido"]
    insuficientes = [e for e in etapas if e["comparacao"]["veredicto"] == "insuficiente"]
    sem_diferenca = [e for e in etapas if e["comparacao"]["veredicto"] == "sem_diferenca"]

    return {
        "formato": FORMATO,
        "jogo": resultado_a.get("jogo") or roteiro.get("jogo"),
        "app": resultado_a.get("app"),
        "fonte": resultado_a.get("fonte"),
        "a": {
            "etiqueta": resultado_a.get("etiqueta") or "A",
            "app_info": resultado_a.get("app_info") or {},
            "aparelho": resultado_a.get("aparelho") or {},
            "condicoes": condicoes_a,
            "roteiro_hash": resultado_a.get("roteiro_hash"),
            "roteiro_caminho": resultado_a.get("roteiro_caminho"),
            "gerado_em": resultado_a.get("gerado_em"),
            "repeticoes_pedidas": resultado_a.get("repeticoes_pedidas", len(resultado_a.get("repeticoes") or [])),
            "interrompido": resultado_a.get("interrompido"),
        },
        "b": {
            "etiqueta": resultado_b.get("etiqueta") or "B",
            "app_info": resultado_b.get("app_info") or {},
            "aparelho": resultado_b.get("aparelho") or {},
            "condicoes": condicoes_b,
            "roteiro_hash": resultado_b.get("roteiro_hash"),
            "roteiro_caminho": resultado_b.get("roteiro_caminho"),
            "gerado_em": resultado_b.get("gerado_em"),
            "repeticoes_pedidas": resultado_b.get("repeticoes_pedidas", len(resultado_b.get("repeticoes") or [])),
            "interrompido": resultado_b.get("interrompido"),
        },
        "roteiro": roteiro,
        "etapas": etapas,
        "pioraram": pioraram,
        "melhoraram": melhoraram,
        "nao_medidos": nao_medidos,
        "insuficientes": insuficientes,
        "sem_diferenca": sem_diferenca,
        "avisos": avisos,
        "avisos_condicoes": avisos_condicoes,
    }


def resumo_texto(comparacao: dict) -> str:
    """Resumo curto para a consola (e para leitura rápida)."""
    linhas = []
    jogo = comparacao.get("jogo") or comparacao.get("app")
    linhas.append(f"Comparação — {jogo} ({comparacao.get('app')})")
    a = comparacao.get("a") or {}
    b = comparacao.get("b") or {}
    linhas.append(f"A (referência): {a.get('etiqueta')}  |  B (candidata): {b.get('etiqueta')}")
    pior = comparacao.get("pioraram") or []
    if pior:
        linhas.append("Regressões acima do ruído observado:")
        for e in pior:
            c = e["comparacao"]
            ra = c["resumo_a"]
            rb = c["resumo_b"]
            pct = (
                f"; {fmt_percentagem(c['diferenca_pct'])}"
                if c.get("diferenca_pct") is not None
                else ""
            )
            linhas.append(
                f"  - Regressão — {e['nome']}: {fmt_valor(ra['mediana'], e['unidade'], True)} → "
                f"{fmt_valor(rb['mediana'], e['unidade'], True)} "
                f"({fmt_diferenca(c['diferenca'], e['unidade'])}{pct}). "
                f"Ruído observado: {fmt_valor(c['ruido'], e['unidade'], True)}. "
                f"n = {c['n_a']}/{c['n_b']}."
            )
    else:
        linhas.append("Nenhuma regressão acima do ruído observado.")
    for e in comparacao.get("melhoraram") or []:
        c = e["comparacao"]
        pct = (
            f" ({fmt_percentagem(c['diferenca_pct'])})"
            if c.get("diferenca_pct") is not None
            else ""
        )
        linhas.append(
            f"Melhoria: {e['nome']}: {fmt_diferenca(c['diferenca'], e['unidade'])}{pct}."
        )
    for e in comparacao.get("nao_medidos") or []:
        razoes = []
        if e["motivos_b"]:
            razoes.append("B: " + "; ".join(e["motivos_b"]))
        if e["motivos_a"]:
            razoes.append("A: " + "; ".join(e["motivos_a"]))
        linhas.append(
            "Não medido — " + e["nome"] + (": " + " | ".join(razoes) if razoes else "")
        )
    for e in comparacao.get("insuficientes") or []:
        linhas.append(
            f"Sem repetições suficientes — {e['nome']}: {e['comparacao'].get('motivo') or ''}"
        )
    for aviso in comparacao.get("avisos") or []:
        linhas.append("Aviso: " + aviso)
    return "\n".join(linhas)
