"""A letra criada pelo Compositor IA precisa caber na duração, senão o ACE-Step pula ou atropela linhas."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "helper"))
import ia_local  # noqa: E402


class LyricLineBudgetTests(unittest.TestCase):
    def test_budget_matches_the_interface(self):
        # Os mesmos valores de interface-fonte/tests/letra.test.js.
        self.assertEqual(ia_local.lyric_line_budget(120), 16)
        self.assertEqual(ia_local.lyric_line_budget(180), 24)
        self.assertEqual(ia_local.lyric_line_budget(300), 42)
        self.assertEqual(ia_local.lyric_line_budget(30), 6)
        js = (ROOT / "interface-fonte" / "src" / "letra.js").read_text(encoding="utf-8")
        self.assertIn("Math.min(45, Math.max(15, d * 0.17))", js)
        self.assertIn("Math.floor(sung / 6)", js)

    def test_renacer_would_no_longer_be_asked_for_45_lines(self):
        # A música "Renacer" (180 s) foi pedida com ~45 linhas e saiu com linhas puladas.
        self.assertLess(ia_local.lyric_line_budget(180), 30)

    def test_prompt_limits_lines_and_structure(self):
        src = (ROOT / "helper" / "ia_local.py").read_text(encoding="utf-8")
        self.assertIn("target_lines = lyric_line_budget(duration)", src)
        self.assertIn("NO MÁXIMO {target_lines} linhas cantadas", src)
        self.assertIsNone(re.search(r"round\(duration / 4\)", src))


if __name__ == "__main__":
    unittest.main()
