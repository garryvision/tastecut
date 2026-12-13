#!/usr/bin/env python3
"""Every check before the render, not after (the creator, 13 December 2026).

On 13 December a v01 was rendered two or three times before the creator saw it: the render came first, the checks found
a fault, the film was rendered again. This script runs the checks that need no render, in one go, on the plan as it
is now, and keeps the fingerprint of what it checked in review/avant-rendu.json; tools/finish_export.sh refuses to
render a project that changed since (AVANT_RENDU=0 to skip, for an old project).

    python3 -I tools/avant_rendu.py edits/<projet>/plan.json            # about 40 s
    python3 -I tools/avant_rendu.py edits/<projet>/plan.json --images   # plus each shot as a still (slow, see below)
    python3 -I tools/avant_rendu.py edits/<projet>/plan.json --etat     # called by finish_export.sh

Checks: build_edit.py when plan.json is newer than index.html; edit_lint.py (rules, opening; blocks on an error);
cut_audio_check.py (clipped words, no voice; to look at, never blocks); hyperframes check (layout, contrast, runtime;
blocks on an error; 35 s on a 13 s montage).

Then the order of a version: this check, a draft (finish_export.sh BROUILLON=1, 15 frames per second) to look at and
for verify_edit.py --render, the fixes (SON_SEUL=… when only the sound changed), and the version for the creator rendered
once. Stills from hyperframes snapshot --review are optional: measured on 13 December, 3 min 37 for 16 stills of a
13 s montage, longer than its full render (45 s), and the free memory fell under the queue's guard.

--etat: the same fingerprint as the last pass, fine. Only the sound changed since (render_cache image fingerprint):
edit_lint and cut_audio_check run again. The image changed: refused, run the check again.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from render_cache import fingerprint  # noqa: E402

HF_VERSION = (TOOLS / "templates/hyperframes-version.txt").read_text(encoding="utf-8").strip()
STATE = "review/avant-rendu.json"
IMAGES = "review/avant-rendu-images"

logger = logging.getLogger("avant_rendu")


def run(label: str, command: list[str], cwd: Path) -> int:
    logger.info(f"— {label}")
    return subprocess.run(command, cwd=cwd).returncode


def heavy(label: str, command: list[str], cwd: Path) -> int:
    """A browser step through the machine queue (light lane)."""
    return run(label, [sys.executable, "-I", str(TOOLS / "heavy.py"), "--voie", "leger", "--label", label, "--"]
               + command, cwd)


def plan_checks(plan: Path) -> bool:
    """edit_lint blocks on an error; cut_audio_check only reports."""
    project = plan.parent
    if run("règles du plan et ouverture (edit_lint)", [sys.executable, "-I", str(TOOLS / "edit_lint.py"), plan.name],
           project) != 0:
        logger.error("ERREUR plan refusé par edit_lint : corriger plan.json")
        return False
    if run("mots coupés et passages sans voix (cut_audio_check)",
           [sys.executable, "-I", str(TOOLS / "cut_audio_check.py"), plan.name], project) != 0:
        logger.warning("À REGARDER ci-dessus avant de rendre (ne bloque pas)")
    return True


def full_pass(plan: Path, images: bool) -> int:
    project = plan.parent
    index = project / "index.html"
    if not index.exists() or plan.stat().st_mtime > index.stat().st_mtime:
        if run("index.html régénéré depuis plan.json", [sys.executable, "-I", str(TOOLS / "build_edit.py"), plan.name],
               project) != 0:
            return 1
    if not plan_checks(plan):
        return 1
    name = project.name
    npx = ["npx", "--yes", f"hyperframes@{HF_VERSION}"]
    if heavy(f"controle {name}", npx + ["check", "."], project) != 0:  # once failed for nothing on a fresh folder
        logger.warning("hyperframes check en échec : second essai")
        if heavy(f"controle {name}", npx + ["check", "."], project) != 0:
            logger.error("ERREUR hyperframes check : corriger avant de rendre")
            return 1
    if images:  # the stills are written even when the browser is slow to close (exit code 1): judge by the files
        heavy(f"snapshots avant-rendu {name}", npx + ["snapshot", ".", "--review", "-o", IMAGES], project)
        if not list((project / IMAGES).glob("*.png")):
            logger.error("ERREUR images de contrôle impossibles")
            return 1
        logger.info(f"images à regarder : {project / IMAGES}")
    save(project)
    logger.info("contrôle avant rendu fait : brouillon (BROUILLON=1) ou rendu possible")
    return 0


def load(project: Path) -> dict:
    path = project / STATE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(project: Path) -> None:
    path = project / STATE
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"empreinte": fingerprint(project), "image": fingerprint(project, image=True),
                                "controle": time.time()}, indent=1), encoding="utf-8")


def state(plan: Path) -> int:
    project = plan.parent
    known = load(project)
    if known.get("empreinte") == fingerprint(project):
        logger.info("contrôle avant rendu à jour")
        return 0
    if known.get("image") and known["image"] == fingerprint(project, image=True):
        logger.info("seul le son a changé depuis le contrôle : règles et son vérifiés à nouveau")
        if not plan_checks(plan):
            return 1
        save(project)
        return 0
    logger.error(f"ERREUR le montage a changé depuis le dernier contrôle (ou n'en a jamais eu) : lancer\n"
                 f"  python3 -I tools/avant_rendu.py {plan}\n(AVANT_RENDU=0 pour un ancien montage)")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("plan", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--images", action="store_true", help="aussi chaque plan en image fixe (lent)")
    group.add_argument("--etat", action="store_true", help="vérifier que le contrôle est à jour (finish_export.sh)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    plan = args.plan.resolve()
    if not plan.is_file():
        parser.error(f"plan introuvable : {plan}")
    return state(plan) if args.etat else full_pass(plan, images=args.images)


if __name__ == "__main__":
    sys.exit(main())
