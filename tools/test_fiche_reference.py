"""Tests of fiche_reference.py: the measured rows of a fiche, with and without a voice."""

from __future__ import annotations

import unittest

import fiche_reference as fr

BASE = {"plans": 23, "duree_s": 17.6, "plan_median_s": 0.7, "coupes_ouverture": [0.7, 1.1],
        "voix_pct": 0, "voix_debut_s": None, "musique_pct": 96, "musique": [[0.0, 17.4]]}


class FicheTest(unittest.TestCase):
    def test_silent_reference(self) -> None:
        rhythm, sound = fr.measured_rows(BASE)
        self.assertIn("23 plans en 17.6 s, plan médian 0.7 s", rhythm)
        self.assertIn("0.7 s, 1.1 s", rhythm)
        self.assertIn("aucune voix", sound)
        self.assertIn("0-17 s", sound)

    def test_spoken_reference(self) -> None:
        m = BASE | {"voix_pct": 68, "voix_debut_s": 2.5, "musique_pct": 0, "musique": [], "coupes_ouverture": []}
        rhythm, sound = fr.measured_rows(m)
        self.assertIn("coupes avant 3 s : aucune", rhythm)
        self.assertIn("voix sur 68 %", sound)
        self.assertIn("musique sur 0 % (aucune)", sound)


if __name__ == "__main__":
    unittest.main()
