"""Testes do gerenciador comum da biblioteca de modelos (helper/storage_manager.ps1).

Mesmos casos de tests/test_storage_manager.py do Social Sound, em unittest (o CI deste
repositorio roda `python -m unittest discover -s tests` dentro de helper/).
Roda o PowerShell de verdade em pastas temporarias, com LOCALAPPDATA/USERPROFILE falsos.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANAGER = ROOT / "helper" / "storage_manager.ps1"
APP = "social-music-beat"


def powershell(*args, timeout=120):
    return subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", *args],
                          capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)


class ManagerFileTests(unittest.TestCase):
    def test_manager_is_ascii_and_versioned(self):
        text = MANAGER.read_bytes()
        self.assertTrue(all(b < 128 for b in text), "use so ASCII: o PowerShell 5.1 le .ps1 sem BOM como ANSI")
        self.assertIn(b'$StorageManagerVersion = "', text)
        # Get-FileHash some quando o PowerShell 5.1 e aberto a partir do 7 (PSModulePath herdado).
        self.assertNotIn(b"Get-FileHash", text.replace(b"em vez de Get-FileHash", b""))


@unittest.skipUnless(sys.platform == "win32", "gerenciador de armazenamento e do Windows")
class StorageManagerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="smb-storage-")
        # Caminho completo: no GitHub Actions o TEMP do Windows vem com nome curto (RUNNER~1)
        # e o gerenciador grava o nome longo, o que quebrava a comparação de texto.
        self.tmp = Path(self._tmp.name).resolve()
        self.local = self.tmp / "LocalAppData"
        self.profile = self.tmp / "Profile"
        self.local.mkdir()
        self.profile.mkdir()
        # Sem ACE-Step instalado: aponta para uma pasta que nao existe.
        self.ace_dir = self.tmp / "sem-ace-step"

    def tearDown(self):
        self._tmp.cleanup()

    @property
    def config(self) -> Path:
        return self.local / "SocialNexus" / "model-storage.bat"

    def write(self, path: Path, data: bytes = b"data") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def run_manager(self, *args, check=True, **extra_env):
        # Nunca deixa o gerenciador ver os caches reais do computador (HF_HOME etc. do Windows).
        env = {k: v for k, v in os.environ.items() if k not in ("ACESTEP_DIR", "SOCIAL_NEXUS_MODELS_DIR", "HF_HOME", "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "TRANSFORMERS_CACHE", "TORCH_HOME")}
        env.update(LOCALAPPDATA=str(self.local), USERPROFILE=str(self.profile), ACESTEP_DIR=str(self.ace_dir),
                   SOCIAL_NEXUS_STORAGE_ENV_SCOPE="Process")
        env.update(extra_env)
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(MANAGER),
             "-App", APP, "-NonInteractive", *args],
            env=env, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
        )
        if check:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_first_setup_writes_config_and_moves_caches_from_both_apps(self):
        hf = self.write(self.profile / ".cache" / "huggingface" / "hub" / "models--x" / "blobs" / "a", b"hf")
        self.write(self.local / "SocialSound" / "models" / "qwen3-4b-q4km" / "Qwen3-4B-Q4_K_M.gguf", b"qwen")
        self.write(self.local / "SocialMusicBeat" / "models" / "gemma3-4b-it-q4km" / "gemma.gguf", b"gemma")
        lib = self.tmp / "IA_MODELS"

        result = self.run_manager("-Root", str(lib), "-RemoveOriginals")

        self.assertEqual(self.config.read_bytes(), f'@echo off\r\nset "SOCIAL_NEXUS_MODELS_DIR={lib}"\r\n'.encode("ascii"))
        self.assertEqual((lib / "HuggingFace" / "hub" / "models--x" / "blobs" / "a").read_bytes(), b"hf")
        self.assertEqual((lib / "LLM" / "qwen3-4b-q4km" / "Qwen3-4B-Q4_K_M.gguf").read_bytes(), b"qwen")
        self.assertEqual((lib / "LLM" / "gemma3-4b-it-q4km" / "gemma.gguf").read_bytes(), b"gemma")
        self.assertFalse(hf.exists())
        self.assertFalse((self.local / "SocialMusicBeat" / "models").exists())
        # Sem ACE-Step: avisa e nao mexe em nada dele.
        self.assertIn("ACE-Step", result.stdout + result.stderr)

    def test_non_interactive_keeps_originals_unless_asked(self):
        src = self.write(self.profile / ".cache" / "torch" / "hub" / "htdemucs.th", b"demucs")
        self.run_manager("-Root", str(self.tmp / "lib"))
        self.assertTrue(src.exists())
        self.assertEqual((self.tmp / "lib" / "Torch" / "hub" / "htdemucs.th").read_bytes(), b"demucs")

    def test_same_model_in_both_apps_is_stored_once(self):
        for app in ("SocialSound", "SocialMusicBeat"):
            self.write(self.local / app / "models" / "qwen3-4b-q4km" / "Qwen3-4B-Q4_K_M.gguf", b"same-bytes")
        self.run_manager("-Root", str(self.tmp / "lib"), "-RemoveOriginals")
        files = list((self.tmp / "lib" / "LLM").rglob("*.gguf"))
        self.assertEqual([f.read_bytes() for f in files], [b"same-bytes"])
        self.assertFalse((self.local / "SocialSound" / "models").exists())

    def test_cache_moved_by_windows_variables_is_found(self):
        hf = self.write(self.tmp / "IA-Cache" / "huggingface" / "hub" / "models--x" / "blobs" / "a", b"hf")
        torch = self.write(self.tmp / "IA-Cache" / "torch" / "hub" / "htdemucs.th", b"t")
        lib = self.tmp / "lib"
        self.run_manager("-Root", str(lib), HF_HOME=str(self.tmp / "IA-Cache" / "huggingface"),
                         HF_HUB_CACHE=str(self.tmp / "IA-Cache" / "huggingface" / "hub"),
                         TORCH_HOME=str(self.tmp / "IA-Cache" / "torch"))
        self.assertEqual((lib / "HuggingFace" / "hub" / "models--x" / "blobs" / "a").read_bytes(), b"hf")
        self.assertEqual((lib / "Torch" / "hub" / "htdemucs.th").read_bytes(), b"t")
        self.assertTrue(hf.exists() and torch.exists())  # sem -RemoveOriginals, a origem fica

    def test_conflicting_file_is_never_overwritten_and_source_is_kept(self):
        lib = self.tmp / "lib"
        self.write(lib / "LLM" / "qwen3-4b-q4km" / "model.json", b"library-version")
        src = self.write(self.local / "SocialMusicBeat" / "models" / "qwen3-4b-q4km" / "model.json", b"other-version")
        result = self.run_manager("-Root", str(lib), "-RemoveOriginals")
        self.assertEqual((lib / "LLM" / "qwen3-4b-q4km" / "model.json").read_bytes(), b"library-version")
        self.assertEqual(src.read_bytes(), b"other-version")
        self.assertIn("conteudo diferente", result.stdout + result.stderr)

    def test_changing_library_moves_other_app_models_too(self):
        old = self.tmp / "old-lib"
        self.write(old / "HuggingFace" / "hub" / "x" / "blob", b"hf")
        self.write(old / "Social-Sound" / "MARK" / "tags.json", b"[]")
        self.write(old / "Narradores" / "Supertonic3" / "onnx" / "tts.json", b"{}")
        self.run_manager("-Root", str(old))
        new = self.tmp / "new-lib"

        self.run_manager("-Root", str(new), "-RemoveOriginals")

        self.assertEqual((new / "HuggingFace" / "hub" / "x" / "blob").read_bytes(), b"hf")
        self.assertTrue((new / "Social-Sound" / "MARK" / "tags.json").exists())
        self.assertTrue((new / "Narradores" / "Supertonic3" / "onnx" / "tts.json").exists())
        self.assertFalse((old / "HuggingFace").exists())
        self.assertIn(f"SOCIAL_NEXUS_MODELS_DIR={new}", self.config.read_text(encoding="ascii"))

    def test_change_is_refused_when_ace_step_models_cannot_be_redirected(self):
        old = self.tmp / "old-lib"
        self.write(old / "ACE-Step" / "acestep-v15" / "model.safetensors", b"ace")
        self.run_manager("-Root", str(old))
        result = self.run_manager("-Root", str(self.tmp / "new-lib"), check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("ACE-Step", result.stdout)
        self.assertIn(f"SOCIAL_NEXUS_MODELS_DIR={old}", self.config.read_text(encoding="ascii"))
        self.assertTrue((old / "ACE-Step" / "acestep-v15" / "model.safetensors").exists())

    def test_unsafe_roots_are_rejected_without_writing_config(self):
        for bad in ("C:\\", "relativo\\pasta", "D:\\IA (modelos)", "D:\\IA&modelos"):
            with self.subTest(bad=bad):
                result = self.run_manager("-Root", bad, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertFalse(self.config.exists())

    def test_not_enough_space_is_detected_before_copying(self):
        # Nao cria arquivo grande: chama Assert-FreeSpace com um plano ficticio de 1 PB.
        script = (
            f". '{MANAGER}'; "
            "$plan = @([pscustomobject]@{ BytesToCopy = [double]1PB }); "
            f"try {{ Assert-FreeSpace $plan '{self.tmp}'; exit 0 }} catch {{ Write-Host $_.Exception.Message; exit 1 }}"
        )
        result = powershell("-Command", script, timeout=60)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Espaco insuficiente", result.stdout)

    def test_junction_redirect_moves_ace_step_to_new_library(self):
        old_target = self.tmp / "old-lib" / "ACE-Step"
        self.write(old_target / "m" / "w.bin", b"weights")
        checkpoints = self.tmp / "ACE" / "checkpoints"
        checkpoints.parent.mkdir()
        subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(checkpoints), str(old_target)],
                       check=True, capture_output=True)
        new_target = self.tmp / "new-lib" / "ACE-Step"
        script = (
            f". '{MANAGER}'; $moved = New-Object System.Collections.ArrayList; "
            f"Install-AceStepJunction '{checkpoints}' '{new_target}' $moved; "
            f"if ((Get-JunctionTarget '{checkpoints}') -ne (Get-NormalPath '{new_target}')) {{ exit 3 }}"
        )
        try:
            result = powershell("-Command", script)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((checkpoints / "m" / "w.bin").read_bytes(), b"weights")
            self.assertTrue((new_target / "m" / "w.bin").exists())
            self.assertTrue((old_target / "m" / "w.bin").exists())  # a origem so e apagada com confirmacao
        finally:
            # Remove so o link antes da limpeza (rmdir nao segue a junction).
            subprocess.run(["cmd", "/d", "/c", "rmdir", str(checkpoints)], capture_output=True)


if __name__ == "__main__":
    unittest.main()
