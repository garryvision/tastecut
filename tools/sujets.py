#!/usr/bin/env python3
"""Sujet of a Reel (step 10 B of a dashboard, the creator's choice of 14 December 2026).

The `sujet:` field of a REVIEW.md front matter groups the declinations of one Reel: `2026-07-03-savon-superstitieux`
and `2026-07-03-savon-superstitieux-vertical` both carry `sujet: 2026-07-03-savon-superstitieux`. The proposed subject
of a folder is its name without the format suffix. Commands, through revue.py (which writes with set_field):

    python3 -I tools/revue.py sujet <dossier> <sujet>     # set sujet: in that REVIEW.md, under its lock
    python3 -I tools/revue.py sujets --json               # dossier, sujet, déclinaison, proposed subject; read only
    python3 -I tools/revue.py sujets --appliquer          # set the proposed subject where none is set, only in
                                                          # REVIEW.md tracked by Git and unchanged in the working tree

A REVIEW.md modified or untracked in the working tree belongs to an editing session in progress: it is listed, never
touched. Also read by ig_planif_montages.py (format of a montage).
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from registre import front_matter  # noqa: E402

VERTICAL_SUFFIX = "-vertical"
SKIP_PREFIXES = ("_",)  # gabarit and look trials
SKIP_SUFFIXES = ("couvertures",)  # cover projects, not declinations of a Reel
SUBJECT_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]*")
FORMATS = {"landscape": "16x9", "portrait": "9x16"}
INDEX_SIZE = re.compile(r'data-width="(\d+)"[^>]*?data-height="(\d+)"')
GIT_TIMEOUT_SECONDS = 30

logger = logging.getLogger("sujets")


def subject_of(name: str) -> str:
    """Proposed subject: the folder name without its format suffix."""
    return name.removesuffix(VERTICAL_SUFFIX)


def check_subject(value: str) -> str:
    if not SUBJECT_PATTERN.fullmatch(value):
        raise SystemExit(f"sujet refusé : {value!r} (minuscules, chiffres et tirets, ex. 2026-07-03-savon-superstitieux)")
    return value


def montage_format(folder: Path) -> str | None:
    """16x9 or 9x16, from plan.json `format`, else from the root composition size of index.html; None when unknown."""
    plan = folder / "plan.json"
    if plan.is_file():
        try:
            known = FORMATS.get(json.loads(plan.read_text(encoding="utf-8")).get("format", ""))
        except (ValueError, AttributeError):
            known = None
        if known:
            return known
    index = folder / "index.html"
    if index.is_file():
        size = INDEX_SIZE.search(index.read_text(encoding="utf-8", errors="replace"))
        if size:
            return "16x9" if int(size.group(1)) > int(size.group(2)) else "9x16"
    return None


def declination(folder: Path) -> str | None:
    return "vertical" if folder.name.endswith(VERTICAL_SUFFIX) else montage_format(folder)


def montage_dir(root: Path, name: str) -> Path:
    """The exact folder edits/<name> with a REVIEW.md (no partial match: a 16:9 verdict once went to the 9:16)."""
    folder = root / "edits" / Path(name.rstrip("/")).name
    if not (folder / "REVIEW.md").is_file():
        raise SystemExit(f"montage introuvable : {name} (dossier exact de edits/, avec REVIEW.md)")
    return folder


def inventory(root: Path) -> list[dict]:
    rows = []
    for review in sorted((root / "edits").glob("*/REVIEW.md")):
        folder = review.parent
        if folder.name.startswith(SKIP_PREFIXES) or folder.name.endswith(SKIP_SUFFIXES):
            continue
        meta = front_matter(review)
        rows.append({"dossier": f"edits/{folder.name}", "sujet": (meta or {}).get("sujet") or None,
                     "declinaison": declination(folder), "propose": subject_of(folder.name), "en_tete": meta is not None})
    return rows


def unclean_reviews(root: Path) -> set[str]:
    """REVIEW.md modified, added or untracked in the working tree (paths relative to the repository)."""
    done = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all", "--", "edits"], cwd=root,
                          capture_output=True, text=True, check=True, timeout=GIT_TIMEOUT_SECONDS)
    paths = {line[3:].strip().strip('"') for line in done.stdout.splitlines()}
    return {p for p in paths if p.endswith("/REVIEW.md")}


def split(rows: list[dict], unclean: set[str]) -> tuple[list[dict], list[dict]]:
    """Rows without a subject: those the tool may write, and those left to the creator with the reason."""
    writable, left = [], []
    for row in (r for r in rows if not r["sujet"]):
        review = f"{row['dossier']}/REVIEW.md"
        reason = ("sans en-tête" if not row["en_tete"] else "modifié ou non suivi dans l'arbre de travail"
                  if review in unclean else None)
        (left if reason else writable).append({**row, **({"raison": reason} if reason else {})})
    return writable, left


def report(root: Path, apply: bool, write: Callable[[Path, str], bool]) -> dict:
    """The subjects of every montage; with apply, the proposed subject written where the tool may write."""
    rows = inventory(root)
    writable, left = split(rows, unclean_reviews(root))
    written = []
    if apply:
        for row in writable:
            if write(root / row["dossier"], row["propose"]):
                written.append(row["dossier"])
        rows = inventory(root)
    public = ("dossier", "sujet", "declinaison", "propose")
    return {"version": 1, "montages": [{k: r[k] for k in public} for r in rows], "poses": written,
            "a_poser": [] if apply else [r["dossier"] for r in writable],
            "laisses": [{"dossier": r["dossier"], "propose": r["propose"], "raison": r["raison"]} for r in left]}


def show(data: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return
    for row in data["montages"]:
        subject = row["sujet"] or f"(sans sujet, proposé : {row['propose']})"
        logger.info(f"  {row['dossier']}  {row['declinaison'] or '?'}  {subject}")
    for dossier in data["poses"]:
        logger.info(f"  posé : {dossier}")
    for row in data["laisses"]:
        logger.info(f"  laissé : {row['dossier']} ({row['raison']}), sujet proposé {row['propose']}")
