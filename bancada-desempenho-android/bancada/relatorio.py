"""Gera o relatório HTML offline (um só ficheiro, sem recursos externos)."""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from . import VERSAO
from .formato import (
    fmt_condicao,
    fmt_diferenca,
    fmt_percentagem,
    fmt_valor,
    texto_veredicto,
)

_CSS = """
:root{--fundo:#f3f5f9;--cartao:#fff;--tinta:#172033;--suave:#5b6475;--linha:#dde2ec;
--azul:#1d4e89;--vermelho:#a3231b;--vermelho-fundo:#fdecea;--verde:#1c6b45;
--verde-fundo:#e8f6ee;--ambar:#7a4d05;--ambar-fundo:#fff4dc;--cinza-fundo:#eef1f6;}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--fundo);color:var(--tinta);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
main{max-width:1120px;margin:0 auto;padding:28px 18px 56px}
h1{font-size:1.65rem;line-height:1.2;margin:0 0 6px}
h2{font-size:1.2rem;margin:0 0 12px}
h3{font-size:1.02rem;margin:0 0 4px}
p{margin:.4rem 0}
small{color:var(--suave)}
code{font:0.9em ui-monospace,SFMono-Regular,Consolas,monospace;background:var(--cinza-fundo);
padding:1px 5px;border-radius:4px;word-break:break-word}
.cabecalho{margin-bottom:18px}
.subtitulo{color:var(--suave);margin:0}
.faixa{border-radius:10px;padding:14px 16px;margin:14px 0;border:1px solid transparent}
.faixa h2{margin-bottom:4px}
.amostra{background:var(--ambar-fundo);border-color:#eccf94;color:#4a3206}
.real{background:var(--verde-fundo);border-color:#b5ddc5;color:#123d28}
.cartao{background:var(--cartao);border:1px solid var(--linha);border-radius:10px;
padding:18px 20px;margin:16px 0;box-shadow:0 1px 2px rgba(23,32,51,.04)}
.cartao > h2{border-bottom:1px solid var(--linha);padding-bottom:8px}
.grade{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:14px}
.bloco{background:var(--fundo);border:1px solid var(--linha);border-radius:8px;padding:12px 14px}
.bloco h3{color:var(--azul)}
.rolar{overflow-x:auto;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%;font-size:.92rem}
th,td{border-bottom:1px solid var(--linha);padding:9px 10px;text-align:left;vertical-align:top}
th{background:var(--fundo);font-weight:600;white-space:nowrap}
tr.grupo td{background:var(--cinza-fundo);font-weight:600;color:var(--suave);
text-transform:uppercase;font-size:.75rem;letter-spacing:.05em;padding:6px 10px}
td.num,th.num{text-align:right;white-space:nowrap}
.etiqueta{display:inline-block;border-radius:999px;padding:2px 10px;font-size:.8rem;
font-weight:600;white-space:nowrap}
.v-regressao{background:var(--vermelho-fundo);color:var(--vermelho)}
.v-melhoria{background:var(--verde-fundo);color:var(--verde)}
.v-neutro{background:var(--cinza-fundo);color:var(--suave)}
.v-nao{background:var(--ambar-fundo);color:var(--ambar)}
.regressao-lista{list-style:none;padding:0;margin:0;display:grid;gap:10px}
.regressao-lista li{background:var(--vermelho-fundo);border:1px solid #f0c2bc;
border-radius:8px;padding:12px 14px}
.regressao-lista .valor{font-size:1.05rem;color:var(--vermelho);font-weight:700}
.lista-avisos{margin:.5rem 0 0;padding-left:20px;color:var(--ambar)}
.lista-avisos li{margin:.25rem 0}
.medido-ok{color:var(--verde);font-weight:600}
.nao-medido{color:var(--ambar);font-weight:600}
.rodape{color:var(--suave);font-size:.85rem;margin-top:22px;text-align:center}
ul.eventos{padding-left:20px;margin:.4rem 0}
ul.eventos li{margin:.3rem 0}
@media print{body{background:#fff}.cartao{break-inside:avoid;box-shadow:none}}
@media (max-width:640px){main{padding:18px 10px 40px}.cartao{padding:14px 12px}}
"""


