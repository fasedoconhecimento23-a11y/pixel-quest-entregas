import copy
import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from bancada.erros import RoteiroInvalido  # noqa: E402
from bancada.roteiros import (  # noqa: E402
    carregar_roteiro,
    hash_roteiro,
    validar_roteiro,
)

ROTEIROS = [
    "fluentia-world.json",
    "mathbrave.json",
    "pixel-quest.json",
    "grandmaster-world.json",
    "dragon-duel-privado.json",
]


def _bruto():
    return {
        "jogo": "Jogo de teste",
        "menu": {"metodo": "manual", "tempo_maximo_s": 30, "intervalo_s": 0.5},
        "etapas": [{"nome": "sessao", "acao": "esperar", "segundos": 1}],
    }


class TestRoteiros(unittest.TestCase):
    def test_cinco_roteiros_carregam(self):
        jogos = set()
        for nome in ROTEIROS:
            caminho = BASE / "roteiros" / nome
            self.assertTrue(caminho.is_file(), nome)
            rot = carregar_roteiro(caminho)
            self.assertTrue(rot["jogo"])
            self.assertEqual(rot["menu"]["metodo"], "manual")
            self.assertGreaterEqual(len(rot["etapas"]), 3)
            self.assertRegex(rot["jogo"], r"\w")
            jogos.add(rot["jogo"])
            self.assertEqual(hash_roteiro(rot), hash_roteiro(copy.deepcopy(rot)))
        self.assertEqual(len(jogos), 5)

    def test_metodos_e_acoes_validos(self):
        r = _bruto()
        r["menu"] = {
            "metodo": "uiautomator",
            "seletor": {"texto": "Jogar", "resource_id": "menu_jogar"},
            "tempo_maximo_s": 20,
            "intervalo_s": 0.4,
        }
        r["etapas"] = [
            {"nome": "tocar", "acao": "tocar_texto", "seletor": {"texto": "Jogar"}},
            {"nome": "deslizar", "acao": "deslizar", "x1": 1, "y1": 2, "x2": 3, "y2": 4},
            {"nome": "voltar", "acao": "tecla", "tecla": "BACK", "amostrar_memoria": False},
        ]
        rot = validar_roteiro(r)
        self.assertEqual(rot["menu"]["metodo"], "uiautomator")
        self.assertEqual(len(rot["etapas"]), 3)
        self.assertFalse(rot["etapas"][2]["amostrar_memoria"])

        r2 = _bruto()
        r2["menu"] = {"metodo": "logcat", "regex": "MENU_PRONTO"}
        rot2 = validar_roteiro(r2)
        self.assertEqual(rot2["menu"]["regex"], "MENU_PRONTO")

    def test_roteiros_invalidos_sao_recusados(self):
        casos = []
        r = _bruto()
        r["jogo"] = ""
        casos.append(r)
        r = _bruto()
        r["menu"]["metodo"] = "telemóvel"
        casos.append(r)
        r = _bruto()
        r["menu"] = {"metodo": "uiautomator"}
        casos.append(r)
        r = _bruto()
        r["menu"] = {"metodo": "logcat", "regex": "[invalida"}
        casos.append(r)
        r = _bruto()
        r["etapas"] = []
        casos.append(r)
        r = _bruto()
        r["etapas"].append({"nome": "sessao", "acao": "esperar", "segundos": 2})
        casos.append(r)
        r = _bruto()
        r["etapas"] = [{"nome": "a", "acao": "tocar", "x": -1, "y": 2}]
        casos.append(r)
        r = _bruto()
        r["etapas"] = [{"nome": "a", "acao": "esperar", "segundos": 0}]
        casos.append(r)
        r = _bruto()
        r["minimo_fotogramas"] = 2.5
        casos.append(r)
        r = _bruto()
        r["etapas"] = [{"nome": "a", "acao": "voar"}]
        casos.append(r)
        for i, r in enumerate(casos):
            with self.subTest(caso=i):
                with self.assertRaises(RoteiroInvalido):
                    validar_roteiro(r)

    def test_ficheiro_inexistente_ou_invalido(self):
        with self.assertRaises(RoteiroInvalido):
            carregar_roteiro(BASE / "roteiros" / "nao-existe.json")


if __name__ == "__main__":
    unittest.main()
