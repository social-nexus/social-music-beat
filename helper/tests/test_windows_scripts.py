"""config.bat e scripts .bat seguindo docs/ARMAZENAMENTO.md.

Os testes que executam o config.bat de verdade so rodam no Windows; os de contrato rodam em qualquer sistema.
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VARS = ("SOCIAL_NEXUS_MODELS_DIR", "SOCIAL_MUSIC_BEAT_MODELS_DIR", "HF_HOME", "HF_HUB_CACHE", "TORCH_HOME")


def norm(value: str) -> str:
    return os.path.normcase(os.path.normpath(value))


@unittest.skipUnless(sys.platform == "win32", "config.bat so roda no Windows")
class ConfigBatTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="smb-config-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_config(self, library=None):
        install = self.tmp / "Social Music Beat (teste)"
        install.mkdir(exist_ok=True)
        (install / "config.bat").write_bytes((ROOT / "config.bat").read_bytes())
        local = self.tmp / "LocalAppData"
        (local / "SocialNexus").mkdir(parents=True, exist_ok=True)
        if library is not None:
            (local / "SocialNexus" / "model-storage.bat").write_bytes(
                f'@echo off\r\nset "SOCIAL_NEXUS_MODELS_DIR={library}"\r\n'.encode())
        env = {k: v for k, v in os.environ.items()
               if k not in VARS + ("HUGGINGFACE_HUB_CACHE", "TRANSFORMERS_CACHE", "ACESTEP_DIR")}
        env.update(LOCALAPPDATA=str(local))
        script = install / "print-env.bat"
        script.write_bytes(('@echo off\r\ncall "%~dp0config.bat"\r\n'
                            + "".join(f"echo {v}=%{v}%\r\n" for v in VARS)).encode())
        out = subprocess.run(["cmd", "/d", "/c", str(script)], env=env, capture_output=True, text=True,
                             check=True, stdin=subprocess.DEVNULL).stdout
        return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)

    def test_library_paths_follow_the_shared_spec(self):
        lib = self.tmp / "IA_MODELS"
        values = self.run_config(lib)
        self.assertEqual(norm(values["SOCIAL_MUSIC_BEAT_MODELS_DIR"]), norm(str(lib / "LLM")))
        self.assertEqual(norm(values["HF_HOME"]), norm(str(lib / "HuggingFace")))
        self.assertEqual(norm(values["HF_HUB_CACHE"]), norm(str(lib / "HuggingFace" / "hub")))
        self.assertEqual(norm(values["TORCH_HOME"]), norm(str(lib / "Torch")))

    def test_library_path_with_parentheses_does_not_break_config(self):
        lib = self.tmp / "IA (modelos)"
        values = self.run_config(lib)
        self.assertEqual(norm(values["HF_HOME"]), norm(str(lib / "HuggingFace")))

    def test_without_library_uses_system_caches_shared_by_both_tools(self):
        values = self.run_config()
        # Vazio = o Python usa %USERPROFILE%\.cache, o mesmo do Social Sound.
        for var in VARS:
            self.assertEqual(values[var], "", var)


def _blocks(text):
    """Conteudo de cada bloco '( ... )' de um .bat (aninhamento simples)."""
    depth, current, blocks = 0, [], []
    for line in text.splitlines():
        stripped = line.strip()
        if depth:
            if stripped.startswith(")"):
                depth -= 1
                if depth == 0:
                    blocks.append(current)
                    current = []
                if not stripped.rstrip().endswith("("):
                    continue
            else:
                current.append(stripped)
        if re.search(r"\(\s*$", stripped) and not stripped.lower().startswith(("echo", "rem")):
            depth += 1
    return blocks


class BatContractTests(unittest.TestCase):
    def test_bat_files_never_expand_storage_paths_inside_parenthesis_blocks(self):
        """Uma pasta com ')' quebraria o bloco inteiro (o cmd expande %VAR% antes de interpretar)."""
        for bat in sorted(ROOT.glob("*.bat")):
            text = bat.read_text(encoding="ascii")
            for block in _blocks(text):
                for line in block:
                    for var in ("SOCIAL_NEXUS_MODELS_DIR", "HF_HOME", "SOCIAL_MUSIC_BEAT_MODELS_DIR", "TORCH_HOME"):
                        with self.subTest(bat=bat.name, line=line):
                            self.assertFalse(f"%{var}" in line and not re.fullmatch(r'set "[A-Z_]+=.*"', line))

    def test_installer_sets_up_the_library_before_downloading_models(self):
        installer = (ROOT / "instalar.bat").read_text(encoding="ascii")
        setup = installer.index('call "%~dp0configurar_armazenamento.bat"')
        repair = installer.index('helper\\storage_manager.ps1" -App social-music-beat -Root "%SOCIAL_NEXUS_MODELS_DIR%"')
        first_download = installer.index("get_model('htdemucs')")
        self.assertLess(setup, first_download)
        self.assertLess(repair, first_download)
        self.assertLess(repair, setup, "o reparo nao deve repetir logo depois do assistente")
        self.assertIn("goto armazenamento_indisponivel", installer)
        self.assertIn(":cancelado_armazenamento", installer)

    def test_storage_configurator_calls_shared_manager_for_this_app(self):
        bat = (ROOT / "configurar_armazenamento.bat").read_text(encoding="ascii")
        self.assertIn('helper\\storage_manager.ps1" -App social-music-beat', bat)
        self.assertTrue((ROOT / "docs" / "ARMAZENAMENTO.md").is_file())

    def test_scripts_use_crlf(self):
        for name in ("config.bat", "configurar_armazenamento.bat", "iniciar.bat", "instalar.bat"):
            data = (ROOT / name).read_bytes()
            with self.subTest(name=name):
                self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))


if __name__ == "__main__":
    unittest.main()