def esc(valor) -> str:
    return html.escape("" if valor is None else str(valor), quote=True)


def _badge(veredicto: str) -> str:
    classe = {
        "regressao": "v-regressao",
        "melhoria": "v-melhoria",
        "sem_diferenca": "v-neutro",
        "insuficiente": "v-nao",
        "nao_medido": "v-nao",
    }.get(veredicto, "v-neutro")
    return f'<span class="etiqueta {classe}">{esc(texto_veredicto(veredicto))}</span>'


def _rotulo_versao(meta: dict, letra: str) -> str:
    etiqueta = meta.get("etiqueta") or f"Versão {letra}"
    info = meta.get("app_info") or {}
    partes = [etiqueta]
    if info.get("version_name"):
        codigo = info.get("version_code")
        partes.append(
            f"{info.get('version_name')} (código {codigo})" if codigo is not None else str(info.get("version_name"))
        )
    return " · ".join(partes)


def _celula_mediana(etapa: dict, lado: str) -> str:
    unidade = etapa["unidade"]
    comparacao = etapa["comparacao"]
    resumo = comparacao.get("resumo_" + lado)
    motivos = etapa.get("motivos_" + lado) or []
    if resumo is None:
        motivo = "; ".join(motivos[:2]) if motivos else "não medido"
        return (
            '<span class="nao-medido">não medido</span><br>'
            f"<small>{esc(motivo)}</small>"
        )
    html_cell = f"<strong>{esc(fmt_valor(resumo['mediana'], unidade, True))}</strong>"
    detalhe = (
        f"n={resumo['n']} · mín {fmt_valor(resumo['minimo'], unidade)} · "
        f"máx {fmt_valor(resumo['maximo'], unidade)} · "
        f"amplitude {fmt_valor(resumo['amplitude'], unidade)} · "
        f"MAD {fmt_valor(resumo['mad'], unidade)}"
    )
    html_cell += f"<br><small>{esc(detalhe)}</small>"
    if motivos:
        html_cell += f'<br><small class="nao-medido">{esc(motivos[0])}</small>'
    return html_cell


