"""Camada fina sobre o `adb` local. Nada aqui instala nem apaga dados."""

from __future__ import annotations

import re
import subprocess

from .erros import (
    AparelhoDesligado,
    AparelhoNaoAutorizado,
    BancadaErro,
    ErroAdb,
)

SINAIS_APARELHO_PERDIDO = (
    "device offline",
    "device '",
    "not found",
    "no devices",
    "no emulators",
    "closed",
    "cannot connect",
    "protocol fault",
    "connection reset",
    "connection refused",
)


class Adb:
    """Executa o adb de linha de comandos, opcionalmente preso a um aparelho."""

    def __init__(self, exe: str = "adb", serial: str | None = None, timeout_padrao: float = 60.0):
        self.exe = exe
        self.serial = serial
        self.timeout_padrao = timeout_padrao

    def _base(self) -> list[str]:
        base = [self.exe]
        if self.serial:
            base += ["-s", self.serial]
        return base

    def executar(self, args: list[str], timeout: float | None = None, verificar: bool = True) -> str:
        cmd = self._base() + [str(a) for a in args]
        limite = timeout if timeout is not None else self.timeout_padrao
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=limite,
            )
        except FileNotFoundError:
            raise BancadaErro(
                f"Não encontrei o programa adb ({self.exe}). "
                "Instale as Android Platform Tools e garanta que o adb está no PATH, "
                "ou indique o caminho completo com --adb."
            )
        except subprocess.TimeoutExpired:
            raise ErroAdb(f"O comando adb excedeu {limite:.0f} s: {' '.join(args)}")
        except OSError as exc:
            raise BancadaErro(f"Não foi possível executar o adb: {exc}")

        saida = proc.stdout or ""
        erro = proc.stderr or ""
        if proc.returncode != 0:
            junto = (saida + "\n" + erro).lower()
            if any(s in junto for s in SINAIS_APARELHO_PERDIDO):
                raise AparelhoDesligado(
                    "O aparelho Android desligou-se ou deixou de responder por USB. "
                    "Verifique o cabo e a depuração USB e repita a medição."
                )
            if verificar:
                detalhe = (erro or saida).strip().splitlines()[:2]
                msg = "O comando adb falhou"
                if detalhe:
                    msg += ": " + " | ".join(detalhe)
                raise ErroAdb(msg)
            return ""
        return saida

    def shell(self, comando, timeout: float | None = None, verificar: bool = True) -> str:
        if isinstance(comando, (list, tuple)):
            comando = " ".join(str(p) for p in comando)
        return self.executar(["shell", comando], timeout=timeout, verificar=verificar)


def listar_dispositivos(adb: Adb) -> list[dict]:
    """Lê `adb devices -l` e devolve uma lista de dicts simples."""
    try:
        saida = adb.executar(["devices", "-l"], timeout=20)
    except ErroAdb as exc:
        raise BancadaErro(
            "Não foi possível falar com o servidor adb. Verifique se o adb está instalado "
            f"e se o servidor arranca. Detalhe: {exc}"
        )
    dispositivos = []
    for linha in saida.splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("List of devices") or linha.startswith("*"):
            continue
        partes = linha.split()
        if len(partes) < 2:
            continue
        info = {"serie": partes[0], "estado": partes[1], "modelo": None}
        m = re.search(r"model:(\S+)", linha)
        if m:
            info["modelo"] = m.group(1)
        dispositivos.append(info)
    return dispositivos


def mascarar_serie(serie: str | None) -> str | None:
    if not serie:
        return None
    if len(serie) <= 4:
        return "****"
    return "****" + serie[-4:]


def selecionar_aparelho(exe: str = "adb", serial: str | None = None) -> tuple[Adb, dict]:
    """Escolhe um aparelho online (ou o indicado em --serial).

    Devolve (Adb, info) ou levanta AparelhoDesligado / AparelhoNaoAutorizado /
    BancadaErro com uma mensagem clara. Nunca inventa um aparelho.
    """
    sonda = Adb(exe=exe)
    dispositivos = listar_dispositivos(sonda)
    if not dispositivos:
        raise AparelhoDesligado(
            "Nenhum aparelho Android encontrado por USB. Ligue o telefone, "
            "ative a depuração USB e autorize este computador. Depois repita."
        )

    if serial:
        encontrados = [d for d in dispositivos if d["serie"] == serial]
        if not encontrados:
            ligados = ", ".join(d["serie"] for d in dispositivos)
            raise AparelhoDesligado(
                f"O aparelho indicado ({serial}) não está ligado. Aparelhos vistos: {ligados}."
            )
        alvo = encontrados[0]
    else:
        online = [d for d in dispositivos if d["estado"] == "device"]
        if not online:
            estados = {d["estado"] for d in dispositivos}
            if "unauthorized" in estados:
                raise AparelhoNaoAutorizado(
                    "O aparelho está ligado mas não autorizou a depuração USB. "
                    "Desbloqueie o telefone e aceite o pedido «Permitir depuração USB»."
                )
            if "offline" in estados:
                raise AparelhoDesligado(
                    "O aparelho aparece como offline. Desligue e volte a ligar o cabo USB "
                    "e confirme que aceita a depuração USB."
                )
            raise AparelhoDesligado(
                "O aparelho não está pronto para medição (estado: "
                + ", ".join(sorted(estados))
                + "). Confirme a depuração USB."
            )
        if len(online) > 1:
            series = ", ".join(d["serie"] for d in online)
            raise BancadaErro(
                "Há vários aparelhos ligados (" + series + "). Escolha um com --serial <id>."
            )
        alvo = online[0]

    estado = alvo["estado"]
    if estado == "unauthorized":
        raise AparelhoNaoAutorizado(
            "O aparelho está ligado mas não autorizou a depuração USB. "
            "Desbloqueie o telefone e aceite o pedido «Permitir depuração USB»."
        )
    if estado != "device":
        raise AparelhoDesligado(
            f"O aparelho {alvo['serie']} não está pronto para medição (estado: {estado})."
        )

    adb = Adb(exe=exe, serial=alvo["serie"])
    return adb, alvo
