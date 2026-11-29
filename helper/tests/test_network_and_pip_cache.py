"""Downloads parados por IPv6 quebrado e cache do pip fora do C: (igual ao Social Sound)."""
import importlib.util
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]


class NetworkFixTests(unittest.TestCase):
    def test_ipv4_addresses_are_tried_first(self):
        v6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2600::1", 443, 0, 0))
        v4 = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.2.3.4", 443))
        with mock.patch.object(socket, "getaddrinfo", lambda *a, **k: [v6, v4]):
            if hasattr(socket, "_social_sound_ipv4_first"):
                delattr(socket, "_social_sound_ipv4_first")
            spec = importlib.util.spec_from_file_location("netfix_test", ROOT / "helper" / "netfix" / "sitecustomize.py")
            spec.loader.exec_module(importlib.util.module_from_spec(spec))
            self.assertEqual([item[0] for item in socket.getaddrinfo("huggingface.co", 443)],
                             [socket.AF_INET, socket.AF_INET6])
        if hasattr(socket, "_social_sound_ipv4_first"):
            delattr(socket, "_social_sound_ipv4_first")

    def test_config_files_load_network_fix_for_every_python(self):
        config = (ROOT / "config.bat").read_text(encoding="ascii")
        self.assertIn('set "PYTHONPATH=%~dp0helper\\netfix"', config)
        self.assertLess(config.index("PYTHONPATH"), config.index("model-storage.bat"))
        self.assertIn('export PYTHONPATH="$SOCIAL_MUSIC_BEAT_ROOT/helper/netfix"',
                      (ROOT / "config.sh").read_text(encoding="utf-8"))

    def test_netfix_is_identical_to_social_sound_copy_when_available(self):
        other = ROOT.parent / "social-sound-ai-workspaces" / "server" / "netfix" / "sitecustomize.py"
        if not other.is_file():
            self.skipTest("cópia do Social Sound não está ao lado")
        self.assertEqual((ROOT / "helper" / "netfix" / "sitecustomize.py").read_bytes(), other.read_bytes())


@unittest.skipUnless(sys.platform == "win32", "config.bat so roda no Windows")
class PipCacheTests(unittest.TestCase):
    def pip_cache(self, preset=None):
        with tempfile.TemporaryDirectory(prefix="smb-pip-") as tmp:
            tmp = Path(tmp)
            install = tmp / "Social Music Beat"
            install.mkdir()
            (install / "config.bat").write_bytes((ROOT / "config.bat").read_bytes())
            local, lib = tmp / "Local", tmp / "IA_MODELS"
            (local / "SocialNexus").mkdir(parents=True)
            (local / "SocialNexus" / "model-storage.bat").write_bytes(
                f'@echo off\r\nset "SOCIAL_NEXUS_MODELS_DIR={lib}"\r\n'.encode())
            script = install / "eco.bat"
            script.write_bytes(b'@echo off\r\ncall "%~dp0config.bat"\r\necho PIP=%PIP_CACHE_DIR%\r\n')
            env = {k: v for k, v in os.environ.items() if k not in ("PIP_CACHE_DIR", "SOCIAL_NEXUS_MODELS_DIR")}
            env.update(LOCALAPPDATA=str(local))
            if preset:
                env["PIP_CACHE_DIR"] = preset
            out = subprocess.run(["cmd", "/d", "/c", str(script)], env=env, capture_output=True, text=True,
                                 check=True, stdin=subprocess.DEVNULL).stdout
            return lib, Path(next(line[4:] for line in out.splitlines() if line.startswith("PIP=")))

    def test_pip_cache_always_goes_to_model_library(self):
        lib, value = self.pip_cache()
        self.assertEqual(value, lib / "Cache" / "pip")
        lib, value = self.pip_cache(preset=r"E:\OutroCache\pip")
        self.assertEqual(value, lib / "Cache" / "pip")
        self.assertIn('export PIP_CACHE_DIR="${SOCIAL_NEXUS_MODELS_DIR}/Cache/pip"',
                      (ROOT / "config.sh").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
