#!/usr/bin/env python3
"""Editing table for the creator: the finished video above tracks of rectangles, like a video editor.

One rectangle per shot (with its image), per spoken passage, per room tone and per caption. A click goes
to that moment and opens a note; one button copies every note, to paste back to Claude Code.

    python3 -I tools/timeline_review.py edits/<project>/plan.json [--render renders/x-final.mp4] [--no-open]
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from build_edit import anchor_time, place_shots

TEMPLATE = Path(__file__).resolve().parent / "templates/timeline.html"
THUMB_HEIGHT = 112
CAPTION = re.compile(r'<div[^>]*class="clip caption[^"]*"[^>]*data-start="([\d.]+)"[^>]*data-duration="([\d.]+)"[^>]*>(.*?)</div>', re.S)
TAG = re.compile(r"<[^>]+>")

logger = logging.getLogger("timeline_review")


def captions(index: Path) -> list[dict]:
    """Captions as they were built, read from the generated composition."""
    found = CAPTION.findall(index.read_text(encoding="utf-8"))
    return [{"start": float(s), "dur": float(d), "label": html.unescape(TAG.sub("", t)).strip()} for s, d, t in found]


def spoken_text(caps: list[dict], start: float, dur: float) -> str:
    """The words heard during a clip, from the captions that start inside it."""
    return " ".join(c["label"] for c in caps if start - 0.05 <= c["start"] < start + dur)


def thumbnail(render: Path, at: float, target: Path) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{at:.3f}", "-i", str(render), "-frames:v", "1",
                    "-vf", f"scale=-2:{THUMB_HEIGHT}", "-q:v", "4", "-y", str(target)], check=True)


def shot_clips(shots: list[dict], render: Path, folder: Path) -> list[dict]:
    clips = []
    for n, shot in enumerate(shots, 1):
        name = f"plan-{n:02d}.jpg"
        thumbnail(render, shot["start"] + shot["dur"] / 2, folder / name)
        speed = "accéléré" if "ramp" in shot or re.search(r"-x\d+\.mp4$", shot["src"]) else "vitesse réelle"
        clips.append({"start": shot["start"], "dur": shot["dur"], "label": f"Plan {n}", "thumb": f"{folder.name}/{name}",
                      "detail": shot.get("note", ""), "source": Path(shot["src"]).stem, "speed": speed})
    return clips


def sound_clips(plan: dict, shots: list[dict], caps: list[dict]) -> tuple[list[dict], list[dict]]:
    """(voice, room tone). A shot that keeps its sound is voice; separate tracks are voice-over or ambiance."""
    by_id = {s["id"]: s for s in shots}
    voice = [{"start": s["start"], "dur": s["dur"], "label": spoken_text(caps, s["start"], s["dur"]) or "son du plan",
              "source": Path(s["src"]).stem} for s in shots if s.get("audio", True)]
    ambiance = []
    for v in plan.get("voice", []):
        start = anchor_time(v, by_id)
        if "ambiance" in v["src"]:
            ambiance.append({"start": start, "dur": v["dur"], "label": "Ambiance de la pièce", "source": Path(v["src"]).stem})
        else:
            voice.append({"start": start, "dur": v["dur"], "label": spoken_text(caps, start, v["dur"]) or "voix", "source": Path(v["src"]).stem})
    return sorted(voice, key=lambda c: c["start"]), ambiance


def table_data(plan: dict, project: Path, render: Path, folder: Path) -> dict:
    shots = place_shots(plan["shots"])
    caps = captions(project / "index.html")
    voice, ambiance = sound_clips(plan, shots, caps)
    tracks = [{"id": "plans", "name": "Plans", "clips": shot_clips(shots, render, folder)},
              {"id": "voix", "name": "Voix", "clips": voice}]
    if ambiance:
        tracks.append({"id": "ambiance", "name": "Ambiance", "clips": ambiance})
    tracks.append({"id": "soustitres", "name": "Sous-titres", "clips": caps})
    return {"title": plan.get("title") or project.name, "project": project.name, "render": render.name,
            "video": f"../renders/{render.name}", "total": shots[-1]["start"] + shots[-1]["dur"], "tracks": tracks}


def latest_render(project: Path) -> Path:
    renders = sorted((project / "renders").glob("*-final.mp4"), key=lambda p: p.stat().st_mtime)
    if not renders:
        raise SystemExit(f"aucun rendu final dans {project / 'renders'}")
    return renders[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("plan", type=Path)
    parser.add_argument("--render", type=Path)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    project = args.plan.resolve().parent
    render = args.render.resolve() if args.render else latest_render(project)
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    folder = project / "review" / "table-images"
    folder.mkdir(parents=True, exist_ok=True)
    data = json.dumps(table_data(plan, project, render, folder), ensure_ascii=False).replace("</", "<\\/")
    out = project / "review" / "table-de-montage.html"
    out.write_text(TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/null", data), encoding="utf-8")
    logger.info(f"{out} : {render.name}")
    if not args.no_open:
        subprocess.run(["open", str(out)], check=False)


if __name__ == "__main__":
    main()
