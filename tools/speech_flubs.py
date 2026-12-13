#!/usr/bin/env python3
"""Liste les ratés de parole d'un rush, à relire avant de choisir les phrases d'un montage.

Lit words/NNNN.json (word_timestamps.py) et propose : mots répétés (« je je »), groupes répétés
(« je vais je vais »), mots abandonnés (« pein- peindre »), « euh », phrases redites (prises multiples).
Adapté du détecteur de Herk Edit Kit (licence MIT, Nate Herk), pour le français.

Le script propose et ne coupe rien : une répétition peut être voulue, et la dernière prise n'est pas
toujours la meilleure. Whisper gomme souvent les bégaiements : zéro proposition ne prouve pas une parole
propre. Écrit NNNN-rates.md à côté du JSON.

    python3 -I tools/speech_flubs.py review/<bloc>/words/0039.json [autres.json ...]
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from lexicon import correct_words
from words_to_phrases import fmt, group_phrases

REPEAT_GAP_S = 0.5        # au-delà, deux mots identiques ne sont plus un bégaiement
MAX_GROUP_WORDS = 3       # longueur maximale d'un groupe répété (« je vais », « c'est que je »)
ABANDONED_MAX_CHARS = 4   # « pein- » : début de mot abandonné
FILLER_SILENCE_S = 0.15   # silence minimal de chaque côté pour retirer un « euh » sans abîmer les mots voisins
RETAKE_WINDOW_S = 75.0    # une reprise suit sa première version de près
RETAKE_NEXT_PHRASES = 8
RETAKE_MIN_TERMS = 3      # en dessous, deux phrases courtes se ressemblent par hasard
RETAKE_SURE = 0.34        # indice de Jaccard, seuils de Herk Edit Kit
RETAKE_SAME_OPENING = 0.24
OPENING_TERMS = 4
OPENING_MIN_SHARED = 2
CONTEXT_WORDS = 5

FILLERS = {"euh", "heu", "hum", "hmm", "bah", "ben"}
NEVER_STUTTER = {"nous", "vous"}                      # « nous nous levons », « vous vous levez »
OFTEN_EMPHASIS = {"très", "si", "non", "oui", "bon", "vite", "encore", "jamais", "rien", "tout", "beaucoup", "trop"}
STOP_WORDS = set("""au aux avec ce ces cette dans de des du elle en et il ils je la le les leur lui ma mais me mes moi
mon ne nos notre on ou par pas pour qu que qui sa se ses si son sur ta te tes toi ton tu un une vos votre c d j l m n s t
est suis sont ai as a ont était être avoir fait faire ça cela donc alors puis comme plus très euh heu ben bah""".split())

logger = logging.getLogger("speech_flubs")


def token(text: str) -> str:
    """Minuscules, sans ponctuation autour, accents gardés."""
    return re.sub(r"^\W+|\W+$", "", text.lower().replace("’", "'"))


def context(words: list[dict], first: int, last: int) -> str:
    return " ".join(w["text"] for w in words[max(0, first - CONTEXT_WORDS):last + CONTEXT_WORDS + 1])


def flub(kind: str, level: str, start: float, end: float, removes: str, why: str) -> dict:
    return {"kind": kind, "level": level, "start": start, "end": end, "removes": removes, "why": why}


def find_repeats(words: list[dict]) -> list[dict]:
    """Groupes de MAX_GROUP_WORDS mots au plus, redits aussitôt ; on enlèverait le premier."""
    found, tokens = [], [token(w["text"]) for w in words]
    index = 0
    while index < len(words):
        for size in range(MAX_GROUP_WORDS, 0, -1):
            first, second = tokens[index:index + size], tokens[index + size:index + 2 * size]
            gap_ok = index + 2 * size <= len(words) and words[index + size]["start"] - words[index + size - 1]["end"] < REPEAT_GAP_S
            if not gap_ok or first != second or not all(first) or (size == 1 and first[0] in NEVER_STUTTER):
                continue
            emphatic = words[index + size - 1]["text"].rstrip().endswith(",") or (size == 1 and first[0] in OFTEN_EMPHASIS)
            level = "à écouter" if emphatic else "probable"  # « c'est bon, c'est bon » est souvent voulu
            found.append(flub("répétition", level, words[index]["start"], words[index + size]["start"],
                              " ".join(w["text"] for w in words[index:index + size]), context(words, index, index + 2 * size - 1)))
            index += size - 1
            break
        index += 1
    return found


def find_abandoned(words: list[dict]) -> list[dict]:
    """« pein- peindre » : un début de mot coupé, puis le mot entier."""
    found = []
    for index, (word, following) in enumerate(zip(words, words[1:])):
        stem = token(word["text"])
        cut_off = word["text"].rstrip().endswith(("-", "…", "..."))
        next_token = token(following["text"])
        counted = next_token == stem and following["start"] - word["end"] < REPEAT_GAP_S  # déjà une répétition
        if cut_off and stem and len(stem) <= ABANDONED_MAX_CHARS and not counted and next_token.startswith(stem):
            found.append(flub("mot abandonné", "probable", word["start"], following["start"], word["text"], context(words, index, index + 1)))
    return found


def find_fillers(words: list[dict]) -> list[dict]:
    """Un « euh » ne se retire que s'il y a du silence des deux côtés ; sinon la coupe abîme les mots voisins."""
    found = []
    for index, word in enumerate(words):
        if token(word["text"]) not in FILLERS:
            continue
        before = word["start"] - words[index - 1]["end"] if index else FILLER_SILENCE_S
        after = words[index + 1]["start"] - word["end"] if index + 1 < len(words) else FILLER_SILENCE_S
        clean = before >= FILLER_SILENCE_S and after >= FILLER_SILENCE_S
        level = "à écouter" if clean else "à garder"
        found.append(flub("hésitation", level, word["start"], word["end"], word["text"], context(words, index, index)))
    return found


