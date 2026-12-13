#!/usr/bin/env python3
"""Prepare one editing brief per montage and open a fresh Claude discussion for it in VS Code.

    python3 -I tools/brief.py new 2026-11-08-mon-reel      # create edits/<slug>/BRIEF.md from the template
    python3 -I tools/brief.py prompt 2026-11-08-mon-reel   # show the opening message, to paste by hand
    python3 -I tools/brief.py open 2026-11-08-mon-reel     # new VS Code tab with that message ready to send

`prompt` and `open` refuse a brief that still contains the template's placeholder.

Two montages at once at most (the creator, 13 December 2026): on 13 December, up to nine montages side by side waited 4 h 10 in
the queue for 5 h of work, with 11 to 14 GB of swap. `open` refuses a third montage worked on in the last
ACTIVE_HOURS (statut « en cours », a file of the folder changed); `--force` opens it anyway. Over MAX_PENDING
montages « en cours », it also lists them: finish or close those before opening more.
"""
import argparse
import json
import time
import logging
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
EDITS = ROOT / "edits"
TEMPLATES = ROOT / "tools" / "templates"
SLUG_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(-[a-z0-9]+)*")
PLACEHOLDER = "À REMPLIR"
VSCODE_OPEN_URI = "vscode://anthropic.claude-code/open"
OPENING_MESSAGE = (
    "Montage {slug}. Cette discussion ne porte que sur cette vidéo. "
    "Lis edits/{slug}/BRIEF.md et applique les règles de CLAUDE.md. "
    "Le preset nommé dans le brief est un point de départ (tools/templates/presets.json) : "
    "reporte-le dans l'en-tête du REVIEW.md, et dis-moi si la matière en appelle un autre. "
    "Regarde d'abord la matière indiquée, puis résume-moi en quelques lignes ce que tu comptes monter, "
    "et ce qui contredit le brief s'il y en a, avant de couper."
)

MAX_ACTIVE = 2              # montages worked on side by side (the creator, 13 December 2026)
ACTIVE_HOURS = 24           # a montage touched within this delay counts as being worked on
MAX_PENDING = 6             # beyond this many « en cours », finish before opening more
WATCHED = ("plan.json", "REVIEW.md", "BRIEF.md", "index.html", "renders", "assets/selects")

logger = logging.getLogger("brief")


def brief_path(slug: str) -> Path:
    return EDITS / slug / "BRIEF.md"


def scaffold_project(project: Path, slug: str) -> None:
    """Create the minimal files import_selects.py needs; build_edit.py keeps existing ones."""
    project.mkdir(parents=True, exist_ok=True)
    for filename in ("hyperframes.json", "package.json"):
        target = project / filename
        if not target.exists():
            text = (TEMPLATES / filename).read_text(encoding="utf-8").replace("{name}", slug)
            target.write_text(text, encoding="utf-8")
    meta = project / "meta.json"
    if not meta.exists():
        meta.write_text(json.dumps({"id": slug, "name": slug}, indent=2), encoding="utf-8")


def create_brief(slug: str) -> int:
    path = brief_path(slug)
    if path.exists():
        logger.error("Le brief existe déjà, rien n'est écrasé : %s", path)
        return 1
    scaffold_project(path.parent, slug)
    template = (TEMPLATES / "brief.md").read_text(encoding="utf-8")
    path.write_text(template.replace("{name}", slug), encoding="utf-8")
    logger.info("Brief créé : %s", path)
    return 0


def ready_message(slug: str) -> str | None:
    """Return the opening message, or None when the brief is missing or unfinished."""
    path = brief_path(slug)
    if not path.exists():
        logger.error("Pas de brief pour ce montage : %s", path)
        return None
    if PLACEHOLDER in path.read_text(encoding="utf-8"):
        logger.error("Brief incomplet, il reste « %s » dans %s", PLACEHOLDER, path)
        return None
    return OPENING_MESSAGE.format(slug=slug)


def in_progress() -> list[tuple[str, float]]:
    """Montages whose REVIEW.md says « en cours », with the time of their last change."""
    out = []
    for review in EDITS.glob("*/REVIEW.md"):
        head = re.match(r"---\n(.*?)\n---", review.read_text(encoding="utf-8"), re.S)
        if not head or not re.search(r"^statut:\s*en cours\s*$", head.group(1), re.M):
            continue
        times = [(review.parent / name).stat().st_mtime for name in WATCHED if (review.parent / name).exists()]
        out.append((review.parent.name, max(times)))
    return sorted(out, key=lambda item: -item[1])


def room_for(slug: str, force: bool) -> bool:
    """False when MAX_ACTIVE other montages were worked on in the last ACTIVE_HOURS (unless forced)."""
    pending = [(name, ts) for name, ts in in_progress() if name != slug]
    active = [name for name, ts in pending if time.time() - ts < ACTIVE_HOURS * 3600]
    if len(pending) > MAX_PENDING:
        logger.warning("%d montages en cours : les finir ou les clore avant d'en ouvrir d'autres :\n  %s",
                       len(pending), "\n  ".join(name for name, _ in pending))
    if len(active) >= MAX_ACTIVE and not force:
        logger.error("Déjà %d montages en travail depuis %d h (%s) : au plus %d en même temps. "
                     "Finir l'un d'eux, ou --force.", len(active), ACTIVE_HOURS, ", ".join(active), MAX_ACTIVE)
        return False
    return True


def open_discussion(message: str) -> int:
    """Bring this workspace's window forward, then open a Claude tab with the message prefilled."""
    try:
        subprocess.run(["code", str(ROOT)], check=True, timeout=30)
        subprocess.run(["open", f"{VSCODE_OPEN_URI}?prompt={quote(message)}"], check=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        logger.error("Ouverture impossible (%s). Message à coller :\n%s", error, message)
        return 1
    logger.info("Nouvelle discussion ouverte dans VS Code, message prêt à envoyer.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("new", "prompt", "open"))
    parser.add_argument("slug", help="dossier du montage dans edits/, par exemple 2026-11-08-mon-reel")
    parser.add_argument("--force", action="store_true", help="ouvrir même si deux montages sont déjà en travail")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if not SLUG_PATTERN.fullmatch(args.slug):
        parser.error("le nom doit ressembler à 2026-11-08-mon-reel")
    if args.action == "new":
        return create_brief(args.slug)
    message = ready_message(args.slug)
    if message is None:
        return 1
    if args.action == "prompt":
        logger.info("%s", message)
        return 0
    if not room_for(args.slug, args.force):
        return 1
    return open_discussion(message)


if __name__ == "__main__":
    sys.exit(main())
