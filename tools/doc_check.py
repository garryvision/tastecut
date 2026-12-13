#!/usr/bin/env python3
"""Flag editing documentation that was not written as the work happened. Never blocks an export.

Checks: CLAUDE.md still imports AGENTS.md, every Python tool has a docstring, the roadmap registry is fresh,
each final render is recorded in its REVIEW.md, and the roadmap log is as recent as the latest REVIEW.md.
The rules themselves live in the vault index, section « Règles de documentation ».

The registry is rewritten on each run. --hook is the Claude Code Stop hook: gaps go back to Claude once per turn.

    python3 -I tools/doc_check.py [--hook]
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from presets import catalogue_problems
from registre import front_matter, tracked

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
EDITS = ROOT / "edits"
ROADMAP = Path(__file__).resolve().parent.parent / "ROADMAP.md"
IMPORT_LINE = "@AGENTS.md"
JOURNAL_HEADING = "## Journal d'avancement"
JOURNAL_DATE = re.compile(r"^\| (\d{4}-\d{2}-\d{2}) \|", re.M)
FINAL_RENDER_GLOB = "renders/*-final.mp4"
VERSION_IN_NAME = re.compile(r"v\d{2}")
HOOK_INSTRUCTION = ("Documentation en retard. Corrige ces points avant de terminer, selon la table « Règles de documentation » "
                    "de docs/explanation/the-loop.md ; si un point ne peut pas être renseigné, dis-le au créateur :")
REGISTRE_TIMEOUT_S = 60

logger = logging.getLogger("doc_check")


def agent_instructions_problems() -> list[str]:
    if IMPORT_LINE in (ROOT / "CLAUDE.md").read_text(encoding="utf-8"):
        return []
    return [f"CLAUDE.md n'importe plus {IMPORT_LINE} : les consignes risquent d'être en double"]


def tool_docstring_problems() -> list[str]:
    problems = []
    for script in sorted(TOOLS.glob("*.py")):
        tree = ast.parse(script.read_text(encoding="utf-8"))
        if not ast.get_docstring(tree):
            problems.append(f"{script.name} : pas de docstring, son usage n'est écrit nulle part")
    return problems


def registry_problems() -> list[str]:
    """Rewrite the roadmap registry from the REVIEW.md headers, then report what could not be computed."""
    subprocess.run(
        [sys.executable, "-I", str(TOOLS / "registre.py")],
        capture_output=True, text=True, timeout=REGISTRE_TIMEOUT_S, check=False,
    )
    result = subprocess.run(
        [sys.executable, "-I", str(TOOLS / "registre.py"), "--check"],
        capture_output=True, text=True, timeout=REGISTRE_TIMEOUT_S, check=False,
    )
    return [] if result.returncode == 0 else [f"registre périmé : {(result.stdout + result.stderr).strip()}"]


def unrecorded_render_problems() -> list[str]:
    problems = []
    for review in sorted(EDITS.glob("*/REVIEW.md")):
        renders = list(review.parent.glob(FINAL_RENDER_GLOB))
        if not renders:
            continue
        newest = max(renders, key=lambda path: path.stat().st_mtime)
        version = VERSION_IN_NAME.search(newest.name)
        if version and version.group(0) not in review.read_text(encoding="utf-8"):
            problems.append(f"{review.parent.name} : {version.group(0)} rendue mais absente de REVIEW.md")
    return problems


def preset_problems() -> list[str]:
    missing = []
    for review in sorted(EDITS.glob("*/REVIEW.md")):
        meta = front_matter(review)
        if meta is not None and tracked(review.parent) and not meta.get("preset"):
            missing.append(f"{review.parent.name} : pas de preset dans l'en-tête du REVIEW.md")
    return missing


def journal_problems() -> list[str]:
    reviews = list(EDITS.glob("*/REVIEW.md"))
    if not reviews or not ROADMAP.exists():
        return []
    journal = ROADMAP.read_text(encoding="utf-8").partition(JOURNAL_HEADING)[2]
    dates = JOURNAL_DATE.findall(journal)
    if not dates:
        return ["roadmap : journal d'avancement introuvable"]
    last_review = dt.date.fromtimestamp(max(path.stat().st_mtime for path in reviews))
    if last_review.isoformat() > max(dates):
        return [f"roadmap : journal arrêté au {max(dates)}, un REVIEW.md date du {last_review}"]
    return []


def hyperframes_pin_problems() -> list[str]:
    """The npm scripts cannot read tools/templates/hyperframes-version.txt: their pins must say the same version."""
    version = (ROOT / "tools/templates/hyperframes-version.txt").read_text(encoding="utf-8").strip()
    return [f"{path} n'épingle pas hyperframes@{version} (tools/templates/hyperframes-version.txt)"
            for path in ("package.json", "tools/templates/package.json")
            if f"hyperframes@{version}" not in (ROOT / path).read_text(encoding="utf-8")]


def stop_hook_already_active() -> bool:
    """True when Claude is already answering this hook's feedback: asking again would loop forever."""
    try:
        return bool(json.load(sys.stdin).get("stop_hook_active"))
    except json.JSONDecodeError:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hook", action="store_true", help="mode hook Stop de Claude Code : renvoie les manques à Claude")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.hook and stop_hook_already_active():
        return 0
    checks = (catalogue_problems, agent_instructions_problems, tool_docstring_problems, registry_problems,
              unrecorded_render_problems, preset_problems, journal_problems, hyperframes_pin_problems)
    problems = [problem for check in checks for problem in check()]
    if args.hook:
        if problems:
            reason = f"{HOOK_INSTRUCTION}\n" + "\n".join(f"- {problem}" for problem in problems)
            sys.stdout.write(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
        return 0
    for problem in problems:
        logger.warning("À DOCUMENTER  %s", problem)
    if not problems:
        logger.info("Documentation à jour.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