def _secao_piorou(comp: dict) -> str:
    partes = ['<section class="cartao" id="piorou"><h2>O que piorou</h2>']
    pioraram = comp.get("pioraram") or []
    if pioraram:
        partes.append('<ul class="regressao-lista">')
        for e in pioraram:
            c = e["comparacao"]
            u = e["unidade"]
            ra = c["resumo_a"]
            rb = c["resumo_b"]
            pct = (
                f" ({esc(fmt_percentagem(c['diferenca_pct']))})"
                if c.get("diferenca_pct") is not None
                else ""
            )
            partes.append(
                "<li>"
                f"<h3>Etapa: {esc(e['nome'])}</h3>"
                f'<p class="valor">Regressão: {esc(fmt_diferenca(c["diferenca"], u))}'
                f"{pct} em B face a A.</p>"
                f"<p>Mediana: A <strong>{esc(fmt_valor(ra['mediana'], u, True))}</strong> → "
                f"B <strong>{esc(fmt_valor(rb['mediana'], u, True))}</strong>. "
                f"Ruído observado (maior amplitude): {esc(fmt_valor(c['ruido'], u, True))}. "
                f"Repetições válidas: A n={c['n_a']} · B n={c['n_b']}.</p>"
                "</li>"
            )
        partes.append("</ul>")
    else:
        partes.append(
            '<p class="medido-ok">Nenhuma regressão acima do ruído observado.</p>'
        )

    melhoraram = comp.get("melhoraram") or []
    if melhoraram:
        partes.append("<h3 style='margin-top:14px'>Melhorias acima do ruído</h3><ul>")
        for e in melhoraram:
            c = e["comparacao"]
            u = e["unidade"]
            pct = (
                f" ({esc(fmt_percentagem(c['diferenca_pct']))})"
                if c.get("diferenca_pct") is not None
                else ""
            )
            partes.append(
                f"<li>{esc(e['nome'])}: "
                f"{esc(fmt_diferenca(c['diferenca'], u))}{pct}.</li>"
            )
        partes.append("</ul>")

    nao_medidos = comp.get("nao_medidos") or []
    if nao_medidos:
        partes.append("<h3 style='margin-top:14px'>Não medido</h3><ul>")
        for e in nao_medidos:
            razoes = []
            if e.get("motivos_b"):
                razoes.append("B: " + "; ".join(e["motivos_b"]))
            if e.get("motivos_a"):
                razoes.append("A: " + "; ".join(e["motivos_a"]))
            partes.append(
                f"<li><span class='nao-medido'>Não medido</span> — {esc(e['nome'])}"
                + (f" <small>({esc(' | '.join(razoes))})</small>" if razoes else "")
                + "</li>"
            )
        partes.append("</ul>")

    insuficientes = comp.get("insuficientes") or []
    if insuficientes:
        partes.append("<h3 style='margin-top:14px'>Sem repetições suficientes</h3><ul>")
        for e in insuficientes:
            partes.append(
                f"<li>{esc(e['nome'])}: {esc(e['comparacao'].get('motivo') or '')}</li>"
            )
        partes.append("</ul>")

    avisos = comp.get("avisos") or []
    if avisos:
        partes.append('<ul class="lista-avisos">')
        for aviso in avisos:
            partes.append(f"<li>{esc(aviso)}</li>")
        partes.append("</ul>")
    partes.append("</section>")
    return "\n".join(partes)


def _secao_tabela(comp: dict) -> str:
    partes = [
        '<section class="cartao" id="comparacao"><h2>Tabela de comparação por etapa</h2>',
        '<div class="rolar"><table><thead><tr>'
        "<th>Etapa</th><th>A — mediana e dispersão</th><th>B — mediana e dispersão</th>"
        '<th class="num">Diferença (B − A)</th><th class="num">Ruído observado</th><th>Veredicto</th>'
        "</tr></thead><tbody>",
    ]
    grupo_atual = None
    for e in comp.get("etapas") or []:
        if e.get("grupo") != grupo_atual:
            grupo_atual = e.get("grupo")
            partes.append(f'<tr class="grupo"><td colspan="6">{esc(grupo_atual)}</td></tr>')
        c = e["comparacao"]
        u = e["unidade"]
        veredicto = c["veredicto"]
        if c.get("diferenca") is not None:
            dif_html = f"<strong>{esc(fmt_diferenca(c['diferenca'], u))}</strong>"
            if c.get("diferenca_pct") is not None:
                dif_html += f"<br><small>{esc(fmt_percentagem(c['diferenca_pct']))}</small>"
        else:
            dif_html = "—"
        ruido_html = (
            esc(fmt_valor(c["ruido"], u, True)) if c.get("ruido") is not None else "—"
        )
        motivo = ""
        if veredicto in ("nao_medido", "insuficiente") and c.get("motivo"):
            motivo = f"<br><small>{esc(c['motivo'])}</small>"
        partes.append(
            "<tr>"
            f"<th scope='row'>{esc(e['nome'])}<br><small>{esc(e.get('grupo', ''))}</small></th>"
            f"<td>{_celula_mediana(e, 'a')}</td>"
            f"<td>{_celula_mediana(e, 'b')}</td>"
            f'<td class="num">{dif_html}</td>'
            f'<td class="num">{ruido_html}</td>'
            f"<td>{_badge(veredicto)}{motivo}</td>"
            "</tr>"
        )
    partes.append("</tbody></table></div>")
    partes.append(
        "<p><small>Regra: há regressão apenas quando a mediana de B é pior (maior) do que a "
        "de A e a diferença é maior do que o ruído observado (maior amplitude entre A e B). "
        "Todos os indicadores são «quanto menor, melhor». São necessárias pelo menos 2 "
        "medições válidas por versão.</small></p>"
    )
    partes.append("</section>")
    return "\n".join(partes)


