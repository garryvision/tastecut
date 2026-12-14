"""Tests of ig_planif.py montages and ajouter --montage (step 10 B of a dashboard, 14 December 2026).

A temporary repository with edits/ folders in both formats and a temporary folder of Reel notes: every rule of
ig_planif_montages.py finds the right declination, a doubtful trial stays out of the file, `montages --json` writes
nothing, and `ajouter --montage` refuses an unknown folder before any upload.
"""

from __future__ import annotations

import argparse
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import ig_planif
import ig_planif_montages as ipm
from ig_publish import PublishError

LANDSCAPE, PORTRAIT = {"format": "landscape"}, {"format": "portrait"}
EXPORT = "/Volumes/D/03_FINISHED/Reels atelier 07_03 - IA/EXPORTS/04 savon/FINAL/07_03 savon - {} - IA.mp4"
NOTE = "---\nmontage: IA\n---\n\nVidéos : `03_FINISHED/Reels atelier 07_03 - IA/EXPORTS/04 savon/FINAL/`\nMontage : `edits/2026-07-03-savon` et `-vertical` (REVIEW.md)\n"


class MontagesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.edits = root / "edits"
        for name, plan in (("2026-07-03-savon", LANDSCAPE), ("2026-07-03-savon-vertical", PORTRAIT),
                           ("2026-07-06-panneau", LANDSCAPE), ("2026-07-06-panneau-vertical", PORTRAIT)):
            (self.edits / name).mkdir(parents=True)
            (self.edits / name / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        notes = root / "notes"
        notes.mkdir()
        (notes / "Reel savon.md").write_text(NOTE, encoding="utf-8")
        self.patches = [mock.patch.object(ipm, "ROOT", root), mock.patch.object(ipm, "REEL_NOTES", notes),
                        mock.patch.object(ipm, "LINKS_FILE", root / "review" / "ig-planif-montages.json")]
        for patch in self.patches:
            patch.start()

    def tearDown(self) -> None:
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def record(self, code: str, titre: str, source: str, **extra: str) -> dict:
        return {"code": code, "titre": titre, "suivi": "en_file", "source_video": source, **extra}

    def test_render_in_its_folder(self) -> None:
        rec = self.record("a", "Panneau 16:9", f"{self.edits}/2026-07-06-panneau/renders/panneau-v01-final.mp4")
        self.assertEqual(ipm.link(rec), ("edits/2026-07-06-panneau", "rendu du montage"))

    def test_vertical_render_left_in_the_landscape_folder_goes_to_the_vertical(self) -> None:
        rec = self.record("b", "Panneau 9:16", f"{self.edits}/2026-07-06-panneau/renders/panneau-9x16-api.mp4")
        self.assertEqual(ipm.link(rec)[0], "edits/2026-07-06-panneau-vertical")

    def test_export_cited_by_one_note_takes_the_montage_of_its_format(self) -> None:
        self.assertEqual(ipm.link(self.record("c", "Savon 9:16", EXPORT.format("9x16")))[0], "edits/2026-07-03-savon-vertical")
        self.assertEqual(ipm.link(self.record("d", "Savon 16:9", EXPORT.format("16x9")))[0], "edits/2026-07-03-savon")

    def test_doubtful_trials_stay_out(self) -> None:
        contradicting = self.record("e", "Savon 16:9", EXPORT.format("9x16"))
        elsewhere = self.record("f", "Résine 9:16", "/private/tmp/scratchpad/resine-9x16-api.mp4")
        uncited = self.record("g", "Lac 9:16", EXPORT.replace("04 savon", "07 lac").format("9x16"))
        data = ipm.build([contradicting, elsewhere, uncited])
        self.assertEqual(data["montages"], {})
        self.assertEqual([m["code"] for m in data["non_relies"]], ["e", "f", "g"])
        self.assertIn("0 note(s)", data["non_relies"][2]["raison"])

    def test_option_montage_wins(self) -> None:
        rec = self.record("h", "Savon 9:16", "/ailleurs/x.mp4", montage="edits/2026-07-03-savon-vertical")
        self.assertEqual(ipm.link(rec), ("edits/2026-07-03-savon-vertical", "option --montage"))

    def test_json_writes_nothing_and_plain_command_writes_the_map(self) -> None:
        records = [self.record("a", "Panneau 16:9", f"{self.edits}/2026-07-06-panneau/renders/p.mp4")]
        with redirect_stdout(io.StringIO()) as out:
            ipm.command(records, as_json=True)
        self.assertEqual(json.loads(out.getvalue())["relies"], 1)
        self.assertFalse(ipm.LINKS_FILE.exists())
        ipm.command(records, as_json=False)
        self.assertEqual(json.loads(ipm.LINKS_FILE.read_text(encoding="utf-8")), {"a": "edits/2026-07-06-panneau"})

    def test_montage_option_is_checked(self) -> None:
        self.assertEqual(ipm.montage_folder("edits/2026-07-03-savon"), "edits/2026-07-03-savon")
        self.assertEqual(ipm.montage_folder("2026-07-03-savon-vertical"), "edits/2026-07-03-savon-vertical")
        for wrong in ("2026-07-03-absent", "edits/2026-07-03-savon/renders", "../edits/2026-07-03-savon/.."):
            with self.assertRaises(PublishError):
                ipm.montage_folder(wrong)


class AddWithMontageTest(unittest.TestCase):
    """ajouter --montage: the trial record keeps its montage and the map gets it; a wrong folder stops before R2."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "edits" / "2026-07-03-savon").mkdir(parents=True)
        self.caption = root / "DESCRIPTION.txt"
        self.caption.write_text("Une description.", encoding="utf-8")
        self.video = root / "savon-v01-final.mp4"
        self.video.write_bytes(b"pas une vraie video")
        self.put = mock.MagicMock()
        fake = {"check_video": mock.DEFAULT, "check_token_lasts": mock.DEFAULT, "check_budget": mock.DEFAULT,
                "record_upload": mock.DEFAULT, "call": mock.DEFAULT, "url": mock.MagicMock(return_value="https://r2"),
                "read_credentials": mock.MagicMock(return_value={}), "file_digest": mock.MagicMock(return_value="ab" * 32),
                "md5": mock.MagicMock(return_value="0" * 32), "put_file": self.put,
                "parse_date": mock.MagicMock(return_value=ig_planif.datetime(2026, 12, 20, 18, tzinfo=ig_planif.PARIS))}
        self.patches = [mock.patch.multiple(ig_planif, STATE_DIR=root / "review" / "ig-planif", **fake),
                        mock.patch.object(ipm, "ROOT", root),
                        mock.patch.object(ipm, "LINKS_FILE", root / "review" / "ig-planif-montages.json")]
        for patch in self.patches:
            patch.start()

    def tearDown(self) -> None:
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def args(self, montage: str | None) -> argparse.Namespace:
        return ig_planif.parse_args(["ajouter", str(self.video), "--caption-file", str(self.caption),
                                     "--date", "2026-12-20 18:00", "--titre", "Savon 16:9"]
                                    + (["--montage", montage] if montage else []))

    def test_montage_is_kept_in_the_record_and_the_map(self) -> None:
        ig_planif.add(self.args("2026-07-03-savon"))
        record = ig_planif.records()[0]
        self.assertEqual(record["montage"], "edits/2026-07-03-savon")
        self.assertEqual(json.loads(ipm.LINKS_FILE.read_text(encoding="utf-8")), {record["code"]: "edits/2026-07-03-savon"})

    def test_unknown_montage_stops_before_any_upload(self) -> None:
        with self.assertRaises(PublishError):
            ig_planif.add(self.args("2026-07-03-absent"))
        self.put.assert_not_called()
        self.assertEqual(ig_planif.records(), [])

    def test_without_montage_nothing_is_linked(self) -> None:
        ig_planif.add(self.args(None))
        self.assertIsNone(ig_planif.records()[0]["montage"])
        self.assertFalse(ipm.LINKS_FILE.exists())


if __name__ == "__main__":
    unittest.main()
