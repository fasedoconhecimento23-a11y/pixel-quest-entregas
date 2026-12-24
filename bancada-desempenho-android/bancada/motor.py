"""Motor de medição de uma versão instalada num Android físico via adb.

Regras invioláveis:
- não instala, não desinstala e não limpa dados da app;
- só regista valores que vieram de facto do aparelho; quando falta um dado,
  guarda `valor: None` com um motivo («não medido»);
- o arranque medido é o tempo até o menu estar utilizável, não apenas até o
  processo arrancar. O TotalTime do `am start -W` fica só como informação.
"""

from __future__ import annotations

import hashlib
import queue
import re
import sys
import threading
import time
from datetime import datetime

from . import FORMATO
from .erros import (
    AparelhoDesligado,
    AppNaoInstalada,
    BancadaErro,
    ErroAdb,
)
from .metricas import (
    encontrar_no,
    erro_arranque,
    parse_am_start,
    parse_battery,
    parse_brilho,
    parse_eventos_logcat,
    parse_framestats,
    parse_meminfo,
    parse_package_info,
    parse_power,
    resumir_fluidez,
)
from .roteiros import hash_roteiro

CHAVE_ARRANQUE = "arranque_ate_menu_ms"
CHAVE_MEM_MENU = "memoria_menu_mb"
CHAVE_FLUI_P90 = "fluidez_p90_ms"
CHAVE_FLUI_ACIMA = "fluidez_acima_limiar_pct"
CHAVE_ANR = "bloqueios_anr"
CHAVE_CRASH = "encerramentos_crash"


def chave_memoria_etapa(indice: int) -> str:
    return f"memoria_etapa_{indice}"


def _metrica(valor, unidade: str, motivo: str | None = None) -> dict:
    return {
        "valor": valor,
        "unidade": unidade,
        "motivo": None if valor is not None else (motivo or "não medido"),
    }


class _TempoEsgotado(Exception):
    pass


class _FalhaRepeticao(Exception):
    pass


def _shell_opcional(adb, comando: str, timeout: float = 15.0) -> str | None:
    """Comando auxiliar: devolve texto ou None se o comando falhar (sem apagar o erro)."""
    try:
        return adb.shell(comando, timeout=timeout, verificar=False)
    except ErroAdb:
        return None


def recolher_aparelho(adb, info_extra: dict | None = None) -> dict:
    def prop(nome: str) -> str | None:
        saida = _shell_opcional(adb, f"getprop {nome}", timeout=10)
        if saida is None:
            return None
        valor = saida.strip()
        return valor or None

    serie = getattr(adb, "serial", None)
    serie_hash = None
    if serie:
        serie_hash = hashlib.sha256(str(serie).encode("utf-8")).hexdigest()[:16]
    aparelho = {
        "fabricante": prop("ro.product.manufacturer"),
        "modelo": prop("ro.product.model"),
        "android": prop("ro.build.version.release"),
        "sdk": None,
        "impressao": prop("ro.build.fingerprint"),
        "serie_hash": serie_hash,
    }
    sdk = prop("ro.build.version.sdk")
    if sdk and sdk.isdigit():
        aparelho["sdk"] = int(sdk)
    elif sdk:
        aparelho["sdk"] = sdk
    if info_extra:
        aparelho["modelo_adb"] = info_extra.get("modelo")
    return aparelho