def _secao_aparelho(comp: dict) -> str:
    a = comp["a"]
    b = comp["b"]
    ap_a = a.get("aparelho") or {}
    ap_b = b.get("aparelho") or {}
    co_a = a.get("condicoes") or {}
    co_b = b.get("condicoes") or {}

    def linha(rotulo: str, va, vb) -> str:
        return (
            f"<tr><th scope='row'>{esc(rotulo)}</th><td>{esc(fmt_condicao(va))}</td>"
            f"<td>{esc(fmt_condicao(vb))}</td></tr>"
        )

    linhas = [
        "<tr><th colspan='3'>Aparelho (o mesmo nas duas medições)</th></tr>",
        linha("Fabricante / modelo", f"{ap_a.get('fabricante') or '?'} {ap_a.get('modelo') or '?'}", f"{ap_b.get('fabricante') or '?'} {ap_b.get('modelo') or '?'}"),
        linha("Versão Android", ap_a.get("android"), ap_b.get("android")),
        linha("Nível API (SDK)", ap_a.get("sdk"), ap_b.get("sdk")),
        linha("Identificador da série (hash)", ap_a.get("serie_hash"), ap_b.get("serie_hash")),
        "<tr><th colspan='3'>Versões medidas</th></tr>",
        linha("Etiqueta", a.get("etiqueta") or "A", b.get("etiqueta") or "B"),
        linha(
            "Versão instalada (versionName / código)",
            f"{(a.get('app_info') or {}).get('version_name', '?')} / {(a.get('app_info') or {}).get('version_code', '?')}",
            f"{(b.get('app_info') or {}).get('version_name', '?')} / {(b.get('app_info') or {}).get('version_code', '?')}",
        ),
        linha("Repetições pedidas", a.get("repeticoes_pedidas"), b.get("repeticoes_pedidas")),
        linha("Medição interrompida", bool(a.get("interrompido")), bool(b.get("interrompido"))),
        "<tr><th colspan='3'>Condições registadas</th></tr>",
        linha("Bateria (%)", co_a.get("bateria_pct"), co_b.get("bateria_pct")),
        linha("A carregar", co_a.get("carregando"), co_b.get("carregando")),
        linha("Temperatura da bateria (°C)", co_a.get("temperatura_c"), co_b.get("temperatura_c")),
        linha("Brilho (valor do sistema)", co_a.get("brilho"), co_b.get("brilho")),
        linha("Ecrã aceso", co_a.get("ecra_aceso"), co_b.get("ecra_aceso")),
        linha("Método do menu", co_a.get("menu_modo"), co_b.get("menu_modo")),
        linha("Notas do operador", co_a.get("notas") or "—", co_b.get("notas") or "—"),
        linha("Hora local da medição", co_a.get("hora_local"), co_b.get("hora_local")),
    ]
    return (
        '<section class="cartao" id="aparelho"><h2>Aparelho, versões e condições</h2>'
        '<div class="rolar"><table><thead><tr><th>Campo</th><th>A — referência</th>'
        f"<th>B — candidata</th></tr></thead><tbody>{''.join(linhas)}</tbody></table></div>"
        "<p><small>Roteiro: "
        f"<code>{esc(a.get('roteiro_caminho') or '—')}</code> · hash "
        f"<code>{esc((a.get('roteiro_hash') or '')[:16])}</code> (igual nas duas medições). "
        "Os valores marcados como «não disponível» não foram lidos do aparelho.</small></p>"
        "</section>"
    )


