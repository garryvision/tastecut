#!/usr/bin/env python3
"""Build a HyperFrames composition (index.html) from a plan.json, instead of writing the HTML by hand.

The plan describes the content: shots in order, voice-over clips, a quote card, captions taken from
the word timestamps, fixed corner legends (whole film, or a span with `at_shot` and `dur`). Every start time is computed from the shot durations
and snapped to the frame grid. The format (landscape or portrait) sets sizes and positions from
the validated values of the Reels charter (vault: MONTAGE IA/1 PROCESS/Charte visuelle des Reels).
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from habillage import (IMPACT_CSS, capsule_border_tags, capsule_window_style, caption_outline_css, film_title_tags,
                       flash_tag, frame_tag, impact_tag, insert_tag, install_impact_fonts)
from mouvement import MOVE_CSS, move_tweens, wrap_move
from caption_groups import DOC_MAX_CHARS, PORTRAIT_MAX_CHARS, build_lines, caption_div, fmt, on_grid

TOOLS = Path(__file__).resolve().parent
TEMPLATES = TOOLS / "templates"
FONTS_SRC = TEMPLATES / "fonts"
LUT_DIR = "assets/luts"  # project copy of tools/templates/luts, referenced by data-color-grading
SELECT_NAME = re.compile(r"^(\d{4})-(\d+(?:\.\d+)?)-")  # assets/selects/<rush>-<source start>-<source end>.mp4

FORMATS = {
    "landscape": {"w": 1920, "h": 1080, "res": "landscape", "caption_bottom": 46, "legend_px": 22,
                  "legend_top": 96, "legend_bottom": 150, "legend_side": 110, "card_px": 76, "emphasis_px": 96},
    "portrait": {"w": 1080, "h": 1920, "res": "portrait", "caption_bottom": 440, "legend_px": 28,
                 "legend_top": 260, "legend_bottom": 260, "legend_side": 72, "card_px": 64, "emphasis_px": 104},
}
PORTRAIT_WINDOW = (9 / 16) / (16 / 9)  # share of a 16:9 frame's width kept by a 9:16 crop
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
CORNERS = {"tl": "haut gauche", "tr": "haut droite", "bl": "bas gauche", "br": "bas droite"}

logger = logging.getLogger("build_edit")


def load_look(name: str) -> dict:
    path = TEMPLATES / f"look-{name}.json"
    if not path.is_file():
        raise ValueError(f"look inconnu : {name} (attendu {path})")
    return json.loads(path.read_text(encoding="utf-8"))


def grading_attr(plan_grade: dict) -> str:
    """Legacy plans give a flat adjust dict. New plans give {"look", "adjust", "curves"}: the session's primary
    correction (measured per session and light), then the look, identical across sessions."""
    grade = json.loads((TEMPLATES / "grading-base.json").read_text(encoding="utf-8"))
    if not {"look", "adjust", "curves"} & plan_grade.keys():
        grade["adjust"].update(plan_grade)
    else:
        grade["adjust"] = {key: 0 for key in grade["adjust"]} | plan_grade.get("adjust", {})
        if "curves" in plan_grade:
            grade["curves"] = plan_grade["curves"]
        if "look" in plan_grade:
            look = load_look(plan_grade["look"])
            for key, delta in look.get("adjust_delta", {}).items():
                grade["adjust"][key] = round(grade["adjust"].get(key, 0) + delta, 4)
            if "wheels" in look:
                grade["wheels"] = look["wheels"]
            grade["details"].update(look.get("details", {}))
            if "lut" in look:
                grade["lut"] = {"src": f"{LUT_DIR}/{look['lut']['file']}", "intensity": look["lut"]["intensity"]}
    return 'data-color-grading="' + html.escape(json.dumps(grade, separators=(",", ":")), quote=True) + '"'


def source_of(src: str, media_in: float) -> tuple[str, float]:
    """Rush number and source time of a select's media time, read from the select file name."""
    m = SELECT_NAME.match(Path(src).name)
    if not m:
        raise ValueError(f"nom d'extrait illisible (attendu <rush>-<début>-<fin>.mp4) : {src}")
    return m.group(1), float(m.group(2)) + media_in


def place_shots(shots: list[dict]) -> list[dict]:
    """Start of each shot = end of the previous one. Boundaries come from the exact running time, then the grid,
    so half-frame durations do not pile up shot after shot."""
    t = 0.0
    placed = []
    for shot in shots:
        if shot.get("sync"):  # capsule: plays with the previous shot, in another window
            placed.append({**shot, "start": placed[-1]["start"], "dur": placed[-1]["dur"]})
            continue
        t -= shot.get("fondu", 0)  # a dissolve overlaps the end of the previous shot (mouvement.py)
        start, end = on_grid(t), on_grid(t + shot["dur"])
        placed.append({**shot, "start": start, "dur": on_grid(end - start)})
        t += shot["dur"]
    return placed


