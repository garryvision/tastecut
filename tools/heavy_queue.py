"""Queues of tools/heavy.py: one lane per kind of work, first come first served, a memory guard between lanes.

Lanes (13 December 2026, the creator): a 4K encode, a short check and a GPU indexing do not fight for the same thing, so
each lane holds one step at a time and the lanes run side by side:
- encodage : rendu, import 4K, déclinaison, stabilisation (CPU and memory; never two 4K encodes at once);
- leger    : images de contrôle (snapshots), analyses de stabilité at 360 px;
- ia       : indexation SentrySearch, transcription (GPU, MLX).
Order: each waiting step drops a ticket in /tmp/tastecut-heavy-file/<lane>/, named by its priority then its arrival
time; only the first live ticket may take the lane. Priority (ATELIER_HEAVY_PRIORITE, chantier D2 of 13 December
2026): revue (the creator waits for this version) before travail (default) before nuit (the night factory); a step
already running is never interrupted. A ticket whose process died is removed.
Memory guard: a step does not start while another lane is busy and the free memory (kern.memorystatus_level) is
under MIN_FREE_PCT; a step alone on the Mac always starts.
The encodage lane keeps the lock file of the first version (/tmp/tastecut-heavy.lock): steps started before the
queues still wait on it, without a ticket (shown apart by --status, order not guaranteed).
ATELIER_HEAVY_DIR moves the locks, holders and tickets out of /tmp (tools/test_heavy.py runs in a temporary folder).
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import IO

LANES = {
    "encodage": "rendu, import 4K, déclinaison, stabilisation",
    "leger": "images de contrôle, analyses courtes",
    "ia": "indexation, transcription sur la puce graphique",
}
DEFAULT_LANE = "encodage"
LANE_KEYWORDS = (
    ("ia", ("sentrysearch", "index", "whisper", "transcri")),
    ("leger", ("snapshot", "stability-analyse", "planche", "contact")),
)
STATE_DIR = Path(os.environ.get("ATELIER_HEAVY_DIR", "/tmp"))  # tests point it to a temporary folder
TICKETS_DIR = STATE_DIR / "tastecut-heavy-file"
PRIORITIES = {"revue": 0, "travail": 1, "nuit": 2}   # revue: the creator waits for it; nuit: can wait for the night
DEFAULT_PRIORITY = "travail"
PRIORITY_ENV = "ATELIER_HEAVY_PRIORITE"
MIN_FREE_PCT = int(os.environ.get("ATELIER_MIN_FREE_PCT", "25"))  # override for tests only
POLL_S = 1.0
WAIT_LOG_EVERY_S = 60.0

logger = logging.getLogger("heavy")


def lock_file(lane: str) -> Path:
    return STATE_DIR / ("tastecut-heavy.lock" if lane == DEFAULT_LANE else f"tastecut-heavy-{lane}.lock")


def holder_file(lane: str) -> Path:
    return STATE_DIR / ("tastecut-heavy.holder.json" if lane == DEFAULT_LANE else f"tastecut-heavy-{lane}.holder.json")


def infer_lane(text: str) -> str:
    low = text.lower()
    for lane, words in LANE_KEYWORDS:
        if any(word in low for word in words):
            return lane
    return DEFAULT_LANE


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def holder(lane: str) -> dict:
    """The step running in this lane, or {} (a holder file whose process died is ignored)."""
    h = read_json(holder_file(lane))
    return h if h and alive(int(h.get("pid", 0))) else {}


def write_holder(lane: str, label: str) -> None:
    holder_file(lane).write_text(json.dumps({"label": label, "pid": os.getpid(), "cwd": os.getcwd(), "voie": lane,
                                             "depuis": time.strftime("%H:%M:%S"), "debut": time.time()}),
                                 encoding="utf-8")


def clear_holder(lane: str) -> None:
    holder_file(lane).unlink(missing_ok=True)


def tickets(lane: str) -> list[tuple[Path, dict]]:
    """Live tickets of the lane, oldest first; tickets of dead processes are removed."""
    folder = TICKETS_DIR / lane
    live = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        data = read_json(path)
        if data and alive(int(data.get("pid", 0))):
            live.append((path, data))
        else:
            path.unlink(missing_ok=True)
    return live


def priority() -> str:
    value = os.environ.get(PRIORITY_ENV, DEFAULT_PRIORITY)
    return value if value in PRIORITIES else DEFAULT_PRIORITY


def take_ticket(lane: str, label: str, key: str | None = None) -> Path:
    """A ticket named <rank>-<arrival>-<pid>: sorted by name, a higher priority passes, then the order of arrival."""
    folder = TICKETS_DIR / lane
    folder.mkdir(parents=True, exist_ok=True)
    prio = priority()
    ticket = folder / f"{PRIORITIES[prio]}-{time.time_ns():020d}-{os.getpid()}.json"
    ticket.write_text(json.dumps({"label": label, "pid": os.getpid(), "cwd": os.getcwd(), "cle": key, "priorite": prio,
                                  "arrivee": time.strftime("%H:%M:%S"), "debut": time.time()}), encoding="utf-8")
    return ticket


def queued_twin(lane: str, key: str) -> dict | None:
    """A live ticket of the lane for the same command (same folder, same arguments), still waiting."""
    return next((t for _, t in tickets(lane) if t.get("cle") == key), None)


def memory_free_pct() -> int:
    try:
        return int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], text=True, capture_output=True,
                                  check=True).stdout.strip())
    except (OSError, ValueError, subprocess.CalledProcessError):
        return 100  # unknown: never block on a probe that failed


def other_lanes_busy(lane: str) -> list[str]:
    return [h["label"] for other in LANES if other != lane and (h := holder(other))]


def blocking_reason(lane: str, ticket: Path) -> str | None:
    queue = [path for path, _ in tickets(lane)]
    if ticket in queue and queue.index(ticket) > 0:
        return f"{queue.index(ticket)} étape(s) arrivée(s) avant dans la voie {lane}"
    busy = other_lanes_busy(lane)
    if busy and (free := memory_free_pct()) < MIN_FREE_PCT:
        return f"mémoire libre {free} % < {MIN_FREE_PCT} % pendant {', '.join(busy)}"
    return None


def wait_turn(handle: IO[str], lane: str, ticket: Path, label: str) -> float:
    """Wait for the ticket's turn, then take the lane's flock; returns the seconds waited."""
    start = time.monotonic()
    last_log = -WAIT_LOG_EVERY_S
    while True:
        reason = blocking_reason(lane, ticket)
        if reason is None:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return time.monotonic() - start
            except BlockingIOError:
                reason = f"voie {lane} occupée par {holder(lane).get('label', 'une étape lancée avant les files')}"
        waited = time.monotonic() - start
        if waited - last_log >= WAIT_LOG_EVERY_S:
            logger.warning(f"{label} attend son tour : {reason}")
            last_log = waited
        time.sleep(POLL_S)


def legacy_waiters(lane: str) -> list[str]:
    """Steps holding the lane's lock file open with no ticket and no holder role: started before the queues."""
    path = lock_file(lane)
    if not path.exists():
        return []
    out = subprocess.run(["lsof", "-t", str(path)], text=True, capture_output=True, check=False).stdout.split()
    known = {int(holder(lane).get("pid", 0)), os.getpid()} | {int(t["pid"]) for _, t in tickets(lane)}
    found = []
    for pid in sorted({int(p) for p in out} - known):
        cmd = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], text=True, capture_output=True,
                             check=False).stdout.strip()
        if not cmd:  # exited meanwhile
            continue
        script = re.search(r"tools/(\w+)\.py", cmd)
        label = (cmd.split("--label ", 1)[1].split(" -- ", 1)[0] if "--label " in cmd
                 else f"{script.group(1) if script else ''} {cmd.rsplit('/', 1)[-1]}".strip())
        found.append(f"{label[:70]} (pid {pid})")
    return found
