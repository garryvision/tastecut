"""Tests of usine_nuit.py (chantier D1, 13 December 2026): python3 -I tools/run_tests.py

Fake rush disk, fake steps (shell commands) and a temporary state: nothing heavy runs.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import usine_nuit  # noqa: E402

OLD_S = 30 * 86400


class NightFactoryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.saved = {n: getattr(usine_nuit, n) for n in ("RAW_ROOT", "STATE", "LOG", "DERUSH", "steps", "notify")}
        usine_nuit.RAW_ROOT = root / "01_RAW"
        usine_nuit.STATE = root / "etat.json"
        usine_nuit.LOG = root / "nuit.log"
        usine_nuit.DERUSH = root / "derush"
        self.out = root / "ordre.txt"
        self.sent: list[tuple] = []
        usine_nuit.notify = lambda title, body, href, failed=False: self.sent.append((title, failed))
        self.fail_at = None
        usine_nuit.steps = lambda day: [(name, ["sh", "-c", f"echo {day}-{name} >> {self.out}; exit {3 if name == self.fail_at else 0}"])
                                        for name in ("proxies", "transcription", "planches")]

    def tearDown(self) -> None:
        for name, value in self.saved.items():
            setattr(usine_nuit, name, value)
        self.tmp.cleanup()

    def day_folder(self, mmdd: str, age_s: float = 0) -> None:
        folder = usine_nuit.RAW_ROOT / "2026" / mmdd[:2] / mmdd
        folder.mkdir(parents=True)
        rush = folder / "DJI_20261220100000_0001_D.MP4"
        rush.write_bytes(b"x")
        stamp = time.time() - age_s
        os.utime(rush, (stamp, stamp))

    def test_only_days_filmed_after_installation_are_new(self) -> None:
        self.day_folder("12_20")
        self.day_folder("11_02", age_s=OLD_S)
        state = {"depuis": time.time() - 60, "jours": {}}
        self.assertEqual(usine_nuit.pending(state), ["2026-12-20"])

    def test_steps_run_in_order_and_are_not_redone(self) -> None:
        state = {"depuis": time.time(), "jours": {"2026-12-20": {"faites": {"proxies": {}}}}}
        self.assertTrue(usine_nuit.process_day(state, "2026-12-20", now_mode=True))
        self.assertEqual(self.out.read_text().split(), ["2026-12-20-transcription", "2026-12-20-planches"])
        self.assertEqual(set(state["jours"]["2026-12-20"]["faites"]), {"proxies", "transcription", "planches"})
        self.assertEqual(self.sent, [("Journée du 20/12 prête", False)])

    def test_a_failure_stops_the_night_and_is_recorded(self) -> None:
        self.fail_at = "transcription"
        usine_nuit.RAW_ROOT.mkdir(parents=True)  # disk present
        state = {"depuis": time.time(), "jours": {}}
        self.assertFalse(usine_nuit.process_day(state, "2026-12-20", now_mode=True))
        record = state["jours"]["2026-12-20"]
        self.assertEqual((set(record["faites"]), record["echec"]["etape"]), ({"proxies"}, "transcription"))
        self.assertTrue(self.sent[-1][1], "l'échec doit être notifié comme tel")

    def test_a_disk_unplugged_in_the_night_makes_the_proxies_wait_without_failing(self) -> None:
        state = {"depuis": time.time(), "jours": {}}  # disk=True at the start of the night, the folder is gone now
        self.assertTrue(usine_nuit.process_day(state, "2026-12-20", now_mode=True, disk=True))
        record = state["jours"]["2026-12-20"]
        self.assertNotIn("echec", record)
        self.assertEqual(set(record["faites"]), {"transcription", "planches"})

    def test_without_disk_a_day_with_proxies_does_the_rest(self) -> None:
        usine_nuit.steps = lambda day: [(name, ["sh", "-c", f"echo {day}-{name} >> {self.out}"])
                                        for name in ("proxies", "transcription", "planches", "faits")]
        (usine_nuit.DERUSH / "2026-07-05").mkdir(parents=True)
        (usine_nuit.DERUSH / "2026-07-05" / "proxies.json").write_text("[]")
        state = {"depuis": time.time(), "jours": {}}
        self.assertTrue(usine_nuit.process_day(state, "2026-07-05", now_mode=True, disk=False))
        self.assertEqual(self.out.read_text().split(), ["2026-07-05-transcription", "2026-07-05-planches"])
        self.assertEqual(set(state["jours"]["2026-07-05"]["faites"]), {"proxies", "transcription", "planches"})
        self.assertEqual(self.sent, [("Journée du 05/07 avancée", False)])
        self.assertTrue(usine_nuit.process_day(state, "2026-07-05", now_mode=True, disk=False))
        self.assertEqual(len(self.sent), 1, "une nuit sans rien à faire ne renotifie pas")

    def test_undated_folders(self) -> None:
        key = "2025-ASIE DERUSH ALAN"
        self.assertEqual(usine_nuit.raw_dir(key), usine_nuit.RAW_ROOT / "2025" / "ASIE DERUSH ALAN")
        steps = dict(self.saved["steps"](key))
        self.assertNotIn("faits", steps, "pas de fiche de faits sans noms DJI")
        self.assertIn("--tout", steps["proxies"])
        self.assertIn("faits", dict(self.saved["steps"]("2026-07-05")))
        (usine_nuit.DERUSH / key).mkdir(parents=True)
        (usine_nuit.DERUSH / key / "proxies.json").write_text("[]")
        self.assertFalse(usine_nuit.proxies_ready(key), "copies d'un lot partiel : refaites, morceaux gardés")
        state = {"depuis": time.time(), "jours": {key: {"faites": {}}, "2026-07-05": {"faites": {}}}}
        self.assertEqual(usine_nuit.pending(state), ["2026-07-05", key], "les journées datées passent d'abord")

    def test_night_window(self) -> None:
        self.assertEqual([usine_nuit.in_night(h) for h in (23, 1, 7, 8, 15, 21)], [True, True, True, False, False, False])


if __name__ == "__main__":
    unittest.main()
