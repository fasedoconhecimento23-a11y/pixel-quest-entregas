"""Leitura de saídas do Android. Funções puras: recebem texto, devolvem
valores ou None com motivo. Nunca inventam um valor quando não há dados."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .estatistica import percentil

_RE_PSS = re.compile(r"TOTAL\s+PSS:\s*(\d+)", re.IGNORECASE)
_RE_TOTAL_ANTIGO = re.compile(r"(?m)^\s*TOTAL\s+(\d+)\s")


def parse_meminfo(texto: str | None) -> tuple[float | None, str | None]:
    """Devolve (PSS total em MB, motivo). Usa dumpsys meminfo <app>."""
    if texto is None or not str(texto).strip():
        return None, "saída vazia do dumpsys meminfo"
    texto = str(texto)
    if "No process found" in texto:
        return None, "processo não encontrado (dumpsys meminfo)"
    m = _RE_PSS.search(texto)
    if not m:
        m = _RE_TOTAL_ANTIGO.search(texto)
    if not m:
        return None, "PSS total não encontrado na saída do dumpsys meminfo"
    kb = int(m.group(1))
    if kb <= 0:
        return None, f"PSS inválido ({kb} kB)"
    return round(kb / 1024.0, 1), None


_COLUNAS_OBRIGATORIAS = ("IntendedVsync", "FrameCompleted")


def parse_framestats(texto: str | None) -> list[float]:
    """Extrai a duração de cada fotograma (ms) de `dumpsys gfxinfo <app> framestats`."""
    if not texto:
        return []
    linhas = str(texto).splitlines()
    indice_cabecalho = None
    colunas: list[str] = []
    for i, linha in enumerate(linhas):
        if "IntendedVsync" in linha and "FrameCompleted" in linha and "," in linha:
            cand = [c.strip() for c in linha.split(",")]
            if all(c in cand for c in _COLUNAS_OBRIGATORIAS):
                indice_cabecalho = i
                colunas = cand
                break
    if indice_cabecalho is None:
        return []
    i_int = colunas.index("IntendedVsync")
    i_fim = colunas.index("FrameCompleted")
    precisao = max(i_int, i_fim) + 1
    duracoes: list[float] = []
    for linha in linhas[indice_cabecalho + 1 :]:
        crua = linha.strip()
        if not crua:
            continue
        if crua.startswith("---") or crua.startswith("**"):
            break
        partes = [p.strip() for p in crua.split(",")]
        if len(partes) < precisao:
            break
        try:
            flags = int(partes[0])
            intended = int(partes[i_int])
            fim = int(partes[i_fim])
        except ValueError:
            continue
        if flags not in (0, 1, 2, 3):
            continue
        dur_ms = (fim - intended) / 1_000_000.0
        if 0.0 < dur_ms < 5000.0:
            duracoes.append(dur_ms)
    return duracoes


def resumir_fluidez(frames_ms, limiar_ms: float, minimo_fotogramas: int) -> dict:
    """Calcula P90 e % de fotogramas acima do limiar, ou marca «não medido»."""
    frames = [float(f) for f in (frames_ms or []) if f is not None and f > 0]
    if not frames:
        return {
            "fotogramas": 0,
            "p90_ms": None,
            "acima_limiar_pct": None,
            "motivo": "sem fotogramas (gfxinfo framestats indisponível ou vazio) — não medido",
        }
    if len(frames) < minimo_fotogramas:
        return {
            "fotogramas": len(frames),
            "p90_ms": None,
            "acima_limiar_pct": None,
            "motivo": (
                f"apenas {len(frames)} fotogramas (mínimo {minimo_fotogramas}) — não medido"
            ),
        }
    p90 = round(percentil(frames, 90), 1)
    acima = round(100.0 * sum(1 for f in frames if f > limiar_ms) / len(frames), 1)
    return {
        "fotogramas": len(frames),
        "p90_ms": p90,
        "acima_limiar_pct": acima,
        "motivo": None,
    }


def parse_package_info(texto: str | None) -> dict | None:
    """Lê versionName/versionCode de `dumpsys package <app>`."""
    if not texto:
        return None
    m_nome = re.search(r"\bversionName=([^\s]+)", texto)
    m_cod = re.search(r"\bversionCode=(\d+)", texto)
    if not m_nome or not m_cod:
        return None
    info = {
        "version_name": m_nome.group(1),
        "version_code": int(m_cod.group(1)),
        "ultima_atualizacao": None,
        "primeira_instalacao": None,
    }
    m_inst = re.search(r"firstInstallTime=([^\n]+)", texto)
    if m_inst:
        info["primeira_instalacao"] = m_inst.group(1).strip()
    m_atu = re.search(r"lastUpdateTime=([^\n]+)", texto)
    if m_atu:
        info["ultima_atualizacao"] = m_atu.group(1).strip()
    return info


def parse_battery(texto: str | None) -> dict:
    saida = {"nivel_pct": None, "carregando": None, "temperatura_c": None}
    if not texto:
        return saida
    m = re.search(r"level:\s*(\d+)", texto)
    if m:
        saida["nivel_pct"] = int(m.group(1))
    m = re.search(r"temperature:\s*(-?\d+)", texto)
    if m:
        saida["temperatura_c"] = round(int(m.group(1)) / 10.0, 1)
    ligado = False
    encontrado = False
    for chave in ("AC powered", "USB powered", "Wireless powered"):
        m = re.search(re.escape(chave) + r":\s*(true|false)", texto, re.IGNORECASE)
        if m:
            encontrado = True
            if m.group(1).lower() == "true":
                ligado = True
    m = re.search(r"status:\s*(\d+)", texto)
    if m and int(m.group(1)) in (2, 5):
        encontrado = True
        ligado = True
    if encontrado:
        saida["carregando"] = ligado
    return saida


def parse_brilho(texto: str | None) -> int | None:
    if not texto:
        return None
    crua = texto.strip()
    try:
        return int(crua)
    except ValueError:
        return None


def parse_power(texto: str | None) -> bool | None:
    if not texto:
        return None
    m = re.search(r"mWakefulness=(\w+)", texto)
    if not m:
        return None
    return m.group(1).lower() == "awake"


def parse_am_start(texto: str | None) -> dict | None:
    """Lê TotalTime/WaitTime informativos do `am start -W`."""
    if not texto:
        return None
    total = re.search(r"TotalTime:\s*(\d+)", texto)
    espera = re.search(r"WaitTime:\s*(\d+)", texto)
    if not total and not espera:
        return None
    return {
        "total_time_ms": int(total.group(1)) if total else None,
        "wait_time_ms": int(espera.group(1)) if espera else None,
        "texto": texto.strip()[:400],
    }


def erro_arranque(texto: str | None) -> str | None:
    if not texto:
        return None
    for marca in ("Error type", "Error: Activity", "does not exist", "Exception", "No activities found"):
        if marca in texto:
            linhas = [l.strip() for l in texto.splitlines() if l.strip()][:3]
            return " | ".join(linhas)[:300]
    return None


_RE_BOUNDS = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


def parse_ui_nodes(xml_texto: str | None) -> list[dict]:
    """Lê os nós <node> de um dump do uiautomator."""
    if not xml_texto:
        return []
    try:
        raiz = ET.fromstring(xml_texto)
    except ET.ParseError:
        return []
    nos: list[dict] = []
    for elem in raiz.iter():
        if elem.tag.split("}")[-1] != "node":
            continue
        attr = dict(elem.attrib)
        centro = None
        m = _RE_BOUNDS.search(attr.get("bounds", ""))
        if m:
            x1, y1, x2, y2 = (int(g) for g in m.groups())
            centro = ((x1 + x2) // 2, (y1 + y2) // 2)
        nos.append(
            {
                "texto": attr.get("text", "") or "",
                "resource_id": attr.get("resource-id", "") or "",
                "descricao": attr.get("content-desc", "") or "",
                "pacote": attr.get("package", "") or "",
                "bounds": attr.get("bounds", "") or "",
                "centro": centro,
            }
        )
    return nos


def _contem(alvo: str, procurado: str) -> bool:
    return procurado.strip().casefold() in (alvo or "").strip().casefold()


def encontrar_no(xml_texto: str | None, app: str, seletor: dict) -> dict | None:
    """Encontra o primeiro nó do pacote `app` que satisfaz todos os campos do seletor."""
    if not isinstance(seletor, dict) or not seletor:
        return None
    for no in parse_ui_nodes(xml_texto):
        if no["pacote"] and no["pacote"] != app:
            continue
        if "texto" in seletor and not _contem(no["texto"], str(seletor["texto"])):
            continue
        if "descricao" in seletor and not _contem(no["descricao"], str(seletor["descricao"])):
            continue
        if "resource_id" in seletor:
            procurado = str(seletor["resource_id"]).strip()
            if ":" in procurado:
                if no["resource_id"] != procurado:
                    continue
            else:
                if not no["resource_id"].endswith(":id/" + procurado):
                    continue
        return no
    return None


_RE_TS = re.compile(r"^\s*(\d{9,}(?:\.\d+)?)\s+")
_RE_EVENTO = re.compile(r"\b(am_anr|am_crash|am_proc_died):\s*(.*)")


def _tempo_linha(linha: str) -> float | None:
    m = _RE_TS.match(linha)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def _evento(tipo: str, ts: float, epoch_inicio: float | None, detalhe: str, origem: str) -> dict:
    segundos = None
    if epoch_inicio is not None:
        segundos = round(ts - epoch_inicio, 1)
    return {
        "tipo": tipo,
        "hora_dispositivo": ts,
        "segundos_desde_inicio": segundos,
        "detalhe": (detalhe or "").strip()[:240],
        "origem": origem,
    }


def parse_eventos_logcat(
    texto_main: str | None,
    texto_events: str | None,
    app: str,
    epoch_inicio: float | None,
) -> list[dict]:
    """Encontra bloqueios (ANR), encerramentos (falhas) e processos terminados
    desde `epoch_inicio`. Ignora eventos antigos e de outras apps."""
    if epoch_inicio is None:
        return []
    limite = float(epoch_inicio) - 1.0

    de_eventos_anr: list[dict] = []
    de_eventos_crash: list[dict] = []
    de_eventos_died: list[dict] = []

    if texto_events:
        for linha in texto_events.splitlines():
            ts = _tempo_linha(linha)
            if ts is None or ts < limite:
                continue
            m = _RE_EVENTO.search(linha)
            if not m:
                continue
            tag, resto = m.group(1), m.group(2)
            if app not in resto:
                continue
            if tag == "am_anr":
                de_eventos_anr.append(_evento("anr", ts, epoch_inicio, resto, "events"))
            elif tag == "am_crash":
                de_eventos_crash.append(_evento("crash", ts, epoch_inicio, resto, "events"))
            elif tag == "am_proc_died":
                de_eventos_died.append(_evento("processo_terminado", ts, epoch_inicio, resto, "events"))

    de_main_anr: list[dict] = []
    de_main_crash: list[dict] = []
    if texto_main:
        linhas = texto_main.splitlines()
        for i, linha in enumerate(linhas):
            ts = _tempo_linha(linha)
            if ts is None or ts < limite:
                continue
            if "ANR in " in linha and app in linha:
                de_main_anr.append(_evento("anr", ts, epoch_inicio, linha.strip(), "main"))
            if "FATAL EXCEPTION" in linha:
                bloco = "\n".join(linhas[i : i + 10])
                if ("Process: " in bloco and app in bloco) or ("Process: " + app) in bloco:
                    detalhe = ""
                    for l2 in linhas[i : i + 10]:
                        if app in l2:
                            detalhe = l2.strip()
                            break
                    de_main_crash.append(
                        _evento("crash", ts, epoch_inicio, detalhe or linha.strip(), "main")
                    )

    eventos = []
    eventos += de_eventos_anr if de_eventos_anr else de_main_anr
    eventos += de_eventos_crash if de_eventos_crash else de_main_crash
    eventos += de_eventos_died
    eventos.sort(key=lambda e: e["hora_dispositivo"])
    return eventos
