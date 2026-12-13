#!/usr/bin/env python3
"""Build caption groups from word timestamps, as HyperFrames caption divs.

Two styles. "court": 2-3 words in lowercase, each group held until the next one (social style).
"documentaire": breath and syntax groups of 20-35 characters in sentence case with punctuation,
cut in and out with the speech (NOWNESS template, see 2 RECHERCHES/NOWNESS in the vault).
Segments map a source interval of a rush onto the composition timeline.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from lexicon import correct_words

MAX_WORDS = 3
MAX_CHARS = 22          # keeps a group on one short line
ORPHAN_MAX_CHARS = 3    # a lone word this short joins a neighbour group
PAUSE_BREAK_S = 0.25    # a longer silence closes the group
TAIL_HOLD_S = 0.35      # how long the last group of a segment stays after its last word
TRAILING_PUNCT = re.compile(r"[.,;:!?…]+$")
SENTENCE_END = re.compile(r"[.!?…]$")

DOC_TARGET_CHARS = 35   # a group past this length closes once it holds DOC_MIN_CHARS
DOC_MAX_CHARS = 46      # hard ceiling, one line at 44 px on 1920 (NOWNESS: 90 % under 44, max 62)
PORTRAIT_MAX_CHARS = 33 # 9:16: a centred line ends left of the Reels buttons (measured 31 October 2026, the creator OK)
PORTRAIT_TARGET_CHARS = 28
DOC_MIN_CHARS = 20      # below this, a comma or a target overrun does not close the group
DOC_ORPHAN_CHARS = 10   # a shorter group joins the previous one when it fits
DOC_PAUSE_BREAK_S = 0.45
DOC_MIN_DURATION_S = 1.2
DOC_TAIL_HOLD_S = 0.6
# A line never ends on one of these: it moves to the head of the next line (no cut inside a noun group).
DANGLING = {"de", "du", "des", "le", "la", "les", "un", "une", "que", "qui", "à", "au", "aux", "et", "ou",
            "ma", "mon", "mes", "sa", "son", "ses", "ce", "cette", "ces", "je", "tu", "il", "on", "en",
            "quelque", "pour", "avec", "sur", "dans", "par", "très", "plus", "se", "ne"}
FRENCH_SPACE_PUNCT = re.compile(r"(?<=\w)([!?;:])")

FPS = 30  # composition frame rate: every start and end lands on a whole frame

logger = logging.getLogger("caption_groups")


def on_grid(t: float) -> float:
    """Nearest whole frame (a half frame goes up, as HyperFrames does), truncated at 6 decimals so it never starts a frame late."""
    return math.floor(math.floor(t * FPS + 0.5 + 1e-9) / FPS * 1e6) / 1e6


def fmt(t: float) -> str:
    return f"{t:.6f}".rstrip("0").rstrip(".")


def load_words(words_dir: Path, rush: str, src_in: float, src_out: float) -> list[dict]:
    words = correct_words(json.loads((words_dir / f"{rush}.json").read_text(encoding="utf-8"))["words"])
    return [w for w in words if src_in <= w["start"] < src_out]


def clean(text: str, fixes: dict[str, str]) -> str:
    text = fixes.get(text, text)
    return TRAILING_PUNCT.sub("", text).replace("'", "’").lower()


def group_words(words: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    current: list[dict] = []
    for word in words:
        if current:
            length = len(" ".join(w["text"] for w in current + [word]))
            pause = word["start"] - current[-1]["end"]
            ends_phrase = bool(TRAILING_PUNCT.search(current[-1]["text"]))
            if len(current) >= MAX_WORDS or length > MAX_CHARS or pause > PAUSE_BREAK_S or ends_phrase:
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    return merge_orphans(groups)


def merge_orphans(groups: list[list[dict]]) -> list[list[dict]]:
    """Attach a lone short word ("ça", "ma") to the previous group, or to the next one if the previous is full."""
    merged: list[list[dict]] = []
    pending: list[dict] = []
    for group in groups:
        group = pending + group
        pending = []
        is_orphan = len(group) == 1 and len(group[0]["text"]) <= ORPHAN_MAX_CHARS
        if is_orphan and merged and len(merged[-1]) < MAX_WORDS + 1:
            merged[-1] = merged[-1] + group
        elif is_orphan:
            pending = group
        else:
            merged.append(group)
    if pending:
        merged.append(pending)
    return merged


def group_phrases(words: list[dict], max_chars: int = DOC_MAX_CHARS) -> list[list[dict]]:
    """Close a group at a sentence end, a long pause, a comma once long enough, or past the target length."""
    target = min(DOC_TARGET_CHARS, PORTRAIT_TARGET_CHARS if max_chars < DOC_TARGET_CHARS else DOC_TARGET_CHARS)
    groups: list[list[dict]] = []
    current: list[dict] = []
    for word in words:
        if current:
            cur_len = len(" ".join(w["text"] for w in current))
            new_len = cur_len + 1 + len(word["text"])
            last = current[-1]["text"]
            if (SENTENCE_END.search(last) or word["start"] - current[-1]["end"] > DOC_PAUSE_BREAK_S
                    or (last.endswith(",") and cur_len >= DOC_MIN_CHARS) or new_len > max_chars
                    or (new_len > target and cur_len >= DOC_MIN_CHARS)):
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    return pull_dangling(merge_short(groups, max_chars), max_chars)


def merge_short(groups: list[list[dict]], max_chars: int = DOC_MAX_CHARS) -> list[list[dict]]:
    merged: list[list[dict]] = []
    for group in groups:
        short = len(" ".join(w["text"] for w in group)) < DOC_ORPHAN_CHARS
        fits = merged and len(" ".join(w["text"] for w in merged[-1] + group)) <= max_chars
        if short and fits and not SENTENCE_END.search(merged[-1][-1]["text"]):
            merged[-1] = merged[-1] + group
        else:
            merged.append(group)
    return merged


def pull_dangling(groups: list[list[dict]], max_chars: int = DOC_MAX_CHARS) -> list[list[dict]]:
    """Move a trailing article or preposition to the next line, when that line still fits."""
    for i in range(len(groups) - 1):
        while len(groups[i]) > 1 and groups[i][-1]["text"].lower() in DANGLING:
            moved = [groups[i][-1]] + groups[i + 1]
            if len(" ".join(w["text"] for w in moved)) > max_chars:
                break
            groups[i], groups[i + 1] = groups[i][:-1], moved
    return groups


def doc_text(group: list[dict], fixes: dict[str, str], opens_sentence: bool) -> str:
    text = " ".join(fixes.get(w["text"], w["text"]) for w in group).replace("'", "’")
    text = FRENCH_SPACE_PUNCT.sub("\u202f\\1", text)
    return text[:1].upper() + text[1:] if opens_sentence else text


def doc_lines(groups: list[list[dict]], offset: float, seg_end: float, fixes: dict[str, str],
              opens_first: bool = True) -> list[tuple]:
    lines = []
    for i, group in enumerate(groups):
        start = group[0]["start"] + offset
        nxt = groups[i + 1][0]["start"] + offset if i + 1 < len(groups) else seg_end
        end = min(nxt, seg_end, max(group[-1]["end"] + offset + DOC_TAIL_HOLD_S, start + DOC_MIN_DURATION_S))
        opens = opens_first if i == 0 else bool(SENTENCE_END.search(groups[i - 1][-1]["text"]))
        lines.append((round(start, 2), round(end - start, 2), doc_text(group, fixes, opens)))
    return lines


def short_lines(groups: list[list[dict]], offset: float, seg_end: float, fixes: dict[str, str],
                opens_first: bool = True) -> list[tuple]:
    lines = []
    for i, group in enumerate(groups):
        start = group[0]["start"] + offset
        nxt = groups[i + 1][0]["start"] + offset if i + 1 < len(groups) else min(group[-1]["end"] + offset + TAIL_HOLD_S, seg_end)
        lines.append((round(start, 2), round(nxt - start, 2), " ".join(clean(w["text"], fixes) for w in group)))
    return lines


def build_lines(words_dir: Path, fixes: dict[str, str], segments: list[dict], style: str,
                max_chars: int = DOC_MAX_CHARS) -> list[tuple[float, float, str]]:
    """Caption groups for every segment, as (start, duration, text) already on the frame grid.
    max_chars: PORTRAIT_MAX_CHARS for a 9:16 edit (documentary style only)."""
    grouper, liner = (group_phrases, doc_lines) if style == "documentaire" else (group_words, short_lines)
    lines: list[tuple[float, float, str]] = []
    for segment in segments:
        offset = segment["at"] - segment["in"]
        seg_end = segment["at"] + (segment["out"] - segment["in"])
        words = load_words(words_dir, segment["rush"], segment["in"], segment["out"])
        groups = grouper(words, max_chars) if grouper is group_phrases else grouper(words)
        # A segment cut mid-sentence (voice-over, jump cut) continues the previous caption: no capital.
        opens_first = not lines or bool(SENTENCE_END.search(lines[-1][2]))
        for start, dur, text in liner(groups, offset, seg_end, fixes, opens_first):
            g_start = on_grid(start)
            lines.append((g_start, on_grid(on_grid(start + dur) - g_start), text))
    return lines


def caption_div(n: int, start: float, dur: float, text: str) -> str:
    # placed by our own measured Reels zones (edit_lint.py, SAFE_BOTTOM_PX), stricter than hyperframes check's generic one
    return (f'<div id="st-{n:02d}" class="clip caption" data-start="{fmt(start)}" data-duration="{fmt(dur)}" '
            f'data-layout-allow-safe-zone>{html.escape(text, quote=False)}</div>')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="JSON: {words_dir, fixes, segments: [{rush, in, out, at}]}")
    parser.add_argument("--style", choices=["court", "documentaire"], default="court")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    lines = build_lines(Path(plan["words_dir"]), plan.get("fixes", {}), plan["segments"], args.style)
    for n, (start, dur, text) in enumerate(lines, 1):
        print("        " + caption_div(n, start, dur, text))
    logger.info(f"{len(lines)} groupes")


if __name__ == "__main__":
    main()