def _secao_valores(comp: dict, resultado_a: dict, resultado_b: dict) -> str:
    def celula_valores(etapa: dict, lado: str) -> str:
        valores = etapa["valores_" + lado]
        indices = etapa["indices_" + lado]
        motivos = etapa["motivos_" + lado]
        unidade = etapa["unidade"]
        if not valores:
            return '<span class="nao-medido">não medido</span>'
        pedacos = []
        for pos, v in enumerate(valores):
            rep = indices[pos] if pos < len(indices) else pos + 1
            pedacos.append(f"R{rep}: {fmt_valor(v, unidade, False)}")
        texto = " · ".join(pedacos)
        if motivos:
            texto += f"<br><small class='nao-medido'>{esc(motivos[0])}</small>"
        return esc(texto).replace("&lt;br&gt;", "<br>")

    partes = [
        '<section class="cartao" id="valores"><h2>Valores por repetição</h2>',
        '<div class="rolar"><table><thead><tr><th>Etapa</th><th>A — referência</th>'
        "<th>B — candidata</th></tr></thead><tbody>",
    ]
    for e in comp.get("etapas") or []:
        partes.append(
            f"<tr><th scope='row'>{esc(e['nome'])}<br><small>{esc(e['unidade'])}</small></th>"
            f"<td>{celula_valores(e, 'a')}</td><td>{celula_valores(e, 'b')}</td></tr>"
        )
    partes.append("</tbody></table></div>")

    for letra, resultado, meta in (("A", resultado_a, comp["a"]), ("B", resultado_b, comp["b"])):
        falhadas = [
            r for r in (resultado.get("repeticoes") or []) if r.get("estado") != "ok"
        ]
        interrompido = resultado.get("interrompido")
        if falhadas or interrompido:
            partes.append(f"<h3 style='margin-top:12px'>Repetições falhadas em {letra}</h3><ul>")
            for r in falhadas:
                partes.append(
                    f"<li>Repetição {esc(r.get('indice'))}: {esc(r.get('erro') or 'falhou')}</li>"
                )
            if interrompido:
                partes.append(
                    f"<li>Medição interrompida depois da repetição "
                    f"{esc(interrompido.get('apos_repeticao'))}: {esc(interrompido.get('motivo'))}</li>"
                )
            partes.append("</ul>")
    partes.append(
        "<p><small>R = número da repetição. As medianas, amplitudes e MAD usam só "
        "as repetições com valor medido. Uma repetição falhada não contribui com "
        "nenhum valor inventado.</small></p>"
        "</section>"
    )
    return "\n".join(partes)


def _rotulo_evento(tipo: str) -> str:
    return {
        "anr": "Bloqueio (ANR)",
        "crash": "Encerramento (falha)",
        "processo_terminado": "Processo terminado",
    }.get(tipo, tipo)


