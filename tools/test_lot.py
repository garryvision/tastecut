"""Tests of lot.py: a batch of rendered montages written as lot/1 and sent to a validation app, against a local fake server.

`ajouter` writes an entry valid against tools/schemas/lot-1.json with the md5 of the rendered file and the results of the
checks, errors included; the same render added twice stays one entry. `pousser` sends each file once, posts the batch
as partial (complet false) until every file is up, and after a cut resumes without sending again what already arrived.
No real network: the server listens on 127.0.0.1 inside the test.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import lot
import schema_check

SCHEMA = json.loads((Path(__file__).resolve().parent / "schemas" / "lot-1.json").read_text(encoding="utf-8"))
TOKEN = "jeton-machine-de-test"
LINT_OK = "ATTENTION règle 13 sous-titres à 300 px du bas\nplan.json : 0 erreur(s), 1 attention(s)\n"
LINT_ERROR = "ERREUR    règle 8 s2 : la coupe de sortie tombe dans le mot « bois »\nplan.json : 1 erreur(s), 0 attention(s)\n"


class FakeOS:
    """A local server that stores files and batches, and can fail on the n-th file it receives."""

    def __init__(self) -> None:
        self.files: dict[str, list[str]] = {}
        self.attempts: list[str] = []
        self.batches: list[dict] = []
        self.headers: list[dict] = []
        self.fail_on: int | None = None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                pass

            def body(self) -> bytes:
                return self.rfile.read(int(self.headers.get("Content-Length", 0)))

            def do_PUT(self) -> None:
                key = self.path.removeprefix("/api/lots/fichiers/")
                fake.headers.append(dict(self.headers))
                fake.attempts.append(key)
                data = self.body()
                if fake.fail_on is not None and len(fake.attempts) == fake.fail_on:
                    self.send_response(503)
                    self.end_headers()
                    return
                fake.files.setdefault(key, []).append(hashlib.md5(data).hexdigest())
                self.send_response(200)
                self.end_headers()

            def do_POST(self) -> None:
                fake.headers.append(dict(self.headers))
                fake.batches.append(json.loads(self.body()))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class LotCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.projects = [self.project(root, "2026-12-15-veste"), self.project(root, "2026-12-15-casquette")]
        self.caption = root / "legende.txt"
        self.caption.write_text("Une veste, une histoire.", encoding="utf-8")
        patches = [mock.patch.object(lot, "LOT_DIR", root / "review" / "lots"),
                   mock.patch.object(lot, "duration", return_value=12.5),
                   mock.patch.object(lot, "run_lint", return_value=(0, LINT_OK)),
                   mock.patch.object(lot, "checks_fresh", return_value=True),
                   mock.patch.object(lot, "make_preview", side_effect=lambda src, dst: dst.write_bytes(src.read_bytes() + b"-apercu")),
                   mock.patch.object(lot, "read_machine_token", return_value=TOKEN),
                   mock.patch.dict(os.environ, {"TASTECUT_TZ": "Europe/Paris"})]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    @staticmethod
    def project(root: Path, name: str) -> Path:
        folder = root / "edits" / name
        (folder / "renders").mkdir(parents=True)
        (folder / "plan.json").write_text("{}", encoding="utf-8")
        (folder / "renders" / f"{name}-v01-final.mp4").write_bytes(f"rendu {name}".encode())
        draft = folder / "renders" / f"{name}-v02-brouillon-final.mp4"
        draft.write_bytes(b"brouillon")
        os.utime(draft, (2_000_000_000, 2_000_000_000))  # newer than the final, must still be ignored
        return folder

    def add(self, project: Path, compte: str = "mybrand", *extra: str) -> int:
        return lot.main(["ajouter", str(project), "--compte", compte, "--legende-file", str(self.caption),
                         "--date", "2026-12-15", *extra])

    def batch(self) -> dict:
        return json.loads((lot.LOT_DIR / "2026-12-15.json").read_text(encoding="utf-8"))


class SchemaCheckTest(unittest.TestCase):
    def test_validator_catches_missing_extra_and_wrong_values(self) -> None:
        good = {"schema": "lot/1", "date": "2026-12-15", "complet": False, "attendus": 0, "reels": []}
        self.assertEqual(schema_check.errors(good, SCHEMA), [])
        self.assertTrue(schema_check.errors({**good, "inconnu": 1}, SCHEMA))
        self.assertTrue(schema_check.errors({k: v for k, v in good.items() if k != "date"}, SCHEMA))
        self.assertTrue(schema_check.errors({**good, "schema": "lot/2"}, SCHEMA))
        self.assertTrue(schema_check.errors({**good, "attendus": -1}, SCHEMA))


class AddTest(LotCase):
    def test_entry_valid_with_md5_of_the_final_render(self) -> None:
        self.assertEqual(self.add(self.projects[0], "mybrand", "--trend", "avant-après", "--piece", "VESTE-01"), 0)
        batch = self.batch()
        self.assertEqual(schema_check.errors(batch, SCHEMA), [])
        reel = batch["reels"][0]
        final = self.projects[0] / "renders" / "2026-12-15-veste-v01-final.mp4"
        self.assertEqual(reel["video_md5"], hashlib.md5(final.read_bytes()).hexdigest())
        self.assertEqual((reel["compte"], reel["trend"], reel["piece"], reel["duree_s"]), ("mybrand", "avant-après", "VESTE-01", 12.5))
        self.assertEqual(reel["controles"], {"erreurs": [], "avertissements": ["règle 13 sous-titres à 300 px du bas"]})
        self.assertEqual((batch["attendus"], batch["complet"]), (1, False))

    def test_checks_with_an_error_are_kept_never_silent(self) -> None:
        with mock.patch.object(lot, "run_lint", return_value=(1, LINT_ERROR)), self.assertLogs("lot", "WARNING"):
            self.assertEqual(self.add(self.projects[0]), 0)
        reel = self.batch()["reels"][0]
        self.assertEqual(len(reel["controles"]["erreurs"]), 1)
        self.assertIn("bois", reel["controles"]["erreurs"][0])

    def test_stale_checks_are_an_error(self) -> None:
        with mock.patch.object(lot, "checks_fresh", return_value=False), self.assertLogs("lot", "WARNING"):
            self.add(self.projects[0])
        self.assertTrue(any("avant_rendu" in e for e in self.batch()["reels"][0]["controles"]["erreurs"]))

    def test_same_render_twice_is_one_entry(self) -> None:
        self.add(self.projects[0])
        self.add(self.projects[0])
        self.assertEqual(len(self.batch()["reels"]), 1)
        self.add(self.projects[0], "autre-compte")  # the same render for another account is another Reel
        self.assertEqual(len(self.batch()["reels"]), 2)

    def test_day_of_the_batch_in_the_chosen_zone(self) -> None:
        evening_utc = datetime(2026, 12, 14, 20, tzinfo=timezone.utc)
        self.assertEqual(lot.today(evening_utc), "2026-12-14")
        with mock.patch.dict(os.environ, {"TASTECUT_TZ": "Asia/Ho_Chi_Minh"}):
            self.assertEqual(lot.today(evening_utc), "2026-12-15")


class PushTest(LotCase):
    def setUp(self) -> None:
        super().setUp()
        self.os = FakeOS()
        self.addCleanup(self.os.close)
        env = mock.patch.dict(os.environ, {"TASTECUT_OS_URL": self.os.url})
        env.start()
        self.addCleanup(env.stop)
        self.add(self.projects[0])
        self.add(self.projects[1])

    def push(self) -> int:
        return lot.main(["pousser", "--date", "2026-12-15"])

    def test_every_file_once_then_complete_batch(self) -> None:
        self.assertEqual(self.push(), 0)
        self.assertEqual(len(self.os.files), 4)  # final and preview of two Reels
        self.assertTrue(all(len(sent) == 1 for sent in self.os.files.values()))
        last = self.os.batches[-1]
        self.assertEqual(schema_check.errors(last, SCHEMA), [])
        self.assertEqual((last["complet"], last["attendus"], len(last["reels"])), (True, 2, 2))
        self.assertTrue(self.batch()["complet"])
        for reel in last["reels"]:
            self.assertEqual(self.os.files[reel["video_key"]], [reel["video_md5"]])
        self.assertTrue(all(h.get("Authorization") == f"Bearer {TOKEN}" for h in self.os.headers))
        self.assertFalse(any(TOKEN in key for key in self.os.attempts))

    def test_cut_upload_stays_partial_then_resumes_without_duplicate(self) -> None:
        self.os.fail_on = 3  # first file of the second Reel
        with self.assertLogs("lot", "ERROR"):
            self.assertEqual(self.push(), 1)
        self.assertFalse(self.batch()["complet"])
        partial = self.os.batches[-1]
        self.assertEqual((partial["complet"], partial["attendus"], len(partial["reels"])), (False, 2, 1))
        self.os.fail_on = None
        self.assertEqual(self.push(), 0)
        self.assertEqual(len(self.os.files), 4)
        self.assertTrue(all(len(sent) == 1 for sent in self.os.files.values()), self.os.files)
        first_reel = self.batch()["reels"][0]
        self.assertEqual(self.os.attempts.count(first_reel["video_key"]), 1)  # not sent again on resume
        self.assertEqual((self.os.batches[-1]["complet"], len(self.os.batches[-1]["reels"])), (True, 2))
        self.assertTrue(self.batch()["complet"])

    def test_adding_after_a_complete_push_reopens_the_batch(self) -> None:
        self.push()
        third = self.project(Path(self.tmp.name), "2026-12-15-sac")
        self.add(third)
        self.assertFalse(self.batch()["complet"])
        self.assertEqual(self.push(), 0)
        self.assertEqual(len(self.os.files), 6)
        self.assertTrue(all(len(sent) == 1 for sent in self.os.files.values()))

    def test_remote_plain_http_refused(self) -> None:
        with mock.patch.dict(os.environ, {"TASTECUT_OS_URL": "http://example.com"}), self.assertLogs("lot", "ERROR"):
            self.assertEqual(self.push(), 1)
        self.assertEqual(self.os.attempts, [])

    def test_date_checked_at_the_boundary(self) -> None:
        for command in (["pousser", "--date", "../../x"], ["etat", "--date", "2026-13-45"]):
            with self.assertRaises(SystemExit):
                lot.parse_args(command)
        with self.assertRaises(SystemExit):
            lot.parse_args(["ajouter", str(self.projects[0]), "--compte", "a", "--legende-file", "x", "--date", "../x"])

    def test_missing_url_refused(self) -> None:
        with mock.patch.dict(os.environ, {"TASTECUT_OS_URL": ""}), self.assertLogs("lot", "ERROR") as logs:
            self.assertEqual(self.push(), 1)
        self.assertIn("TASTECUT_OS_URL", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
