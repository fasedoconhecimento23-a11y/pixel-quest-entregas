import json
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from simulador.cenarios import cenario_fluentia, medir_simulado  # noqa: E402


def _correr(args, cwd=BASE):
    return subprocess.run(
        [sys.executable, str(BASE / "bancada.py"), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=120,
    )


def _adb_desligado(pasta: Path) -> Path:
    caminho = pasta / "adb_falso_desligado.py"
    conteudo = (
        f"#!{sys.executable}\n"
        "import sys\n"
        "if 'devices' in sys.argv:\n"
        "    print('List of devices attached')\n"
        "    print()\n"
        "sys.exit(0)\n"
    )
    caminho.write_text(conteudo, encoding="utf-8")
    caminho.chmod(caminho.stat().st_mode | stat.S_IEXEC)
    return caminho


class TestCli(unittest.TestCase):
    def test_ajuda_lista_comandos(self):
        r = _correr(["--help"])
        self.assertEqual(r.returncode, 0, r.stderr)
        for comando in ("medir", "comparar", "instalar", "aparelho"):
            self.assertIn(comando, r.stdout)
        r2 = _correr(["medir", "--help"])
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("--menu-manual", r2.stdout)
        self.assertIn("--app", r2.stdout)
        self.assertIn("--roteiro", r2.stdout)

    def test_aparelho_desligado_erro_claro_sem_ficheiro(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            adb = _adb_desligado(tmp)
            saida = tmp / "resultado.json"
            r = _correr(
                [
                    "medir",
                    "--app",
                    "com.exemplo.fluentiaworld",
                    "--roteiro",
                    str(BASE / "roteiros" / "fluentia-world.json"),
                    "--adb",
                    str(adb),
                    "--saida",
                    str(saida),
                    "--repeticoes",
                    "2",
                ]
            )
            self.assertEqual(r.returncode, 2)
            self.assertIn("Nenhum aparelho Android encontrado", r.stderr)
            self.assertFalse(saida.exists())

    def test_adb_inexistente_erro_claro(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            saida = tmp / "resultado.json"
            r = _correr(
                [
                    "medir",
                    "--app",
                    "com.exemplo.fluentiaworld",
                    "--roteiro",
                    str(BASE / "roteiros" / "fluentia-world.json"),
                    "--adb",
                    str(tmp / "adb-que-nao-existe"),
                    "--saida",
                    str(saida),
                    "--repeticoes",
                    "2",
                ]
            )
            self.assertEqual(r.returncode, 2)
            self.assertIn("Não encontrei o programa adb", r.stderr)
            self.assertFalse(saida.exists())

    def test_roteiro_invalido_erro_claro(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            roteiro = tmp / "mau.json"
            roteiro.write_text(
                json.dumps({"jogo": "X", "menu": {"metodo": "manual"}, "etapas": []}),
                encoding="utf-8",
            )
            saida = tmp / "resultado.json"
            r = _correr(
                [
                    "medir",
                    "--app",
                    "com.exemplo.fluentiaworld",
                    "--roteiro",
                    str(roteiro),
                    "--saida",
                    str(saida),
                    "--repeticoes",
                    "2",
                ]
            )
            self.assertEqual(r.returncode, 2)
            self.assertIn("etapas", r.stderr)
            self.assertFalse(saida.exists())

    def test_instalar_exige_confirmacao_e_apk(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            r = _correr(["instalar", "--apk", str(tmp / "versao.apk")])
            self.assertEqual(r.returncode, 2)
            self.assertIn("Instalação cancelada", r.stderr)
            r2 = _correr(["instalar", "--apk", str(tmp / "nao-existe.apk"), "--confirmo"])
            self.assertEqual(r2.returncode, 2)
            self.assertIn("APK não encontrado", r2.stderr)

    def test_comparar_gera_relatorio_e_devolve_regressao(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            res_a, _, _ = medir_simulado(cenario_fluentia("A"), etiqueta="A")
            res_b, _, _ = medir_simulado(cenario_fluentia("B"), etiqueta="B")
            f_a = tmp / "a.json"
            f_b = tmp / "b.json"
            f_a.write_text(json.dumps(res_a, ensure_ascii=False), encoding="utf-8")
            f_b.write_text(json.dumps(res_b, ensure_ascii=False), encoding="utf-8")
            html = tmp / "relatorio.html"
            r = _correr(["comparar", "--a", str(f_a), "--b", str(f_b), "--saida", str(html)])
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn("Regressão", r.stdout)
            self.assertIn("Arranque a frio até menu utilizável", r.stdout)
            self.assertIn("Relatório HTML offline", r.stdout)
            self.assertTrue(html.is_file())
            texto = html.read_text(encoding="utf-8")
            self.assertIn("dados fictícios", texto)
            self.assertIn("medições reais por fazer", texto.lower())

    def test_comparar_ficheiro_invalido(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            f = tmp / "mau.json"
            f.write_text("{nao e json", encoding="utf-8")
            r = _correr(["comparar", "--a", str(f), "--b", str(f), "--saida", str(tmp / "r.html")])
            self.assertEqual(r.returncode, 2)
            self.assertIn("Não foi possível ler o resultado", r.stderr)


if __name__ == "__main__":
    unittest.main()
