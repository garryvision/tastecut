"""Tests of couverture.py: a pépite is close to what is already made only on at least two shared words."""

from __future__ import annotations

import unittest

from couverture import Coverage


class CoverageTest(unittest.TestCase):
    def test_closest(self) -> None:
        docs = [{"nom": "a", "type": "montage", "statut": "validé", "texte": "plaque de mycélium qui sèche au soleil"},
                {"nom": "b", "type": "reel", "statut": "publié", "texte": "Intéressé ? DM"},
                {"nom": "c", "type": "montage", "statut": "validé", "texte": "scotch retiré sur le dégradé bleu"}]
        index = Coverage(docs)
        self.assertEqual([d["nom"] for _, d in index.closest("il retourne la plaque de mycélium sèche")], ["a"])
        self.assertEqual(index.closest("c'est intéressant, cette révolution"), [], "un seul mot commun ne suffit pas")


if __name__ == "__main__":
    unittest.main()
