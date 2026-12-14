"""Tests of reserve_vues.py: preset guess, exclusions, merging and the per-rush cap, on an in-memory catalogue."""

from __future__ import annotations

import sqlite3
import unittest

import reserve_vues as rv
from catalogue import create

RULES = {"plages": [{"jour": "2026-10-27", "rushs": ["0047", "0094"], "raison": "t"}],
         "mots_exclus": [{"motif": "t-?shirt", "raison": "t"}],
         "mots_signales": [{"motif": "turquoise", "raison": "Wave-3"}]}


def moment(rush: str, start: float, end: float, **kw) -> tuple:
    m = {"jour": "2026-09-17", "action": "il montre l'œuvre", "parole": "", "sujet": "oeuvre", "nettete": "nette",
         "vertical": 1, "interet": 5, "hook": 5, "formats": "revelation", "pourquoi": ""} | kw
    return (m["jour"], rush, start, end, m["action"], m["parole"], m["sujet"], m["nettete"], m["vertical"],
            m["interet"], m["hook"], m["formats"], m["pourquoi"], "test")


class ReserveTest(unittest.TestCase):
    def setUp(self) -> None:
        self.db = sqlite3.connect(":memory:")
        create(self.db)

    def add(self, *rows: tuple) -> None:
        self.db.executemany("INSERT INTO moments(jour,rush,debut,fin,action,parole,sujet,nettete,vertical,interet,hook,"
                            "formats,pourquoi,source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)

    def test_guess(self) -> None:
        base = {"action": "", "parole": "", "pourquoi": "", "sujet": "visage", "formats": "parole"}
        self.assertEqual(rv.guess_preset(base), "parole-forte")
        self.assertEqual(rv.guess_preset(base | {"pourquoi": "toile préparée"}), "parole-forte")  # not « réparer »
        self.assertEqual(rv.guess_preset(base | {"action": "la toile est ratée"}), "erreur-rattrapage")
        self.assertIsNone(rv.guess_preset(base | {"formats": "geste"}))  # a face is not a matter shot
        self.assertIsNone(rv.guess_preset(base | {"formats": "geste", "sujet": "mains", "parole": "oui"}))

    def test_exclusions_and_merge(self) -> None:
        self.add(moment("0010", 0, 5), moment("0010", 5.5, 9, action="la sculpture turquoise"),
                 moment("0011", 0, 4), moment("0011", 30, 40, action="il retourne le t-shirt", hook=1),
                 moment("0050", 0, 4, jour="2026-10-27"), moment("0012", 0, 4, nettete="floue"),
                 moment("0013", 0, 4, hook=3))
        self.db.execute("INSERT INTO utilisations VALUES('2026-09-17','0014',0,10,'m','p')")
        self.add(moment("0014", 2, 6))
        pepites = rv.merge(rv.strong_moments(self.db, RULES))
        self.assertEqual([(p["rush"], p["debut"], p["fin"]) for p in pepites], [("0010", 0, 9)])
        self.assertEqual(pepites[0]["signal"], ["Wave-3"])
        self.assertEqual(pepites[0]["id"], "2026-09-17_0010_0")

    def test_whole_day_and_clean_id(self) -> None:
        self.add(moment("V1-12", 0, 4, jour="2025-ASIE DERUSH ALAN"), moment("0001", 0, 4, jour="2025-TIKTOK GROWTH"))
        rules = RULES | {"jours": [{"jour": "2025-TIKTOK GROWTH", "raison": "compte à décider"}]}
        pepites = rv.merge(rv.strong_moments(self.db, rules))
        self.assertEqual([p["id"] for p in pepites], ["2025-ASIE-DERUSH-ALAN_V1-12_0"])

    def test_per_rush(self) -> None:
        self.add(*[moment("0020", t, t + 3, hook=5 - (t // 10) % 2) for t in range(0, 50, 10)])
        kept = rv.best_per_rush(rv.merge(rv.strong_moments(self.db, RULES)))
        self.assertEqual(len(kept), rv.PER_RUSH)
        self.assertTrue(all(p["hook"] == 5 for p in kept))


if __name__ == "__main__":
    unittest.main()
