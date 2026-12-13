"""Conferência da música criada: linhas que faltaram e corte da introdução longa (revisao.py)."""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "helper"))
import revisao  # noqa: E402

LETRA = """[Verse 1]
A chuva caía, fria e sem cor
Lembranças ruins, um amargo sabor
O chão se abria sob meus pés

[Chorus]
Mas eu vou levantar, vou seguir em frente (uh uh)
Eu vou renascer, vou recomeçar
"""


def ouvido(frases):
    """[(início, "texto")] -> palavras com tempo, 0,4 s cada, como o Whisper devolve."""
    out = []
    for start, text in frases:
        t = start
        for w in text.split():
            out.append((" " + w, t, t + 0.35))
            t += 0.4
    return out


class SungLinesTests(unittest.TestCase):
    def test_ignores_tags_blank_lines_and_backing_vocals(self):
        lines = revisao.sung_lines(LETRA)
        self.assertEqual(len(lines), 5)
        self.assertEqual(lines[3], "Mas eu vou levantar, vou seguir em frente")
        self.assertEqual(revisao.sung_lines("[Intro]\n(oh oh)\n\n[Outro]"), [])


class AlignTests(unittest.TestCase):
    def test_finds_missing_line_and_first_sung_time(self):
        # Como na "Renascer 2": "uuu" antes da letra e a 2ª linha do verso não foi cantada.
        heard = ouvido([
            (4.0, "uuu uuu"),
            (26.0, "A chuva caia fria e sem cor"),
            (31.0, "O chão se abria sob meus pés"),
            (40.0, "mas eu vou levantar vou seguir em frente"),
            (45.0, "eu vou renascer vou recomeçar"),
        ])
        aligned = revisao.align_lines(revisao.sung_lines(LETRA), heard)
        self.assertEqual([e["found"] for e in aligned], [True, False, True, True, True])
        self.assertEqual(revisao.first_sung_time(aligned), 26.0)
        summary = revisao.summarize(aligned, 26.0, 16.0, 194.0)
        self.assertEqual(summary["missing"], ["Lembranças ruins, um amargo sabor"])
        self.assertEqual(summary["lines"], 5)

    def test_tolerates_misheard_words(self):
        heard = ouvido([(10.0, "a chuva caiu fria e sem cor"), (14.0, "lembrança ruim um amargo sabor")])
        aligned = revisao.align_lines(revisao.sung_lines(LETRA)[:2], heard)
        self.assertTrue(all(e["found"] for e in aligned))

    def test_repeated_chorus_is_matched_in_order(self):
        lines = ["Eu vou renascer, vou recomeçar", "Outra linha diferente aqui", "Eu vou renascer, vou recomeçar"]
        heard = ouvido([(20.0, "eu vou renascer vou recomeçar"), (60.0, "eu vou renascer vou recomeçar")])
        aligned = revisao.align_lines(lines, heard)
        self.assertEqual([e["found"] for e in aligned], [True, False, True])
        self.assertEqual(aligned[2]["start"], 60.0)

    def test_misheard_line_does_not_drag_the_rest_of_the_song(self):
        # "Renascer 2" pelo servidor: "Com a força da vida" virou "colaposar na vida" no 1º refrão e a
        # busca linha a linha pulava para o 2º refrão, dando 16 linhas "faltando" em vez de 6.
        lines = ["Deixar pra trás essa dor pungente", "Com a força da vida em mim a brilhar",
                 "Eu vou renascer, vou recomeçar", "Que o futuro é novo, puro e decente",
                 "Deixar pra trás essa dor pungente", "Com a força da vida em mim a brilhar",
                 "Eu vou renascer, vou recomeçar", "Não me prendo ao que já se foi"]
        heard = ouvido([
            (52.0, "deixar pra trás essa purgem de colaposar na vida em minha brilhar"),
            (60.0, "eu vou renascer vou recomeçar"), (79.6, "o futuro é novo furo e descente"),
            (90.7, "deixar pra trás essa fulgem de cola forçada amiga em mim a brilhar"),
            (100.0, "eu vou renascer vou recomeçar"), (110.8, "não me prendo ao que já se foi"),
        ])
        aligned = revisao.align_lines(lines, heard)
        self.assertEqual([e["found"] for e in aligned][2:], [True, True, True, True, True, True])
        self.assertEqual(aligned[7]["start"], 110.8)

    def test_first_attempt_before_the_first_line_counts_as_singing(self):
        heard = ouvido([(18.0, "acheu vaca e eu fria e segura"), (26.0, "a chuva caia fria e sem cor")])
        aligned = revisao.align_lines(revisao.sung_lines(LETRA)[:1], heard)
        # A 1ª tentativa ("acheu vaca...", 18 s) conta como canto; o "uuu" não é escrito pelo Whisper.
        self.assertEqual(revisao.first_sung_time(aligned, heard), 18.0)

    def test_nothing_heard_means_every_line_missing(self):
        aligned = revisao.align_lines(["uma linha", "outra linha"], [])
        self.assertEqual(revisao.first_sung_time(aligned), None)
        self.assertEqual(len(revisao.summarize(aligned, None, None, 100)["missing"]), 2)


class IntroTests(unittest.TestCase):
    def test_limit_intro(self):
        self.assertEqual(revisao.limit_intro(10), 10.0)
        self.assertIsNone(revisao.limit_intro(0))
        self.assertEqual(revisao.limit_intro("x"), revisao.DEFAULT_MAX_INTRO)
        self.assertEqual(revisao.limit_intro(999), revisao.MAX_ALLOWED_INTRO)

    def test_cut_point(self):
        self.assertIsNone(revisao.intro_cut_point(10.5, 10))  # dentro da tolerância
        self.assertIsNone(revisao.intro_cut_point(None, 10))  # letra não encontrada: não mexe
        self.assertIsNone(revisao.intro_cut_point(30, None))  # desligado
        self.assertEqual(revisao.intro_cut_point(26.0, 10), 16.0)

    def test_cut_point_moves_to_a_quiet_spot_and_only_shortens_the_intro(self):
        energy = np.ones(600)
        energy[330] = 0.01  # 16,5 s: ponto baixo logo depois do corte exato
        energy[310] = 0.0  # 15,5 s: mais baixo, mas deixaria a introdução maior que 10 s
        self.assertAlmostEqual(revisao.intro_cut_point(26.0, 10, energy), 16.5)

    def test_cut_intro_removes_start_with_fade_in(self):
        sr = 1000
        audio = np.ones((sr * 30, 2), dtype=np.float32)
        out = revisao.cut_intro(audio, sr, 16.0)
        self.assertEqual(out.shape, (sr * 14, 2))
        self.assertEqual(out.dtype, np.float32)
        self.assertEqual(out[0, 0], 0.0)
        self.assertEqual(out[-1, 0], 1.0)


class ServerWiringTests(unittest.TestCase):
    def test_review_routes_and_ui(self):
        server = (ROOT / "helper" / "server.py").read_text(encoding="utf-8")
        self.assertIn('@app.post("/api/review")', server)
        self.assertIn("revisao.intro_cut_point(", server)
        app = (ROOT / "interface-fonte" / "src" / "App.jsx").read_text(encoding="utf-8")
        self.assertIn("generateWithPlanner(", app)
        self.assertIn("reviewSong(", app)


if __name__ == "__main__":
    unittest.main()
