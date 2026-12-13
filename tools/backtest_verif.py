#!/usr/bin/env python3
"""Test the adversarial verifier on past versions whose verdict the creator already gave (chantier B4, 13 December 2026).

verify_edit.py is advisory until it is shown to agree with the creator. Here each case is an old version (its plan file,
its final render, the creator's verdict: postable as it was, or sent back). The verifier gets the same brief as usual,
built without touching the project (frames taken from the old render into review/backtest-verif/<case>/, lint run
on the old plan), and is told not to read REVIEW.md, BRIEF.md nor the project's review/ folder: it is blind.

    python3 -I tools/backtest_verif.py preparer            # one consigne.md per case of review/backtest-verif/cas.json
    # Agent tool, general-purpose, fresh context, one per case: "Lis <consigne.md> et suis-la. Ne modifie aucun fichier.
    #   Réponds uniquement par le JSON demandé." Save each reply to review/backtest-verif/<case>/reponse.json
    python3 -I tools/backtest_verif.py bilan               # agreement with the creator, case by case and in total

Limit: the rules given to the verifier are today's, some written after these very versions; the test measures
whether today's verifier and rules would catch these faults, not whether the November ones would have.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from verify_edit import MAX_FRAMES, SCHEMA, TEMPLATE, rules_text  # noqa: E402

BASE = ROOT / "review/backtest-verif"
CASES = BASE / "cas.json"
BLIND = ("\n\n## Test en aveugle\n\nCe montage est une ancienne version, rejouée pour mesurer le vérificateur. "
         "Ne lis pas `REVIEW.md`, `BRIEF.md`, ni aucun fichier du dossier `review/` du projet, ni d'autre version du "
         "plan : juge seulement ce plan, ce rendu, ces images et les mots horodatés.")
EXPECTED = {"postable": "vert", "refusee": "rouge"}

logger = logging.getLogger("backtest_verif")


def duration(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         text=True, capture_output=True, check=True).stdout
    return float(out.strip())


def extract_frames(video: Path, folder: Path) -> list[Path]:
    """MAX_FRAMES images spread over the film, named like the approval frames (t0012.340.png = 12.34 s)."""
    folder.mkdir(parents=True, exist_ok=True)
    total = duration(video)
    frames = []
    for i in range(MAX_FRAMES):
        at = total * i / MAX_FRAMES
        path = folder / f"t{at:08.3f}.png"
        if not path.exists():
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{at:.3f}", "-i", str(video),
                            "-frames:v", "1", "-vf", "scale=-2:720", str(path)], check=True)
        frames.append(path)
    return frames


def lint_of(plan: Path) -> str:
    done = subprocess.run([sys.executable, "-I", str(TOOLS / "edit_lint.py"), str(plan)], capture_output=True,
                          text=True, check=False, cwd=plan.parent)
    return (done.stdout + done.stderr).strip()


def prepare(case: dict) -> Path:
    project = ROOT / "edits" / case["montage"]
    plan, render = project / case["plan"], project / case["rendu"]
    folder = BASE / case["id"]
    frames = extract_frames(render, folder / "images")
    text = (TEMPLATE.read_text(encoding="utf-8").replace("{plan}", str(plan)).replace("{render}", str(render))
            .replace("{lint}", lint_of(plan)).replace("{rules}", rules_text()))
    listing = "\n".join(f"- `{f}`" for f in frames)
    consigne = folder / "consigne.md"
    consigne.write_text(text + BLIND + f"\n\n## Images à lire avec l'outil Read, toutes, avant de conclure\n\n{listing}"
                        f"\n\n## Réponse\n\nRéponds uniquement par un objet JSON conforme à ce schéma, sans texte autour :"
                        f"\n\n```json\n{SCHEMA.read_text(encoding='utf-8')}\n```\n", encoding="utf-8")
    return consigne


def bilan(cases: list[dict]) -> list[str]:
    lines = ["| Cas | Le créateur | Vérificateur | Accord | Défauts bloquants (règle) | Motif du créateur |",
             "| --- | --- | --- | --- | --- | --- |"]
    agree = done = 0
    for case in cases:
        answer = BASE / case["id"] / "reponse.json"
        if not answer.exists():
            lines.append(f"| {case['id']} | {case['clement']} | (pas de réponse) | | | {case['motif']} |")
            continue
        verdict = json.loads(answer.read_text(encoding="utf-8"))
        blocking = [d["regle"] for d in verdict.get("defauts", []) if d.get("gravite") == "bloquant"]
        ok = verdict.get("verdict") == EXPECTED[case["clement"]]
        agree, done = agree + ok, done + 1
        lines.append(f"| {case['id']} | {case['clement']} | {verdict.get('verdict')} | {'oui' if ok else 'non'} | "
                     f"{'; '.join(blocking)[:140] or '—'} | {case['motif']} |")
    lines.append(f"\nAccord : {agree} sur {done} ({100 * agree / done:.0f} %)." if done else "\nAucune réponse.")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("preparer", "bilan"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if args.action == "preparer":
        for case in cases:
            logger.info(f"{case['id']} : {prepare(case)}")
        return 0
    report = bilan(cases)
    (BASE / "bilan.md").write_text("# Test du vérificateur sur l'historique\n\n" + "\n".join(report) + "\n", encoding="utf-8")
    for line in report:
        logger.info(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
