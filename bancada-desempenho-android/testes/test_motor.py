import copy
import json
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from bancada.erros import AppNaoInstalada  # noqa: E402
from bancada.motor import CHAVE_ANR, CHAVE_ARRANQUE, CHAVE_CRASH, CHAVE_MEM_MENU  # noqa: E402
from bancada.roteiros import validar_roteiro  # noqa: E402
from simulador.cenarios import (  # noqa: E402
    cenario_fluentia,
    medir_simulado,
)

PROIBIDOS = ("install", "uninstall", "pm clear", "clear")


def _roteiro_variante(menu=None, etapas=None, **extras):
    bruto = json.loads((BASE / "roteiros" / "fluentia-world.json").read_text(encoding="utf-8"))
    if menu is not None:
        bruto["menu"] = menu
    if etapas is not None:
        bruto["etapas"] = etapas
    bruto.update(extras)
    return validar_roteiro(bruto)


def _cenario_rapido(menu_ms=400, n=2):
    c = copy.deepcopy(cenario_fluentia("A"))
    c["repeticoes"] = c["repeticoes"][:n]
    for rep in c["repeticoes"]:
        rep["menu_ms"] = menu_ms
        rep["memoria_mb"] = [180.0, 190.0]
    return c


class TestMotor(unittest.TestCase):
    def test_medicao_manual_completa_e_sem_comandos_proibidos(self):
        cenario = cenario_fluentia("A")
        res, adb, _ = medir_simulado(cenario, etiqueta="A", gerado_em="2026-12-24T08:00:00+00:00")
        self.assertEqual(res["fonte"], "simulacao")
        self.assertEqual(res["app"], "com.exemplo.fluentiaworld")
        self.assertEqual(res["app_info"]["version_name"], "1.0.0")
        self.assertEqual(res["aparelho"]["modelo"], "Modelo de amostra")
        self.assertEqual(res["aparelho"]["android"], "14")
        self.assertEqual(len(res["repeticoes"]), 3)
        for i, rep in enumerate(res["repeticoes"]):
            self.assertEqual(rep["estado"], "ok", rep.get("erro"))
            metricas = rep["metricas"]
            cfg = cenario["repeticoes"][i]
            arranque = metricas[CHAVE_ARRANQUE]["valor"]
            # O arranque até ao menu inclui o tempo de deteção, não é só o início do processo.
            self.assertGreaterEqual(arranque, cfg["menu_ms"])
            self.assertLess(arranque, cfg["menu_ms"] + 500)
            self.assertEqual(rep["inicio"]["am_start_total_ms"], cfg["am_total_ms"])
            self.assertLess(rep["inicio"]["am_start_total_ms"], arranque)
            mem = cfg["memoria_mb"]
            self.assertAlmostEqual(metricas[CHAVE_MEM_MENU]["valor"], mem[0], places=1)
            self.assertAlmostEqual(metricas["memoria_etapa_1"]["valor"], mem[1], places=1)
            self.assertAlmostEqual(metricas["memoria_etapa_2"]["valor"], mem[2], places=1)
            self.assertAlmostEqual(metricas["memoria_etapa_3"]["valor"], mem[3], places=1)
            self.assertAlmostEqual(metricas["fluidez_p90_ms"]["valor"], 15.5, places=1)
            self.assertAlmostEqual(metricas["fluidez_acima_limiar_pct"]["valor"], 3.3, places=1)
            self.assertEqual(metricas[CHAVE_ANR]["valor"], 0)
            self.assertEqual(metricas[CHAVE_CRASH]["valor"], 0)
            self.assertEqual(rep["eventos"], [])
            self.assertEqual(rep["inicio"]["detalhe_menu"], {"confirmado_pelo_operador": True})
        # Não pode haver instalação, desinstalação, limpeza de dados nem APK.
        for comando in adb.comandos:
            baixo = comando.lower()
            for proibido in PROIBIDOS:
                self.assertNotIn(proibido, baixo, comando)
            self.assertNotIn("pm ", baixo.replace("pm list", ""))
        self.assertTrue(any(c.startswith("am force-stop com.exemplo.fluentiaworld") for c in adb.comandos))
        self.assertIn("input tap 540 1320", adb.comandos)
        json.dumps(res)

    def test_versao_b_com_regressoes_e_anr(self):
        cenario = cenario_fluentia("B")
        res, _, _ = medir_simulado(cenario, etiqueta="B")
        for i, rep in enumerate(res["repeticoes"]):
            self.assertEqual(rep["estado"], "ok")
            cfg = cenario["repeticoes"][i]
            arranque = rep["metricas"][CHAVE_ARRANQUE]["valor"]
            self.assertGreaterEqual(arranque, cfg["menu_ms"])
            self.assertEqual(rep["metricas"][CHAVE_ANR]["valor"], 1)
            self.assertEqual(rep["metricas"][CHAVE_CRASH]["valor"], 0)
            self.assertEqual(len(rep["eventos"]), 1)
            ev = rep["eventos"][0]
            self.assertEqual(ev["tipo"], "anr")
            self.assertAlmostEqual(ev["segundos_desde_inicio"], cfg["eventos"][0]["em_s"], delta=0.6)
            # Fluidez com 12 fotogramas fica «não medido», sem valor inventado.
            self.assertIsNone(rep["metricas"]["fluidez_p90_ms"]["valor"])
            self.assertIsNone(rep["metricas"]["fluidez_acima_limiar_pct"]["valor"])
            self.assertIn("12 fotogramas", rep["metricas"]["fluidez_p90_ms"]["motivo"])

    def test_menu_por_uiautomator_nao_confunde_launcher(self):
        roteiro = _roteiro_variante(
            menu={
                "metodo": "uiautomator",
                "seletor": {"texto": "Jogar"},
                "tempo_maximo_s": 10,
                "intervalo_s": 0.4,
            },
            etapas=[{"nome": "sessao", "acao": "esperar", "segundos": 1}],
        )
        cenario = _cenario_rapido(menu_ms=350, n=2)
        res, _, _ = medir_simulado(
            cenario, roteiro=roteiro, repeticoes=2, usemenu_manual_callback=False
        )
        for rep in res["repeticoes"]:
            self.assertEqual(rep["estado"], "ok", rep.get("erro"))
            self.assertGreaterEqual(rep["metricas"][CHAVE_ARRANQUE]["valor"], 350)
            detalhe = rep["inicio"]["detalhe_menu"]
            self.assertIn("no", detalhe)
            self.assertEqual(detalhe["no"]["pacote"], "com.exemplo.fluentiaworld")
            self.assertTrue(detalhe["no"]["resource_id"].endswith(":id/menu_jogar"))
            self.assertEqual(rep["metricas"]["memoria_etapa_1"]["valor"], 190.0)

    def test_menu_por_logcat(self):
        roteiro = _roteiro_variante(
            menu={
                "metodo": "logcat",
                "regex": "MENU_PRONTO",
                "tempo_maximo_s": 10,
                "intervalo_s": 0.4,
            },
            etapas=[{"nome": "sessao", "acao": "esperar", "segundos": 1}],
        )
        cenario = _cenario_rapido(menu_ms=400, n=2)
        res, _, _ = medir_simulado(
            cenario, roteiro=roteiro, repeticoes=2, usemenu_manual_callback=False
        )
        for rep in res["repeticoes"]:
            self.assertEqual(rep["estado"], "ok", rep.get("erro"))
            self.assertGreaterEqual(rep["metricas"][CHAVE_ARRANQUE]["valor"], 400)
            self.assertIn("MENU_PRONTO", rep["inicio"]["detalhe_menu"]["linha"])

    def test_menu_nunca_aparece_fica_nao_medido(self):
        roteiro = _roteiro_variante(
            menu={
                "metodo": "uiautomator",
                "seletor": {"texto": "Jogar"},
                "tempo_maximo_s": 1.0,
                "intervalo_s": 0.4,
            },
            etapas=[{"nome": "sessao", "acao": "esperar", "segundos": 1}],
        )
        cenario = _cenario_rapido(menu_ms=400, n=2)
        for rep in cenario["repeticoes"]:
            rep["menu_nunca"] = True
        res, _, _ = medir_simulado(
            cenario, roteiro=roteiro, repeticoes=2, usemenu_manual_callback=False
        )
        self.assertIsNone(res["interrompido"])
        self.assertEqual(len(res["repeticoes"]), 2)
        for rep in res["repeticoes"]:
            self.assertEqual(rep["estado"], "falhou")
            self.assertIn("Menu utilizável não detetado", rep["erro"])
            self.assertEqual(rep["metricas"], {})
            self.assertEqual(rep["eventos"], [])

    def test_menu_manual_nao_assinalado_falha_sem_valores(self):
        roteiro = _roteiro_variante(
            menu={"metodo": "manual", "tempo_maximo_s": 5, "intervalo_s": 0.5},
            etapas=[{"nome": "sessao", "acao": "esperar", "segundos": 1}],
        )
        cenario = _cenario_rapido(menu_ms=400, n=2)
        for rep in cenario["repeticoes"]:
            rep["menu_nunca"] = True
        res, _, _ = medir_simulado(cenario, roteiro=roteiro, repeticoes=2)
        for rep in res["repeticoes"]:
            self.assertEqual(rep["estado"], "falhou")
            self.assertIn("não assinalado", rep["erro"])
            self.assertEqual(rep["metricas"], {})

    def test_metricas_em_falta_nao_inventam_valores(self):
        cenario = _cenario_rapido(menu_ms=500, n=2)
        rep0 = cenario["repeticoes"][0]
        rep0["memoria_mb"] = [None, 195.0, None, 203.0]
        rep0["falhar_gfxinfo"] = True
        rep0["falhar_logcat"] = True
        res, _, _ = medir_simulado(cenario, repeticoes=2)
        r0 = res["repeticoes"][0]
        self.assertEqual(r0["estado"], "ok")
        m = r0["metricas"]
        self.assertIsNotNone(m[CHAVE_ARRANQUE]["valor"])
        self.assertIsNone(m[CHAVE_MEM_MENU]["valor"])
        self.assertIn("processo não encontrado", m[CHAVE_MEM_MENU]["motivo"])
        self.assertAlmostEqual(m["memoria_etapa_1"]["valor"], 195.0, places=1)
        self.assertIsNone(m["memoria_etapa_2"]["valor"])
        self.assertIsNotNone(m["memoria_etapa_2"]["motivo"])
        self.assertAlmostEqual(m["memoria_etapa_3"]["valor"], 203.0, places=1)
        self.assertIsNone(m["fluidez_p90_ms"]["valor"])
        self.assertIn("gfxinfo", m["fluidez_p90_ms"]["motivo"])
        self.assertIsNone(m["fluidez_acima_limiar_pct"]["valor"])
        self.assertIsNone(m[CHAVE_ANR]["valor"])
        self.assertIn("logcat", m[CHAVE_ANR]["motivo"])
        self.assertIsNone(m[CHAVE_CRASH]["valor"])
        self.assertIn("logcat", m[CHAVE_CRASH]["motivo"])
        r1 = res["repeticoes"][1]
        self.assertEqual(r1["estado"], "ok")
        self.assertEqual(r1["metricas"][CHAVE_ANR]["valor"], 0)

    def test_aparelho_desliga_no_meio_da_medicao(self):
        cenario = copy.deepcopy(cenario_fluentia("A"))
        cenario["desligar_apos_arranques"] = 2
        res, _, _ = medir_simulado(cenario, repeticoes=3)
        self.assertIsNotNone(res["interrompido"])
        self.assertIn("desligou-se", res["interrompido"]["motivo"])
        self.assertEqual(res["interrompido"]["apos_repeticao"], 1)
        self.assertEqual(len(res["repeticoes"]), 1)
        self.assertEqual(res["repeticoes"][0]["estado"], "ok")

    def test_medir_com_app_nao_instalada(self):
        from bancada.motor import medir
        from simulador.adb_simulado import AdbSimulado, RelogioSimulado

        cenario = _cenario_rapido(menu_ms=500, n=2)
        relogio = RelogioSimulado()
        adb = AdbSimulado(cenario, relogio)
        roteiro = _roteiro_variante(
            etapas=[{"nome": "sessao", "acao": "esperar", "segundos": 1}]
        )
        with self.assertRaises(AppNaoInstalada):
            medir(
                adb,
                "com.exemplo.naoinstalada",
                roteiro,
                repeticoes=2,
                confirmar_menu=adb.confirmar_menu_manual,
                relogio=relogio,
                dormir=relogio.dormir,
            )


if __name__ == "__main__":
    unittest.main()
