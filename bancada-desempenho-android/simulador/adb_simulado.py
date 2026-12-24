"""AdbSimulado — aparelho Android fictício em memória, com relógio controlado.

Serve para testes automáticos e para gerar a amostra fictícia. Os resultados
gerados com este módulo levam sempre `fonte = "simulacao"`.
"""

from __future__ import annotations

from bancada.erros import AparelhoDesligado, ErroAdb

EPOCH_BASE = 1_800_000_000  # época fictícia (não corresponde a uma data real)


class RelogioSimulado:
    """Relógio monotónico falso. `dormir` avança o tempo sem esperar."""

    def __init__(self, inicio: float = 1000.0):
        self.agora = float(inicio)

    def __call__(self) -> float:
        return self.agora

    def avancar(self, segundos: float) -> None:
        self.agora += float(segundos)

    def dormir(self, segundos: float) -> None:
        self.avancar(max(0.0, float(segundos)))


_CABECALHO_FRAMESTATS = (
    "Flags,IntendedVsync,Vsync,OldestInputEvent,NewestInputEvent,HandleInputStart,"
    "AnimationStart,PerformTraversalsStart,DrawStart,SyncQueued,SyncStart,"
    "IssueDrawCommandsStart,SwapBuffers,FrameCompleted,DequeueBufferDuration,"
    "QueueBufferDuration,GpuCompleted"
)


def construir_framestats(duracoes_ms) -> str:
    if not duracoes_ms:
        return (
            "** Graphics info for pid 1234 **\n---PROFILEDATA---\n"
            + _CABECALHO_FRAMESTATS
            + "\n---PROFILEDATA---\n"
        )
    linhas = []
    for i, dur in enumerate(duracoes_ms):
        intended = i * 16_666_667
        fim = intended + int(round(float(dur) * 1_000_000))
        linha = [0] * 17
        linha[0] = 0
        linha[1] = intended
        linha[2] = intended
        linha[5] = intended
        linha[6] = intended
        linha[7] = intended
        linha[8] = fim - 1_000_000
        linha[9] = fim - 800_000
        linha[10] = fim - 600_000
        linha[11] = fim - 400_000
        linha[12] = fim - 200_000
        linha[13] = fim
        linha[14] = 100_000
        linha[15] = 100_000
        linha[16] = fim
        linhas.append(",".join(str(v) for v in linha))
    return (
        "** Graphics info for pid 1234 **\n---PROFILEDATA---\n"
        + _CABECALHO_FRAMESTATS
        + "\n"
        + "\n".join(linhas)
        + "\n---PROFILEDATA---\n"
    )