def _secao_eventos(comp: dict, resultado_a: dict, resultado_b: dict) -> str:
    def bloco(letra: str, resultado: dict) -> str:
        repeticoes = resultado.get("repeticoes") or []
        bons = [r for r in repeticoes if r.get("estado") == "ok"]
        falhadas = [r for r in repeticoes if r.get("estado") != "ok"]
        medidos = [r for r in bons if (r.get("monitorizacao") or {}).get("motivo") is None]
        motivos = []
        for r in bons:
            motivo = (r.get("monitorizacao") or {}).get("motivo")
            if motivo and motivo not in motivos:
                motivos.append(motivo)
        partes = [f"<div class='bloco'><h3>{esc(letra)} — {esc(_rotulo_versao(comp[letra.lower()], letra))}</h3>"]
        if medidos:
            eventos = []
            for r in medidos:
                for ev in r.get("eventos") or []:
                    eventos.append((r.get("indice"), ev))
            if eventos:
                partes.append("<ul class='eventos'>")
                for indice_rep, ev in eventos:
                    segundos = ev.get("segundos_desde_inicio")
                    tempo = (
                        f"{esc(fmt_valor(segundos, '', False))} s após o arranque"
                        if segundos is not None
                        else "hora relativa não disponível"
                    )
                    partes.append(
                        f"<li>Repetição {esc(indice_rep)} · "
                        f"<strong>{esc(_rotulo_evento(ev.get('tipo')))}</strong> · {tempo}"
                        f"<br><small>{esc(ev.get('detalhe'))}</small></li>"
                    )
                partes.append("</ul>")
            else:
                partes.append(
                    f"<p class='medido-ok'>Nenhum bloqueio (ANR), encerramento (falha) ou "
                    f"processo terminado observado nas {len(medidos)} repetições monitorizadas.</p>"
                )
        if motivos and not medidos:
            partes.append(
                f"<p class='nao-medido'>Não medido — {esc('; '.join(motivos))}</p>"
            )
        elif motivos:
            partes.append(
                f"<p class='nao-medido'>Em algumas repetições não foi possível monitorizar: "
                f"{esc('; '.join(motivos))}</p>"
            )
        if not bons and not falhadas:
            partes.append("<p class='nao-medido'>Não medido — sem repetições.</p>")
        for r in falhadas:
            partes.append(
                f"<p class='nao-medido'>Repetição {esc(r.get('indice'))} falhou: "
                f"{esc(r.get('erro') or '')} — sem dados de eventos.</p>"
            )
        partes.append("</div>")
        return "".join(partes)

    return (
        '<section class="cartao" id="eventos"><h2>Bloqueios e encerramentos observados</h2>'
        '<div class="grade">'
        + bloco("A", resultado_a)
        + bloco("B", resultado_b)
        + "</div>"
        "<p><small>Lidos do logcat desde o arranque de cada repetição, antes da paragem "
        "forçada do fim da sessão. «Processo terminado» é informativo e não conta como "
        "falha. Se o logcat não puder ser lido, o indicador fica «não medido».</small></p>"
        "</section>"
    )


def _secao_metodo(comp: dict) -> str:
    roteiro = comp.get("roteiro") or {}
    menu = roteiro.get("menu") or {}
    metodo = menu.get("metodo") or "?"
    if menu.get("metodo") == "manual":
        metodo_txt = "manual (o operador assinala «menu utilizável»)"
    elif menu.get("metodo") == "uiautomator":
        seletor = menu.get("seletor") or {}
        metodo_txt = (
            "uiautomator (elemento do menu: "
            + ", ".join(f"{k}={v}" for k, v in seletor.items())
            + ")"
        )
    elif menu.get("metodo") == "logcat":
        metodo_txt = f"logcat (expressão regular: {menu.get('regex')})"
    else:
        metodo_txt = str(metodo)
    minimo = roteiro.get("minimo_fotogramas", 30)
    limiar = roteiro.get("limiar_fotograma_ms", 16.7)
    return (
        '<section class="cartao" id="metodo"><h2>Método, regra de decisão e limites</h2><ul>'
        "<li><strong>Arranque a frio até o menu utilizável:</strong> a app é parada com "
        "<code>am force-stop</code> (não desinstala nem apaga dados), depois é lançada. "
        "O tempo conta desde o lançamento até o sinal de menu utilizável: "
        f"{esc(metodo_txt)}. O <code>TotalTime</code> do <code>am start -W</code> fica "
        "guardado só como informação — não é o tempo até o menu aceitar toques.</li>"
        "<li><strong>Memória:</strong> PSS total de <code>dumpsys meminfo &lt;app&gt;</code>, "
        "em MB, amostrada no menu e depois de cada etapa do roteiro.</li>"
        f"<li><strong>Fluidez:</strong> fotogramas de <code>gfxinfo &lt;app&gt; framestats</code>. "
        f"Só é dada como medida com pelo menos {esc(minimo)} fotogramas; caso contrário fica "
        f"«não medido». Limiar de fotograma lento: {esc(fmt_valor(limiar, 'ms'))} ms.</li>"
        "<li><strong>Bloqueios e encerramentos:</strong> eventos ANR e falhas do logcat "
        "desde o início de cada repetição; contagem por repetição e lista de eventos "
        "observados. Sem logcat legível, fica «não medido».</li>"
        "<li><strong>Repetições:</strong> mediana e dispersão (amplitude e MAD) por versão. "
        "Regressão só quando a mediana de B piora e a diferença é maior do que o ruído "
        "observado (maior amplitude entre A e B), com pelo menos 2 medições válidas por "
        "versão. Execuções anormalmente lentas são assinaladas, mas não escondidas.</li>"
        "<li><strong>Sem fabricação de valores:</strong> qualquer dado em falta fica "
        "«não medido» com o motivo, e não entra nos cálculos.</li>"
        "<li><strong>Segurança:</strong> a medição não instala, não desinstala e não apaga "
        "dados da app. A instalação só existe no comando <code>instalar</code>, com o APK "
        "indicado pelo operador e confirmação expressa.</li>"
        f"<li><strong>Menu manual:</strong> opção <code>--menu-manual</code> (ou "
        "«menu.metodo = manual» no roteiro) para o operador assinalar «menu utilizável» "
        "com Enter quando a app não fornece esse sinal.</li>"
        "</ul></section>"
    )


