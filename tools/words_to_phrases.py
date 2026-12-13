#!/usr/bin/env python3
"""Transforme words/NNNN.json (word_timestamps.py) en NNNN-phrases.md lisible pour le montage.

Une ligne par phrase ou groupe de souffle (`début–fin s | texte`), coupure sur
ponctuation finale ou silence > 0,5 s, silences signalés. Un fichier de notes
facultatif ajoute les passages écartés (musique, hallucination) et les mots à
vérifier à l'écoute :
    {"0039": {"exclude": [[346.0, 349.0, "raison"]], "check": [["motif", "remarque"]]}}

Exemple :
    python3 -I tools/words_to_phrases.py review/bloc/words/0039.json --notes review/bloc/words/notes.json
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
from pathlib import Path

SILENCE_S = 0.5           # silence signalé et coupure de groupe de souffle
LOW_CONFIDENCE = 0.3      # probabilité minimale du jeton le plus faible du mot
SENTENCE_END = (".", "?", "!", "…")

logger = logging.getLogger("words_to_phrases")


def group_phrases(words: list[dict]) -> list[list[dict]]:
    phrases: list[list[dict]] = []
    for word in words:
        if phrases:
            previous = phrases[-1][-1]
            gap = word["start"] - previous["end"]
            if gap <= SILENCE_S and not previous["text"].endswith(SENTENCE_END):
                phrases[-1].append(word)
                continue
        phrases.append([word])
    return phrases


def dtw_lag(words: list[dict], segments: list[list[float]]) -> float | None:
    """Écart médian entre le premier mot après un silence et le début du segment VAD (juge externe)."""
    lags = []
    for start, end in segments:
        first = next((w for w in words if start - SILENCE_S <= w["start"] <= end), None)
        if first:
            lags.append(first["start"] - start)
    return round(statistics.median(lags), 2) if lags else None


def in_ranges(phrase: list[dict], ranges: list[list]) -> str | None:
    middle = (phrase[0]["start"] + phrase[-1]["end"]) / 2
    return next((r[2] for r in ranges if r[0] <= middle <= r[1]), None)


def fmt(seconds: float) -> str:
    return f"{seconds:.2f}".replace(".", ",")


def render(name: str, data: dict, notes: dict) -> str:
    words, segments = data["words"], data["vad_segments"]
    phrases = group_phrases(words)
    excluded, lines = [], []
    for index, phrase in enumerate(phrases):
        reason = in_ranges(phrase, notes.get("exclude", []))
        text = " ".join(w["text"] for w in phrase)
        line = f"{fmt(phrase[0]['start'])}–{fmt(phrase[-1]['end'])} s | {text}"
        if reason:
            excluded.append(f"- {line} ({reason})")
        else:
            lines.append(line)
        if index + 1 < len(phrases):
            gap = phrases[index + 1][0]["start"] - phrase[-1]["end"]
            if gap > SILENCE_S and not reason:
                lines.append(f"  · silence {fmt(gap)} s")
    lag = dtw_lag(words, segments)
    low = [f"- {fmt(w['start'])} s « {w['text']} » (p = {fmt(w['p'])})" for w in words if w["p"] < LOW_CONFIDENCE]
    out = [f"# Rush {name} : phrases horodatées", "",
           f"Source : `{Path(data['source']).name}`. Méthode : {data['method']}.",
           f"Temps à 0,01 s, en secondes depuis le début du rush. {len(words)} mots, {len(segments)} segments de parole VAD.",
           f"Recalage DTW : le premier mot après un silence tombe en médiane {fmt(lag) if lag is not None else '?'} s"
           " après le début de parole détecté par le VAD. Pour une coupe serrée, avancer le point d'entrée d'autant.", "",
           "## Phrases", "", *lines, ""]
    if excluded or data.get("rejected_outside_vad"):
        out += ["## Écartées (hallucination ou musique probable)", "", *excluded]
        out += [f"- {fmt(w['start'])} s « {w['text']} » (hors parole VAD)" for w in data.get("rejected_outside_vad", [])]
        out.append("")
    out += ["## À vérifier à l'écoute", ""]
    out += [f"- {pattern} : {remark}" for pattern, remark in notes.get("check", [])]
    if low:
        out += ["", f"Mots de faible confiance (jeton le plus faible < {fmt(LOW_CONFIDENCE)}) :", *low]
    return "\n".join(out) + "\n"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words_json", type=Path, nargs="+")
    parser.add_argument("--notes", type=Path, help="JSON de notes par rush (exclusions, mots à vérifier)")
    args = parser.parse_args()
    all_notes = json.loads(args.notes.read_text(encoding="utf-8")) if args.notes else {}
    for path in args.words_json:
        data = json.loads(path.read_text(encoding="utf-8"))
        name = path.stem
        target = path.with_name(f"{name}-phrases.md")
        target.write_text(render(name, data, all_notes.get(name, {})), encoding="utf-8")
        logger.info(f"{name} : {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