def terms(phrase: list[dict]) -> list[str]:
    parts = (part for w in phrase for part in token(w["text"]).split("'"))
    return [t for t in parts if len(t) > 2 and t not in STOP_WORDS]


def similarity(first: list[str], second: list[str]) -> float:
    a, b = set(first), set(second)
    return len(a & b) / max(1, len(a | b))


def find_retakes(words: list[dict]) -> list[dict]:
    """Phrase redite peu après : on propose d'enlever la première version, à comparer à l'écoute."""
    found, phrases = [], group_phrases(words)
    signatures = [terms(p) for p in phrases]
    for index, (phrase, first) in enumerate(zip(phrases, signatures)):
        for later, second in list(zip(phrases, signatures))[index + 1:index + 1 + RETAKE_NEXT_PHRASES]:
            if later[0]["start"] - phrase[-1]["end"] > RETAKE_WINDOW_S:
                break
            if len(first) < RETAKE_MIN_TERMS or len(second) < RETAKE_MIN_TERMS:
                continue
            score = similarity(first, second)
            shared = sum(x == y for x, y in zip(first[:OPENING_TERMS], second[:OPENING_TERMS]))
            if score >= RETAKE_SURE or (score >= RETAKE_SAME_OPENING and shared >= OPENING_MIN_SHARED):
                level = "probable" if score >= RETAKE_SURE else "à écouter"
                keep = " ".join(w["text"] for w in later)
                found.append(flub("reprise", level, phrase[0]["start"], phrase[-1]["end"], " ".join(w["text"] for w in phrase),
                                  f"redite à {fmt(later[0]['start'])} s : {keep} (similarité {fmt(score)})"))
                break
    return found


def find_flubs(words: list[dict]) -> list[dict]:
    found = find_repeats(words) + find_abandoned(words) + find_fillers(words) + find_retakes(words)
    return sorted(found, key=lambda f: f["start"])


def render(name: str, flubs: list[dict]) -> str:
    lines = [f"# Rush {name} : ratés de parole proposés", "",
             "À relire : le script ne coupe rien. Zéro proposition ne prouve pas une parole propre.", ""]
    if not flubs:
        return "\n".join([*lines, "Aucune proposition."]) + "\n"
    for f in flubs:
        lines += [f"- **{fmt(f['start'])}–{fmt(f['end'])} s · {f['kind']} · {f['level']}** : « {f['removes']} »", f"  {f['why']}"]
    return "\n".join(lines) + "\n"


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words_json", type=Path, nargs="+")
    args = parser.parse_args()
    for path in args.words_json:
        try:
            words = correct_words(json.loads(path.read_text(encoding="utf-8"))["words"])
        except (OSError, ValueError, KeyError) as e:
            logger.error(f"{path} : illisible ({e})")
            return 1
        flubs = find_flubs(words)
        target = path.with_name(f"{path.stem}-rates.md")
        target.write_text(render(path.stem, flubs), encoding="utf-8")
        logger.info(f"{path.stem} : {len(flubs)} proposition(s), {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