def construir_html(comparacao: dict, resultado_a: dict, resultado_b: dict) -> str:
    origem = comparacao.get("fonte")
    a = comparacao["a"]
    b = comparacao["b"]
    agora = datetime.now().astimezone().isoformat(timespec="seconds")
    titulo = f"Bancada de Desempenho Android — {comparacao.get('jogo') or comparacao.get('app')}"
    if origem != "dispositivo":
        faixa = (
            '<div class="faixa amostra"><h2>Amostra com dados fictícios</h2>'
            "<p><strong>Estado: medições reais por fazer.</strong> Esta amostra foi gerada "
            "com dados fictícios para validar a ferramenta. Não representa nenhum jogo nem "
            "aparelho real. Para medir a sério, ligue um Android físico por USB e use "
            "<code>bancada.py medir</code> em cada versão instalada.</p></div>"
        )
    else:
        faixa = (
            '<div class="faixa real"><h2>Medições reais num Android físico</h2>'
            "<p>Dados recolhidos por <code>adb</code> no aparelho indicado. "
            "Confirme as condições registadas antes de tirar conclusões.</p></div>"
        )

    html_saida = f"""<!DOCTYPE html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titulo)}</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<header class="cabecalho">
<h1>{esc(titulo)}</h1>
<p class="subtitulo">Relatório de comparação entre duas versões do mesmo jogo · app
<code>{esc(comparacao.get('app'))}</code></p>
<p class="subtitulo">A — referência: <strong>{esc(_rotulo_versao(a, 'A'))}</strong> &nbsp;|&nbsp;
B — candidata: <strong>{esc(_rotulo_versao(b, 'B'))}</strong></p>
</header>
{faixa}
{_secao_piorou(comparacao)}
{_secao_tabela(comparacao)}
{_secao_aparelho(comparacao)}
{_secao_valores(comparacao, resultado_a, resultado_b)}
{_secao_eventos(comparacao, resultado_a, resultado_b)}
{_secao_metodo(comparacao)}
<p class="rodape">Gerado por bancada-desempenho-android {esc(VERSAO)} em {esc(agora)}.
Ficheiro HTML offline, sem ligações nem recursos externos.</p>
</main>
</body>
</html>
"""
    return html_saida


def gerar_html(comparacao: dict, resultado_a: dict, resultado_b: dict, caminho_saida) -> Path:
    caminho = Path(caminho_saida)
    if caminho.parent and str(caminho.parent) not in ("", "."):
        caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(construir_html(comparacao, resultado_a, resultado_b), encoding="utf-8")
    return caminho