def recolher_condicoes(adb) -> dict:
    bateria = parse_battery(_shell_opcional(adb, "dumpsys battery", timeout=15))
    brilho = parse_brilho(_shell_opcional(adb, "settings get system screen_brightness", timeout=10))
    ecra = parse_power(_shell_opcional(adb, "dumpsys power", timeout=15))
    return {
        "bateria_pct": bateria["nivel_pct"],
        "carregando": bateria["carregando"],
        "temperatura_c": bateria["temperatura_c"],
        "brilho": brilho,
        "ecra_aceso": ecra,
        "notas": "",
        "hora_local": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def obter_info_app(adb, app: str, exigir: bool = True) -> dict | None:
    try:
        texto = adb.shell(f"dumpsys package {app}", timeout=20, verificar=False)
    except ErroAdb as exc:
        raise BancadaErro(f"Não foi possível consultar a app instalada: {exc}")
    info = parse_package_info(texto)
    if info is None and exigir:
        raise AppNaoInstalada(
            f"A app {app} não está instalada no aparelho (ou não foi possível ler a versão). "
            "Instale primeiro a versão que quer medir; a bancada não instala nada sozinha."
        )
    return info


def _epoch_dispositivo(adb) -> int | None:
    saida = _shell_opcional(adb, "date +%s", timeout=10)
    if not saida:
        return None
    m = re.search(r"(\d{9,})", saida)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def _resolver_componente(adb, app: str) -> str | None:
    saida = _shell_opcional(adb, f"cmd package resolve-activity --brief {app}", timeout=15)
    if not saida:
        return None
    for linha in reversed([l.strip() for l in saida.splitlines() if l.strip()]):
        if "/" in linha and " " not in linha and not linha.startswith("priority"):
            return linha
    return None


def _iniciar_app(adb, app: str, componente: str | None) -> tuple[str, str]:
    if componente:
        saida = adb.shell(f"am start -W -n {componente}", timeout=60, verificar=False)
        return saida, "am_start"
    saida = adb.shell(
        f"monkey -p {app} -c android.intent.category.LAUNCHER 1", timeout=60, verificar=False
    )
    return saida, "monkey"


def _parar_app(adb, app: str) -> None:
    try:
        adb.shell(f"am force-stop {app}", timeout=20, verificar=False)
    except ErroAdb:
        pass


def _ler_enter_com_limite(segundos: float) -> bool:
    fila: queue.Queue = queue.Queue()

    def leitor():
        try:
            linha = sys.stdin.readline()
            fila.put(linha != "")
        except Exception:
            fila.put(False)

    fio = threading.Thread(target=leitor, daemon=True)
    fio.start()
    try:
        return bool(fila.get(timeout=max(0.01, segundos)))
    except queue.Empty:
        return False


def _esperar_menu_uiautomator(
    adb, app: str, seletor: dict, intervalo: float, limite: float, relogio, dormir
):
    ultimo_erro = None
    while relogio() < limite:
        xml = None
        try:
            adb.shell("uiautomator dump /data/local/tmp/bancada_ui.xml", timeout=20, verificar=False)
            xml = adb.shell("cat /data/local/tmp/bancada_ui.xml", timeout=10, verificar=False)
        except ErroAdb as exc:
            ultimo_erro = str(exc)
        finally:
            try:
                adb.shell("rm -f /data/local/tmp/bancada_ui.xml", timeout=10, verificar=False)
            except ErroAdb:
                pass
        if xml:
            no = encontrar_no(xml, app, seletor)
            if no:
                return {
                    "no": {
                        "texto": no["texto"],
                        "resource_id": no["resource_id"],
                        "descricao": no["descricao"],
                        "pacote": no["pacote"],
                        "bounds": no["bounds"],
                    }
                }
        restante = limite - relogio()
        if restante <= 0:
            break
        dormir(min(intervalo, restante))
    detalhe = "elemento do menu não apareceu na árvore do uiautomator"
    if ultimo_erro:
        detalhe += f" (erro adb: {ultimo_erro})"
    raise _TempoEsgotado(detalhe)


_RE_TS_LOGCAT = re.compile(r"^\s*(\d{9,}(?:\.\d+)?)\s+")


def _esperar_menu_logcat(
    adb, regex: str, epoch_inicio: int, intervalo: float, limite: float, relogio, dormir
):
    padrao = re.compile(regex)
    while relogio() < limite:
        saida = None
        try:
            saida = adb.shell("logcat -d -v epoch -t 2000", timeout=20, verificar=False)
        except ErroAdb:
            saida = None
        if saida:
            for linha in saida.splitlines():
                m = _RE_TS_LOGCAT.match(linha)
                if m:
                    try:
                        ts = float(m.group(1))
                    except ValueError:
                        continue
                    if ts < float(epoch_inicio) - 1.0:
                        continue
                if padrao.search(linha):
                    return {"linha": linha.strip()[:240]}
        restante = limite - relogio()
        if restante <= 0:
            break
        dormir(min(intervalo, restante))
    raise _TempoEsgotado("a expressão regular do menu não apareceu no logcat")


def _esperar_menu_manual(confirmar_menu, limite: float, relogio):
    restante = limite - relogio()
    if restante <= 0:
        raise _TempoEsgotado("tempo esgotado antes de o operador marcar o menu")
    if confirmar_menu is not None:
        ok = bool(confirmar_menu(restante))
    else:
        ok = _ler_enter_com_limite(restante)
    if not ok:
        raise _TempoEsgotado("o operador não assinalou o menu utilizável")
    return {"confirmado_pelo_operador": True}


def _amostrar_memoria(adb, app: str) -> dict:
    try:
        texto = adb.shell(f"dumpsys meminfo {app}", timeout=20, verificar=False)
    except ErroAdb as exc:
        return _metrica(None, "MB", f"erro no comando adb: {exc}")
    mb, motivo = parse_meminfo(texto)
    if mb is None:
        return _metrica(None, "MB", motivo)
    return _metrica(mb, "MB")


_RE_TECLA = re.compile(r"^[A-Za-z0-9_]+$")


def _executar_etapa(
    adb, app: str, etapa: dict, dormir, relogio, limite_padrao_s: float = 10.0
) -> dict:
    acao = etapa["acao"]
    try:
        if acao == "esperar":
            dormir(float(etapa["segundos"]))
            return {"estado": "ok"}
        if acao == "tocar":
            adb.shell(f"input tap {int(etapa['x'])} {int(etapa['y'])}", timeout=15, verificar=False)
            return {"estado": "ok"}
        if acao == "deslizar":
            adb.shell(
                "input swipe {x1} {y1} {x2} {y2} {d}".format(
                    x1=int(etapa["x1"]),
                    y1=int(etapa["y1"]),
                    x2=int(etapa["x2"]),
                    y2=int(etapa["y2"]),
                    d=int(etapa["duracao_ms"]),
                ),
                timeout=20,
                verificar=False,
            )
            return {"estado": "ok"}
        if acao == "tecla":
            tecla = str(etapa["tecla"])
            if not _RE_TECLA.match(tecla):
                return {"estado": "falhou", "motivo": f"tecla inválida: {tecla!r}"}
            adb.shell(f"input keyevent {tecla}", timeout=15, verificar=False)
            return {"estado": "ok"}
        if acao == "tocar_texto":
            limite = relogio() + float(etapa.get("tempo_maximo_s", limite_padrao_s))
            seletor = etapa["seletor"]
            intervalo = 0.25
            while relogio() < limite:
                xml = None
                try:
                    adb.shell(
                        "uiautomator dump /data/local/tmp/bancada_ui.xml",
                        timeout=20,
                        verificar=False,
                    )
                    xml = adb.shell("cat /data/local/tmp/bancada_ui.xml", timeout=10, verificar=False)
                except ErroAdb:
                    xml = None
                finally:
                    try:
                        adb.shell("rm -f /data/local/tmp/bancada_ui.xml", timeout=10, verificar=False)
                    except ErroAdb:
                        pass
                no = encontrar_no(xml, app, seletor) if xml else None
                if no and no.get("centro"):
                    x, y = no["centro"]
                    adb.shell(f"input tap {int(x)} {int(y)}", timeout=15, verificar=False)
                    return {"estado": "ok", "alvo": no["bounds"]}
                dormir(intervalo)
            return {
                "estado": "falhou",
                "motivo": "elemento não encontrado para tocar dentro do tempo limite",
            }
        return {"estado": "falhou", "motivo": f"ação desconhecida: {acao}"}
    except ErroAdb as exc:
        return {"estado": "falhou", "motivo": f"erro no comando adb: {exc}"}


def _ler_eventos(adb, app: str, epoch_inicio: int | None) -> dict:
    if epoch_inicio is None:
        return {
            "eventos": [],
            "motivo": "hora do aparelho indisponível — logcat não monitorizado",
            "buffers": {"main": False, "events": False},
            "aviso": None,
        }
    texto_main = None
    texto_events = None
    erros = []
    try:
        texto_main = adb.shell("logcat -d -v epoch -t 3000", timeout=30)
    except ErroAdb as exc:
        erros.append(f"main: {exc}")
    try:
        texto_events = adb.shell("logcat -d -b events -v epoch -t 3000", timeout=30)
    except ErroAdb as exc:
        erros.append(f"events: {exc}")
    buffers = {"main": texto_main is not None, "events": texto_events is not None}
    if texto_main is None and texto_events is None:
        return {
            "eventos": [],
            "motivo": "não foi possível ler o logcat: " + "; ".join(erros),
            "buffers": buffers,
            "aviso": None,
        }
    eventos = parse_eventos_logcat(texto_main, texto_events, app, float(epoch_inicio))
    aviso = None
    if not buffers["main"] or not buffers["events"]:
        aviso = "monitorização parcial: um dos buffers do logcat falhou"
    return {"eventos": eventos, "motivo": None, "buffers": buffers, "aviso": aviso}


def _executar_repeticao(
    indice: int,
    adb,
    app: str,
    roteiro: dict,
    metodo_menu: str,
    componente: str | None,
    confirmar_menu,
    relogio,
    dormir,
    logger,
) -> dict:
    # Paragem forçada antes do arranque a frio. Não desinstala nem apaga dados.
    try:
        adb.shell(f"am force-stop {app}", timeout=20, verificar=False)
    except ErroAdb:
        pass
    pid = _shell_opcional(adb, f"pidof {app}", timeout=10)
    if pid and pid.strip():
        _parar_app(adb, app)
        dormir(0.5)
    epoch_inicio = _epoch_dispositivo(adb)
    if metodo_menu == "logcat" and epoch_inicio is None:
        raise _FalhaRepeticao(
            "Não foi possível ler a hora do aparelho (date +%s) para usar o sinal logcat do menu."
        )
    try:
        adb.shell(f"dumpsys gfxinfo {app} reset", timeout=15, verificar=False)
    except ErroAdb:
        pass

    t0 = relogio()
    saida_inicio, via = _iniciar_app(adb, app, componente)
    erro = erro_arranque(saida_inicio)
    if erro:
        _parar_app(adb, app)
        raise _FalhaRepeticao(f"A app não arrancou: {erro}")
    am_info = parse_am_start(saida_inicio)

    menu = roteiro["menu"]
    limite = t0 + float(menu["tempo_maximo_s"])
    if metodo_menu == "manual":
        logger("  Menu utilizável? Carregue Enter assim que o menu aceitar toques...")
        try:
            detalhe_menu = _esperar_menu_manual(confirmar_menu, limite, relogio)
        except _TempoEsgotado as exc:
            _parar_app(adb, app)
            raise _FalhaRepeticao(
                f"Menu utilizável não assinalado em {menu['tempo_maximo_s']:.0f} s ({exc})."
            )
    elif metodo_menu == "uiautomator":
        try:
            detalhe_menu = _esperar_menu_uiautomator(
                adb,
                app,
                menu["seletor"],
                float(menu["intervalo_s"]),
                limite,
                relogio,
                dormir,
            )
        except _TempoEsgotado as exc:
            _parar_app(adb, app)
            raise _FalhaRepeticao(
                f"Menu utilizável não detetado em {menu['tempo_maximo_s']:.0f} s ({exc})."
            )
    else:
        try:
            detalhe_menu = _esperar_menu_logcat(
                adb,
                menu["regex"],
                epoch_inicio,
                float(menu["intervalo_s"]),
                limite,
                relogio,
                dormir,
            )
        except _TempoEsgotado as exc:
            _parar_app(adb, app)
            raise _FalhaRepeticao(
                f"Menu utilizável não detetado em {menu['tempo_maximo_s']:.0f} s ({exc})."
            )

    t_menu = relogio()
    arranque_ms = int(round((t_menu - t0) * 1000.0))
    metricas = {
        CHAVE_ARRANQUE: _metrica(arranque_ms, "ms"),
    }

    # Memória no menu, depois de um pequeno tempo de assentamento definido no roteiro.
    dormir(float(roteiro["assentar_menu_s"]))
    metricas[CHAVE_MEM_MENU] = _amostrar_memoria(adb, app)

    registos_etapas = []
    for idx, etapa in enumerate(roteiro["etapas"], start=1):
        resultado_etapa = _executar_etapa(adb, app, etapa, dormir, relogio)
        registos_etapas.append(
            {
                "indice": idx,
                "nome": etapa["nome"],
                "acao": etapa["acao"],
                **resultado_etapa,
            }
        )
        if etapa.get("amostrar_memoria", True):
            metricas[chave_memoria_etapa(idx)] = _amostrar_memoria(adb, app)

    # Fluidez: só é dada como medida se houver fotogramas suficientes.
    limiar_ms = float(roteiro["limiar_fotograma_ms"])
    detalhe_fluidez = None
    try:
        texto_gfx = adb.shell(f"dumpsys gfxinfo {app} framestats", timeout=20, verificar=False)
        frames = parse_framestats(texto_gfx)
        fluidez = resumir_fluidez(frames, limiar_ms, int(roteiro["minimo_fotogramas"]))
    except ErroAdb as exc:
        fluidez = {
            "fotogramas": 0,
            "p90_ms": None,
            "acima_limiar_pct": None,
            "motivo": f"erro no comando adb: {exc}",
        }
    detalhe_fluidez = {
        "fotogramas": fluidez["fotogramas"],
        "limiar_ms": limiar_ms,
        "minimo_fotogramas": int(roteiro["minimo_fotogramas"]),
    }
    metricas[CHAVE_FLUI_P90] = _metrica(fluidez["p90_ms"], "ms", fluidez["motivo"])
    metricas[CHAVE_FLUI_ACIMA] = _metrica(
        fluidez["acima_limiar_pct"], "%", fluidez["motivo"]
    )

    # Bloqueios e encerramentos: lidos antes da paragem forçada do fim da sessão.
    monitorizacao = _ler_eventos(adb, app, epoch_inicio)
    eventos = monitorizacao["eventos"]
    if monitorizacao["motivo"] is None:
        n_anr = sum(1 for e in eventos if e["tipo"] == "anr")
        n_crash = sum(1 for e in eventos if e["tipo"] == "crash")
        metricas[CHAVE_ANR] = _metrica(n_anr, "contagem")
        metricas[CHAVE_CRASH] = _metrica(n_crash, "contagem")
    else:
        metricas[CHAVE_ANR] = _metrica(None, "contagem", monitorizacao["motivo"])
        metricas[CHAVE_CRASH] = _metrica(None, "contagem", monitorizacao["motivo"])

    _parar_app(adb, app)

    return {
        "indice": indice,
        "estado": "ok",
        "erro": None,
        "inicio": {
            "via": via,
            "componente": componente,
            "epoch_dispositivo": epoch_inicio,
            "am_start_total_ms": am_info["total_time_ms"] if am_info else None,
            "am_start_wait_ms": am_info["wait_time_ms"] if am_info else None,
            "nota_am_start": "TotalTime/WaitTime do am start -W são informativos e não são o tempo até o menu utilizável.",
            "detalhe_menu": detalhe_menu,
        },
        "metricas": metricas,
        "etapas": registos_etapas,
        "fluidez_detalhe": detalhe_fluidez,
        "eventos": eventos,
        "monitorizacao": {
            "motivo": monitorizacao["motivo"],
            "buffers": monitorizacao["buffers"],
            "aviso": monitorizacao["aviso"],
        },
    }


def _repeticao_falhada(indice: int, motivo: str) -> dict:
    return {
        "indice": indice,
        "estado": "falhou",
        "erro": motivo,
        "metricas": {},
        "etapas": [],
        "eventos": [],
        "monitorizacao": None,
        "fluidez_detalhe": None,
        "inicio": None,
    }


def medir(
    adb,
    app: str,
    roteiro: dict,
    *,
    etiqueta: str = "",
    repeticoes: int = 3,
    roteiro_caminho: str = "",
    fonte: str = "dispositivo",
    pausa_entre_repeticoes_s: float = 2.0,
    menu_manual: bool = False,
    notas: str = "",
    confirmar_menu=None,
    relogio=time.monotonic,
    dormir=time.sleep,
    logger=None,
    gerado_em: str | None = None,
    info_aparelho: dict | None = None,
) -> dict:
    """Mede uma versão instalada e devolve o resultado em dict (sem escrever ficheiros)."""
    if not isinstance(repeticoes, int) or repeticoes < 2:
        raise BancadaErro("Use pelo menos 2 repetições (--repeticoes 2 ou mais) para estimar o ruído.")
    if not re.fullmatch(r"[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+", str(app or "")):
        raise BancadaErro(
            f"Identificador de app inválido: {app!r}. Exemplo: com.exemplo.fluentiaworld"
        )
    if logger is None:
        logger = lambda *_: None  # noqa: E731

    if True:
        aparelho = recolher_aparelho(adb, info_aparelho)
        condicoes = recolher_condicoes(adb)
        condicoes["notas"] = notas or ""
        condicoes["menu_modo"] = "manual" if menu_manual else roteiro["menu"]["metodo"]
        condicoes["menu_modo_forcado_manual"] = bool(menu_manual)
        condicoes["pausa_entre_repeticoes_s"] = float(pausa_entre_repeticoes_s)
        info_app = obter_info_app(adb, app, exigir=True)
        componente = _resolver_componente(adb, app)
        metodo_menu = "manual" if menu_manual else roteiro["menu"]["metodo"]

        resultado = {
            "formato": FORMATO,
            "fonte": fonte,
            "gerado_em": gerado_em or datetime.now().astimezone().isoformat(timespec="seconds"),
            "jogo": roteiro["jogo"],
            "app": app,
            "etiqueta": etiqueta or "",
            "roteiro": roteiro,
            "roteiro_caminho": str(roteiro_caminho),
            "roteiro_hash": hash_roteiro(roteiro),
            "aparelho": aparelho,
            "condicoes": condicoes,
            "app_info": info_app,
            "repeticoes_pedidas": repeticoes,
            "repeticoes": [],
            "interrompido": None,
        }

        for i in range(1, repeticoes + 1):
            logger(f"Repetição {i}/{repeticoes}")
            # Confirma que o aparelho ainda responde antes de cada repetição.
            adb.shell("echo ok", timeout=10)
            try:
                rep = _executar_repeticao(
                    i,
                    adb,
                    app,
                    roteiro,
                    metodo_menu,
                    componente,
                    confirmar_menu,
                    relogio,
                    dormir,
                    logger,
                )
            except _FalhaRepeticao as exc:
                rep = _repeticao_falhada(i, str(exc))
                logger(f"  Repetição {i} falhou: {exc}")
            except AparelhoDesligado as exc:
                resultado["interrompido"] = {"apos_repeticao": i - 1, "motivo": str(exc)}
                return resultado
            except ErroAdb as exc:
                resultado["interrompido"] = {
                    "apos_repeticao": i - 1,
                    "motivo": f"O adb falhou durante a repetição {i}: {exc}",
                }
                return resultado
            resultado["repeticoes"].append(rep)
            if i < repeticoes:
                dormir(float(pausa_entre_repeticoes_s))
        return resultado
