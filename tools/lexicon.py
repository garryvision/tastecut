"""The creator's transcription lexicon (lexique.json): a hint for Whisper, then corrections applied to every transcript.

Corrections match whole words in sequence, ignoring case and punctuation. A correction may change
the number of words ("bois bûcher" → "Boisbuchet"): the first matched word takes the new text and
the span of the others, so timestamps stay valid for captions and cut checks.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

LEXICON = Path(__file__).resolve().parent / "lexique.json"
EDGE_PUNCT = re.compile(r"^[«“\"'(]+|[.,;:!?…»”\"')]+$")


def norm(word: str) -> str:
    return EDGE_PUNCT.sub("", word).lower().replace("’", "'")


@cache
def load() -> dict:
    return json.loads(LEXICON.read_text(encoding="utf-8"))


def whisper_prompt() -> list[str]:
    """Arguments for whisper-cli: the creator's vocabulary as the initial prompt."""
    return ["--prompt", load()["vocabulaire"]]


def correct_words(words: list[dict]) -> list[dict]:
    """Word timestamps with the lexicon's expressions corrected (longest match first)."""
    rules = sorted(((k.split(), v.split()) for k, v in load()["expressions"].items()), key=lambda r: -len(r[0]))
    out: list[dict] = []
    i = 0
    while i < len(words):
        for wrong, right in rules:
            span = words[i:i + len(wrong)]
            if len(span) == len(wrong) and [norm(w["text"]) for w in span] == wrong:
                trail = re.search(r"[.,;:!?…]+$", span[-1]["text"])
                new = [{**w} for w in span[:len(right)]]
                new[-1]["end"] = span[-1]["end"]
                texts = right[:len(new) - 1] + [" ".join(right[len(new) - 1:])]  # a longer correction fills the last word
                for w, text in zip(new, texts):
                    w["text"] = text
                if trail:
                    new[-1]["text"] += trail.group()
                if span[0]["text"][:1].isupper():
                    new[0]["text"] = new[0]["text"][:1].upper() + new[0]["text"][1:]
                out += new
                i += len(wrong)
                break
        else:
            out.append(words[i])
            i += 1
    return out


def correct_text(text: str) -> str:
    """The same corrections on plain text (transcripts read by Claude)."""
    words = [{"text": t, "start": 0, "end": 0} for t in text.split(" ")]
    return " ".join(w["text"] for w in correct_words(words))
