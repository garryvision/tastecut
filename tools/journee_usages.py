"""What has already been taken from a filming day: montages and briefs of the system, archives the creator published themselves.

A montage counts for every day its selects come from (`assets/selects/selects.json`, field `source`), and for the date
of its folder name; a folder with only a BRIEF.md counts as « brief ». The creator's own Reels are read from the
« ARCHIVE <date> » titles of `Statistiques Instagram.md` in the vault (14 December 2026: two briefs were written on
days the creator had already published). Used by `carte_rushs.py` (columns and the `jour` action).

    python3 -I tools/journee_usages.py 2026-07-06      # same as carte_rushs.py jour 2026-07-06
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EDITS = ROOT / "edits"
STATS_NOTE = Path(__file__).resolve().parent.parent / "reports" / "instagram-statistics.md"
ARCHIVE_YEAR = 2026
RAW_DAY = re.compile(r"/01_RAW/(\d{4})/(\d{2})[^/]*/(\d{2})_(\d{2})")
FOLDER_DAY = re.compile(r"^(\d{4}-\d{2}-\d{2})-")
STATUS = re.compile(r"^statut:\s*(.+)$", re.MULTILINE)
ARCHIVE_ROW = re.compile(r"\[ARCHIVE(?: du)?(?: Atelier)? ([^\]]+)\]\((https://[^)]+)\)", re.IGNORECASE)
MONTHS = {"janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
          "aout": 8, "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "décembre": 12}


def status_of(folder: Path) -> str:
    review = folder / "REVIEW.md"
    if review.exists():
        found = STATUS.search(review.read_text(encoding="utf-8"))
        return found.group(1).strip() if found else "en cours"
    return "brief" if (folder / "BRIEF.md").exists() else "dossier"


def days_of(folder: Path) -> set[str]:
    days = set()
    named = FOLDER_DAY.match(folder.name)
    if named:
        days.add(named.group(1))
    selects = folder / "assets" / "selects" / "selects.json"
    if selects.exists():
        try:
            entries = json.loads(selects.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            entries = []
        for entry in entries if isinstance(entries, list) else []:
            found = RAW_DAY.search(str(entry.get("source", "")))
            if found:
                days.add(f"{found.group(1)}-{found.group(3)}-{found.group(4)}")
    return days


def montages_by_day() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for folder in sorted(p for p in EDITS.iterdir() if p.is_dir() and not p.name.startswith("_")):
        for day in days_of(folder):
            out.setdefault(day, []).append({"montage": folder.name, "statut": status_of(folder)})
    return out


def archive_day(label: str) -> str | None:
    """« 22 avril », « 09 AVRIL », « 06/02 » (day/month), « 02/25 » (month/day when the second number is over 12)."""
    words = re.match(r"(\d{1,2})\s+([a-zéû]+)", label.strip().lower())
    if words and words.group(2) in MONTHS:
        return f"{ARCHIVE_YEAR}-{MONTHS[words.group(2)]:02d}-{int(words.group(1)):02d}"
    nums = re.match(r"(\d{1,2})/(\d{1,2})", label.strip())
    if nums:
        a, b = int(nums.group(1)), int(nums.group(2))
        day, month = (b, a) if b > 12 else (a, b)
        return f"{ARCHIVE_YEAR}-{month:02d}-{day:02d}"
    return None


def archives_by_day(note: Path = STATS_NOTE) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    if not note.exists():
        return out
    for label, link in ARCHIVE_ROW.findall(note.read_text(encoding="utf-8")):
        day = archive_day(label)
        if day and link not in out.get(day, []):
            out.setdefault(day, []).append(link)
    return out


def report(day: str) -> str:
    montages = montages_by_day().get(day, [])
    archives = archives_by_day().get(day, [])
    lines = [f"Journée {day}"]
    lines += [f"  montage {m['montage']} : {m['statut']}" for m in montages] or ["  aucun montage ni brief du système"]
    lines += [f"  archive publiée par le créateur : {link}" for link in archives] or ["  aucune archive publiée (titres « ARCHIVE <date> »)"]
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(report(sys.argv[1]))
