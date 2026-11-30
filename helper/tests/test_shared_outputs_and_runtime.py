"""Motor llama.cpp compartilhado (IA_MODELS/Runtimes) e músicas prontas em IA_MODELS/SHARED."""
import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "helper"))
import runtime_compartilhado as rc  # noqa: E402


class SharedRuntimeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="smb-shared-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_runtime_goes_to_library_only_when_configured(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("SOCIAL_NEXUS_MODELS_DIR", None)
            self.assertEqual(rc.runtime_dir(self.tmp / "local"), self.tmp / "local")
            os.environ["SOCIAL_NEXUS_MODELS_DIR"] = str(self.tmp / "IA_MODELS")
            self.assertEqual(rc.runtime_dir(self.tmp / "local"), self.tmp / "IA_MODELS" / "Runtimes" / "llama.cpp")

    def test_in_use_marker_from_social_sound_blocks_this_app(self):
        rc.mark_in_use(self.tmp, "social-sound", "win-cpu-x64", os.getpid())
        self.assertEqual(rc.used_by_other_app(self.tmp, "social-music-beat", "win-cpu-x64"), "social-sound")
        rc.clear_in_use(self.tmp, "social-sound")
        self.assertIsNone(rc.used_by_other_app(self.tmp, "social-music-beat", "win-cpu-x64"))

    def test_old_runtime_skips_hidden_staging_and_backups(self):
        local, shared = self.tmp / "local", self.tmp / "shared"
        (local / "win-cpu-x64").mkdir(parents=True)
        (local / "win-cpu-x64" / "llama-server.exe").write_bytes(b"exe")
        (local / ".win-cpu-x64.staging-abc").mkdir()
        (local / ".win-cpu-x64.backup-abc").mkdir()
        self.assertEqual(rc.bring_old_runtime(local, shared), ["win-cpu-x64"])
        self.assertTrue((shared / "win-cpu-x64" / "llama-server.exe").is_file())
        self.assertTrue((local / ".win-cpu-x64.staging-abc").exists())
        self.assertTrue((local / ".win-cpu-x64.backup-abc").exists())

    def test_shared_files_are_identical_to_social_sound_copies_when_available(self):
        other = ROOT.parent / "social-sound-ai-workspaces"
        pairs = [(ROOT / "helper" / "runtime_compartilhado.py", other / "server" / "runtime_compartilhado.py"),
                 (ROOT / "helper" / "storage_manager.ps1", other / "helper" / "storage_manager.ps1"),
                 (ROOT / "docs" / "ARMAZENAMENTO.md", other / "docs" / "ARMAZENAMENTO.md")]
        if not all(b.is_file() for _, b in pairs):
            self.skipTest("cópia do Social Sound não está ao lado")
        for mine, theirs in pairs:
            self.assertEqual(mine.read_bytes().replace(b"\r\n", b"\n"), theirs.read_bytes().replace(b"\r\n", b"\n"), mine.name)

    def test_ia_local_uses_shared_runtime_and_marks_use(self):
        source = (ROOT / "helper" / "ia_local.py").read_text(encoding="utf-8")
        self.assertIn('RUNTIME_DIR = runtime_compartilhado.runtime_dir(ROOT / "runtime")', source)
        self.assertIn("runtime_compartilhado.mark_in_use(RUNTIME_DIR, APP_ID, variant, proc.pid)", source)
        self.assertIn("runtime_compartilhado.clear_in_use(RUNTIME_DIR, APP_ID)", source)
        self.assertIn("runtime_compartilhado.used_by_other_app(RUNTIME_DIR, APP_ID, variant)", source)


class MusicFolderTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="smb-musicas-")
        self.tmp = Path(self._tmp.name)
        import server
        self.server = server

    def tearDown(self):
        self._tmp.cleanup()

    def test_music_folder_follows_the_library(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("SOCIAL_NEXUS_MODELS_DIR", None)
            self.assertEqual(self.server.music_dir(), self.server.LEGACY_DATA)
            os.environ["SOCIAL_NEXUS_MODELS_DIR"] = str(self.tmp / "IA_MODELS")
            self.assertEqual(self.server.music_dir(),
                             self.tmp / "IA_MODELS" / "SHARED" / "SOCIAL MUSIC BEAT" / "MUSICAS")

    def test_old_library_moves_once_with_index_last_and_hidden_files_kept(self):
        old, new = self.tmp / "instalacao" / "musicas", self.tmp / "IA_MODELS" / "MUSICAS"
        old.mkdir(parents=True)
        (old / "a.wav").write_bytes(b"a")
        (old / "b_voz.wav").write_bytes(b"b")
        (old / ".quarantine-x").write_bytes(b"q")
        (old / "biblioteca.json").write_text(json.dumps([{"file": "/musicas/a.wav"}]), encoding="utf-8")
        self.assertEqual(self.server.move_old_library(old, new), 3)
        self.assertEqual(json.loads((new / "biblioteca.json").read_text(encoding="utf-8"))[0]["file"], "/musicas/a.wav")
        self.assertTrue((new / "a.wav").is_file() and (new / "b_voz.wav").is_file())
        self.assertTrue((old / ".quarantine-x").exists() and not (old / "a.wav").exists())
        self.assertEqual(self.server.move_old_library(old, new), 0)  # a pasta nova já tem biblioteca

    def test_existing_library_in_shared_is_never_overwritten(self):
        old, new = self.tmp / "instalacao" / "musicas", self.tmp / "IA_MODELS" / "MUSICAS"
        old.mkdir(parents=True); new.mkdir(parents=True)
        (old / "biblioteca.json").write_text("[]", encoding="utf-8")
        (new / "biblioteca.json").write_text('[{"file": "/musicas/novo.wav"}]', encoding="utf-8")
        self.assertEqual(self.server.move_old_library(old, new), 0)
        self.assertIn("novo.wav", (new / "biblioteca.json").read_text(encoding="utf-8"))

    def test_caption_is_saved_next_to_the_track(self):
        from fastapi import HTTPException
        track = self.tmp / "musica.wav"
        track.write_bytes(b"RIFF")
        with mock.patch.object(self.server, "DATA", self.tmp):
            result = self.server.save_caption_next_to_track({"file": "/musicas/musica.wav", "srt": "1\n00:00:00,000 --> 00:00:01,000\nOi\n", "lrc": "[00:00.00]Oi"})
            self.assertEqual(result["arquivos"], {"srt": "musica.srt", "lrc": "musica.lrc"})
            self.assertIn("Oi", (self.tmp / "musica.srt").read_text(encoding="utf-8"))
            for bad in ("/musicas/../x.wav", "/outro/musica.wav", "/musicas/.oculto.wav", "/musicas/nao-existe.wav"):
                with self.assertRaises(HTTPException):
                    self.server.save_caption_next_to_track({"file": bad, "srt": "x"})

    def test_interface_opens_folder_instead_of_downloading(self):
        app = (ROOT / "interface-fonte" / "src" / "App.jsx").read_text(encoding="utf-8")
        self.assertIn('const openMusicFolder = () => http("/api/pastas/abrir", { method: "POST" });', app)
        self.assertIn('jsonPost("/api/legenda/salvar", { file: track.file, srt: s.srt, lrc: s.lrc })', app)
        self.assertNotIn("download={`${t.title}.", app)



class TitleNamesTests(unittest.TestCase):
    """Músicas salvas com o título no nome (e as antigas renomeadas uma vez)."""

    def setUp(self):
        import threading
        import server
        self.server = server
        self._tmp = tempfile.TemporaryDirectory(prefix="smb-nomes-")
        self.data = Path(self._tmp.name).resolve()
        self._saved = (server.DATA, server.LIB_FILE, server._lib_lock)
        server.DATA, server.LIB_FILE, server._lib_lock = self.data, self.data / "biblioteca.json", threading.Lock()

    def tearDown(self):
        self.server.DATA, self.server.LIB_FILE, self.server._lib_lock = self._saved
        self._tmp.cleanup()

    def test_title_names_are_safe_readable_and_recognized(self):
        s = self.server
        base = s.title_base('Férias: parte 1/2? <final>', 0, "abcdef1234")
        self.assertTrue(base.startswith("Férias parte 1 2 final - ") and base.endswith(" (abcdef)"))
        self.assertTrue(s.title_base("CON", 0, "abcdef").startswith("Musica CON - "))
        self.assertTrue(s.title_base("", 0, "abcdef").startswith("Musica - "))
        self.assertLessEqual(len(s.title_base("x" * 500, 0, "abcdef")), 80 + 30)
        voz = s.stem_file_name(base, "voz")
        self.assertTrue(voz.endswith(" (abcdef) - voz.wav") and s._AUDIO_FINAL_RE.fullmatch(voz))
        self.assertEqual(s.stem_base(voz, "voz"), s.stem_base(s.stem_file_name(base, "instrumental"), "instrumental"))
        self.assertEqual(s.stem_file_name("1795887910_f818b7", "voz"), "1795887910_f818b7_voz.wav")
        for ok in ("1795887910_f818b7_voz.wav", "1795887580_cb8e20.wav", base + ".mp3"):
            self.assertTrue(s._AUDIO_FINAL_RE.fullmatch(ok), ok)
        for bad in ("biblioteca.json", "minha musica.wav", "x (abcdef).exe", ".x (abcdef).wav.tmp"):
            self.assertFalse(s._AUDIO_FINAL_RE.fullmatch(bad), bad)

    def test_saved_audio_uses_the_song_title(self):
        name = Path(self.server._persist_audio_content(b"RIFF", "wav", "Noite de Desejo")).name
        self.assertTrue(name.startswith("Noite de Desejo - ") and name.endswith(".wav"))
        self.assertTrue((self.data / name).is_file())

    def test_separated_track_can_be_deleted(self):
        name = self.server.stem_file_name(self.server.title_base("Canção", 0, "abcdef"), "voz")
        (self.data / name).write_bytes(b"voz")
        self.server.write_lib([{"id": "v1", "kind": "voz", "title": "Canção (voz)", "file": f"/musicas/{name}"}])
        self.server.delete_track("v1")
        self.assertFalse((self.data / name).exists())
        self.assertEqual(self.server.read_lib(), [])
        from fastapi import HTTPException
        self.server.write_lib([{"id": "x", "title": "x", "file": "/musicas/sub/" + name}])
        with self.assertRaises(HTTPException):
            self.server.delete_track("x")  # subpasta continua proibida

    def test_old_names_are_renamed_once_with_pairs_and_captions(self):
        s = self.server
        for f in ("1795887580_cb8e20.wav", "1795887910_f818b7_voz.wav", "1795887910_f818b7_instrumental.wav",
                  "1795887580_cb8e20.srt", "outra.wav"):
            (self.data / f).write_bytes(b"x")
        s.write_lib([
            {"id": "p", "kind": "song", "title": "Aventura na Cidade", "file": "/musicas/1795887580_cb8e20.wav"},
            {"id": "v", "kind": "voz", "parent": "p", "title": "Aventura na Cidade (voz)", "file": "/musicas/1795887910_f818b7_voz.wav"},
            {"id": "i", "kind": "instrumental", "parent": "p", "title": "Aventura na Cidade (instrumental)", "file": "/musicas/1795887910_f818b7_instrumental.wav"},
            {"id": "d", "kind": "song", "title": "Repetida", "file": "/musicas/1795887580_cb8e20.wav"},
            {"id": "o", "kind": "song", "title": "Importada", "file": "/musicas/outra.wav"},
        ])
        self.assertEqual(s.rename_legacy_tracks(), 3)
        items = {i["id"]: Path(i["file"]).name for i in s.read_lib()}
        self.assertTrue(items["p"].startswith("Aventura na Cidade - ") and items["p"].endswith(" (cb8e20).wav"))
        self.assertEqual(items["d"], items["p"])  # duas entradas para o mesmo arquivo continuam juntas
        self.assertTrue(items["v"].startswith("Aventura na Cidade - ") and items["v"].endswith(" (f818b7) - voz.wav"))
        self.assertEqual(s.stem_base(items["v"], "voz"), s.stem_base(items["i"], "instrumental"))
        self.assertEqual(items["o"], "outra.wav")  # nome fora do padrão antigo: não mexe
        for name in items.values():
            self.assertTrue((self.data / name).is_file(), name)
        self.assertTrue((self.data / items["p"]).with_suffix(".srt").is_file())
        self.assertEqual(s.rename_legacy_tracks(), 0)  # segunda vez: nada a fazer

    def test_corrupt_library_is_never_renamed(self):
        (self.data / "1795887580_cb8e20.wav").write_bytes(b"x")
        (self.data / "biblioteca.json").write_text("[{}", encoding="utf-8")
        self.assertEqual(self.server.rename_legacy_tracks(), 0)
        self.assertTrue((self.data / "1795887580_cb8e20.wav").exists())

if __name__ == "__main__":
    unittest.main()
