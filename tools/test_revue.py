"""Tests of revue.py (chantier C, 13 December 2026): python3 -I tools/run_tests.py

A fake montage in a temporary edits/ folder: a remark is filed in REVIEW.md with its verdict, the front matter
follows, and retours.py reads the remark back with its version (so the version leaves the waiting list).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import revue  # noqa: E402
from retours import remarks_of  # noqa: E402

REVIEW = "---\nreel: essai\nstatut: en cours\nversions: 1\nv01_postable:\nvalide_le:\n---\n\n# Essai\n"


class ReviewTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = (revue.ROOT, revue.current_session)
        revue.ROOT = Path(self.tmp.name)
        revue.current_session = lambda: None
        self.folder = revue.ROOT / "edits/2026-12-13-essai"
        self.folder.mkdir(parents=True)
        self.review = self.folder / "REVIEW.md"
        self.review.write_text(REVIEW, encoding="utf-8")

    def tearDown(self) -> None:
        revue.ROOT, revue.current_session = self.saved
        self.tmp.cleanup()

    def file(self, version: str, verdict: str, text: str, moment: float | None = None,
             cause: list[str] | None = None) -> str:
        revue.record(argparse.Namespace(montage="essai", version=version, verdict=verdict, texte=text, moment=moment,
                                        correction=None, cause=cause))
        return self.review.read_text(encoding="utf-8")

    def test_v01_validated(self) -> None:
        text = self.file("v01", "valide", "c'est bon, je valide")
        self.assertIn("statut: validé", text)
        self.assertIn("v01_postable: oui", text)
        self.assertRegex(text, r"valide_le: \d{4}-\d{2}-\d{2}")

    def test_correction_keeps_the_montage_open_and_counts_the_version(self) -> None:
        self.file("v01", "correction", "enlève le plan de fin", moment=27.0)
        text = self.file("v02", "correction", "le son coupe | trop tôt")
        self.assertIn("statut: en cours", text)
        self.assertIn("v01_postable: non", text)
        self.assertIn("versions: 2", text)
        self.assertEqual(text.count("## Retour du créateur"), 1, "une seule section par jour")
        self.assertIn("le son coupe / trop tôt", text)

    def test_causes_of_refusal_go_to_the_front_matter(self) -> None:
        self.file("v01", "correction", "le son coupe", cause=["technique", "moment-mort"])
        text = self.file("v02", "refaire", "l'angle ne marche pas", cause=["comprehension"])
        self.assertIn("refus: v01 technique,moment-mort; v02 comprehension", text)
        text = self.file("v02", "refaire", "en fait c'est le son", cause=["technique"])
        self.assertIn("refus: v01 technique,moment-mort; v02 technique", text, "une version notée deux fois garde la dernière cause")
        families = {r["version"]: (r["familles"], r["classement"]) for r in remarks_of(self.review)}
        self.assertEqual(families["v01"], (["technique", "moment-mort"], "verdict"), "la cause notée remplace les mots-clés")

    def test_waiting_json_is_the_waiting_list_without_judged_versions(self) -> None:
        other = revue.ROOT / "edits/2026-12-13-autre"
        other.mkdir(parents=True)
        listed = [{"nom": "essai", "dossier": str(self.folder), "version": "v01", "ts": 2.0},
                  {"nom": "autre", "dossier": str(other), "version": "v02", "ts": 1.0}]
        saved = revue.to_review
        revue.to_review = lambda: [dict(item) for item in listed]
        try:
            self.file("v01", "valide", "c'est bon")
            before = self.review.read_text(encoding="utf-8")
            payload = json.loads(revue.waiting_json())
            self.assertEqual(payload, revue.waiting())
            self.assertEqual([(i["nom"], i["version"]) for i in payload], [("autre", "v02")], "v01 a déjà un retour")
            self.assertEqual(self.review.read_text(encoding="utf-8"), before, "la sortie JSON n'écrit rien")
        finally:
            revue.to_review = saved

    def test_remark_is_read_back_with_its_version(self) -> None:
        self.file("v02", "refaire", "l'angle ne marche pas")
        remarks = remarks_of(self.review)
        self.assertEqual([(r["version"], r["citation"]) for r in remarks], [("v02", "l'angle ne marche pas")])


if __name__ == "__main__":
    unittest.main()
