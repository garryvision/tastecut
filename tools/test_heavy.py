"""Tests of the heavy-step queue (heavy.py, heavy_queue.py, heavy_journal.py, file_attente.py), chantier A2, 13 December 2026.

    python3 -I tools/run_tests.py

Every test runs the real command line in a temporary folder (ATELIER_HEAVY_DIR for locks and tickets,
ATELIER_HEAVY_JOURNAL for the measures, ATELIER_NO_NOTIFY=1): the real lanes and renders are never touched.
These are the checks made by hand on 13 December, kept: order of arrival, one step at a time per lane, lanes side by
side, a waiting twin joined instead of run twice, the memory guard, a dead ticket removed, the exit code recorded.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
HEAVY = TOOLS / "heavy.py"
STAGGER_S = 0.4          # between two launches: enough for the first ticket to be written
STEP_S = 1.5             # length of a fake step


class QueueTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.journal = root / "journal.jsonl"
        self.out = root / "ordre.txt"
        self.env = {**os.environ, "ATELIER_HEAVY_DIR": str(root), "ATELIER_HEAVY_JOURNAL": str(self.journal),
                    "ATELIER_NO_NOTIFY": "1"}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def launch(self, label: str, shell: str, lane: str = "leger", env: dict | None = None,
               priority: str | None = None) -> subprocess.Popen:
        extra = ["--priorite", priority] if priority else []
        cmd = [sys.executable, "-I", str(HEAVY), "--voie", lane, *extra, "--label", label, "--", "sh", "-c", shell]
        return subprocess.Popen(cmd, env=env or self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def mark(self, name: str) -> str:
        """Shell writing « name start » then « name end » around a fake step."""
        return f"echo '{name} debut' >> {self.out}; sleep {STEP_S}; echo '{name} fin' >> {self.out}"

    def lines(self) -> list[str]:
        return self.out.read_text().split("\n")[:-1] if self.out.exists() else []

    def journal_entries(self) -> list[dict]:
        return [json.loads(line) for line in self.journal.read_text().splitlines()] if self.journal.exists() else []

    def test_one_at_a_time_in_order_of_arrival(self) -> None:
        procs = []
        for name in ("a", "b", "c"):
            procs.append(self.launch(f"rendu {name}", self.mark(name)))
            time.sleep(STAGGER_S)
        for proc in procs:
            proc.wait(timeout=30)
        self.assertEqual(self.lines(), ["a debut", "a fin", "b debut", "b fin", "c debut", "c fin"])

    def test_priority_passes_before_arrival(self) -> None:
        holder = self.launch("rendu h", f"sleep {STEP_S}")
        time.sleep(STAGGER_S)
        procs = []
        for name, prio in (("n", "nuit"), ("t", "travail"), ("r", "revue")):
            procs.append(self.launch(f"rendu {name}", f"echo {name} >> {self.out}", priority=prio))
            time.sleep(STAGGER_S)
        for proc in [holder, *procs]:
            proc.wait(timeout=30)
        self.assertEqual(self.lines(), ["r", "t", "n"], "revue, puis travail, puis nuit")

    def test_two_lanes_run_side_by_side(self) -> None:
        first = self.launch("rendu x", self.mark("x"), lane="encodage")
        time.sleep(STAGGER_S)
        second = self.launch("index y", self.mark("y"), lane="ia")
        first.wait(timeout=30)
        second.wait(timeout=30)
        lines = self.lines()
        self.assertLess(lines.index("y debut"), lines.index("x fin"), f"les deux voies auraient dû se chevaucher : {lines}")

    def test_waiting_twin_is_joined_not_run_twice(self) -> None:
        holder = self.launch("rendu long", f"sleep {STEP_S * 2}")
        time.sleep(STAGGER_S)
        shell = f"echo une-fois >> {self.out}; exit 5"
        twin_a = self.launch("rendu jumeau", shell)
        time.sleep(STAGGER_S)
        twin_b = self.launch("rendu jumeau", shell)
        codes = [twin_a.wait(timeout=30), twin_b.wait(timeout=30)]
        holder.wait(timeout=30)
        self.assertEqual(self.lines(), ["une-fois"], "la commande jumelle a tourné deux fois")
        self.assertEqual(codes, [5, 5], "le jumeau doit rendre le code de la commande qu'il a rejointe")

    def test_memory_guard_waits_for_the_other_lane(self) -> None:
        other = self.launch("index z", self.mark("z"), lane="ia")
        time.sleep(STAGGER_S)
        guarded = self.launch("rendu g", self.mark("g"), lane="encodage", env={**self.env, "ATELIER_MIN_FREE_PCT": "101"})
        other.wait(timeout=30)
        guarded.wait(timeout=30)
        lines = self.lines()
        self.assertLess(lines.index("z fin"), lines.index("g debut"), f"la garde mémoire n'a pas retenu l'étape : {lines}")

    def test_dead_ticket_does_not_block(self) -> None:
        holder = self.launch("rendu h", f"sleep {STEP_S}")
        time.sleep(STAGGER_S)
        doomed = self.launch("rendu mort", "echo jamais")
        time.sleep(STAGGER_S)
        doomed.kill()
        doomed.wait(timeout=10)
        after = self.launch("rendu apres", f"echo apres >> {self.out}")
        self.assertEqual(after.wait(timeout=30), 0)
        holder.wait(timeout=30)
        self.assertEqual(self.lines(), ["apres"])

    def test_journal_records_code_and_lane(self) -> None:
        self.launch("snapshots essai", "exit 3").wait(timeout=30)
        entry = self.journal_entries()[-1]
        self.assertEqual((entry["type"], entry["voie"], entry["code"]), ("snapshots", "leger", 3))
        self.assertIn("ram_max_mo", entry)


if __name__ == "__main__":
    unittest.main()
