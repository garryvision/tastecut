#!/usr/bin/env python3
"""Film dressing used by build_edit.py, after the creator's « frames of the day » (June 2026).

In plan.json:
    "titles": [{"id": "t", "style": "film", "at_shot": "a", "offset": 0.3, "dur": 2.1, "step": 0.35, "lift": 0.12, "text": "..."}]
        a title written word by word; "lift" raises it by that share of the frame height, to leave a bright area.
    "frame": {"px": 18, "color": "#ffffff"}
        a thin border over the whole film.
    "flashes": [{"id": "f", "src": "assets/flash/x.mp4", "at_shot": "b", "offset": -0.5, "dur": 1.1}]
        a film burn laid over the image in screen mode: its dark parts vanish, its light adds to the shot.
    "capsule": true, with a "window" (0 top, 1 middle, 2 bottom) on each shot and "sync": true on the shots that start
        with the previous one: three uncropped 16:9 windows stacked in a 9:16 frame (charter, « Capsule »), a thin white border on each.
    "impacts": [{"id": "i", "text": "épuisé", "at_shot": "a", "offset": 2.5, "dur": 1.8, "px": 340, "veil": 0.3}]
        one word in thick type (Jost 900, OFL) across the frame, in capitals; "veil" darkens the image behind it
        (0 to 1). Asked by the creator on 12 November 2026 for « deux heures de résine »: hypothesis, not in the charter.
    "inserts": [{"id": "sac", "src": "assets/images/sac.jpg", "at_shot": "a", "offset": 7.2, "dur": 3.0, "x": 0.05, "y": 0.07, "h": 0.78}]
        a still image laid over the shot while the creator speaks, cut in and out, no border, shadow or motion: a context picture
        « brut, un peu comme un scientifique l'aurait fait » (the creator, 17 November 2026, the bag of mycelium spawn on
        « champignon inoculé »). x, y: top-left corner as a share of the frame; h: height as a share of the frame
        height, width from the image ratio. Leave the speaker visible beside it (rule 16). Hypothesis, not in the charter.
    "caption_outline": true
        dark outline around the captions over a light, busy background (27 October 2026): opt-in, not in the charter.
"""

from __future__ import annotations

import html
import re
import shutil
from pathlib import Path

from caption_groups import fmt, on_grid

FILM_WORD_STEP_S = 0.5  # one word every half second, as in « frames of the day »
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
IMPACT_FONTS = Path(__file__).resolve().parent / "templates/fonts"  # Jost 900, @fontsource/jost 5.1.1, OFL
IMPACT_PX = {"landscape": 470, "portrait": 260}  # « ÉPUISÉ » across about 85 % of the width
# The Instagram app fills a screen taller than 9:16 and crops about 46 px on each side of a 1080 px frame
# (measured on the creator's screenshot, 10 November 2026: the 18 px side borders of the first capsule vanished).
APP_SIDE_CROP = 46
CAPSULE_SIDE = 66            # cropped band + about 20 px of black left visible
CAPSULE_W, CAPSULE_H = 912, 513  # exact 16:9 inside 1080 - 2 × (side + border), so the rushes are not cropped
CAPSULE_BORDER, CAPSULE_GAP = 18, 24
CAPSULE_WINDOWS = 3
CAPSULE_TOP = (1920 - CAPSULE_WINDOWS * (CAPSULE_H + 2 * CAPSULE_BORDER) - (CAPSULE_WINDOWS - 1) * CAPSULE_GAP) // 2  # centred: 112


def film_title_tags(t: dict, start: float) -> list[str]:
    """One clip per state of the line, later words hidden so that the line keeps its layout."""
    words = t["text"].split()
    step = t.get("step", FILM_WORD_STEP_S)
    lift = f' style="padding-bottom: {t["lift"] * 200:g}%"' if t.get("lift") else ""
    tags = []
    for n in range(1, len(words) + 1):
        begin = on_grid(start + (n - 1) * step)
        end = on_grid(start + n * step) if n < len(words) else on_grid(start + t["dur"])
        line = " ".join(html.escape(w, quote=False) if i < n else f'<span class="cache">{html.escape(w, quote=False)}</span>'
                        for i, w in enumerate(words))
        tags.append(f'      <div id="{t["id"]}-{n}" class="clip titre film" data-start="{fmt(begin)}" '
                    f'data-duration="{fmt(on_grid(end - begin))}" data-track-index="2"{lift}><p class="titre-film">{line}</p></div>')
    return tags


def frame_tag(frame: dict, total: float) -> str:
    """The border, above the image and the flashes."""
    color = frame.get("color", "#ffffff")
    if not HEX_COLOR.match(color):
        raise ValueError(f"frame color must be #rrggbb, got {color!r}")
    return (f'      <div id="bords" class="clip" data-start="0" data-duration="{fmt(total)}" data-track-index="3" '
            f'style="position: absolute; inset: 0; z-index: 10; pointer-events: none; box-sizing: border-box; '
            f'border: {int(frame["px"])}px solid {color}"></div>')