def mix_attrs(item: dict) -> str:
    """Volume, clip-edge fades, a volume envelope ("duck": [[t, v], ...], t from the clip's start) and a speed
    ramp ("ramp": [[t, rate], ...], overrides "rate"), as HyperFrames attributes."""
    extra = "".join(f' data-{key.replace("_", "-")}="{item[key]:g}"' for key in ("volume", "fade_in", "fade_out") if key in item)
    lanes = [{"target": target, "points": [{"t": t, "v": v} for t, v in item[key]]}
             for key, target in (("duck", "volume"), ("ramp", "rate")) if key in item]
    if lanes:
        extra += f" data-automation='{json.dumps({'version': 1, 'lanes': lanes}, separators=(',', ':'))}'"
    return extra


def shot_tag(shot: dict, grade: str) -> str:
    rate = shot.get("rate", 1)
    sound = 'data-has-audio="true"' if shot.get("audio", True) else "muted"
    extra = f' data-playback-rate="{rate:g}"' if rate != 1 and "ramp" not in shot else ""
    # HyperFrames 0.10.39 renders a clip starting at 0 s with data-fade-in silent for its whole duration
    # (measured on 14 December 2026: two December montages, -70 LUFS on their first shot)
    extra += mix_attrs({k: v for k, v in shot.items() if not (k == "fade_in" and shot.get("start", 0) <= 0)})
    styles: list[str] = []
    if "crop_x" in shot:  # 9:16 window over a 16:9 select: centre of the window, 0 = left edge, 1 = right edge
        position = (shot["crop_x"] - PORTRAIT_WINDOW / 2) / (1 - PORTRAIT_WINDOW) * 100
        styles.append(f"object-position: {min(max(position, 0), 100):.1f}% 50%")
    backdrop = ""
    if shot.get("fit") == "entier":  # 16:9 frame kept whole in a 9:16 edit (rule 2: work never cut)
        # "fond": colour around it (black by default), "marge": px left and right (the creator's test of 13 December: white,
        # light margin). The video box itself is sized: the renderer swaps the video for a frame image laid on that box
        # and drops background and padding, so the colour is a timed block behind it.
        fond = shot.get("fond", "#000000")
        if not HEX_COLOR.match(fond):
            raise ValueError(f'{shot["id"]} : fond must be #rrggbb, got {fond!r}')
        marge = int(shot.get("marge", 0))
        frame_w, frame_h = FORMATS["portrait"]["w"], FORMATS["portrait"]["h"]
        box_w = frame_w - 2 * marge
        box_h = round(box_w * 9 / 16)
        styles.append(f"inset: auto; left: {marge}px; top: {(frame_h - box_h) // 2}px; width: {box_w}px; height: {box_h}px; "
                      "object-fit: contain")
        backdrop = (f'      <div id="{shot["id"]}-fond" class="clip" data-start="{fmt(shot["start"])}" data-duration="{fmt(shot["dur"])}" '
                    f'data-track-index="0" style="position: absolute; inset: 0; background: {fond}"></div>\n')
    if "window" in shot:
        styles.append(capsule_window_style(shot["window"]))
    if "zoom" in shot and "move" not in shot:  # tighter frame from a 4K select: {"scale": 1.8, "x": 0.5, "y": 0.4}, the point that stays in place
        z = shot["zoom"]
        styles.append(f'transform: scale({z["scale"]:g}); transform-origin: {z["x"] * 100:.0f}% {z["y"] * 100:.0f}%')
    if styles:
        extra += f' style="{"; ".join(styles)}"'
    return backdrop + wrap_move(shot, f'      <!-- {html.escape(shot.get("note", ""), quote=False)} -->\n'
            f'      <video {grade} id="{shot["id"]}" class="clip take" data-start="{fmt(shot["start"])}" '
            f'data-duration="{fmt(shot["dur"])}" data-track-index="0" data-media-start="{shot["in"]:g}"{extra} '
            f'{sound} src="{shot["src"]}" playsinline preload="auto"></video>')


def anchor_time(item: dict, by_id: dict[str, dict]) -> float:
    """An overlay starts at a shot (`at_shot`, plus `offset`) or at an absolute time (`at`)."""
    if "at_shot" in item:
        return on_grid(by_id[item["at_shot"]]["start"] + item.get("offset", 0))
    return on_grid(item["at"])


