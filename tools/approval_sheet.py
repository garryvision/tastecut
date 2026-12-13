#!/usr/bin/env python3
"""Approval sheet: one page that shows a montage at the moments that matter, before the slow render.

From plan.json: the opening frame, a frame just after every cut (when the eye reads the new shot),
each quote card, and the end. Frames come from `hyperframes snapshot`,
no render needed. The page has a « à corriger » box and a note per frame, and a button that copies
the corrections as a list to paste back to Claude Code. Idea taken from ghost-editor's approval gate.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from build_edit import anchor_time, place_shots
from caption_groups import fmt

# one pinned version for every tool (12 December 2026: 0.8.206 → 0.10.39, renders compared identical on two edits)
HF_VERSION = (Path(__file__).resolve().parent / "templates" / "hyperframes-version.txt").read_text(encoding="utf-8").strip()
HF = ["npx", "--yes", f"hyperframes@{HF_VERSION}"]
OPEN_AT = 0.05
AFTER_CUT_S = 0.12      # just after the cut, once the new shot is on screen
END_BEFORE_S = 0.10
MERGE_S = 0.30          # two moments closer than this become one frame
FRAME_NAME = re.compile(r"frame-\d+-at-([\d.]+)s\.png$")

logger = logging.getLogger("approval_sheet")


def moments(plan: dict) -> list[tuple[float, str, str]]:
    """(time, shot id, why this frame), sorted, close moments merged."""
    shots = place_shots(plan["shots"])
    total = shots[-1]["start"] + shots[-1]["dur"]
    raw = [(OPEN_AT, shots[0]["id"], "ouverture")]
    raw += [(s["start"] + AFTER_CUT_S, s["id"], "après la coupe") for s in shots[1:]]
    by_id = {s["id"]: s for s in shots}
    raw += [(anchor_time(c, by_id) + MERGE_S + AFTER_CUT_S, c.get("at_shot", c["id"]), "carte") for c in plan.get("cards", [])]
    raw.append((total - END_BEFORE_S, shots[-1]["id"], "fin"))
    merged: list[tuple[float, str, str]] = []
    for t, sid, why in sorted(raw):
        if merged and t - merged[-1][0] < MERGE_S:
            continue
        merged.append((round(t, 3), sid, why))
    return merged


def snapshot(project: Path, times: list[float], dest: Path) -> dict[float, Path]:
    before = set((project / ".hyperframes/artifacts/snapshots").glob("*")) if (project / ".hyperframes").exists() else set()
    subprocess.run(HF + ["snapshot", "--at", ",".join(f"{t:g}" for t in times)], cwd=project, check=True, capture_output=True)
    new = [d for d in (project / ".hyperframes/artifacts/snapshots").glob("*") if d not in before]
    frames = {}
    dest.mkdir(parents=True, exist_ok=True)
    for f in max(new, key=lambda d: d.stat().st_mtime).glob("frame-*.png"):
        m = FRAME_NAME.search(f.name)
        if m:
            target = dest / f"t{float(m.group(1)):08.3f}.png"
            shutil.copy2(f, target)
            frames[round(float(m.group(1)), 3)] = target
    return frames


def card(t: float, sid: str, why: str, note: str, img: str) -> str:
    return f'''    <article class="card" data-t="{fmt(t)}" data-shot="{html.escape(sid)}">
      <img src="{img}" alt="{html.escape(sid)} à {fmt(t)} s" loading="lazy">
      <div class="meta"><span class="t">{t:.2f} s</span> <b>{html.escape(sid)}</b> · {why}</div>
      <p class="why">{html.escape(note)}</p>
      <label><input type="checkbox" class="flag"> à corriger</label>
      <textarea class="note" placeholder="ce qui ne va pas"></textarea>
    </article>'''


def build_page(plan: dict, project: Path, frames: dict[float, Path], items: list[tuple[float, str, str]]) -> str:
    notes = {s["id"]: s.get("note", "") for s in plan["shots"]}
    cards = []
    for t, sid, why in items:
        img = min(frames, key=lambda k: abs(k - t))
        cards.append(card(t, sid, why, notes.get(sid, ""), "approbation/" + frames[img].name))
    page = (Path(__file__).resolve().parent / "templates/approval.html").read_text(encoding="utf-8")
    title = html.escape(plan.get("title") or project.name)
    return page.replace("{title}", title).replace("{project}", html.escape(project.name)).replace("{cards}", "\n".join(cards))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    project = args.plan.resolve().parent
    items = moments(plan)
    frames = snapshot(project, [t for t, _, _ in items], project / "review/approbation")
    out = project / "review/approbation.html"
    out.write_text(build_page(plan, project, frames, items), encoding="utf-8")
    logger.info(f"{out} : {len(items)} images")
    if not args.no_open:
        subprocess.run(["open", str(out)], check=False)


if __name__ == "__main__":
    main()