def flash_tag(flash: dict, start: float) -> str:
    """A silent film burn in screen mode, under the title and the border."""
    return (f'      <video id="{flash["id"]}" class="clip" data-start="{fmt(on_grid(start))}" data-duration="{fmt(on_grid(flash["dur"]))}" '
            f'data-track-index="4" data-media-start="0" muted src="{flash["src"]}" playsinline preload="auto" '
            f'style="position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; mix-blend-mode: screen; z-index: 8"></video>')


def _capsule_top(window: int) -> int:
    return CAPSULE_TOP + window * (CAPSULE_H + 2 * CAPSULE_BORDER + CAPSULE_GAP) + CAPSULE_BORDER


def capsule_window_style(window: int) -> str:
    """Inline position of a shot in its window."""
    return (f"left: {CAPSULE_SIDE + CAPSULE_BORDER}px; top: {_capsule_top(window)}px; "
            f"width: {CAPSULE_W}px; height: {CAPSULE_H}px")


def capsule_border_tags(total: float) -> list[str]:
    """The white border of each window, for the whole film."""
    outer_w, outer_h = CAPSULE_W + 2 * CAPSULE_BORDER, CAPSULE_H + 2 * CAPSULE_BORDER
    return [f'      <div id="bord-{i}" class="clip" data-start="0" data-duration="{fmt(total)}" data-track-index="3" '
            f'style="position: absolute; left: {CAPSULE_SIDE}px; top: {_capsule_top(i) - CAPSULE_BORDER}px; width: {outer_w}px; '
            f'height: {outer_h}px; z-index: 9; box-sizing: border-box; border: {CAPSULE_BORDER}px solid #ffffff"></div>'
            for i in range(CAPSULE_WINDOWS)]


IMPACT_CSS = """
      @font-face { font-family: "Jost Impact"; src: url("assets/fonts/jost-latin-900-normal.woff2") format("woff2"); font-weight: 900; }
      @font-face { font-family: "Jost Impact"; src: url("assets/fonts/jost-latin-ext-900-normal.woff2") format("woff2"); font-weight: 900;
                   unicode-range: U+0100-024F, U+1E00-1EFF; }
      .impact { position: absolute; inset: 0; z-index: 11; display: flex; align-items: center; justify-content: center; }
      .impact-mot { margin: 0; font-family: "Jost Impact", "Jost", sans-serif; font-weight: 900; line-height: 1; letter-spacing: -0.02em;
                    text-transform: uppercase; color: #ffffff; text-shadow: 0 4px 24px rgba(0, 0, 0, 0.45); white-space: nowrap; }"""


def impact_tag(item: dict, start: float, layout: str) -> str:
    """One thick word over the whole frame, cut in and out with the shot (no animation)."""
    veil = float(item.get("veil", 0))
    if not 0 <= veil <= 1:
        raise ValueError(f"impact veil must be between 0 and 1, got {veil}")
    px = int(item.get("px", IMPACT_PX[layout]))
    return (f'      <div id="{item["id"]}" class="clip impact" data-start="{fmt(on_grid(start))}" data-duration="{fmt(on_grid(item["dur"]))}" '
            f'data-track-index="5" style="background: rgba(0, 0, 0, {veil:g})">'
            f'<p class="impact-mot" style="font-size: {px}px">{html.escape(item["text"], quote=False)}</p></div>')


def insert_tag(item: dict, start: float) -> str:
    """A still picture over the shot, under the captions; it appears and disappears with a cut."""
    for key in ("x", "y", "h"):
        if not 0 <= float(item[key]) <= 1:
            raise ValueError(f"insert {item['id']}: {key} must be between 0 and 1, got {item[key]}")
    return (f'      <img id="{item["id"]}" class="clip" data-start="{fmt(on_grid(start))}" data-duration="{fmt(on_grid(item["dur"]))}" '
            f'data-track-index="6" src="{html.escape(item["src"])}" alt="" style="position: absolute; '
            f'left: {item["x"] * 100:g}%; top: {item["y"] * 100:g}%; height: {item["h"] * 100:g}%; width: auto; z-index: 6">')


CAPTION_OUTLINE_CSS = """
      .caption { text-shadow: 0 0 2px rgba(0, 0, 0, 0.9), 0 0 6px rgba(0, 0, 0, 0.75), 1px 2px 3px rgba(0, 0, 0, 0.6); }"""


def caption_outline_css(plan: dict) -> str:
    return CAPTION_OUTLINE_CSS if plan.get("caption_outline") else ""


def install_impact_fonts(project: Path) -> None:
    """Copy the 900 weight next to the charter's Jost 400, for projects that already have their fonts."""
    shutil.copytree(IMPACT_FONTS, project / "assets/fonts", dirs_exist_ok=True)
