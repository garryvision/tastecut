"""Tests of the chosen time zone and of several Instagram accounts (ig_planif.py, ig_reglages.py, the two Workers).

Without TASTECUT_TZ nor TASTECUT_COMPTE nothing changes: dates are read in Europe/Paris, the bucket is reels-planifies
and the records stay in review/ig-planif. With them, a date is read in the chosen zone, each account has its bucket and
its records, and the Workers read the Instagram account id from their environment instead of a constant in the code.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import ig_planif
import ig_reglages
import ig_workers_compte
from ig_publish import PublishError

TOOLS = Path(__file__).resolve().parent
NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
HO_CHI_MINH_EPOCH = 1800018000  # 2027-01-15 13:00 UTC = 20:00 in Asia/Ho_Chi_Minh (UTC+7)
PARIS_EPOCH = 1800039600  # 2027-01-15 19:00 UTC = 20:00 in Europe/Paris in winter (UTC+1)
NODE = shutil.which("node")


class TimeZoneTest(unittest.TestCase):
    def test_date_read_in_chosen_zone(self) -> None:
        with mock.patch.dict(os.environ, {"TASTECUT_TZ": "Asia/Ho_Chi_Minh"}):
            moment = ig_planif.parse_date("2027-01-15 20:00", now=NOW)
        self.assertEqual(int(moment.timestamp()), HO_CHI_MINH_EPOCH)

    def test_paris_without_variable(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TASTECUT_TZ", None)
            moment = ig_planif.parse_date("2027-01-15 20:00", now=NOW)
        self.assertEqual(int(moment.timestamp()), PARIS_EPOCH)
        self.assertEqual(ig_reglages.time_zone(), ig_planif.PARIS)

    def test_unknown_zone_refused_clearly(self) -> None:
        with mock.patch.dict(os.environ, {"TASTECUT_TZ": "Mars/Olympus"}):
            with self.assertRaisesRegex(ig_reglages.SettingsError, "TASTECUT_TZ"):
                ig_reglages.time_zone()

    def test_window_still_checked(self) -> None:
        with self.assertRaises(PublishError):
            ig_planif.parse_date("2027-03-15 20:00", now=NOW)  # beyond 45 days

    def test_job_label_in_local_time(self) -> None:
        with mock.patch.dict(os.environ, {"TASTECUT_TZ": "Asia/Ho_Chi_Minh"}):
            moment = ig_planif.parse_date("2027-01-15 20:00", now=NOW)
        self.assertEqual(f"{moment:%d/%m à %H:%M}", "15/01 à 20:00")


class AccountTest(unittest.TestCase):
    def setUp(self) -> None:
        self.env = mock.patch.dict(os.environ, {})
        self.env.start()
        os.environ.pop("TASTECUT_COMPTE", None)
        self.addCleanup(self.env.stop)

    def test_defaults_unchanged(self) -> None:
        self.assertEqual(ig_reglages.planif_bucket(), "reels-planifies")
        self.assertEqual(ig_planif.state_dir(), ig_planif.STATE_DIR)

    def test_each_account_has_its_bucket_and_records(self) -> None:
        os.environ["TASTECUT_COMPTE"] = "My.Brand_VN"
        self.assertEqual(ig_reglages.compte(), "my-brand-vn")
        self.assertEqual(ig_reglages.planif_bucket(), "reels-planifies-my-brand-vn")
        self.assertEqual(ig_planif.state_dir(), ig_planif.STATE_DIR / "my-brand-vn")

    def test_invalid_account_refused(self) -> None:
        os.environ["TASTECUT_COMPTE"] = "../.."
        with self.assertRaisesRegex(ig_reglages.SettingsError, "TASTECUT_COMPTE"):
            ig_reglages.compte()


class WorkerConfigTest(unittest.TestCase):
    def test_one_config_per_account_for_both_workers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in ("ig_planif_worker", "ig_stats_worker"):
                (root / folder).mkdir()
                shutil.copy(TOOLS / folder / "wrangler.toml", root / folder / "wrangler.toml")
            written = ig_workers_compte.write_configs("mybrand", "Asia/Ho_Chi_Minh", root)
            planif = (root / "ig_planif_worker" / "wrangler.mybrand.toml").read_text(encoding="utf-8")
            stats = (root / "ig_stats_worker" / "wrangler.mybrand.toml").read_text(encoding="utf-8")
        self.assertEqual(len(written), 2)
        self.assertIn('name = "ig-planif-mybrand"', planif)
        self.assertIn('bucket_name = "reels-planifies-mybrand"', planif)
        self.assertIn('BUCKET_NAME = "reels-planifies-mybrand"', planif)
        self.assertIn('TASTECUT_TZ = "Asia/Ho_Chi_Minh"', planif)
        self.assertIn('name = "ig-stats-releve-mybrand"', stats)
        self.assertIn('bucket_name = "ig-stats-releves-mybrand"', stats)
        self.assertIn('TASTECUT_TZ = "Asia/Ho_Chi_Minh"', stats)
        self.assertNotIn("IG_USER_ID", planif + stats)  # a secret of the Worker, never in a file

    def test_configs_are_ignored_by_git(self) -> None:
        for folder in ("ig_planif_worker", "ig_stats_worker"):
            path = f"tools/{folder}/wrangler.someone.toml"
            done = subprocess.run(["git", "check-ignore", "-q", path], cwd=TOOLS.parent, check=False)
            self.assertEqual(done.returncode, 0, path)


WORKER_PROBE = """
const [path, envJson] = process.argv.slice(2);
const worker = (await import(path)).default;
const calls = [];
const store = { list: async (o) => { calls.push("list"); return { objects: [] }; }, put: async (k, v) => { calls.push(`put ${k}`); },
  get: async () => null, head: async () => null, delete: async () => {} };
