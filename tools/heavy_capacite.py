"""How many montages at once on this Mac (M4, 16 GB), read from the measures of review/heavy-journal.jsonl.

Shown by `python3 -I tools/file_attente.py capacite`. Method (13 December 2026, a heuristic to recalibrate):
- a work session = heavy steps separated by less than SESSION_GAP_S;
- per session: montages (distinct project folders), share of the session span the encodage lane was busy, median
  wait of its steps; the encodage lane is the bottleneck (one 4K encode at a time);
- suggestion = montages x TARGET_OCCUPANCY / occupancy, at most MAX_STEP_UP more than that session, at least 1.
  A lane busy more than FULL_OCCUPANCY or a median wait over LONG_WAIT_S means more tabs only wait longer;
  more tabs are suggested only under a median wait of ROOM_WAIT_S.
- memory: lowest free memory measured while two lanes ran together (under LOW_FREE_PCT: do not add a lane).
GPU use is not measured. The editing discussions themselves are light (about 50 to 150 MB each).
"""

from __future__ import annotations

import statistics
import time
from collections import defaultdict
from pathlib import Path

from heavy_journal import entries, summary

SESSION_GAP_S = 30 * 60
TARGET_OCCUPANCY = 0.75
FULL_OCCUPANCY = 0.85
LONG_WAIT_S = 5 * 60
ROOM_WAIT_S = 2 * 60
MAX_STEP_UP = 2
LOW_FREE_PCT = 15
LAST_SESSIONS = 3
MAX_MONTAGES = 2             # the creator's ceiling (13 December 2026), the same as tools/brief.py open


def span(entry: dict) -> tuple[float, float]:
    start = time.mktime(time.strptime(entry["debut"], "%Y-%m-%dT%H:%M:%S"))
    return start, start + float(entry["duree_s"])


def project(entry: dict) -> str | None:
    cwd = Path(entry.get("cwd", ""))
    if "edits" in cwd.parts:
        return cwd.parts[cwd.parts.index("edits") + 1] if len(cwd.parts) > cwd.parts.index("edits") + 1 else None
    detail = (entry["label"].split() + [""])[1]  # older lines without cwd: "rendu <projet>-vNN"
    return detail.rsplit("-v", 1)[0] if entry["type"] == "rendu" and detail else None


def sessions(rows: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    last_end = 0.0
    for row in sorted(rows, key=lambda r: span(r)[0]):
        start, end = span(row)
        if not groups or start - last_end > SESSION_GAP_S:
            groups.append([])
        groups[-1].append(row)
        last_end = max(last_end, end)
    return groups


def busy_share(rows: list[dict]) -> float:
    lane = [span(r) for r in rows if r["voie"] == "encodage"]
    if not lane:
        return 0.0
    first, last = min(s for s, _ in lane), max(e for _, e in lane)
    first = min(first, min(span(r)[0] - r.get("attente_s", 0) for r in rows if r["voie"] == "encodage"))
    busy = sum(e - s for s, e in lane)
    return min(busy / (last - first), 1.0) if last > first else 1.0


def overlap_min_free(rows: list[dict]) -> int | None:
    """Lowest free memory of steps that ran while a step of another lane ran."""
    lows = [a["memoire_libre_min_pct"] for a in rows for b in rows
            if a["voie"] != b["voie"] and span(a)[0] < span(b)[1] and span(b)[0] < span(a)[1]]
    return min(lows) if lows else None


def suggestion(n_projects: int, share: float, wait_s: float) -> str:
    if share <= 0 or n_projects == 0:
        return "pas assez de mesures"
    target = max(1, min(round(n_projects * TARGET_OCCUPANCY / share), n_projects + MAX_STEP_UP, MAX_MONTAGES))
    if share > FULL_OCCUPANCY or wait_s > LONG_WAIT_S:
        return f"file encodage saturée : {min(target, n_projects - 1) or 1} montage(s) en même temps la prochaine fois"
    if target > n_projects and wait_s < ROOM_WAIT_S:
        return f"de la marge : jusqu'à {target} montages en même temps"
    return f"à l'équilibre : garder {n_projects} montages en même temps, pas plus"


def session_lines(rows: list[dict]) -> list[str]:
    start, end = min(span(r)[0] for r in rows), max(span(r)[1] for r in rows)
    projects = {p for r in rows if (p := project(r))}
    share = busy_share(rows)
    waits = [r.get("attente_s", 0) for r in rows if r["voie"] == "encodage"] or [0]
    low = overlap_min_free(rows)
    lines = [f"Séance du {time.strftime('%d/%m %H:%M', time.localtime(start))} à {time.strftime('%H:%M', time.localtime(end))} : "
             f"{len(projects)} montage(s), {len(rows)} étapes lourdes",
             f"  file encodage occupée {share:.0%}, attente médiane {statistics.median(waits) / 60:.1f} min",
             f"  → {suggestion(len(projects), share, statistics.median(waits))}"]
    if low is not None:
        verdict = "trop juste, ne pas ajouter de file" if low < LOW_FREE_PCT else "ça tient"
        lines.append(f"  mémoire libre la plus basse avec deux files à la fois : {low} % ({verdict})")
    return lines


def report() -> list[str]:
    rows = [r for r in entries() if r.get("duree_s") is not None and r.get("debut")]
    if not rows:
        return ["aucune mesure encore : le journal se remplit à chaque étape lourde (review/heavy-journal.jsonl)"]
    lines = ["Par type d'étape :"] + [f"  {line}" for line in summary()] + [""]
    for group in sessions(rows)[-LAST_SESSIONS:]:
        lines += session_lines(group) + [""]
    lines.append(f"Plafond fixé par le créateur le 13 décembre : {MAX_MONTAGES} montages en même temps au plus (tools/brief.py open). "
                 "Règle fixe : un seul encodage 4K à la fois (rendu, import, déclinaison, stabilisation). "
                 "Les discussions de montage elles-mêmes sont légères ; c'est la file encodage qui fixe le rythme.")
    return lines
