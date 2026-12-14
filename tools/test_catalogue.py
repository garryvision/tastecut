"""Tests of catalogue.py (13 December 2026): python3 -I tools/run_tests.py

A two-moment shot log in a temporary folder; the real vocabulary.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import catalogue  # noqa: E402

DAY = "2026-12-20"
MOMENTS = [
    {"rush": "0003", "start": 10.0, "end": 16.0, "action": "Il retire le scotch, le bord net du dégradé apparaît",
     "speech": "", "subject": "mains", "interest": 4, "hook": 3, "formats": ["geste", "revelation"], "why": "révélation"},
    {"rush": "0004", "start": 0.0, "end": 8.0, "action": "Il sort du champ, la caméra filme la table vide",
     "speech": "", "subject": "lieu", "interest": 1, "hook": 0, "formats": ["broll"], "why": "temps mort"},
]


class CatalogueTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.saved = (catalogue.ROOT, catalogue.DB, catalogue.ETAGES)
        catalogue.ROOT, catalogue.DB, catalogue.ETAGES = root, root / "catalogue.sqlite", root / "etages.json"
        (root / "derush" / DAY).mkdir(parents=True)
        (root / "derush" / DAY / catalogue.SHOTLOGS[0]).write_text(json.dumps({"model": "test", "moments": MOMENTS}))
        catalogue.build([DAY])

    def tearDown(self) -> None:
        catalogue.ROOT, catalogue.DB, catalogue.ETAGES = self.saved
        self.tmp.cleanup()

    def labels(self, rush: str) -> set[str]:
        with sqlite3.connect(catalogue.DB) as db:
            return {c for (c,) in db.execute("SELECT e.concept FROM etiquettes e JOIN moments m ON m.id=e.moment "
                                             "WHERE m.rush=?", (rush,))}

    def test_words_fields_broader_concepts_and_openings_become_labels(self) -> None:
        labels = self.labels("0003")
        self.assertTrue({"retirer-scotch", "scotch", "degrade", "mains", "oeuvre-finie", "geste-en-cours"} <= labels)

    def test_a_dead_moment_gets_no_opening(self) -> None:
        self.assertIn("temps-mort", self.labels("0004"))
        self.assertNotIn("contemplation", self.labels("0004"))

    def test_search_finds_the_gesture_and_rebuilding_does_not_duplicate(self) -> None:
        catalogue.build([DAY])
        found = catalogue.search("le scotch part sur le dégradé", DAY, 10)
        self.assertEqual([m["rush"] for m in found], ["0003"])


if __name__ == "__main__":
    unittest.main()
