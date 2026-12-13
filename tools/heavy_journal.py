"""Measures of each heavy step of tools/heavy.py, to know with numbers what the Mac (M4, 16 GB) can run at once.

One JSON line per step in review/heavy-journal.jsonl: label, kind (first word of the label), lane, wait, duration,
CPU time and mean CPU (100 % = one core, 1000 % = the ten cores), peak memory of the step's process tree (sampled
every SAMPLE_EVERY_S), lowest free memory of the Mac during the step, swap at start and end, exit code.
GPU use is not measured (powermetrics needs root). Each line also goes to heavy_notify.notify_end (macOS notification). `python3 -I tools/heavy.py --journal` sums it up per kind.
"""

from __future__ import annotations

import json
import os
import resource
import statistics
import subprocess
import threading
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from heavy_queue import memory_free_pct

JOURNAL = Path(os.environ.get("ATELIER_HEAVY_JOURNAL")  # tests write to a temporary journal
               or Path(__file__).resolve().parent.parent / "review/heavy-journal.jsonl")
SAMPLE_EVERY_S = 2.0
KB_PER_MB = 1024


def kind(label: str) -> str:
    return (label.split() or ["?"])[0]


def swap_used_mb() -> float | None:
    out = subprocess.run(["sysctl", "-n", "vm.swapusage"], text=True, capture_output=True, check=False).stdout
    try:
        return float(out.split("used = ", 1)[1].split("M", 1)[0])
    except (IndexError, ValueError):
        return None


def tree_rss_mb(root: int) -> float:
    """Resident memory of a process and all its descendants, in MB."""
    out = subprocess.run(["ps", "-Ao", "pid=,ppid=,rss="], text=True, capture_output=True, check=False).stdout
    children: dict[int, list[int]] = defaultdict(list)
    rss: dict[int, int] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            pid, ppid, kb = map(int, parts)
            children[ppid].append(pid)
            rss[pid] = kb
    total, stack = 0, [root]
    while stack:
        pid = stack.pop()
        total += rss.get(pid, 0)
        stack.extend(children.get(pid, []))
    return total / KB_PER_MB


class Sampler(threading.Thread):
    def __init__(self, root: int) -> None:
        super().__init__(daemon=True)
        self.root, self.peak_mb, self.min_free = root, 0.0, 100
        self.stop_event = threading.Event()

    def run(self) -> None:
        while not self.stop_event.is_set():
            self.peak_mb = max(self.peak_mb, tree_rss_mb(self.root))
            self.min_free = min(self.min_free, memory_free_pct())
            self.stop_event.wait(SAMPLE_EVERY_S)


def cpu_seconds() -> float:
    own, kids = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return own.ru_utime + own.ru_stime + kids.ru_utime + kids.ru_stime


@contextmanager
def measure(label: str, lane: str, waited: float, root: int, key: str | None = None) -> Iterator[dict]:
    """Measure the block; the caller may set result["code"]. The line is written even if the block fails."""
    result: dict = {"code": None}
    sampler, cpu0, t0, swap0 = Sampler(root), cpu_seconds(), time.monotonic(), swap_used_mb()
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    sampler.start()
    try:
        yield result
    except BaseException:
        result["code"] = result["code"] if result["code"] is not None else "exception"
        raise
    finally:
        sampler.stop_event.set()
        sampler.join(SAMPLE_EVERY_S * 2)
        duration, cpu = time.monotonic() - t0, cpu_seconds() - cpu0
        entry = {"label": label, "type": kind(label), "voie": lane, "debut": started, "attente_s": round(waited),
                 "duree_s": round(duration, 1), "cpu_s": round(cpu, 1),
                 "cpu_moy_pct": round(100 * cpu / duration) if duration > 0 else None,
                 "ram_max_mo": round(sampler.peak_mb), "memoire_libre_min_pct": sampler.min_free,
                 "swap_debut_mo": swap0, "swap_fin_mo": swap_used_mb(), "code": result["code"],
                 "cwd": str(Path.cwd()), "cle": key, "fin": time.time()}
        JOURNAL.parent.mkdir(parents=True, exist_ok=True)
        with JOURNAL.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        from heavy_notify import notify_end  # late: heavy_notify needs heavy_queue only
        notify_end(entry)


def entries() -> list[dict]:
    if not JOURNAL.exists():
        return []
    with JOURNAL.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def code_for(key: str, since: float) -> int | None:
    """Exit code of the last journal line for this command that ended after `since` (0 for a block without code)."""
    found = [e for e in entries() if e.get("cle") == key and e.get("fin", 0) >= since]
    if not found:
        return None
    code = found[-1].get("code")
    return code if isinstance(code, int) else (0 if code is None else 1)


def estimate_s(step_kind: str) -> float | None:
    """Median duration of the kind's successful steps, or None with no measure yet."""
    durations = [e["duree_s"] for e in entries() if e.get("type") == step_kind and e.get("code") in (0, None)]
    return statistics.median(durations) if durations else None


def summary() -> list[str]:
    by_kind: dict[str, list[dict]] = defaultdict(list)
    for e in entries():
        by_kind[e["type"]].append(e)
    if not by_kind:
        return [f"aucune mesure encore ({JOURNAL})"]
    lines = [f"{'type':<22}{'voie':<10}{'n':>3}{'durée méd.':>12}{'CPU moy.':>10}{'RAM max':>10}{'mém. libre min':>16}"]
    for step_kind, rows in sorted(by_kind.items()):
        cpu = [r["cpu_moy_pct"] for r in rows if r.get("cpu_moy_pct") is not None]
        lines.append(f"{step_kind:<22}{rows[-1]['voie']:<10}{len(rows):>3}"
                     f"{statistics.median(r['duree_s'] for r in rows) / 60:>9.1f} min"
                     f"{(statistics.mean(cpu) if cpu else 0):>9.0f}%"
                     f"{max(r['ram_max_mo'] for r in rows):>7} Mo"
                     f"{min(r['memoire_libre_min_pct'] for r in rows):>15} %")
    return lines
