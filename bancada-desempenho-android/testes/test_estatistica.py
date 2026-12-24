import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from bancada.estatistica import (  # noqa: E402
    comparar_series,
    detetar_atipicos,
    mad,
    mediana,
    percentil,
    resumo,
)


class TestEstatistica(unittest.TestCase):
    def test_mediana_mad_amplitude(self):
        self.assertEqual(mediana([3, 1, 2]), 2.0)
        self.assertEqual(mediana([1, 2, 3, 4]), 2.5)
        self.assertIsNone(mediana([]))
        self.assertEqual(mad([1, 2, 3]), 1.0)
        r = resumo([10, 12, 14])
        self.assertEqual(r["n"], 3)
        self.assertEqual(r["mediana"], 12.0)
        self.assertEqual(r["minimo"], 10.0)
        self.assertEqual(r["maximo"], 14.0)
        self.assertEqual(r["amplitude"], 4.0)
        self.assertEqual(r["mad"], 2.0)
        self.assertIsNone(resumo([None, None]))

    def test_percentil(self):
        self.assertEqual(percentil([10, 20, 30, 40], 50), 25.0)
        self.assertAlmostEqual(percentil([10, 12, 16, 20], 90), 18.8, places=6)
        self.assertIsNone(percentil([], 90))

    def test_regressao_consistente(self):
        a = [2180, 2250, 2210]
        b = [3310, 3400, 3360]
        r = comparar_series(a, b)
        self.assertEqual(r["veredicto"], "regressao")
        self.assertEqual(r["resumo_a"]["mediana"], 2210.0)
        self.assertEqual(r["resumo_b"]["mediana"], 3360.0)
        self.assertEqual(r["diferenca"], 1150.0)
        self.assertEqual(r["ruido"], 90.0)
        self.assertGreater(r["diferenca"], r["ruido"])
        self.assertGreater(r["diferenca_pct"], 0)

    def test_diferenca_igual_ao_ruido_nao_e_regressao(self):
        r = comparar_series([100, 110, 100], [105, 115, 110])
        self.assertEqual(r["resumo_a"]["amplitude"], 10.0)
        self.assertEqual(r["resumo_b"]["amplitude"], 10.0)
        self.assertEqual(r["diferenca"], 10.0)
        self.assertEqual(r["ruido"], 10.0)
        self.assertEqual(r["veredicto"], "sem_diferenca")

    def test_execucao_anormalmente_lenta_nao_da_regressao(self):
        a = [1800, 1850, 5200]
        b = [1750, 1790, 1820]
        r = comparar_series(a, b)
        self.assertEqual(r["veredicto"], "sem_diferenca")
        self.assertEqual(detetar_atipicos(a), [2])
        self.assertEqual(detetar_atipicos(b), [])

    def test_melhoria(self):
        r = comparar_series([300, 310, 305], [200, 205, 210])
        self.assertEqual(r["veredicto"], "melhoria")
        self.assertLess(r["diferenca"], 0)

    def test_sem_repeticoes_suficientes(self):
        r = comparar_series([100], [200, 210])
        self.assertEqual(r["veredicto"], "insuficiente")
        self.assertIsNone(r["diferenca"])
        r2 = comparar_series([100, 110], [200])
        self.assertEqual(r2["veredicto"], "insuficiente")

    def test_nao_medido_quando_falta_um_lado(self):
        r = comparar_series([100, 110], [None, None])
        self.assertEqual(r["veredicto"], "nao_medido")
        self.assertIn("B", r["motivo"])
        r2 = comparar_series([], [])
        self.assertEqual(r2["veredicto"], "nao_medido")

    def test_contagens_zero_para_um_e_regressao(self):
        r = comparar_series([0, 0, 0], [1, 1, 1])
        self.assertEqual(r["veredicto"], "regressao")
        self.assertEqual(r["diferenca"], 1.0)
        self.assertEqual(r["ruido"], 0.0)

    def test_valores_em_falta_sao_ignorados(self):
        r = comparar_series([100, None, 110], [200, 210, None])
        self.assertEqual(r["n_a"], 2)
        self.assertEqual(r["n_b"], 2)


if __name__ == "__main__":
    unittest.main()