class AdbSimulado:
    """Implementa o subconjunto de `Adb` usado pelo motor, de forma fictícia."""

    def __init__(self, cenario: dict, relogio: RelogioSimulado | None = None):
        self.cenario = cenario
        self.relogio = relogio or RelogioSimulado()
        self.serial = str((cenario.get("aparelho") or {}).get("serie") or "SERIAL-SIMULADO")
        self.app = cenario["app"]["id"]
        self.comandos: list[str] = []
        self.indice_rep = -1
        self.menu_pronto_em: float | None = None
        self.epoch_rep_float: float | None = None
        self.amostras_memoria = 0
        self.ui_xml = "<hierarchy rotation='0' />"
        self._registar_ultimo_estado = None

    # ------------------------------------------------------------------ utilidades
    def _cfg(self) -> dict:
        reps = self.cenario.get("repeticoes") or []
        if not reps:
            return {}
        idx = min(max(self.indice_rep, 0), len(reps) - 1)
        return reps[idx]

    def _verificar_desligado(self) -> None:
        k = self.cenario.get("desligar_apos_arranques")
        if k is not None and (self.indice_rep + 1) >= int(k):
            raise AparelhoDesligado(
                "O aparelho desligou-se durante a medição (simulação de cabo removido)."
            )

    def _xml_menu(self) -> str:
        app = self.app
        texto = self.cenario.get("menu_texto", "Jogar")
        return (
            "<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>"
            "<hierarchy rotation='0'>"
            "<node text='Jogar' resource-id='com.android.launcher:id/atalho' "
            "content-desc='Atalho' package='com.android.launcher' "
            "bounds='[0,0][100,100]' />"
            f"<node text='{texto}' resource-id='{app}:id/menu_jogar' "
            "content-desc='Botão Jogar' "
            f"package='{app}' bounds='[420,1800][660,1920]' />"
            f"<node text='Definições' resource-id='{app}:id/menu_definicoes' "
            "content-desc='Definições' "
            f"package='{app}' bounds='[420,1950][660,2050]' />"
            "</hierarchy>"
        )

    # ------------------------------------------------------------------ execução
    def executar(self, args, timeout=None, verificar=True) -> str:
        self._verificar_desligado()
        cmd = " ".join(str(a) for a in args)
        self.comandos.append("adb " + cmd)
        if args and args[0] == "install":
            return "Success\n"
        if args and args[0] == "devices":
            return (
                "List of devices attached\n"
                f"{self.serial}\tdevice model:{self.cenario['aparelho'].get('modelo', 'Simulado')}\n"
            )
        return self.shell(cmd, timeout=timeout, verificar=verificar)

    def shell(self, comando, timeout=None, verificar: bool = True) -> str:
        self._verificar_desligado()
        cmd = str(comando).strip() if not isinstance(comando, (list, tuple)) else " ".join(
            str(x) for x in comando
        )
        self.comandos.append(cmd)
        self.relogio.avancar(0.005)
        ap = self.cenario["aparelho"]
        cond = self.cenario.get("condicoes") or {}

        if cmd == "echo ok":
            return "ok\n"
        if cmd.startswith("getprop "):
            prop = cmd.split(None, 1)[1]
            mapa = {
                "ro.product.manufacturer": ap.get("fabricante", ""),
                "ro.product.model": ap.get("modelo", ""),
                "ro.build.version.release": ap.get("android", ""),
                "ro.build.version.sdk": str(ap.get("sdk", "")),
                "ro.build.fingerprint": ap.get("impressao", ""),
            }
            return str(mapa.get(prop, "")) + "\n"
        if cmd == "date +%s":
            if self._cfg().get("sem_data"):
                return ""
            self.epoch_rep_float = EPOCH_BASE + self.relogio()
            return f"{int(self.epoch_rep_float)}\n"
        if cmd == "dumpsys battery":
            nivel = cond.get("bateria_pct", 80)
            carregando = bool(cond.get("carregando", False))
            temp = int(round(float(cond.get("temperatura_c", 30.0)) * 10))
            estado = 2 if carregando else 3
            return (
                "Current Battery Service state:\n"
                f"  AC powered: false\n"
                f"  USB powered: {'true' if carregando else 'false'}\n"
                "  Wireless powered: false\n"
                f"  status: {estado}\n"
                f"  level: {nivel}\n"
                f"  temperature: {temp}\n"
            )
        if cmd == "settings get system screen_brightness":
            brilho = cond.get("brilho")
            return (str(brilho) if brilho is not None else "null") + "\n"
        if cmd == "dumpsys power":
            return ("mWakefulness=Awake\n" if cond.get("ecra_aceso", True) else "mWakefulness=Asleep\n")
        if cmd.startswith("dumpsys package "):
            alvo = cmd.split()[-1]
            app = self.cenario["app"]
            if alvo != app["id"]:
                return f"Unable to find package: {alvo}\n"
            return (
                f"Package [{app['id']}] (fictício):\n"
                f"  versionCode={app['version_code']} minSdk=24 targetSdk=34\n"
                f"  versionName={app['version_name']}\n"
                "  firstInstallTime=2026-01-01 00:00:00\n"
                "  lastUpdateTime=2026-01-01 00:00:00\n"
            )
        if cmd.startswith("cmd package resolve-activity --brief "):
            if self.cenario.get("sem_componente"):
                return "No activity found\n"
            return f"{self.app}/.MainActivity\n"
        if cmd.startswith("am force-stop "):
            self.menu_pronto_em = None
            self.relogio.avancar(0.01)
            return ""
        if cmd.startswith("pidof "):
            return ""
        if cmd.startswith("dumpsys gfxinfo ") and "framestats" in cmd:
            return self._gfxinfo()
        if cmd.startswith("dumpsys gfxinfo "):
            return ""
        if cmd.startswith("am start ") or cmd.startswith("monkey "):
            return self._arrancar()
        if cmd.startswith("uiautomator dump "):
            self.relogio.avancar(0.18)
            pronto = self.menu_pronto_em is not None and self.relogio() >= self.menu_pronto_em
            self.ui_xml = self._xml_menu() if pronto else "<hierarchy rotation='0' />"
            return "UI hierchary dumped to: /data/local/tmp/bancada_ui.xml\n"
        if cmd.startswith("cat /data/local/tmp/bancada_ui.xml"):
            return self.ui_xml
        if cmd.startswith("rm -f /data/local/tmp/bancada_ui.xml"):
            return ""
        if cmd.startswith("input "):
            self.relogio.avancar(0.02)
            return ""
        if cmd.startswith("dumpsys meminfo "):
            return self._meminfo()
        if cmd.startswith("logcat "):
            return self._logcat(cmd)
        return ""

    def _arrancar(self) -> str:
        self.indice_rep += 1
        self.amostras_memoria = 0
        cfg = self._cfg()
        self.relogio.avancar(0.02)
        if cfg.get("erro_arranque"):
            return str(cfg["erro_arranque"])
        if cfg.get("menu_nunca"):
            self.menu_pronto_em = None
        else:
            self.menu_pronto_em = self.relogio() + float(cfg.get("menu_ms", 2000)) / 1000.0
        total = cfg.get("am_total_ms", max(1, int(cfg.get("menu_ms", 2000)) - 200))
        return (
            "Starting: Intent { act=android.intent.action.MAIN }\n"
            "Status: ok\n"
            "Activity: com.exemplo/.MainActivity\n"
            f"ThisTime: {total}\nTotalTime: {total}\nWaitTime: {total}\n"
        )

    def _meminfo(self) -> str:
        cfg = self._cfg()
        indice = self.amostras_memoria
        self.amostras_memoria += 1
        if indice in (cfg.get("falhar_meminfo") or []):
            raise ErroAdb("dumpsys meminfo indisponível (simulado)")
        lista = cfg.get("memoria_mb") or []
        if indice >= len(lista) or lista[indice] is None:
            return f"No process found for: {self.app}\n"
        mb = float(lista[indice])
        kb = int(round(mb * 1024))
        return (
            f"** MEMINFO in pid 1234 [{self.app}] **\n"
            "                   Pss  Private  Private  SwapPss      Rss\n"
            "                 Total    Dirty    Clean    Dirty    Total\n"
            f"  Native Heap    {kb // 2}    {kb // 4}        0        0    {kb // 2}\n"
            f"  TOTAL PSS:   {kb}    {kb}        0        0    {kb}\n"
        )

    def _gfxinfo(self) -> str:
        cfg = self._cfg()
        if cfg.get("falhar_gfxinfo"):
            raise ErroAdb("dumpsys gfxinfo indisponível (simulado)")
        frames = cfg.get("fotogramas_ms")
        return construir_framestats(frames)

    def _logcat(self, cmd: str) -> str:
        cfg = self._cfg()
        if cfg.get("falhar_logcat"):
            raise ErroAdb("logcat indisponível (simulado)")
        epoch = self.epoch_rep_float if self.epoch_rep_float is not None else (EPOCH_BASE + self.relogio())
        eh_events = "-b events" in cmd
        eh_menu_2000 = "-t 2000" in cmd
        linhas = []
        # Linha antiga (antes do início da repetição) — tem de ser ignorada.
        linhas.append(
            f"{epoch - 1000.0:.3f}  1000  1000 I am_crash: [0,99,{self.app},0,antigo] (fictício)"
        )
        # Outra app — tem de ser ignorada.
        linhas.append(
            f"{epoch + 1.0:.3f}  1000  1000 I am_crash: [0,77,com.outra.app,0,outra] (fictício)"
        )
        for ev in cfg.get("eventos") or []:
            ts = epoch + float(ev.get("em_s", 1.0))
            tipo = ev.get("tipo", "anr")
            detalhe = ev.get("detalhe", f"{tipo} em {self.app} (simulado)")
            if eh_events:
                if tipo == "anr":
                    linhas.append(
                        f"{ts:.3f}  1000  1000 I am_anr: [0,1234,{self.app},0,{detalhe}]"
                    )
                elif tipo == "crash":
                    linhas.append(
                        f"{ts:.3f}  1000  1000 I am_crash: [0,1234,{self.app},0,{detalhe}]"
                    )
                else:
                    linhas.append(
                        f"{ts:.3f}  1000  1000 I am_proc_died: [0,1234,{self.app},0]"
                    )
            else:
                if tipo == "anr":
                    linhas.append(
                        f"{ts:.3f}  1000  1000 E ActivityManager: ANR in {self.app} ({detalhe})"
                    )
                elif tipo == "crash":
                    linhas.append(f"{ts:.3f}  1234  1234 E AndroidRuntime: FATAL EXCEPTION: main")
                    linhas.append(
                        f"{ts:.3f}  1234  1234 E AndroidRuntime: Process: {self.app}, PID: 1234"
                    )
                    linhas.append(f"{ts:.3f}  1234  1234 E AndroidRuntime: {detalhe}")
        if not eh_events:
            pronto = self.menu_pronto_em is not None and self.relogio() >= self.menu_pronto_em
            if pronto:
                agora = epoch + max(0.0, self.relogio() - (epoch - EPOCH_BASE))
                linhas.append(
                    f"{agora:.3f}  1234  1234 I BancadaSimulada: MENU_PRONTO {self.app}"
                )
        return "\n".join(linhas) + "\n"

    # ------------------------------------------------------------------ menu manual
    def confirmar_menu_manual(self, timeout_s: float = 60.0) -> bool:
        """Usado pelo motor no modo manual: avança o relógio até o menu estar pronto."""
        cfg = self._cfg()
        if cfg.get("menu_nunca"):
            self.relogio.avancar(min(float(timeout_s), 5.0))
            return False
        if self.menu_pronto_em is None:
            return False
        espera = self.menu_pronto_em - self.relogio()
        if espera > timeout_s:
            return False
        if espera > 0:
            self.relogio.avancar(espera)
        return True
