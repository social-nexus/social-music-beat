"""No máximo N segundos de silêncio no início e no fim da música criada e da banda para a minha voz."""
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "helper"))
import silencio  # noqa: E402

SR = 22050


def song(lead=12.0, body=3.0, tail=9.0, channels=2):
    tone = 0.3 * np.sin(2 * np.pi * 440 * np.arange(int(SR * body)) / SR)
    x = np.concatenate([np.zeros(int(SR * lead)), tone, np.zeros(int(SR * tail))]).astype(np.float32)
    return np.stack([x] * channels, 1)


def encoded(data, fmt="WAV", subtype="PCM_16"):
    buf = io.BytesIO()
    sf.write(buf, data, SR, format=fmt, subtype=subtype)
    return buf.getvalue()


def seconds(content):
    data, sr = sf.read(io.BytesIO(content))
    return len(data) / sr


class TrimTests(unittest.TestCase):
    def test_long_silence_is_cut_to_the_limit_in_every_format(self):
        for fmt, subtype in (("WAV", "PCM_16"), ("FLAC", "PCM_16"), ("MP3", "MPEG_LAYER_III")):
            out, cut = silencio.trim_bytes(encoded(song(), fmt, subtype), fmt.lower(), 5.0)
            self.assertAlmostEqual(seconds(out), 13.0, delta=0.15, msg=fmt)  # 5 + 3 + 5
            self.assertAlmostEqual(cut, 11.0, delta=0.15, msg=fmt)

    def test_short_silence_and_middle_pauses_are_kept(self):
        data = np.concatenate([song(2, 2, 0), np.zeros((SR * 8, 2), np.float32), song(0, 2, 3)])
        out, cut = silencio.trim_bytes(encoded(data), "wav", 5.0)
        self.assertEqual(cut, 0.0)  # 2 s no início, 3 s no fim, pausa de 8 s no meio: nada muda
        self.assertAlmostEqual(seconds(out), len(data) / SR, delta=0.01)

    def test_custom_limit_and_fade_without_clicks(self):
        out, _, _ = silencio.trim_array(song(10, 2, 10), SR, 1.5)
        self.assertAlmostEqual(len(out) / SR, 5.0, delta=0.06)
        self.assertLess(abs(out[0]).max(), 1e-6)  # a emenda começa em silêncio, sem estalo

    def test_fully_silent_or_unreadable_audio_is_saved_as_it_came(self):
        silent = encoded(np.zeros((SR * 20, 2), np.float32))
        self.assertEqual(silencio.trim_bytes(silent, "wav", 5.0), (silent, 0.0))
        self.assertEqual(silencio.trim_bytes(b"not audio", "wav", 5.0), (b"not audio", 0.0))

    def test_limit_from_interface(self):
        self.assertEqual(silencio.limit_seconds("5"), 5.0)
        self.assertIsNone(silencio.limit_seconds(0))  # 0 = não cortar
        self.assertEqual(silencio.limit_seconds(500), 60.0)
        self.assertEqual(silencio.limit_seconds("abc"), 5.0)
        self.assertEqual(silencio.limit_seconds(float("nan")), 5.0)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        import server
        self.server = server
        self._tmp = tempfile.TemporaryDirectory(prefix="smb-silencio-")
        self.data = Path(self._tmp.name).resolve()
        self._saved = (server.DATA, server.LIB_FILE, server._lib_lock)
        server.DATA, server.LIB_FILE, server._lib_lock = self.data, self.data / "biblioteca.json", threading.Lock()

    def tearDown(self):
        self.server.DATA, self.server.LIB_FILE, self.server._lib_lock = self._saved
        self._tmp.cleanup()

    def test_save_trims_only_when_the_limit_is_sent(self):
        raw = encoded(song())
        with_limit = Path(self.server._persist_audio_content(raw, "wav", "Com limite", 5.0)).name
        without = Path(self.server._persist_audio_content(raw, "wav", "Sem limite")).name
        self.assertAlmostEqual(seconds((self.data / with_limit).read_bytes()), 13.0, delta=0.1)
        self.assertEqual((self.data / without).read_bytes(), raw)

    def test_existing_music_is_fixed_once_with_original_kept_and_stems_untouched(self):
        raw = encoded(song())
        names = {k: f"{k} - 2026-11-30 10-00 (abcdef).wav" for k in ("song", "banda", "inst", "voz", "sep", "leg")}
        for name in names.values():
            (self.data / name).write_bytes(raw)
        (self.data / names["leg"]).with_suffix(".srt").write_text("1\n00:00:12,000 --> 00:00:13,000\nOi\n", encoding="utf-8")
        self.server.write_lib([
            {"id": "s", "kind": "song", "file": f"/musicas/{names['song']}"},
            {"id": "b", "kind": "banda", "parent": "s", "file": f"/musicas/{names['banda']}"},
            {"id": "i", "kind": "instrumental", "file": f"/musicas/{names['inst']}"},  # "Só instrumental"
            {"id": "v", "kind": "voz", "parent": "s", "file": f"/musicas/{names['voz']}"},
            {"id": "e", "kind": "instrumental", "parent": "s", "file": f"/musicas/{names['sep']}"},
            {"id": "l", "kind": "song", "file": f"/musicas/{names['leg']}"},
        ])
        self.assertEqual(self.server.fix_existing_silence(), 3)
        for key in ("song", "banda", "inst"):
            self.assertAlmostEqual(seconds((self.data / names[key]).read_bytes()), 13.0, delta=0.1, msg=key)
            self.assertEqual((self.data / "originais-antes-do-corte" / names[key]).read_bytes(), raw)
        for key in ("voz", "sep", "leg"):  # faixas separadas e música com legenda ficam como estão
            self.assertEqual((self.data / names[key]).read_bytes(), raw, key)
        flags = {i["id"]: i.get("silencioVerificado") for i in self.server.read_lib()}
        self.assertEqual(flags, {"s": True, "b": True, "i": True, "v": None, "e": None, "l": True})
        self.assertEqual(self.server.fix_existing_silence(), 0)  # segunda vez: nada a fazer

    def test_corrupt_library_is_left_alone(self):
        (self.data / "biblioteca.json").write_text("[{", encoding="utf-8")
        self.assertEqual(self.server.fix_existing_silence(), 0)

    def test_interface_sends_limit_only_for_created_song_and_band(self):
        app = (ROOT / "interface-fonte" / "src" / "App.jsx").read_text(encoding="utf-8")
        self.assertEqual(app.count("{ maxSilence: form.maxSilence }"), 2)
        self.assertIn('if (opts.maxSilence !== undefined) body.max_silence = Number(opts.maxSilence) || 0;', app)
        self.assertIn('tx("maxSilence")', app)


if __name__ == "__main__":
    unittest.main()
