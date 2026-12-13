"""Tests of faits.py (chantier B1-B2, 13 December 2026): python3 -I tools/run_tests.py

A fake project: DJI file names give the shooting time, a fact sheet names the works, the tone and a reserved rush.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from faits import PHRASE_HEADER, RUSH_HEADER, check_facts  # noqa: E402

RAW = "/Volumes/X/01_RAW/2026/07/07_01/"
SELECTION = ("source,in_s,out_s\n"
             f"{RAW}DJI_20260701100000_0001_D.MP4,10,20\n"
             f"{RAW}DJI_20260701110000_0002_D.MP4,0,30\n"
             f"{RAW}DJI_20260705090000_0003_D.MP4,5,15\n")
SHEET = (f"{RUSH_HEADER}\n| --- | --- | --- | --- | --- |\n"
         "| 2026-07-01 0001 | 10:00 | panneau-a | masquage |  |\n"
         "| 2026-07-01 0002 | 11:00 | panneau-a | aérographe |  |\n"
         "| 2026-07-05 0003 | 09:00 | panneau-b | révélation | privé |\n\n"
         f"{PHRASE_HEADER}\n| --- | --- | --- | --- |\n"
         "| 2026-07-01 0002 | 12 | « c'est horrible » | ironique |\n")


def shot(sid: str, src: str, **extra: object) -> dict:
    return {"id": sid, "src": f"assets/selects/{src}", "in": 0.0, "dur": 5.0, **extra}


class FactsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name)
        (self.project / "selection.csv").write_text(SELECTION, encoding="utf-8")
        self.sheet = self.project / "FAITS.md"
        self.sheet.write_text(SHEET, encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_check(self, plan: dict) -> list[tuple]:
        out: list[tuple] = []
        check_facts(plan, self.project, out)
        return out

    def texts(self, out: list[tuple], level: str) -> str:
        return " ".join(text for lvl, _, text in out if lvl == level)

    def test_reversed_order_warns_without_sheet_and_blocks_with_it(self) -> None:
        shots = [shot("apres", "0002-0-30.mp4"), shot("avant", "0001-10-20.mp4")]
        self.assertIn("chronologie", self.texts(self.run_check({"shots": shots}), "ATTENTION"))
        self.assertIn("chronologie", self.texts(self.run_check({"shots": shots, "faits": [str(self.sheet)]}), "ERREUR"))

    def test_flashback_is_allowed(self) -> None:
        shots = [shot("apres", "0002-0-30.mp4", ordre="flashback"), shot("avant", "0001-10-20.mp4")]
        self.assertNotIn("chronologie", self.texts(self.run_check({"shots": shots}), "ATTENTION"))

    def test_two_works_block_unless_declared(self) -> None:
        shots = [shot("a", "0001-10-20.mp4"), shot("b", "5003-5-15.mp4")]
        plan = {"shots": shots, "faits": [str(self.sheet)]}
        self.assertIn("plusieurs œuvres", self.texts(self.run_check(plan), "ERREUR"))
        plan["oeuvres"] = ["panneau-a", "panneau-b"]
        self.assertNotIn("plusieurs œuvres", self.texts(self.run_check(plan), "ERREUR"))

    def test_reserved_rush_blocks(self) -> None:
        plan = {"shots": [shot("b", "5003-5-15.mp4")], "faits": [str(self.sheet)]}
        self.assertIn("rush réservé", self.texts(self.run_check(plan), "ERREUR"))

    def test_ironic_sentence_inside_a_shot_is_flagged(self) -> None:
        plan = {"shots": [shot("x", "0002-0-30.mp4", **{"in": 10.0})], "faits": [str(self.sheet)]}
        self.assertIn("ironique", self.texts(self.run_check(plan), "ATTENTION"))

    def test_context_declared_silences_the_warning(self) -> None:
        plan = {"shots": [shot("a", "0001-10-20.mp4")], "contexte": {"phrase": "premier masquage", "plan": "a"}}
        self.assertNotIn("contexte", self.texts(self.run_check(plan), "ATTENTION"))


if __name__ == "__main__":
    unittest.main()
