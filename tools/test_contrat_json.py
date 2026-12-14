"""Tests of the read-only JSON views and decision commands read by a dashboard (chantier F, 14 December 2026)."""

from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import fiche_reference as fr
import phrases_accroche as pa

FICHE = "---\nid: a-1\ncompte: \"@a\"\nsource: veille S50\nstatut: a-juger   # commentaire\n---\n\n# Structure A\n\ntexte\n"


class FicheJsonTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        root = Path(self.dir.name)
        self.structures = root / "review" / "structures"
        self.structures.mkdir(parents=True)
        (self.structures / "a-1.md").write_text(FICHE, encoding="utf-8")
        (self.structures / "a-1-pont.md").write_text("# Pont", encoding="utf-8")
        self.patches = [mock.patch.object(fr, "ROOT", root), mock.patch.object(fr, "STRUCTURES", self.structures),
                        mock.patch.object(fr, "SHEETS", self.structures / "_planches")]
        for patch in self.patches:
            patch.start()

    def tearDown(self) -> None:
        for patch in self.patches:
            patch.stop()
        self.dir.cleanup()

    def test_json_lists_fiches_not_bridges(self) -> None:
        data = fr.as_json()
        self.assertEqual(data["version"], 1)
        self.assertEqual([f["id"] for f in data["fiches"]], ["a-1"])
        self.assertEqual(data["fiches"][0]["statut"], "a-juger")
        self.assertEqual(data["fiches"][0]["compte"], "@a")
        self.assertEqual(data["fiches"][0]["titre"], "Structure A")
        self.assertIsNone(data["fiches"][0]["planche"])

    def test_judge_rewrites_only_the_status(self) -> None:
        fr.judge("a-1", "retenue")
        text = (self.structures / "a-1.md").read_text(encoding="utf-8")
        self.assertIn("statut: retenue\n", text)
        self.assertIn("# Structure A", text)
        with self.assertRaises(SystemExit):
            fr.judge("a-1", "peut-etre")
        with self.assertRaises(SystemExit):
            fr.judge("a-1-pont", "retenue")


class PhrasesJsonTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        root = Path(self.dir.name)
        judged = root / "jugees.jsonl"
        rows = [{"id": "d/0001@1.0", "score": 4, "type": "aveu", "texte": "x"},
                {"id": "d/0002@2.0", "score": 5, "type": "enjeu", "texte": "y"}]
        judged.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.patches = [mock.patch.object(pa, "JUDGED", judged), mock.patch.object(pa, "STATE", root / "etat.json"),
                        mock.patch.object(pa, "write_md", lambda: None)]
        for patch in self.patches:
            patch.start()

    def tearDown(self) -> None:
        for patch in self.patches:
            patch.stop()
        self.dir.cleanup()

    def test_unsorted_first_then_score(self) -> None:
        pa.decide(argparse.Namespace(action="garder", cible=["d/0002@2.0"], note=""))
        phrases = pa.as_json()["phrases"]
        self.assertEqual([(p["id"], p["statut"]) for p in phrases], [("d/0001@1.0", "a-trier"), ("d/0002@2.0", "retenu")])

    def test_undo_puts_the_phrase_back_to_sort(self) -> None:
        pa.decide(argparse.Namespace(action="ecarter", cible=["d/0001@1.0"], note=""))
        pa.decide(argparse.Namespace(action="remettre", cible=["d/0001@1.0"], note=""))
        self.assertEqual({p["statut"] for p in pa.as_json()["phrases"]}, {"a-trier"})
        with self.assertRaises(SystemExit):
            pa.decide(argparse.Namespace(action="remettre", cible=["d/0001@1.0"], note=""))

    def test_unknown_phrase_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            pa.decide(argparse.Namespace(action="ecarter", cible=["inconnue"], note=""))


if __name__ == "__main__":
    unittest.main()
