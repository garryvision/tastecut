"""Tests of ab_paire.py (chantier E1, 13 December 2026): python3 -I tools/run_tests.py

A B that changes more than the opening is refused; readings are taken at 1, 3 and 7 days after publication.
"""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ab_paire  # noqa: E402
from ab_registry import COLUMNS  # noqa: E402

TAIL = [{"id": "b", "src": "assets/selects/0002-0-9.mp4", "in": 0, "dur": 4}, {"id": "c", "src": "assets/selects/0003-0-9.mp4", "in": 1, "dur": 3}]
PLAN_A = {"shots": [{"id": "a", "src": "assets/selects/0001-0-9.mp4", "in": 0, "dur": 3}] + TAIL}
PLAN_B = {"shots": [{"id": "z", "src": "assets/selects/0009-0-9.mp4", "in": 2, "dur": 3}] + TAIL}
LINK = "https://www.instagram.com/reel/TEST/"


class PairTest(unittest.TestCase):
    def test_only_the_opening_may_change(self) -> None:
        self.assertTrue(ab_paire.same_after_opening(PLAN_A, PLAN_B))
        changed = {"shots": PLAN_B["shots"][:2] + [{**TAIL[1], "dur": 5}]}
        self.assertFalse(ab_paire.same_after_opening(PLAN_A, changed))

    def test_readings_fill_views_and_skip_rate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            saved = (ab_paire.REGISTRY, ab_paire.STATS)
            ab_paire.REGISTRY, ab_paire.STATS = Path(tmp) / "registre.csv", Path(tmp) / "stats.csv"
            try:
                ab_paire.write_registry([{"id_test": "t", "variable": "ouverture", "variante": "A", "lien": LINK,
                                          "date": "2026-12-01", "heure": "18:00"}])
                with ab_paire.STATS.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=["releve", "lien", "vues", "saut_pct"])
                    writer.writeheader()
                    for when, views, skip in (("2026-12-01T20:00", 50, 60), ("2026-12-02T19:00", 300, 48),
                                              ("2026-12-04T19:00", 500, 47), ("2026-12-08T19:00", 650, 46)):
                        writer.writerow({"releve": when, "lien": LINK, "vues": views, "saut_pct": skip})
                ab_paire.collect()
                row = ab_paire.read_registry()[0]
                self.assertEqual((row["vues_24h"], row["vues_72h"], row["vues_7j"], row["saut_3s_pct"]), ("300", "500", "650", "46"))
                self.assertEqual(list(row), COLUMNS)
            finally:
                ab_paire.REGISTRY, ab_paire.STATS = saved

    def test_reading_at_waits_for_the_day(self) -> None:
        readings = [{"releve": "2026-12-01T20:00"}, {"releve": "2026-12-02T19:00"}]
        self.assertIsNone(ab_paire.reading_at(readings, datetime(2026, 12, 1, 18), 3))


if __name__ == "__main__":
    unittest.main()
