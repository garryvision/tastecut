#!/usr/bin/env python3
"""Measure the opening of a montage from its plan.json, before any render: the first second and a half decides the skip.

Rules R1 to R3 of the research « Hooks des vidéos courtes » (summary: docs/explanation/publishing-research.md), checked on the selects:
- R1: frame 0 is neither black nor empty of detail (a soft or plain frame does not stop the thumb);
- R2: a visible change (motion or cut) starts before EVENT_MAX_S;
- R3: the opening is not silent for more than SILENCE_MAX_S (direct sound of the gesture, or a voice laid at 0).
It also looks inside the first shot for a later half-second clearly more active than its start, a possible better
in-point (idea of github.com/itzjk/hookcheck, MIT, research of 12 December 2026).

Thresholds are starting values to calibrate on published Reels, not proven limits. Findings are ATTENTION only:
taste and the choice of the opening stay with the editing discussion and the creator.

    python3 -I tools/opening_check.py edits/<projet>/plan.json          # table and findings
    python3 -I tools/opening_check.py edits/<projet>/plan.json --json   # also writes review/ouverture.json

edit_lint.py calls check_opening() on every plan.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from build_edit import anchor_time, place_shots

OPENING_S = 1.5          # window measured at the start of the film (hookcheck)
EVENT_MAX_S = 0.5        # R2: first visible change before this
SILENCE_MAX_S = 0.3      # R3: no longer silence at the start
FPS = 12                 # analysis frame rate, enough for motion at the scale of a gesture
THUMB_W = 160            # analysis width in pixels
DARK_LUMA = 0.08         # mean luminance of frame 0 (0 to 1) under which it reads as black
LOW_DETAIL = 1.5         # mean gradient of frame 0 (0-255); a published vertical opening measures 1.76
EVENT_LEVEL = 2.5        # mean frame difference (0-255): still shot ~0.5, slow landscape 1.2-1.9, gesture or hand-held 3+
                         # (measured on 9 montages, 12 December 2026)
SILENCE_DB = -50.0       # RMS level (dBFS) under which a 50 ms window counts as silence
AUDIO_RATE = 16_000
AUDIO_WINDOW_S = 0.05
BETTER_START_FACTOR = 2.0  # a later half-second this many times more active than the first one
HALF_S = 0.5
SCAN_MAX_S = 8.0         # how far into the first shot a better start is searched
RESULT = Path("review") / "ouverture.json"

logger = logging.getLogger("opening_check")


def probe_size(video: Path) -> tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True).stdout
    width, height = (int(v) for v in out.strip().splitlines()[0].split(",")[:2])
    return width, height


def gray_frames(video: Path, start: float, dur: float) -> np.ndarray:
    """Frames of a span as a (n, h, w) array of 0-255 luminance, at low resolution."""
    width, height = probe_size(video)
    thumb_h = max(2, round(height * THUMB_W / width / 2) * 2)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
                          "-vf", f"fps={FPS},scale={THUMB_W}:{thumb_h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, dtype=np.uint8)
    return frames[: frames.size - frames.size % (THUMB_W * thumb_h)].reshape(-1, thumb_h, THUMB_W).astype(np.float32)


def audio_levels(video: Path, start: float, dur: float) -> np.ndarray:
    """RMS level in dBFS of each AUDIO_WINDOW_S window of a span; empty if the file has no sound."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
                          "-vn", "-ac", "1", "-ar", str(AUDIO_RATE), "-f", "s16le", "-"], capture_output=True).stdout
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    size = round(AUDIO_RATE * AUDIO_WINDOW_S)
    count = samples.size // size
    if count == 0:
        return np.array([])
    rms = np.sqrt(np.mean(samples[: count * size].reshape(count, size) ** 2, axis=1))
    return 20 * np.log10(np.maximum(rms, 1e-6))


def opening_spans(project: Path, shots: list[dict]) -> list[tuple[dict, Path, float, float]]:
    """(shot, file, media start, media length) of the shots that cover the first OPENING_S seconds."""
    spans = []
    for shot in shots:
        if shot.get("sync"):
            continue
        if shot["start"] >= OPENING_S:
            break
        used = min(shot["dur"], OPENING_S - shot["start"]) * shot.get("rate", 1)
        spans.append((shot, project / shot["src"], shot["in"], used))
    return spans


def first_event(spans: list[tuple[dict, Path, float, float]], frames: list[np.ndarray]) -> float | None:
    """Film time of the first visible change: motion above EVENT_LEVEL inside a shot, or the first cut."""
    for (shot, _, _, _), shot_frames in zip(spans, frames):
        if shot["start"] > 0:
            return shot["start"]  # the cut itself is a change
        diffs = np.abs(np.diff(shot_frames, axis=0)).mean(axis=(1, 2)) if len(shot_frames) > 1 else np.array([])
        moving = np.nonzero(diffs > EVENT_LEVEL)[0]
        if moving.size:
            return shot["start"] + (moving[0] + 1) / FPS / shot.get("rate", 1)
    return None


