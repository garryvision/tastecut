#!/usr/bin/env python3
"""Adversarial check of a montage by Claude, in a fresh context, before the creator sees it.

The agent that cut a montage keeps the assumptions that produced its mistakes; asking it to double-check
is two optimists agreeing. This script hands a headless `claude -p` only the plan, the render, the approval
frames, the lint output and the creator's rules, with one job: find the reasons to reject. It may only read files
and probe media (Read, Glob, Grep, ffprobe, ffmpeg); it repairs nothing. Its verdict lands in
<project>/review/verification.json; a red verdict exits 1.

    python3 -I tools/verify_edit.py edits/<projet>/plan.json [--render renders/x.mp4]

Inside a Claude Code discussion a nested `claude -p` is refused, so the check runs in two steps:

    python3 -I tools/verify_edit.py edits/<projet>/plan.json            # writes review/verification-consigne.md
    # Agent tool, general-purpose, fresh context: "Lis <consigne> et suis-la. Ne modifie aucun fichier.
    #   Réponds uniquement par le JSON demandé." Save its JSON reply to review/verification-reponse.json, then:
    python3 -I tools/verify_edit.py edits/<projet>/plan.json --record edits/<projet>/review/verification-reponse.json

Idea from « Harness Engineering » (LunarResearcher) and « Loop and graph » (hanakoxbt), 1 November 2026.
Codex until 12 December 2026, Claude since.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
TEMPLATE = TOOLS / "templates/verifier.md"
SCHEMA = TOOLS / "templates/verifier-schema.json"
RULES_NOTE = (Path(__file__).resolve().parent.parent / "profile" / "RULES.md")
RULES_HEADING = "## Rules"
MAX_FRAMES = 12              # images attached to the prompt; beyond that, evenly sampled (24 until 8 November 2026)
EFFORT = "medium"            # a rule check against evidence; "high" until 8 November 2026
MODEL = "opus"
VERIFIER_TIMEOUT_S = 900
VERIFIER_TOOLS = "Read Glob Grep Bash(ffprobe:*) Bash(ffmpeg:*)"

logger = logging.getLogger("verify_edit")


def rules_text() -> str:
    text = RULES_NOTE.read_text(encoding="utf-8")
    start = text.index(RULES_HEADING)
    end = text.find("\n## ", start + len(RULES_HEADING))
    return text[start + len(RULES_HEADING):end].strip()


def latest_render(project: Path) -> Path:
    renders = sorted((project / "renders").glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    if not renders:
        raise SystemExit(f"aucun rendu dans {project / 'renders'} : passer --render")
    return renders[-1]


def approval_frames(plan: Path) -> list[Path]:
    folder = plan.parent / "review/approbation"
    if not any(folder.glob("t*.png")):
        subprocess.run([sys.executable, "-I", str(TOOLS / "approval_sheet.py"), str(plan), "--no-open"], check=True)
    frames = sorted(folder.glob("t*.png"))
    if frames and min(p.stat().st_mtime for p in frames) < plan.stat().st_mtime:  # stale frames gave false alarms
        for stale in frames:  # new frames are named after other instants: keep none of the old version
            stale.unlink()
        subprocess.run([sys.executable, "-I", str(TOOLS / "approval_sheet.py"), str(plan), "--no-open"], check=True)
        frames = sorted(folder.glob("t*.png"))
    if len(frames) > MAX_FRAMES:
        step = len(frames) / MAX_FRAMES
        frames = [frames[int(i * step)] for i in range(MAX_FRAMES)]
    return frames


def lint_output(plan: Path) -> str:
    done = subprocess.run([sys.executable, "-I", str(TOOLS / "edit_lint.py"), str(plan)],
                          capture_output=True, text=True, check=False)
    return (done.stdout + done.stderr).strip()


def prompt(plan: Path, render: Path) -> str:
    return (TEMPLATE.read_text(encoding="utf-8")
            .replace("{plan}", str(plan)).replace("{render}", str(render))
            .replace("{lint}", lint_output(plan)).replace("{rules}", rules_text()) + accepted_text(plan))


def accepted_text(plan: Path) -> str:
    """Choices the creator asked for or approved ("verif_acceptes" in plan.json): not to be reported again."""
    items = json.loads(plan.read_text(encoding="utf-8")).get("verif_acceptes", [])
    return "\n\nChoix décidés par le créateur, à ne pas signaler :\n" + "\n".join(f"- {i}" for i in items) if items else ""


def fingerprint(plan: Path, render: Path) -> str:
    return hashlib.sha256(plan.read_bytes() + str(render.stat().st_mtime).encode()).hexdigest()


def frames_text(frames: list[Path]) -> str:
    listing = "\n".join(f"- `{f}`" for f in frames)
    return f"\n\n## Images à lire avec l'outil Read, toutes, avant de conclure\n\n{listing}"


def write_brief(text: str, frames: list[Path], project: Path) -> Path:
    """Instructions for a fresh Claude Code subagent, when this script runs inside a discussion."""
    brief = project / "review/verification-consigne.md"
    schema = SCHEMA.read_text(encoding="utf-8")
    brief.write_text(text + frames_text(frames) + "\n\n## Réponse\n\nRéponds uniquement par un objet JSON conforme à ce "
                     f"schéma, sans texte autour :\n\n```json\n{schema}\n```\n", encoding="utf-8")
    return brief


def check_verdict(verdict: dict) -> dict:
    missing = {"verdict", "defauts", "non_verifie"} - verdict.keys()
    if missing or verdict["verdict"] not in ("rouge", "vert"):
        raise SystemExit(f"verdict invalide (clés manquantes : {sorted(missing)}, verdict : {verdict.get('verdict')})")
    return verdict


def run_verifier(text: str, frames: list[Path]) -> dict:
    cmd = ["claude", "-p", "--model", MODEL, "--effort", EFFORT, "--output-format", "json",
           "--json-schema", SCHEMA.read_text(encoding="utf-8"), "--no-session-persistence",
           "--permission-mode", "dontAsk", "--allowedTools", VERIFIER_TOOLS]
    try:
        done = subprocess.run(cmd, input=text + frames_text(frames), text=True, check=True,
                              timeout=VERIFIER_TIMEOUT_S, capture_output=True, cwd=ROOT)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
        tail = (e.stderr or "")[-2000:] if isinstance(e.stderr, str) else ""
        logger.exception(f"Le vérificateur n'a pas rendu de verdict : {e}\n{tail}")
        raise SystemExit(2) from e
    envelope = json.loads(done.stdout)
    verdict = envelope.get("structured_output")
    if verdict is None:
        result = envelope.get("result", "")
        verdict = json.loads(result[result.find("{"):result.rfind("}") + 1])
    return verdict


def report(verdict: dict) -> None:
    logger.info(f"verdict : {verdict['verdict'].upper()}")
    for d in sorted(verdict["defauts"], key=lambda d: (d["gravite"] != "bloquant", d["moment_s"])):
        logger.info(f"{d['gravite']:11} {d['regle']:10} {d['moment_s']:6.2f} s  {d['plan']} : {d['preuve']}")
    for item in verdict["non_verifie"]:
        logger.info(f"non vérifié  {item}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--render", type=Path, help="MP4 à vérifier (défaut : le plus récent de renders/)")
    parser.add_argument("--force", action="store_true", help="revérifier un plan et un rendu inchangés")
    parser.add_argument("--record", type=Path, help="JSON rendu par le sous-agent : l'enregistrer comme verdict")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    plan = args.plan.resolve()
    render = (args.render or latest_render(plan.parent)).resolve()
    out = plan.parent / "review/verification.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    mark = fingerprint(plan, render)
    if out.exists() and not args.force and json.loads(out.read_text(encoding="utf-8")).get("empreinte") == mark:
        logger.info("plan et rendu inchangés depuis le dernier verdict : vérificateur non relancé (--force pour relancer)")
        report(json.loads(out.read_text(encoding="utf-8")))
        return
    if args.record:
        raw = args.record.read_text(encoding="utf-8")
        verdict = check_verdict(json.loads(raw[raw.find("{"):raw.rfind("}") + 1]))
    elif os.environ.get("CLAUDECODE"):
        brief = write_brief(prompt(plan, render), approval_frames(plan), plan.parent)
        logger.info(f"Discussion Claude Code : consigne écrite dans {brief}. Lance un sous-agent neuf (Agent, "
                    "general-purpose) : « Lis cette consigne et suis-la. Ne modifie aucun fichier. Réponds uniquement "
                    "par le JSON demandé. » Enregistre sa réponse dans review/verification-reponse.json, puis relance "
                    "ce script avec --record review/verification-reponse.json.")
        return
    else:
        frames = approval_frames(plan)
        logger.info(f"Claude ({MODEL}) vérifie {render.name} ({len(frames)} images), contexte neuf, lecture seule")
        verdict = check_verdict(run_verifier(prompt(plan, render), frames))
    verdict["rendu"] = str(render)
    verdict["empreinte"] = mark
    out.write_text(json.dumps(verdict, ensure_ascii=False, indent=2), encoding="utf-8")
    report(verdict)
    sys.exit(1 if verdict["verdict"] == "rouge" else 0)


if __name__ == "__main__":
    main()
