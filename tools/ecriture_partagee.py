#!/usr/bin/env python3
"""Write the files shared by every tab without losing a write (chantier A6, 13 December 2026).

Several editing tabs write the same files (vault roadmap, Content dashboard, presets.json, AGENTS.md). A script that
reads, changes and writes can erase what another tab wrote in between. Here every change takes a lock on the file
(/tmp/tastecut-ecriture/<hash>.lock), reads the file again under the lock, applies the change and replaces the file in
one step (temporary dot-file in the same folder, then rename).

    python3 -I tools/ecriture_partagee.py journal-roadmap "<avancée>" "<suite>"     # dated line on top of the log
    python3 -I tools/ecriture_partagee.py inserer <fichier> --apres "<ligne repère>" --texte "<texte>"
    python3 -I tools/ecriture_partagee.py remplacer <fichier> --ancien "<texte unique>" --nouveau "<texte>"

In Python: `from ecriture_partagee import locked_edit`, then `locked_edit(path, lambda text: changed_text)`.
The Edit tool of Claude Code already refuses a file changed since it was read; this is for scripts and quick edits.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import logging
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

LOCK_DIR = Path(os.environ.get("TASTECUT_WRITE_DIR", "/tmp/tastecut-ecriture"))
ROADMAP = Path(__file__).resolve().parent.parent / "ROADMAP.md"
LOG_HEADING = "## Journal d'avancement"

logger = logging.getLogger("ecriture_partagee")


def lock_path(path: Path) -> Path:
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    return LOCK_DIR / f"{hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:16]}.lock"


def locked_edit(path: Path, transform: Callable[[str], str]) -> bool:
    """Apply `transform` to the file's current text under its lock; True when the file changed."""
    with lock_path(path).open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = path.read_text(encoding="utf-8")
        updated = transform(current)
        if updated == current:
            return False
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temporary.write_text(updated, encoding="utf-8")
        os.replace(temporary, path)
        return True


def insert_after(anchor: str, addition: str) -> Callable[[str], str]:
    def transform(text: str) -> str:
        lines = text.split("\n")
        hits = [i for i, line in enumerate(lines) if line.strip() == anchor.strip()]
        if len(hits) != 1:
            raise SystemExit(f"repère trouvé {len(hits)} fois au lieu d'une : {anchor!r}")
        return "\n".join(lines[: hits[0] + 1] + addition.split("\n") + lines[hits[0] + 1:])
    return transform


def replace_once(old: str, new: str) -> Callable[[str], str]:
    def transform(text: str) -> str:
        if text.count(old) != 1:
            raise SystemExit(f"texte trouvé {text.count(old)} fois au lieu d'une : {old[:60]!r}")
        return text.replace(old, new)
    return transform


def roadmap_line(progress: str, next_step: str) -> Callable[[str], str]:
    """A dated row at the top of the roadmap log (rows are newest first, under the table header)."""
    row = f"| {time.strftime('%Y-%m-%d')} | {progress.replace('|', '/')} | {next_step.replace('|', '/')} |"

    def transform(text: str) -> str:
        lines = text.split("\n")
        start = lines.index(LOG_HEADING)
        header = next(i for i in range(start, len(lines)) if lines[i].startswith("| Date"))
        at = header + 1 + (lines[header + 1].startswith("| ---") if header + 1 < len(lines) else 0)
        return "\n".join(lines[:at] + [row] + lines[at:])
    return transform


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    log = sub.add_parser("journal-roadmap", help="ligne datée en tête du journal de la roadmap")
    log.add_argument("avancee")
    log.add_argument("suite")
    ins = sub.add_parser("inserer", help="insérer après une ligne repère unique")
    ins.add_argument("fichier", type=Path)
    ins.add_argument("--apres", required=True)
    ins.add_argument("--texte", required=True)
    rep = sub.add_parser("remplacer", help="remplacer un texte unique")
    rep.add_argument("fichier", type=Path)
    rep.add_argument("--ancien", required=True)
    rep.add_argument("--nouveau", required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "journal-roadmap":
        path, transform = ROADMAP, roadmap_line(args.avancee, args.suite)
    elif args.command == "inserer":
        path, transform = args.fichier, insert_after(args.apres, args.texte)
    else:
        path, transform = args.fichier, replace_once(args.ancien, args.nouveau)
    changed = locked_edit(path, transform)
    logger.info(f"{path.name} : {'écrit' if changed else 'inchangé'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