def leading_silence(plan: dict, shots: list[dict], spans: list[tuple[dict, Path, float, float]]) -> float:
    """Seconds of silence at the start: the first shot's own sound, unless a voice or room tone starts at 0."""
    by_id = {s["id"]: s for s in shots}
    if any(anchor_time(v, by_id) <= SILENCE_MAX_S for v in plan.get("voice", [])):
        return 0.0
    shot, video, start, used = spans[0]
    if not shot.get("audio", True):
        return min(OPENING_S, shot["dur"])
    levels = audio_levels(video, start, used)
    if levels.size == 0:
        return min(OPENING_S, shot["dur"])
    loud = np.nonzero(levels > SILENCE_DB)[0]
    return OPENING_S if not loud.size else loud[0] * AUDIO_WINDOW_S / shot.get("rate", 1)


def better_start(project: Path, shot: dict) -> float | None:
    """Offset into the first shot of a half-second clearly more active than its first one, if any."""
    scan = min(shot["dur"] * shot.get("rate", 1), SCAN_MAX_S)
    frames = gray_frames(project / shot["src"], shot["in"], scan)
    step = round(HALF_S * FPS)
    if len(frames) < 2 * step + 1:
        return None
    diffs = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))
    energy = [diffs[i:i + step].mean() for i in range(0, len(diffs) - step + 1, step)]
    best = int(np.argmax(energy))
    if best > 0 and energy[0] < EVENT_LEVEL and energy[best] >= BETTER_START_FACTOR * max(energy[0], 1e-3):
        return best * HALF_S
    return None


def measure(plan: dict, project: Path) -> dict:
    """Opening metrics of a plan: frame 0, first change, leading silence, possible better in-point."""
    shots = place_shots(plan["shots"])
    spans = opening_spans(project, shots)
    frames = [gray_frames(video, start, used) for _, video, start, used in spans]
    frame0 = frames[0][0]
    gradient = (np.abs(np.diff(frame0, axis=0)).mean() + np.abs(np.diff(frame0, axis=1)).mean()) / 2
    first = spans[0][0]
    return {"plan_ouverture": first["id"], "premiere_coupe_s": round(first["dur"], 2),
            "luminance_image0": round(float(frame0.mean()) / 255, 3), "detail_image0": round(float(gradient), 2),
            "premier_changement_s": first_event(spans, frames), "silence_tete_s": round(leading_silence(plan, shots, spans), 2),
            "meilleur_depart_s": better_start(project, first)}


def findings_of(metrics: dict) -> list[tuple]:
    """ATTENTION findings from the metrics, each naming its rule of the hooks research."""
    out = []
    shot = metrics["plan_ouverture"]
    if metrics["luminance_image0"] < DARK_LUMA:
        out.append(("ATTENTION", 0, f"ouverture R1 : image 0 presque noire ({shot}, luminance {metrics['luminance_image0']})"))
    if metrics["detail_image0"] < LOW_DETAIL:
        out.append(("ATTENTION", 0, f"ouverture R1 : image 0 pauvre en détail, floue ou unie ? ({shot}, {metrics['detail_image0']})"))
    event = metrics["premier_changement_s"]
    if event is None or event > EVENT_MAX_S:
        when = "aucun dans la première seconde et demie" if event is None else f"à {event:.2f} s"
        out.append(("ATTENTION", 0, f"ouverture R2 : premier changement visible {when} (visé avant {EVENT_MAX_S} s)"))
    if metrics["silence_tete_s"] > SILENCE_MAX_S:
        out.append(("ATTENTION", 0, f"ouverture R3 : {metrics['silence_tete_s']:.2f} s sans son en tête (visé {SILENCE_MAX_S} s au plus)"))
    if metrics["meilleur_depart_s"]:
        out.append(("ATTENTION", 0, f"ouverture : {shot} est nettement plus actif {metrics['meilleur_depart_s']:g} s plus loin, départ à regarder"))
    return out


def check_opening(project: Path, plan: dict, out: list[tuple]) -> None:
    """For edit_lint: never blocks, and a failed measure is reported instead of stopping the lint."""
    try:
        out.extend(findings_of(measure(plan, project)))
    except (OSError, subprocess.CalledProcessError, IndexError, KeyError, ValueError) as e:
        logger.exception("mesure de l'ouverture impossible")
        out.append(("ATTENTION", 0, f"ouverture : mesure impossible ({e})"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--json", action="store_true", help=f"écrire {RESULT} dans le projet")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    project = args.plan.resolve().parent
    try:
        metrics = measure(json.loads(args.plan.read_text(encoding="utf-8")), project)
    except (OSError, subprocess.CalledProcessError) as e:
        logger.error(f"mesure impossible : un extrait manque ou ne se lit pas ({e})")
        sys.exit(1)
    for key, value in metrics.items():
        logger.info(f"{key:22} {value}")
    for level, _, msg in findings_of(metrics):
        logger.info(f"{level:9} {msg}")
    if args.json:
        (project / RESULT).parent.mkdir(exist_ok=True)
        (project / RESULT).write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
