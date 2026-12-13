"""Estrutura escolhida no Compositor IA: quantas partes, linhas por parte e corte do que passar."""
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from starlette.requests import Request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "helper"))
import ia_local  # noqa: E402


def tags(plan):
    return [tag for _, tag in ia_local.structure_sections(plan)]


class ChosenStructureTests(unittest.TestCase):
    def test_parse_clamps_values(self):
        plan = ia_local.parse_structure({"verses": 9, "verse_lines": 1, "choruses": -1, "chorus_lines": 6,
                                         "bridges": 1, "bridge_lines": 20})
        self.assertEqual(plan, {"verse": (4, 2), "chorus": (0, 6), "bridge": (1, 8)})
        self.assertIsNone(ia_local.parse_structure(None))
        with self.assertRaises(ValueError):
            ia_local.parse_structure({"verses": "x"})

    def test_sections_alternate_and_keep_a_chorus_after_the_bridge(self):
        self.assertEqual(tags(ia_local.parse_structure({"verses": 2, "choruses": 3, "bridges": 1})),
                         ["Verse 1", "Chorus", "Verse 2", "Chorus", "Bridge", "Chorus"])
        self.assertEqual(tags(ia_local.parse_structure({"verses": 1, "choruses": 0, "bridges": 0})), ["Verse"])
        self.assertEqual(tags(ia_local.parse_structure({"verses": 1, "choruses": 4, "bridges": 0})),
                         ["Verse", "Chorus", "Chorus", "Chorus", "Chorus"])
        self.assertEqual(tags(ia_local.parse_structure({"verses": 3, "choruses": 2, "bridges": 2})),
                         ["Verse 1", "Chorus", "Verse 2", "Verse 3", "Bridge", "Chorus", "Bridge"])

    def test_extra_lines_are_trimmed_per_part(self):
        plan = ia_local.parse_structure({"verses": 1, "verse_lines": 2, "choruses": 1, "chorus_lines": 3, "bridges": 0})
        text = "\n".join(["TÍTULO: X", "[Verse 1]", "a", "b", "c", "", "[Pre-Chorus]", "p1", "p2", "p3",
                          "[Refrão]", "r1", "r2", "r3", "r4", "[Outro]", "o1"])
        expected = "\n".join(["TÍTULO: X", "[Verse 1]", "a", "b", "", "[Pre-Chorus]", "p1", "p2", "p3",
                              "[Refrão]", "r1", "r2", "r3", "[Outro]", "o1"])
        self.assertEqual(ia_local.limit_section_lines(text, plan), expected)


class ChosenStructureRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_prompt_follows_structure_and_answer_is_trimmed(self):
        request = Request({"type": "http", "method": "POST",
                           "headers": [(b"host", b"localhost:8002"), (b"origin", b"http://localhost:8002")]})
        payload = {"provider": "openai", "provider_model": "m", "mode": "full", "theme": "amizade",
                   "structure": {"verses": 1, "verse_lines": 2, "choruses": 1, "chorus_lines": 2, "bridges": 0}}
        answer = "\n".join(["[Verse]", "a", "b", "c", "[Chorus]", "r1", "r2", "r3"])
        with patch.object(ia_local, "generate_with_provider", new=AsyncMock(return_value=answer)) as gen:
            result = await ia_local.generate_lyrics(payload, request)
        prompt = gen.await_args.args[3]
        self.assertIn("[Verse] (2 linhas), [Chorus] (2 linhas)", prompt)
        self.assertIn("4 linhas cantadas no total", prompt)
        self.assertEqual(result["lyrics"], "\n".join(["[Verse]", "a", "b", "[Chorus]", "r1", "r2"]))

    async def test_without_structure_the_duration_budget_is_used(self):
        request = Request({"type": "http", "method": "POST",
                           "headers": [(b"host", b"localhost:8002"), (b"origin", b"http://localhost:8002")]})
        payload = {"provider": "openai", "provider_model": "m", "mode": "full", "theme": "amizade", "duration": 120}
        with patch.object(ia_local, "generate_with_provider", new=AsyncMock(return_value="[Verse]\na")) as gen:
            await ia_local.generate_lyrics(payload, request)
        self.assertIn("NO MÁXIMO 16 linhas cantadas", gen.await_args.args[3])


if __name__ == "__main__":
    unittest.main()
