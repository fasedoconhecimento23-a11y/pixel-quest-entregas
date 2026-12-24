import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from bancada.metricas import (  # noqa: E402
    encontrar_no,
    parse_am_start,
    parse_battery,
    parse_eventos_logcat,
    parse_framestats,
    parse_meminfo,
    parse_package_info,
    parse_ui_nodes,
    resumir_fluidez,
)

FRAMESTATS = """** Graphics info for pid 1234 [com.app] **
---PROFILEDATA---
Flags,IntendedVsync,Vsync,OldestInputEvent,NewestInputEvent,HandleInputStart,AnimationStart,PerformTraversalsStart,DrawStart,SyncQueued,SyncStart,IssueDrawCommandsStart,SwapBuffers,FrameCompleted,DequeueBufferDuration,QueueBufferDuration,GpuCompleted
0,0,0,0,0,0,0,0,0,0,0,0,0,10000000,0,0,0
0,0,0,0,0,0,0,0,0,0,0,0,0,20000000,0,0,0
---PROFILEDATA---
"""

XML_UI = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation='0'>
  <node text='Jogar' resource-id='com.android.launcher:id/atalho' content-desc='Atalho'
        package='com.android.launcher' bounds='[0,0][100,100]' />
  <node text='Jogar' resource-id='com.app:id/menu_jogar' content-desc='Botão Jogar'
        package='com.app' bounds='[420,1800][660,1920]' />
  <node text='Definições' resource-id='com.app:id/menu_definicoes' content-desc='Definições'
        package='com.app' bounds='[420,1950][660,2050]' />
