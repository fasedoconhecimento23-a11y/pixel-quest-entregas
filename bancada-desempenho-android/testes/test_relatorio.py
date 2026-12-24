import copy
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from bancada.comparacao import comparar  # noqa: E402
from bancada.erros import DadosInvalidos  # noqa: E402
from bancada.formato import fmt_diferenca  # noqa: E402
from bancada.relatorio import construir_html, gerar_html  # noqa: E402
from simulador.cenarios import cenario_fluentia, medir_simulado  # noqa: E402


class TestRelatorioEComparacao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res_a, cls.adb_a, _ = medir_simulado(
            cenario_fluentia("A"), etiqueta="A — 1.0.0 (amostra)"
        )
        cls.res_b, cls.adb_b, _ = medir_simulado(
            cenario_fluentia("B"), etiqueta="B — 1.1.0 (amostra)"
        )
        cls.comp = comparar(cls.res_a, cls.res_b)
        cls.html = construir_html(cls.comp, cls.res_a, cls.res_b)
        cls.etapas = {e["chave"]: e for e in cls.comp["etapas"]}

    def test_regressao_consistente_identifica_etapa_e_quanto(self):
        for chave in ("arranque_ate_menu_ms", "memoria_etapa_3", "bloqueios_anr"):
            self.assertEqual(self.etapas[chave]["comparacao"]["veredicto"], "regressao", chave)
        self.assertEqual(self.etapas["memoria_menu_mb"]["comparacao"]["veredicto"], "sem_diferenca")
        self.assertEqual(self.etapas["fluidez_p90_ms"]["comparacao"]["veredicto"], "nao_medido")
        self.assertEqual(self.etapas["encerramentos_crash"]["comparacao"]["veredicto"], "sem_diferenca")
        arranque = self.etapas["arranque_ate_menu_ms"]
        dif_txt = fmt_diferenca(arranque["comparacao"]["diferenca"], "ms")
        self.assertIn("Etapa: Arranque a frio até menu utilizável", self.html)
        self.assertIn("Regressão:", self.html)
        self.assertIn(dif_txt, self.html)
        self.assertIn("Memória na sessão — partida_em_curso", self.html)
        self.assertIn("Bloqueios (ANR)", self.html)
        self.assertGreater(arranque["comparacao"]["diferenca"], arranque["comparacao"]["ruido"])
        etapas_pior = [e["chave"] for e in self.comp["pioraram"]]
        self.assertIn("arranque_ate_menu_ms", etapas_pior)
        self.assertIn("memoria_etapa_3", etapas_pior)

    def test_relatorio_offline_e_amostra_ficticia(self):
        self.assertIn("Amostra com dados fictícios", self.html)
        self.assertIn("medições reais por fazer", self.html.lower())
        self.assertNotIn("http://", self.html)
        self.assertNotIn("https://", self.html)
        self.assertNotIn("<script", self.html.lower())
        self.assertNotIn("<link", self.html.lower())
        self.assertNotIn("src=", self.html.lower())
        self.assertIn("não medido", self.html.lower())
        self.assertIn("apenas 12 fotogramas", self.html)
        # Não há repetições anormalmente lentas nesta amostra.
        self.assertNotIn("Execução anormalmente lenta", self.html)

    def test_html_escapa_texto_do_operador(self):
        b = copy.deepcopy(self.res_b)
        b["condicoes"]["notas"] = '<script>alert("x")</script> & "teste"'
        comp = comparar(self.res_a, b)
        html = construir_html(comp, self.res_a, b)
        self.assertNotIn('<script>alert("x")', html)
        self.assertIn("&lt;script&gt;alert", html)
        self.assertIn("&amp;", html)

    def test_condicoes_diferentes_geram_aviso(self):
        b = copy.deepcopy(self.res_b)
        b["condicoes"]["bateria_pct"] = 55
        comp = comparar(self.res_a, b)
        self.assertTrue(any("Bateria" in a for a in comp["avisos_condicoes"]))
        html = construir_html(comp, self.res_a, b)
        self.assertIn("Condição diferente entre A e B", html)

    def test_recusa_comparar_aparelhos_apps_roteiros_ou_origens_diferentes(self):
        mutacoes = [
            ("aparelho", lambda r: r["aparelho"].__setitem__("serie_hash", "outro-hash")),
            ("app", lambda r: r.__setitem__("app", "com.outra.app")),
            ("roteiro", lambda r: r.__setitem__("roteiro_hash", "hash-diferente")),
            ("fonte", lambda r: r.__setitem__("fonte", "dispositivo")),
            (
                "metodo_menu",
                lambda r: r["condicoes"].__setitem__("menu_modo", "uiautomator"),
            ),
        ]
        for nome, mutar in mutacoes:
            with self.subTest(caso=nome):
                b = copy.deepcopy(self.res_b)
                mutar(b)
                with self.assertRaises(DadosInvalidos):
                    comparar(self.res_a, b)
        # Sem hash de série, compara fabricante/modelo/Android/API.
        a = copy.deepcopy(self.res_a)
        b = copy.deepcopy(self.res_b)
        a["aparelho"]["serie_hash"] = None
        b["aparelho"]["serie_hash"] = None
        b["aparelho"]["modelo"] = "Outro modelo"
        with self.assertRaises(DadosInvalidos):
            comparar(a, b)

    def test_execucao_anormalmente_lenta_avisa_sem_falsa_regressao(self):
        ca = copy.deepcopy(cenario_fluentia("A"))
        cb = copy.deepcopy(cenario_fluentia("A"))
        cb["app"] = {
            "id": ca["app"]["id"],
            "version_name": "1.1.0",
            "version_code": 11,
        }
        for rep, ms in zip(ca["repeticoes"], [1800, 1850, 5200]):
            rep["menu_ms"] = ms
        for rep, ms in zip(cb["repeticoes"], [1760, 1800, 1830]):
            rep["menu_ms"] = ms
        for rep_b, rep_a in zip(cb["repeticoes"], ca["repeticoes"]):
            for chave in ("am_total_ms", "memoria_mb", "fotogramas_ms", "eventos"):
                rep_b[chave] = copy.deepcopy(rep_a[chave])
        res_a, _, _ = medir_simulado(ca, etiqueta="A lenta")
        res_b, _, _ = medir_simulado(cb, etiqueta="B")
        comp = comparar(res_a, res_b)
        self.assertEqual(comp["pioraram"], [])
        etapa = [e for e in comp["etapas"] if e["chave"] == "arranque_ate_menu_ms"][0]
        self.assertEqual(etapa["comparacao"]["veredicto"], "sem_diferenca")
        self.assertEqual(len(etapa["atipicos_a"]), 1)
        self.assertEqual(etapa["atipicos_a"][0]["repeticao"], 3)
        self.assertGreater(etapa["comparacao"]["ruido"], abs(etapa["comparacao"]["diferenca"]))
        self.assertTrue(any("anormalmente lenta" in a for a in comp["avisos"]))
        html = construir_html(comp, res_a, res_b)
        self.assertIn("Execução anormalmente lenta em A", html)
        self.assertIn("repetição 3", html)
        self.assertIn("Nenhuma regressão acima do ruído observado", html)
        self.assertNotIn('class="etiqueta v-regressao"', html)

    def test_metricas_em_falta_ficam_nao_medido_na_comparacao(self):
        a = copy.deepcopy(self.res_a)
        for rep in a["repeticoes"]:
            for chave in ("fluidez_p90_ms", "fluidez_acima_limiar_pct"):
                rep["metricas"][chave] = {
                    "valor": None,
                    "unidade": "ms" if chave.endswith("_ms") else "%",
                    "motivo": "sem fotogramas (teste) — não medido",
                }
        comp = comparar(a, self.res_b)
        etapa = [e for e in comp["etapas"] if e["chave"] == "fluidez_p90_ms"][0]
        self.assertEqual(etapa["comparacao"]["veredicto"], "nao_medido")
        self.assertEqual(etapa["valores_a"], [])
        self.assertEqual(etapa["valores_b"], [])
        self.assertTrue(any("sem fotogramas" in m for m in etapa["motivos_a"]))
        html = construir_html(comp, a, self.res_b)
        self.assertIn("Não medido", html)
        self.assertIn("sem fotogramas", html)

    def test_gerar_html_escreve_ficheiro(self):
        with tempfile.TemporaryDirectory() as tmp:
            saida = Path(tmp) / "sub" / "relatorio.html"
            caminho = gerar_html(self.comp, self.res_a, self.res_b, saida)
            self.assertEqual(caminho, saida)
            texto = saida.read_text(encoding="utf-8")
            self.assertTrue(texto.startswith("<!DOCTYPE html>"))
            self.assertIn("</html>", texto)
            self.assertIn('lang="pt-PT"', texto)

    def test_relatorio_real_nao_mostra_faixa_de_amostra(self):
        comp = copy.deepcopy(self.comp)
        comp["fonte"] = "dispositivo"
        html = construir_html(comp, self.res_a, self.res_b)
        self.assertIn("Medições reais num Android físico", html)
        self.assertNotIn("Amostra com dados fictícios", html)
        self.assertNotIn("medições reais por fazer", html.lower())


if __name__ == "__main__":
    unittest.main()