globalThis.fetch = async (url) => { calls.push(`fetch ${String(url).split("?")[0]}`);
  return new Response(JSON.stringify({ data: [] }), { status: 200 }); };
const env = { ...JSON.parse(envJson), REELS: store, RELEVES: store };
let error = null;
try {
  const pending = [];
  await worker.scheduled({}, env, { waitUntil: (p) => pending.push(p) });
  await Promise.all(pending);
} catch (e) { error = e.message; }
console.log(JSON.stringify({ error, calls }));
"""


@unittest.skipUnless(NODE, "node absent")
class WorkerEnvTest(unittest.TestCase):
    def run_worker(self, folder: str, env: dict) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            module = Path(tmp) / "worker.mjs"
            shutil.copy(TOOLS / folder / "worker.js", module)
            probe = Path(tmp) / "probe.mjs"
            probe.write_text(WORKER_PROBE, encoding="utf-8")
            done = subprocess.run([NODE, str(probe), str(module), json.dumps(env)], capture_output=True, text=True,
                                  check=True, timeout=30)
        return json.loads(done.stdout.strip().splitlines()[-1])

    def test_planif_refuses_to_start_without_account_id(self) -> None:
        result = self.run_worker("ig_planif_worker", {"IG_TOKEN": "x"})
        self.assertIn("IG_USER_ID", result["error"] or "")
        # no job touched, none closed as failed; but the creator is alerted: scheduled Reels would not go out
        self.assertEqual(result["calls"], ["fetch https://ntfy.sh"])

    def test_planif_reads_account_id_from_env(self) -> None:
        result = self.run_worker("ig_planif_worker", {"IG_TOKEN": "x", "IG_USER_ID": "17841400000000000"})
        self.assertIsNone(result["error"])
        self.assertEqual(result["calls"], ["list"])

    def test_stats_refuses_to_start_without_account_id(self) -> None:
        result = self.run_worker("ig_stats_worker", {"IG_TOKEN": "x"})
        self.assertIn("IG_USER_ID", result["error"] or "")
        self.assertEqual(result["calls"], [])

    def test_stats_uses_account_id_and_zone_from_env(self) -> None:
        result = self.run_worker("ig_stats_worker", {"IG_TOKEN": "x", "IG_USER_ID": "1784", "TASTECUT_TZ": "Asia/Ho_Chi_Minh"})
        self.assertIsNone(result["error"])
        self.assertIn("fetch https://graph.facebook.com/v27.0/1784/media", result["calls"])
        today = datetime.now(ig_reglages.ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%Y-%m-%d")
        self.assertEqual([c for c in result["calls"] if c.startswith("put ")], [f"put releves/{today}.json"])


class ScheduleInstallTest(unittest.TestCase):
    def test_dry_run_names_the_job_per_account_and_keeps_the_zone(self) -> None:
        env = {**os.environ, "TASTECUT_IG_USER_ID": "1784", "TASTECUT_COMPTE": "mybrand", "TASTECUT_TZ": "Asia/Ho_Chi_Minh",
               "IG_SCHEDULE_DRY_RUN": "1", "HOME": tempfile.gettempdir()}
        done = subprocess.run(["zsh", str(TOOLS / "ig_schedule_install.sh")], capture_output=True, text=True, env=env, check=True)
        self.assertIn("<string>com.tastecut.instagram-stats.mybrand</string>", done.stdout)
        self.assertIn("<key>TASTECUT_TZ</key><string>Asia/Ho_Chi_Minh</string>", done.stdout)
        self.assertIn("<key>TASTECUT_COMPTE</key><string>mybrand</string>", done.stdout)

    def test_dry_run_default_label_unchanged(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in {"TASTECUT_COMPTE", "TASTECUT_TZ"}}
        env.update({"TASTECUT_IG_USER_ID": "1784", "IG_SCHEDULE_DRY_RUN": "1", "HOME": tempfile.gettempdir()})
        done = subprocess.run(["zsh", str(TOOLS / "ig_schedule_install.sh")], capture_output=True, text=True, env=env, check=True)
        self.assertIn("<string>com.tastecut.instagram-stats</string>", done.stdout)
        self.assertIn("<key>TASTECUT_TZ</key><string>Europe/Paris</string>", done.stdout)


if __name__ == "__main__":
    unittest.main()
