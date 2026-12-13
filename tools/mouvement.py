#!/usr/bin/env python3
"""Very slow zooms and pull-backs inside a shot, used by build_edit.py (the creator, 12 November 2026: « des zooms très
lents, des dézooms très lents » to give life to the clips, as in YouTube edits and some Reels).

In plan.json, on a shot:
    "move": {"from": 1.0, "to": 1.06, "x": 0.5, "y": 0.45}
        scale at the first and last frame of the shot (to > from: zoom in, to < from: pull back), around the point
        (x, y) of the frame that stays in place (0 to 1). Linear, so the motion keeps the same speed across the cut.
        A "move" replaces the static "zoom" of the same shot.

    "fondu": 0.8
        cross-dissolve from the previous shot (the creator, 12 November 2026, on the texture cut: « une sorte de fondu »,
        while the creator usually dislikes them): the shot starts that many seconds before the previous one ends and fades in
        on top of it (place_shots). For the sound, set the previous shot's "fade_out" and this shot's "fade_in"
        to the same span.

HyperFrames rule: transforms and opacity are tweened on a wrapper around the timed <video>, never on the media itself.
"""

from __future__ import annotations

import html

from caption_groups import fmt

MAX_SPEED = 0.06  # scale change per second above which the move stops being « very slow »


def check_move(shot: dict) -> None:
    move = shot["move"]
    for key in ("from", "to"):
        if not 1 <= move[key] <= 4:
            raise ValueError(f"{shot['id']} : move.{key} doit être entre 1 et 4 (pas de bord noir), reçu {move[key]}")
    for key in ("x", "y"):
        if not 0 <= move.get(key, 0.5) <= 1:
            raise ValueError(f"{shot['id']} : move.{key} doit être entre 0 et 1")
    speed = abs(move["to"] - move["from"]) / shot["dur"]
    if speed > MAX_SPEED:
        raise ValueError(f"{shot['id']} : mouvement de {speed:.3f}/s, au-delà de {MAX_SPEED}/s, plus « très lent »")


def wrap_move(shot: dict, tag: str) -> str:
    """The timed <video> inside an untimed full-frame wrapper that the timeline scales."""
    if "move" not in shot and not shot.get("fondu"):
        return tag
    if "move" in shot:
        check_move(shot)
    return (f'      <div id="{html.escape(shot["id"])}-cadre" class="cadre">\n'
            + "\n".join("  " + line for line in tag.split("\n")) + "\n      </div>")


def move_tweens(shots: list[dict]) -> str:
    """One fromTo per moving shot and per dissolve, placed at the shot's start on the root timeline."""
    lines = [f'      tl.fromTo("#{shot["id"]}-cadre", {{ opacity: 0 }}, {{ opacity: 1, duration: {fmt(shot["fondu"])}, '
             f'ease: "sine.inOut" }}, {fmt(shot["start"])});' for shot in shots if shot.get("fondu")]
    for shot in shots:
        if "move" not in shot:
            continue
        m = shot["move"]
        origin = f'{m.get("x", 0.5) * 100:.0f}% {m.get("y", 0.5) * 100:.0f}%'
        lines.append(f'      tl.fromTo("#{shot["id"]}-cadre", {{ scale: {m["from"]:g}, transformOrigin: "{origin}" }}, '
                     f'{{ scale: {m["to"]:g}, duration: {fmt(shot["dur"])}, ease: "none" }}, {fmt(shot["start"])});')
    return "\n".join(lines)


MOVE_CSS = """
      .cadre { position: absolute; inset: 0; }"""
