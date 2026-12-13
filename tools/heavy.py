#!/usr/bin/env python3
"""Machine lock for the heavy steps: one step at a time per lane, first come first served, at low priority, measured.

Several editing discussions run in parallel since 12 December 2026; the Mac
(Apple M4, 16 GB) only holds one heavy encode at a time. Since 13 December the steps wait in three lanes that run
side by side (encodage: rendu, import 4K, déclinaison, stabilisation; leger: snapshots, analyses; ia: indexation,
transcription), in their order of arrival, with a memory guard between lanes (tools/heavy_queue.py). Each step
writes its measures to review/heavy-journal.jsonl (tools/heavy_journal.py).

    python3 -I tools/heavy.py -- npx --yes hyperframes@$(cat tools/templates/hyperframes-version.txt) render -o renders/x.mp4   # wait, then run at nice 15
    python3 -I tools/heavy.py --voie leger --label "snapshots <projet>" -- npx hyperframes snapshot --at 1,3
    python3 -I tools/heavy.py --priorite revue --label "rendu x-v02" -- …   # passes before travail and nuit steps
    python3 -I tools/heavy.py --status     # = tools/file_attente.py etat: per lane, running step and queue, clock times
    python3 -I tools/heavy.py --journal    # measures per kind of step: duration, CPU, memory

Without --voie the lane is guessed from the label and the command (tools/heavy_queue.py LANE_KEYWORDS), else
encodage. The label's first word is the kind used for the estimates: keep "<kind> <detail>" (rendu x, index rushs y).
The same command (same folder, same arguments) already waiting in its lane is joined: the second call waits and
returns the first one's exit code. One already running is not joined (its inputs may have changed since).
To send a step without blocking the tab, or see the queue in clock times: tools/file_attente.py.
In Python: `from heavy import heavy_lock`, then `with heavy_lock("import_selects"): ...` (optional `lane=`).
The lock is an flock per lane, released by the kernel if the holder dies. A process that already holds a lane marks
its environment (ATELIER_HEAVY_HELD), so the tools it starts do not wait for themselves.
Used by import_selects.py, declinaison.py, stability.py, rush_search.py (index) and finish_export.sh (render).
In Claude Code, start a heavy step with run_in_background: the wait can be longer than a tool call's timeout.
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from heavy_journal import code_for, measure, summary  # noqa: E402
from heavy_queue import (LANES, POLL_S, PRIORITIES, PRIORITY_ENV, alive, clear_holder, infer_lane, lock_file, queued_twin,  # noqa: E402
                         take_ticket, wait_turn, write_holder)

HELD_ENV = "ATELIER_HEAVY_HELD"
LOW_PRIORITY = 15

logger = logging.getLogger("heavy")


@contextmanager
def heavy_lock(label: str, lane: str | None = None, key: str | None = None) -> Iterator[dict]:
    """Hold a lane for the block, at low CPU priority; yields the measure dict (set ["code"] to record it)."""
    if os.environ.get(HELD_ENV):
        yield {}
        return
    lane = lane or infer_lane(label)
    with lock_file(lane).open("a+") as handle:
        ticket = take_ticket(lane, label, key)
        try:
            waited = wait_turn(handle, lane, ticket, label)
        finally:
            ticket.unlink(missing_ok=True)
        os.setpriority(os.PRIO_PROCESS, 0, LOW_PRIORITY)
        write_holder(lane, label)
        os.environ[HELD_ENV] = label
        try:
            with measure(label, lane, waited, os.getpid(), key) as result:
                yield result
        finally:
            os.environ.pop(HELD_ENV, None)
            clear_holder(lane)
            # the flock goes with the file handle


def command_key(cmd: list[str], cwd: str | None = None) -> str:
    return f"{cwd or os.getcwd()}|{' '.join(cmd)}"


def wait_for_twin(twin: dict, key: str) -> int:
    """The same command already waits in the lane: wait for it and return its exit code instead of running it twice."""
    while alive(int(twin["pid"])):
        time.sleep(POLL_S)
    code = code_for(key, since=float(twin.get("debut", 0)))
    if code is None:
        logger.error("la commande jumelle s'est arrêtée sans résultat dans le journal : relancer")
        return 1
    return code


def run_command(label: str, lane: str, cmd: list[str]) -> int:
    """Run cmd in its lane; a twin already queued (same folder, same command) is joined, not run again."""
    key = command_key(cmd)
    if not os.environ.get(HELD_ENV) and (twin := queued_twin(lane, key)):
        logger.warning(f"{label} : la même commande attend déjà (pid {twin['pid']}, arrivée {twin['arrivee']}) ; "
                       "j'attends son résultat au lieu de la refaire")
        return wait_for_twin(twin, key)
    with heavy_lock(label, lane, key) as result:
        code = subprocess.run(cmd, check=False).returncode
        result["code"] = code
        return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--status", action="store_true", help="per lane: running step and queue, then exit")
    parser.add_argument("--journal", action="store_true", help="measures per kind of step, then exit")
    parser.add_argument("--voie", choices=list(LANES), help="lane (default: guessed from the label and command)")
    parser.add_argument("--priorite", choices=list(PRIORITIES), help="revue, travail (défaut) ou nuit")
    parser.add_argument("--label", help="'<kind> <detail>', shown to the steps that wait (default: the command)")
    parser.add_argument("cmd", nargs=argparse.REMAINDER, help="-- then the command to run")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.status:
        from file_attente import show_etat  # the queue view lives with the queue script
        show_etat()
        return 0
    if args.journal:
        for line in summary():
            logger.info(line)
        return 0
    cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if not cmd:
        parser.error("commande manquante : heavy.py -- <commande>")
    label = args.label or " ".join(cmd)[:80]
    if args.priorite:
        os.environ[PRIORITY_ENV] = args.priorite
    return run_command(label, args.voie or infer_lane(f"{label} {' '.join(cmd)}"), cmd)


if __name__ == "__main__":
    sys.exit(main())