</hierarchy>
"""


class TestMetricas(unittest.TestCase):
    def test_meminfo_moderno_e_antigo(self):
        moderno = "** MEMINFO in pid 1 [com.app] **\n  TOTAL PSS:   186368    123    456\n"
        mb, motivo = parse_meminfo(moderno)
        self.assertEqual(mb, 182.0)
        self.assertIsNone(motivo)
        antigo = "                   Pss  Private\n  TOTAL        102400   0\n"
        mb2, motivo2 = parse_meminfo(antigo)
        self.assertEqual(mb2, 100.0)
        self.assertIsNone(motivo2)

    def test_meminfo_em_falta_nao_inventa(self):
        mb, motivo = parse_meminfo("No process found for: com.app\n")
        self.assertIsNone(mb)
        self.assertIn("processo não encontrado", motivo)
        mb2, motivo2 = parse_meminfo("")
        self.assertIsNone(mb2)
        self.assertIn("vazia", motivo2)
        mb3, motivo3 = parse_meminfo("saída estranha sem totais")
        self.assertIsNone(mb3)
        self.assertIn("PSS total não encontrado", motivo3)

    def test_framestats(self):
        frames = parse_framestats(FRAMESTATS)
        self.assertEqual(len(frames), 2)
        self.assertAlmostEqual(frames[0], 10.0, places=3)
        self.assertAlmostEqual(frames[1], 20.0, places=3)
        self.assertEqual(parse_framestats("lixo"), [])
        self.assertEqual(parse_framestats(""), [])
        self.assertEqual(parse_framestats(None), [])

    def test_fluidez_fiavel(self):
        r = resumir_fluidez([10, 16, 20, 12], limiar_ms=16.7, minimo_fotogramas=3)
        self.assertIsNone(r["motivo"])
        self.assertAlmostEqual(r["p90_ms"], 18.8, places=1)
        self.assertEqual(r["acima_limiar_pct"], 25.0)
        self.assertEqual(r["fotogramas"], 4)

    def test_fluidez_poucos_fotogramas_fica_nao_medido(self):
        r = resumir_fluidez([10, 12, 20], limiar_ms=16.7, minimo_fotogramas=30)
        self.assertIsNone(r["p90_ms"])
        self.assertIsNone(r["acima_limiar_pct"])
        self.assertIn("3 fotogramas", r["motivo"])
        self.assertIn("não medido", r["motivo"])
        r2 = resumir_fluidez([], limiar_ms=16.7, minimo_fotogramas=30)
        self.assertIsNone(r2["p90_ms"])
        self.assertIn("sem fotogramas", r2["motivo"])

    def test_package_info(self):
        texto = (
            "Package [com.app] (abc):\n"
            "  versionCode=11 minSdk=24 targetSdk=34\n"
            "  versionName=1.1.0\n"
        )
        info = parse_package_info(texto)
        self.assertEqual(info["version_name"], "1.1.0")
        self.assertEqual(info["version_code"], 11)
        self.assertIsNone(parse_package_info("Unable to find package: com.app"))

    def test_battery_e_am_start(self):
        b = parse_battery(
            "  AC powered: false\n  USB powered: true\n  status: 2\n  level: 78\n  temperature: 315\n"
        )
        self.assertEqual(b["nivel_pct"], 78)
        self.assertTrue(b["carregando"])
        self.assertEqual(b["temperatura_c"], 31.5)
        am = parse_am_start("Status: ok\nTotalTime: 1980\nWaitTime: 2010\n")
        self.assertEqual(am["total_time_ms"], 1980)
        self.assertEqual(am["wait_time_ms"], 2010)

    def test_uiautomator_encontrar_no_do_pacote_certo(self):
        nos = parse_ui_nodes(XML_UI)
        self.assertEqual(len(nos), 3)
        no = encontrar_no(XML_UI, "com.app", {"texto": "Jogar"})
        self.assertIsNotNone(no)
        self.assertEqual(no["pacote"], "com.app")
        self.assertEqual(no["resource_id"], "com.app:id/menu_jogar")
        self.assertEqual(no["centro"], (540, 1860))
        no2 = encontrar_no(XML_UI, "com.app", {"resource_id": "menu_jogar"})
        self.assertEqual(no2["texto"], "Jogar")
        no3 = encontrar_no(XML_UI, "com.app", {"descricao": "Definições"})
        self.assertEqual(no3["resource_id"], "com.app:id/menu_definicoes")
        self.assertIsNone(encontrar_no(XML_UI, "com.app", {"texto": "Inexistente"}))
        self.assertEqual(len(parse_ui_nodes("não é xml")), 0)

    def test_logcat_anr_crash_processo_e_filtros(self):
        epoch = 1800000100.0
        events = "\n".join(
            [
                "1799999000.000  1000  1000 I am_crash: [0,99,com.app,0,antigo]",
                "1800000105.500  1000  1000 I am_anr: [0,1234,com.app,0,motivo]",
                "1800000110.250  1000  1000 I am_crash: [0,1234,com.app,0,falha]",
                "1800000112.000  1000  1000 I am_proc_died: [0,1234,com.app,0]",
                "1800000113.000  1000  1000 I am_anr: [0,55,com.outra,0,x]",
            ]
        )
        main = "\n".join(
            [
                "1799999001.000  1000  1000 E ActivityManager: ANR in com.app",
                "1800000105.600  1000  1000 E ActivityManager: ANR in com.app",
                "1800000105.700  1234  1234 E AndroidRuntime: FATAL EXCEPTION: main",
                "1800000105.700  1234  1234 E AndroidRuntime: Process: com.app, PID: 1234",
            ]
        )
        eventos = parse_eventos_logcat(main, events, "com.app", epoch)
        tipos = [e["tipo"] for e in eventos]
        self.assertEqual(tipos, ["anr", "crash", "processo_terminado"])
        self.assertTrue(all(e["origem"] == "events" for e in eventos))
        self.assertAlmostEqual(eventos[0]["segundos_desde_inicio"], 5.5, places=1)
        self.assertNotIn("antigo", " ".join(e["detalhe"] for e in eventos))

    def test_logcat_so_com_buffer_principal(self):
        epoch = 1800000100.0
        main = "\n".join(
            [
                "1800000105.600  1000  1000 E ActivityManager: ANR in com.app",
                "1800000107.000  1234  1234 E AndroidRuntime: FATAL EXCEPTION: main",
                "1800000107.000  1234  1234 E AndroidRuntime: Process: com.app, PID: 1234",
            ]
        )
        eventos = parse_eventos_logcat(main, None, "com.app", epoch)
        self.assertEqual([e["tipo"] for e in eventos], ["anr", "crash"])
        self.assertTrue(all(e["origem"] == "main" for e in eventos))
        self.assertEqual(parse_eventos_logcat(None, None, "com.app", None), [])


if __name__ == "__main__":
    unittest.main()
