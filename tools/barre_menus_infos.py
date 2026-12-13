"""Data behind the menu bar icon, beyond the queue itself (13 December 2026, the creator: clarify the little interface and
add the useful information). Used by tools/barre_menus.py (the menu) and tools/heavy_notify.py (the notifications).

Only the standard library here: no import of the heavy_* modules, so both users can import it without a cycle.
- names: a step shown by its montage (folder under edits/) instead of the label chosen by the tab that sent it;
- to_review: montages whose REVIEW.md says « en cours » and whose latest final video is recent (waiting for the creator);
- failures: the last step of each (montage, kind) when it failed, until the same step succeeds again;
- health: free disk space and age of the last Time Machine backup (read from its settings, the disk may be away);
- estimate: duration of a step from the last same step of the same montage (a render's length depends on the video);
- group_review: variants of one montage (same day, same name prefix) shown as one line with a sub-menu;
- preview: a demonstration state of the icon (failure, low memory, running render) for PREVIEW_S, chosen in Outils.
"""

from __future__ import annotations

import calendar
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EDITS = ROOT / "edits"
DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}-")
VERSION_IN_NAME = re.compile(r"v\d{2,}")
SECONDS_PER_DAY = 24 * 3600
REVIEW_MAX_AGE_S = 7 * SECONDS_PER_DAY      # an older « en cours » is a forgotten montage, not a waiting one
FAILURE_MAX_AGE_S = SECONDS_PER_DAY         # an unresolved failure older than this is let go
DISK_LOW_GB = 50
BACKUP_MAX_AGE_S = 7 * SECONDS_PER_DAY
CHECK_TIME_MACHINE = True                   # False for someone who backs up another way
DATA_VOLUME = "/System/Volumes/Data"
BYTES_PER_GB = 1024 ** 3
PREVIEW_FILE = Path("/tmp/tastecut-barre-apercu.json")
PREVIEW_S = 30
PREVIEWS = {"echec": "un échec", "memoire": "la mémoire basse", "rendu": "un rendu en cours"}
BACKUP_DATE = re.compile(r'"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \+0000"')


def montage_name(cwd: str | None) -> str | None:
    """The montage a step ran in (edits/<date>-<name> → <name>), or None outside a montage folder."""
    parts = Path(cwd or "").parts
    if "edits" not in parts or len(parts) <= parts.index("edits") + 1:
        return None
    return DATE_PREFIX.sub("", parts[parts.index("edits") + 1])


def step_name(label: str, cwd: str | None, with_kind: bool = True) -> str:
    """« montage · rendu » for a step run in a montage, else the label as the sender wrote it."""
    montage = montage_name(cwd)
    if not montage:
        return label
    kind = (label.split() or ["?"])[0]
    return f"{montage} · {kind}" if with_kind else montage


def entry_end(entry: dict) -> float:
    """End of a journal line (epoch); older lines have no `fin`, so start + duration."""
    if entry.get("fin"):
        return float(entry["fin"])
    return time.mktime(time.strptime(entry["debut"], "%Y-%m-%dT%H:%M:%S")) + float(entry["duree_s"])


def front_matter(text: str) -> dict[str, str]:
    match = re.match(r"---\n(.*?)\n---", text, re.S)
    pairs = (line.split(":", 1) for line in (match.group(1).splitlines() if match else []) if ":" in line)
    return {key.strip(): value.strip() for key, value in pairs}


def latest_final(folder: Path) -> Path | None:
    renders = sorted((folder / "renders").glob("*.mp4"), key=lambda p: p.stat().st_mtime) if (folder / "renders").is_dir() else []
    finals = [p for p in renders if "final" in p.name]
    return (finals or renders or [None])[-1]


def to_review(now: float | None = None, edits: Path = EDITS) -> list[dict]:
    """Montages « en cours » with a final video made in the last REVIEW_MAX_AGE_S, newest first."""
    now, found = now or time.time(), []
    for folder in sorted(edits.iterdir()) if edits.is_dir() else []:
        review = folder / "REVIEW.md"
        if not review.is_file() or front_matter(review.read_text(encoding="utf-8")).get("statut") != "en cours":
            continue
        video = latest_final(folder)
        if video is None or now - video.stat().st_mtime > REVIEW_MAX_AGE_S:
            continue
        version = VERSION_IN_NAME.search(video.name)
        found.append({"nom": montage_name(str(folder)) or folder.name, "dossier": str(folder),
                      "version": version.group(0) if version else "", "ts": video.stat().st_mtime})
    return sorted(found, key=lambda item: item["ts"], reverse=True)


