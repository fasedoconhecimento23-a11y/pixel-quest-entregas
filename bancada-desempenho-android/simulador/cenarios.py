"""Cenários fictícios e atalho para correr a mediação simulada."""

from __future__ import annotations

from pathlib import Path

from bancada.motor import medir
from bancada.roteiros import carregar_roteiro

from .adb_simulado import AdbSimulado, RelogioSimulado

BASE = Path(__file__).resolve().parents[1]
ROTEIRO_FLUENTIA = BASE / "roteiros" / "fluentia-world.json"


def fotogramas_bons() -> list[float]:
    """60 fotogramas: 58 dentro do limiar e 2 lentos (P90 = 15,5 ms; 3,3% acima)."""
    frames: list[float] = []
    for _ in range(12):
        frames.extend([9.5, 11.0, 12.5, 14.0, 15.5])
    frames[-2] = 21.0
    frames[-1] = 24.5
    return frames


def fotogramas_insuficientes() -> list[float]:
    """Só 12 fotogramas: abaixo do mínimo de 30, logo a fluidez fica «não medido»."""
    return [10.0, 12.0, 14.0, 15.0] * 3


def cenario_fluentia(lado: str = "A") -> dict:
    """Cenário fictício da amostra: A é a referência; B tem regressões reais na amostra."""
    aparelho = {
        "fabricante": "Fabricante fictício",
        "modelo": "Modelo de amostra",
        "android": "14",
        "sdk": 34,
        "impressao": "ficticio/amostra/fluentia",
        "serie": "AMOSTRA-FLUENTIA-01",
    }
    condicoes = {
        "bateria_pct": 78,
        "carregando": False,
        "temperatura_c": 31.5,
        "brilho": 145,
        "ecra_aceso": True,
    }
    if lado.upper() == "A":
        app = {"id": "com.exemplo.fluentiaworld", "version_name": "1.0.0", "version_code": 10}
        reps = [
            {
                "menu_ms": 2180,
                "am_total_ms": 1980,
                "memoria_mb": [181.8, 195.6, 200.4, 203.8],
                "fotogramas_ms": fotogramas_bons(),
                "eventos": [],
            },
            {
                "menu_ms": 2250,
                "am_total_ms": 2030,
                "memoria_mb": [182.6, 196.4, 201.2, 204.9],
                "fotogramas_ms": fotogramas_bons(),
                "eventos": [],
            },
            {
                "menu_ms": 2210,
                "am_total_ms": 2000,
                "memoria_mb": [181.2, 194.9, 199.7, 203.1],
                "fotogramas_ms": fotogramas_bons(),
                "eventos": [],
            },
        ]
    else:
        app = {"id": "com.exemplo.fluentiaworld", "version_name": "1.1.0", "version_code": 11}
        reps = [
            {
                "menu_ms": 3290,
                "am_total_ms": 2900,
                "memoria_mb": [182.9, 196.2, 199.9, 336.0],
                "fotogramas_ms": fotogramas_insuficientes(),
                "eventos": [
                    {
                        "tipo": "anr",
                        "em_s": 12.5,
                        "detalhe": "ANR in com.exemplo.fluentiaworld (simulado) — UI bloqueada",
                    }
                ],
            },
            {
                "menu_ms": 3380,
                "am_total_ms": 3000,
                "memoria_mb": [183.5, 196.8, 200.6, 342.5],
                "fotogramas_ms": fotogramas_insuficientes(),
                "eventos": [
                    {
                        "tipo": "anr",
                        "em_s": 13.1,
                        "detalhe": "ANR in com.exemplo.fluentiaworld (simulado) — UI bloqueada",
                    }
                ],
            },
            {
                "menu_ms": 3340,
                "am_total_ms": 2960,
                "memoria_mb": [182.6, 195.9, 199.1, 338.2],
                "fotogramas_ms": fotogramas_insuficientes(),
                "eventos": [
                    {
                        "tipo": "anr",
                        "em_s": 12.8,
                        "detalhe": "ANR in com.exemplo.fluentiaworld (simulado) — UI bloqueada",
                    }
                ],
            },
        ]
    return {
        "app": app,
        "aparelho": aparelho,
        "condicoes": condicoes,
        "menu_texto": "Jogar",
        "repeticoes": reps,
    }


def medir_simulado(
    cenario: dict,
    *,
    roteiro: dict | None = None,
    roteiro_caminho: str | Path | None = None,
    etiqueta: str = "",
    repeticoes: int | None = None,
    gerado_em: str | None = None,
    logger=None,
    usemenu_manual_callback: bool = True,
):
    """Corre o motor verdadeiro contra o AdbSimulado. Devolve (resultado, adb, roteiro)."""
    if roteiro is None:
        caminho = Path(roteiro_caminho) if roteiro_caminho else ROTEIRO_FLUENTIA
        roteiro = carregar_roteiro(caminho)
        roteiro_caminho = caminho
    relogio = RelogioSimulado()
    adb = AdbSimulado(cenario, relogio)
    n_rep = repeticoes if repeticoes is not None else len(cenario["repeticoes"])
    resultado = medir(
        adb,
        cenario["app"]["id"],
        roteiro,
        etiqueta=etiqueta,
        repeticoes=n_rep,
        roteiro_caminho=str(roteiro_caminho or ""),
        fonte="simulacao",
        pausa_entre_repeticoes_s=2.0,
        menu_manual=False,
        notas="Amostra fictícia gerada pelo simulador local.",
        confirmar_menu=adb.confirmar_menu_manual if usemenu_manual_callback else None,
        relogio=relogio,
        dormir=relogio.dormir,
        logger=logger,
        gerado_em=gerado_em,
        info_aparelho=None,
    )
    return resultado, adb, roteiro
