"""Tests of ecriture_partagee.py (chantier A6, 13 December 2026): python3 -I tools/run_tests.py

Many processes add a line to the same file at the same time: with the lock every line is kept. Without it (the
plain read, change, write of a script) some are lost, which is the risk this tool removes.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

from ecriture_partagee import replace_once, roadmap_line  # noqa: E402

WRITERS = 12
LINES_EACH = 15
ANCHOR = "## Journal"
WRITER = """
import sys, time
sys.path.insert(0, {tools!r})
from pathlib import Path
from ecriture_partagee import locked_edit, insert_after
for n in range({lines}):
    locked_edit(Path({path!r}), insert_after({anchor!r}, f"ligne {{sys.argv[1]}}-{{n}}"))
"""


class SharedWriteTest(unittest.TestCase):
    def test_parallel_writers_lose_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "note.md"
            path.write_text(f"# Note\n{ANCHOR}\nfin\n", encoding="utf-8")
            code = WRITER.format(tools=str(TOOLS), lines=LINES_EACH, path=str(path), anchor=ANCHOR)
            env = {**os.environ, "TASTECUT_WRITE_DIR": str(Path(tmp) / "verrous")}
            procs = [subprocess.Popen([sys.executable, "-I", "-c", code, str(w)], env=env) for w in range(WRITERS)]
            self.assertEqual([p.wait(timeout=60) for p in procs], [0] * WRITERS)
            written = [line for line in path.read_text(encoding="utf-8").split("\n") if line.startswith("ligne ")]
            self.assertEqual(len(written), WRITERS * LINES_EACH)
            self.assertFalse(list(Path(tmp).glob(".*.tmp")), "fichier temporaire oublié")

    def test_roadmap_line_goes_on_top_of_the_log(self) -> None:
        text = "## Journal d'avancement\n\n| Date | Avancée | Suite |\n| 2026-12-12 | ancienne | suite |\n"
        updated = roadmap_line("nouvelle | avec barre", "après")(text).split("\n")
        self.assertTrue(updated[3].endswith("| nouvelle / avec barre | après |"))
        self.assertTrue(updated[4].startswith("| 2026-12-12"))

    def test_replace_refuses_an_ambiguous_text(self) -> None:
        with self.assertRaises(SystemExit):
            replace_once("a", "b")("a et a")


if __name__ == "__main__":
    unittest.main()