def voice_tag(v: dict, by_id: dict[str, dict]) -> str:
    # data-volume always written: without it, HyperFrames 0.10.39 reads the clip at volume 0 when every shot is muted
    # (render silent at -91 dB, danse-aerographe v01, 13 December 2026); 1 is the default gain, so nothing else changes.
    return (f'      <audio id="{v["id"]}" class="clip" data-start="{fmt(anchor_time(v, by_id))}" data-duration="{fmt(on_grid(v["dur"]))}" '
            f'data-track-index="{v.get("track", 1)}" data-media-start="{v["in"]:g}"{mix_attrs({"volume": 1, **v})} src="{v["src"]}"></audio>')


def card_tag(c: dict, by_id: dict[str, dict]) -> str:
    return (f'      <div id="{c["id"]}" class="clip carte" data-start="{fmt(anchor_time(c, by_id))}" data-duration="{fmt(on_grid(c["dur"]))}" data-track-index="2">\n'
            f'        <p id="{c["id"]}-texte" class="carte-texte">{html.escape(c["text"], quote=False)}</p>\n      </div>')


def caption_segments(spec: dict, by_id: dict[str, dict]) -> list[dict]:
    """A segment names a shot (its speech, as cut) or gives rush, in, out, at explicitly (voice-over)."""
    segments = []
    for seg in spec["segments"]:
        if "shot" in seg:
            shot = by_id[seg["shot"]]
            rush, src_in = source_of(shot["src"], shot["in"])
            segments.append({"rush": rush, "in": src_in, "out": src_in + shot["dur"] * shot.get("rate", 1), "at": shot["start"],
                             **{k: seg[k] for k in ("emphasis", "quote") if k in seg}})
        else:
            segments.append({**seg, "at": anchor_time(seg, by_id)})
    return segments


def emphasize(div: str, line: tuple, next_start: float, segments: list[dict]) -> str:
    """A segment with "emphasis": true shows its words large and centred over the image (the creator, 30 October:
    the phrases that should stay with the viewer), held until the next caption or the end of the video.
    "quote": true sets them between French quotation marks."""
    start = line[0]
    for seg in segments:
        if seg.get("emphasis") and seg["at"] - 0.01 <= start < seg["at"] + seg["out"] - seg["in"]:
            div = div.replace('class="clip caption"', 'class="clip caption fort"', 1)
            div = re.sub(r'data-duration="[\d.]+"', f'data-duration="{fmt(on_grid(next_start - start))}"', div, count=1)
            if seg.get("quote"):
                div = re.sub(r'>(.*)</div>$', lambda m: f">«\u202f{m.group(1)}\u202f»</div>", div)
            return div
    return div


def title_tag(t: dict, by_id: dict[str, dict]) -> str:
    """Opening title of the « Journée » template, in the covers' style: a word, then « archive JJ mois »."""
    line = f'\n        <p class="titre-ligne">{html.escape(t["line"], quote=False)}</p>' if t.get("line") else ""
    return (f'      <div id="{t["id"]}" class="clip titre" data-start="{fmt(anchor_time(t, by_id))}" '
            f'data-duration="{fmt(on_grid(t["dur"]))}" data-track-index="2">\n'
            f'        <p class="titre-mot">{html.escape(t["text"], quote=False)}</p>{line}\n      </div>')


def legend_tags(legends: list[dict], total: float, by_id: dict[str, dict]) -> list[str]:
    """Fixed corner legends, for the whole film by default. A legend with `at_shot` (or `at`) and `dur` shows only
    for that span, e.g. the date of each filming day in a montage over several days."""
    tags = []
    for i, leg in enumerate(legends, 1):
        text = "<br>".join(html.escape(line, quote=False) for line in leg["text"].split("\n"))
        timed = "at_shot" in leg or "at" in leg
        start = anchor_time(leg, by_id) if timed else 0.0
        dur = on_grid(leg["dur"]) if timed else total
        # own "color" (#rrggbb) for one legend over a different background, e.g. the black band of a whole 16:9 frame
        style = f' style="color: {leg["color"]}"' if HEX_COLOR.match(leg.get("color", "")) else ""
        tags.append(f'      <div id="leg-{i}" class="clip legende {CORNERS[leg["corner"]]}" data-start="{fmt(start)}" '
                    f'data-duration="{fmt(dur)}" data-track-index="{2 + i}"{style}>{text}</div>')
    return tags


def caption_max_chars(plan: dict) -> int:
    """Shorter lines in 9:16 (the creator, 31 October 2026); plans built before keep theirs with "legacy_captions": true."""
    if plan.get("format") == "portrait" and not plan.get("legacy_captions"):
        return PORTRAIT_MAX_CHARS
    return DOC_MAX_CHARS


def legend_color(plan: dict) -> str:
    """Charter white by default; a dark ink (e.g. #222222) for light frames, where white drops under 2:1."""
    color = plan.get("legend_color", "#ffffff")
    if not HEX_COLOR.match(color):
        raise ValueError(f"legend_color must be #rrggbb, got {color!r}")
    return color