def failures(entries: list[dict], now: float | None = None) -> list[dict]:
    """Failed steps not yet fixed: the last line of each (folder or label, kind) failed, within FAILURE_MAX_AGE_S."""
    now, last = now or time.time(), {}
    for entry in sorted(entries, key=entry_end):
        last[(entry.get("cwd") or entry.get("label"), entry.get("type"))] = entry
    return [e for e in last.values()
            if e.get("code") not in (0, None) and now - entry_end(e) < FAILURE_MAX_AGE_S]


def last_backup() -> float | None:
    """Most recent Time Machine snapshot date in the system settings (readable while the disk is unplugged)."""
    out = subprocess.run(["defaults", "read", "/Library/Preferences/com.apple.TimeMachine"], text=True,
                         capture_output=True, check=False).stdout
    stamps = [calendar.timegm(time.strptime(m, "%Y-%m-%d %H:%M:%S")) for m in BACKUP_DATE.findall(out)]
    return max(stamps) if stamps else None


def disk_free_gb() -> float:
    return shutil.disk_usage(DATA_VOLUME).free / BYTES_PER_GB


def stale_backup(now: float | None = None) -> float | None:
    """Timestamp of the last backup when older than BACKUP_MAX_AGE_S (or None when recent, unknown or not checked)."""
    if not CHECK_TIME_MACHINE:
        return None
    stamp = last_backup()
    return stamp if stamp is not None and (now or time.time()) - stamp > BACKUP_MAX_AGE_S else None


def estimate(journal: list[dict], step_kind: str, cwd: str | None) -> float | None:
    """Duration of the last successful step of this kind in this folder, or None (the caller falls back to the median)."""
    same = [e["duree_s"] for e in journal
            if cwd and e.get("cwd") == cwd and e.get("type") == step_kind and e.get("code") in (0, None)]
    return same[-1] if same else None


def shared_tokens(a: str, b: str) -> int:
    count = 0
    for x, y in zip(a.split("-"), b.split("-")):
        if x != y:
            break
        count += 1
    return count


def group_review(items: list[dict]) -> list[dict]:
    """Group variants: montages of the same day whose names share their first words become one entry
    {"nom": prefix, "variantes": [items with "variante"], "ts": newest}; a lone montage stays {"nom", "variantes": [it]}."""
    groups: dict[str, list[dict]] = {}
    for item in items:
        day = Path(item["dossier"]).name[:10]
        best = max((shared_tokens(item["nom"], other["nom"]) for other in items
                    if other is not item and Path(other["dossier"]).name[:10] == day), default=0)
        key = "-".join(item["nom"].split("-")[:best]) if best else item["nom"]
        groups.setdefault(key, []).append(item)
    result = []
    for key, members in groups.items():
        if len(members) == 1:
            result.append({"nom": members[0]["nom"], "variantes": members, "ts": members[0]["ts"]})
            continue
        for member in members:
            member["variante"] = member["nom"][len(key) + 1:] or "principale"
        result.append({"nom": key, "variantes": members, "ts": max(m["ts"] for m in members)})
    return sorted(result, key=lambda group: group["ts"], reverse=True)


def set_preview(state: str) -> None:
    PREVIEW_FILE.write_text(json.dumps({"etat": state, "jusqua": time.time() + PREVIEW_S}), encoding="utf-8")


def preview() -> str | None:
    """The demonstration state still running, if any."""
    try:
        data = json.loads(PREVIEW_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("etat") if data.get("jusqua", 0) > time.time() and data.get("etat") in PREVIEWS else None


def apply_preview(state: str, views: list[dict], free: int, failed: list[dict],
                  waiting: list[dict], low_pct: int) -> tuple[list[dict], int, list[dict]]:
    """Demonstration states, to see the icon's alerts and the progress bar without waiting for the real thing."""
    now = time.time()
    folders = [item["dossier"] for item in waiting] + [None, None]
    if state == "memoire":
        return views, min(free, low_pct - 5), failed
    if state == "echec":
        return views, free, failed + [{"label": "rendu (aperçu)", "type": "rendu", "cwd": folders[0], "code": 1,
                                       "fin": now - 60, "duree_s": 95}]
    demo = {"voie": "encodage", "anciennes": [],
            "en_cours": {"label": "rendu (aperçu)", "debut": now - 40, "fin": now + 55, "cwd": folders[0]},
            "file": [{"label": "rendu (aperçu)", "depart": now + 55, "fin": now + 150, "cwd": folders[1]}]}
    return [demo if v["voie"] == "encodage" else v for v in views], free, failed
