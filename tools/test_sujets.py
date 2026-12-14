"""Tests of revue.py sujet and sujets (step 10 B of a dashboard, 14 December 2026).

A temporary Git repository with three montages: `sujet` sets the field through set_field, `sujets --json` writes
nothing, and `--appliquer` writes the proposed subject only in REVIEW.md that are tracked and unchanged; a modified
one, an untracked one, one without front matter and a cover project are left alone.
"""

from __future__ import annotations

import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import revue
import sujets

REVIEW = "---\nreel: {}\nstatut: validé\nversions: 1\n---\n\n# {}\n"
LANDSCAPE, PORTRAIT = '{"format": "landscape"}', '{"format": "portrait"}'


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True, capture_output=True)


class SubjectsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for name, plan, header in (("2026-07-03-savon", LANDSCAPE, True), ("2026-07-03-savon-vertical", PORTRAIT, True),
                                   ("2026-07-03-lac", LANDSCAPE, True), ("2026-07-03-vlog-vertical", PORTRAIT, False),
                                   ("2026-07-03-savon-couvertures", LANDSCAPE, True), ("_essai-gabarit", LANDSCAPE, True)):
            folder = self.root / "edits" / name
            folder.mkdir(parents=True)
            (folder / "plan.json").write_text(plan, encoding="utf-8")
            (folder / "REVIEW.md").write_text(REVIEW.format(name, name) if header else f"# {name}\n", encoding="utf-8")
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "départ")
        lac = self.root / "edits/2026-07-03-lac/REVIEW.md"
        lac.write_text(lac.read_text(encoding="utf-8") + "\nretour en cours\n", encoding="utf-8")
        new = self.root / "edits/2026-07-03-lac-vertical"
        new.mkdir()
        (new / "plan.json").write_text(PORTRAIT, encoding="utf-8")
        (new / "REVIEW.md").write_text(REVIEW.format("lac", "lac"), encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def review(self, name: str) -> str:
        return (self.root / "edits" / name / "REVIEW.md").read_text(encoding="utf-8")

    def test_sujet_sets_the_field_in_the_front_matter(self) -> None:
        self.assertTrue(revue.set_subject(sujets.montage_dir(self.root, "edits/2026-07-03-savon"), "savon"))
        self.assertIn("versions: 1\nsujet: savon\n---", self.review("2026-07-03-savon"))
        self.assertFalse(revue.set_subject(sujets.montage_dir(self.root, "2026-07-03-savon"), "savon"), "déjà posé")

    def test_sujet_refuses_a_bad_subject_a_partial_name_and_a_missing_header(self) -> None:
        folder = sujets.montage_dir(self.root, "2026-07-03-savon")
        for bad in ("Savon superstitieux", "../x", ""):
            with self.assertRaises(SystemExit):
                revue.set_subject(folder, bad)
        with self.assertRaises(SystemExit):
            sujets.montage_dir(self.root, "savon")
        with self.assertRaises(SystemExit):
            revue.set_subject(sujets.montage_dir(self.root, "2026-07-03-vlog-vertical"), "2026-07-03-vlog")

    def test_json_lists_declinations_and_writes_nothing(self) -> None:
        before = {p: p.read_text(encoding="utf-8") for p in self.root.glob("edits/*/REVIEW.md")}
        with redirect_stdout(io.StringIO()) as out:
            sujets.show(sujets.report(self.root, apply=False, write=revue.set_subject), as_json=True)
        data = json.loads(out.getvalue())
        rows = {r["dossier"]: (r["declinaison"], r["propose"]) for r in data["montages"]}
        self.assertEqual(rows["edits/2026-07-03-savon"], ("16x9", "2026-07-03-savon"))
        self.assertEqual(rows["edits/2026-07-03-savon-vertical"], ("vertical", "2026-07-03-savon"))
        self.assertNotIn("edits/2026-07-03-savon-couvertures", rows)
        self.assertNotIn("edits/_essai-gabarit", rows)
        self.assertEqual(data["a_poser"], ["edits/2026-07-03-savon", "edits/2026-07-03-savon-vertical"])
        self.assertEqual({p: p.read_text(encoding="utf-8") for p in self.root.glob("edits/*/REVIEW.md")}, before)

    def test_apply_writes_only_clean_reviews(self) -> None:
        lac_before = self.review("2026-07-03-lac")
        data = sujets.report(self.root, apply=True, write=revue.set_subject)
        self.assertEqual(data["poses"], ["edits/2026-07-03-savon", "edits/2026-07-03-savon-vertical"])
        self.assertIn("sujet: 2026-07-03-savon", self.review("2026-07-03-savon-vertical"))
        left = {r["dossier"]: r["raison"] for r in data["laisses"]}
        self.assertEqual(set(left), {"edits/2026-07-03-lac", "edits/2026-07-03-lac-vertical", "edits/2026-07-03-vlog-vertical"})
        self.assertEqual(left["edits/2026-07-03-vlog-vertical"], "sans en-tête")
        self.assertEqual(self.review("2026-07-03-lac"), lac_before)
        self.assertNotIn("sujet:", self.review("2026-07-03-lac-vertical"))


if __name__ == "__main__":
    unittest.main()