def render_css(fmt_spec: dict) -> str:
    css = (TEMPLATES / "edit.css").read_text(encoding="utf-8")
    for key, value in fmt_spec.items():
        css = css.replace("{" + key + "}", str(value))
    return css


def shot_grade(plan_grade: dict, shot: dict) -> dict:
    """The plan's grade with the shot's `adjust` offsets added to its primary correction."""
    adjust = dict(plan_grade.get("adjust", {}))
    for key, offset in shot["adjust"].items():
        adjust[key] = round(adjust.get(key, 0) + offset, 4)
    return {**plan_grade, "adjust": adjust}


def build_html(plan: dict) -> str:
    spec = FORMATS[plan.get("format", "landscape")]
    grade = grading_attr(plan.get("grade", {}))
    shots = place_shots(plan["shots"])
    by_id = {s["id"]: s for s in shots}
    total = on_grid(shots[-1]["start"] + shots[-1]["dur"])
    # "grade": "none" on a shot: footage already finished (e.g. a TouchDesigner export), no primary nor look
    # "adjust" on a shot: offsets added to the session's primary, to match shots of one session (exposure, whites...)
    body = [shot_tag(s, "" if s.get("grade") == "none" else grading_attr(shot_grade(plan.get("grade", {}), s)) if "adjust" in s else grade)
            for s in shots]
    body += [voice_tag(v, by_id) for v in plan.get("voice", [])]
    body += [card_tag(c, by_id) for c in plan.get("cards", [])]
    for t in plan.get("titles", []):
        body += film_title_tags(t, anchor_time(t, by_id)) if t.get("style") == "film" else [title_tag(t, by_id)]
    body += [flash_tag(f, anchor_time(f, by_id)) for f in plan.get("flashes", [])]
    body += [impact_tag(i, anchor_time(i, by_id), spec["res"]) for i in plan.get("impacts", [])]
    body += [insert_tag(i, anchor_time(i, by_id)) for i in plan.get("inserts", [])]
    if plan.get("capsule"):
        body += capsule_border_tags(total)
    if "frame" in plan:
        body.append(frame_tag(plan["frame"], total))
    body += legend_tags(plan.get("legends", []), total, by_id)
    caps = plan.get("captions")
    if caps:
        segments = caption_segments(caps, by_id)
        lines = build_lines(Path(caps["words_dir"]), caps.get("fixes", {}), segments, caps.get("style", "documentaire"),
                            caption_max_chars(plan))
        starts = [line[0] for line in lines[1:]] + [total]
        divs = [emphasize(caption_div(n, *line), line, nxt, segments) for n, (line, nxt) in enumerate(zip(lines, starts), 1)]
        body.append('      <div id="captions" data-track-kind="captions">\n'
                    + "\n".join("        " + d for d in divs) + "\n      </div>")
    page = (TEMPLATES / "edit.html").read_text(encoding="utf-8")
    return (page.replace("{res}", spec["res"]).replace("{w}", str(spec["w"])).replace("{h}", str(spec["h"]))
            .replace("{css}", render_css({**spec, "legend_color": legend_color(plan)}) + caption_outline_css(plan) + (IMPACT_CSS if plan.get("impacts") else "") + MOVE_CSS).replace("{title}", html.escape(plan.get("title", ""), quote=False))
            .replace("{total}", fmt(total)).replace("{tweens}", move_tweens(shots)).replace("{body}", "\n".join(body)))


def scaffold(project: Path, name: str) -> None:
    """Project files HyperFrames expects, and the fonts of the charter."""
    (project / "renders").mkdir(exist_ok=True)
    fonts = project / "assets/fonts"
    if not fonts.exists():
        shutil.copytree(FONTS_SRC, fonts)
    install_impact_fonts(project)  # Jost 900 for "impacts", also in projects whose fonts predate it
    shutil.copytree(TEMPLATES / "luts", project / LUT_DIR, dirs_exist_ok=True)
    for f in ("hyperframes.json", "package.json"):
        if not (project / f).exists():
            text = (TEMPLATES / f).read_text(encoding="utf-8").replace("{name}", name)
            (project / f).write_text(text, encoding="utf-8")
    if not (project / "meta.json").exists():
        (project / "meta.json").write_text(json.dumps({"id": name, "name": name}, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="plan.json, placé à la racine du projet HyperFrames")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    project = args.plan.resolve().parent
    scaffold(project, project.name)
    (project / "index.html").write_text(build_html(plan), encoding="utf-8")
    n = len(plan["shots"])
    logger.info(f"{project / 'index.html'} : {n} plan{'s' if n > 1 else ''}, format {plan.get('format', 'landscape')}")


if __name__ == "__main__":
    main()
