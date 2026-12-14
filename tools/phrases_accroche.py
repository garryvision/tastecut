"""Phrases-accroches: the sentences the creator said while filming that could open a Reel (14 December 2026).

Vault « Systèmes viraux et inspiration hors niche - recherche du 14 décembre », step 7: their outliers (×3 to ×8 their
median) are all sentences said to the camera, so the cheapest lever is to find, in every transcript of the rush disk,
the sentences shaped like a proven hook. Three steps:
  - extraire: every phrase of derush/<day>/words (Whisper words, tools/word_timestamps.py), cut as in
    words_to_phrases.py, kept when short enough to open a Reel (MIN_WORDS to MAX_WORDS, at most MAX_DURATION_S) and
    heard well enough (mean word probability ≥ MIN_CONFIDENCE); days and rushes of reserve_exclusions.json left out
    (t-shirt launch, business account). Writes review/phrases-accroches/phrases.jsonl.
  - juger: a text model on OpenRouter (key in the Keychain, as shot_log.py) reads the phrases by batches of BATCH, each
    with the phrase before and after, and keeps only those scored 3 to 5, with a hook type (prompt:
    templates/phrases_accroche_prompt.md; the types follow Kallaway's archetypes plus question, emerveillement, aveu).
    Every batch answer is cached per model and prompt version, so a phrase is never paid twice.
  - liste: review/phrases-accroches.md, by type, best first, with day, rush and time to find the shot.
The model's score is a first sort, never a choice: the creator keeps or drops a phrase (`marquer`), their marks survive.

    python3 -I tools/phrases_accroche.py extraire
    python3 -I tools/phrases_accroche.py juger [--modele google/gemini-3.8-flash] [--limite 3]   # --limite: batches
    python3 -I tools/phrases_accroche.py liste [--ouvrir]
    python3 -I tools/phrases_accroche.py marquer "2026-04-27/0012@31.4" retenu|ecarte [--note "…"]
    python3 -I tools/phrases_accroche.py garder|ecarter "2026-04-27/0012@31.4"   # same, a dashboard's commands
    python3 -I tools/phrases_accroche.py remettre "2026-04-27/0012@31.4"         # undo: back to « a-trier »
    python3 -I tools/phrases_accroche.py json     # read-only, for a dashboard: {version, types, statuts, phrases}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
import shot_log
from words_to_phrases import group_phrases

logger = logging.getLogger("phrases_accroche")

ROOT = Path(__file__).resolve().parent.parent
DERUSH = ROOT / "derush"
OUT_DIR = ROOT / "review" / "phrases-accroches"
PHRASES = OUT_DIR / "phrases.jsonl"
JUDGED = OUT_DIR / "jugees.jsonl"
CACHE = OUT_DIR / "cache"
STATE = OUT_DIR / "etat.json"
OUT_MD = ROOT / "review" / "phrases-accroches.md"
EXCLUSIONS = ROOT / "tools" / "templates" / "reserve_exclusions.json"
PROMPT_PATH = Path(__file__).resolve().parent / "templates" / "phrases_accroche_prompt.md"
PROMPT_VERSION = "v1"
DEFAULT_MODEL = "google/gemini-3.8-flash"  # chosen on 14 Dec. 2026: 7 kept of 180 against 27 for Qwen4, the right ones
NO_REASONING_PREFIXES = ("qwen/",)  # models answered without thinking first: faster and cheaper
MIN_WORDS, MAX_WORDS = 4, 35
MAX_DURATION_S = 12.0
MIN_CONFIDENCE = 0.5
BATCH = 60
WORKERS = 4
MIN_SCORE = 3
SHOWN_PER_TYPE = 25
TYPES = ("question", "contre-idee", "experience", "secret", "lecon", "enjeu", "prediction", "emerveillement", "aveu")
STATUSES = ("retenu", "ecarte")
JSON_VERSION = 1  # bump when a field of `json` changes: a dashboard reads it


def load_json(path: Path, default: dict) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def excluded(day: str, rush: str, text: str, rules: dict) -> bool:
    if any(d["jour"] == day for d in rules.get("jours", [])):
        return True
    if any(r["jour"] == day and r["rushs"][0] <= rush <= r["rushs"][1] for r in rules.get("plages", [])):
        return True
    return any(re.search(w["motif"], text.lower()) for w in rules.get("mots_exclus", []))


def text_of(words: list[dict]) -> str:
    return " ".join(w["text"].strip() for w in words).strip()


def rush_phrases(day: str, rush: str, words: list[dict], rules: dict) -> list[dict]:
    """Phrases of one rush short and clear enough to open a Reel, each with its neighbours for context."""
    groups = group_phrases(words)
    texts = [text_of(g) for g in groups]
    kept = []
    for i, group in enumerate(groups):
        text, duration = texts[i], group[-1]["end"] - group[0]["start"]
        confidence = sum(w.get("p", 1.0) for w in group) / len(group)
        if not MIN_WORDS <= len(text.split()) <= MAX_WORDS or duration > MAX_DURATION_S or confidence < MIN_CONFIDENCE:
            continue
        if excluded(day, rush, text, rules):
            continue
        kept.append({"id": f"{day}/{rush}@{group[0]['start']:.1f}", "jour": day, "rush": rush,
                     "debut": round(group[0]["start"], 2), "fin": round(group[-1]["end"], 2), "texte": text,
                     "avant": texts[i - 1] if i else "", "apres": texts[i + 1] if i + 1 < len(texts) else "",
                     "confiance": round(confidence, 2)})
    return kept


def extract() -> int:
    rules = load_json(EXCLUSIONS, {})
    phrases = []
    for path in sorted(DERUSH.glob("*/words/*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"{path} illisible : {e}")
            continue
        phrases += rush_phrases(path.parent.parent.name, path.stem, data.get("words", []), rules)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PHRASES.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in phrases), encoding="utf-8")
    logger.info(f"{len(phrases)} phrases de {len({p['jour'] for p in phrases})} journées → {PHRASES}")
    return len(phrases)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def batch_prompt(prompt: str, batch: list[dict]) -> str:
    lines = [f"{i}. P: {p['texte']}\n   avant: {p['avant'] or '—'}\n   apres: {p['apres'] or '—'}"
             for i, p in enumerate(batch, 1)]
    return f"{prompt}\n\n" + "\n".join(lines)


def parse_answer(text: str, batch: list[dict]) -> list[dict]:
    """The model's kept phrases, mapped back to their ids; an unknown type or a score under MIN_SCORE is dropped."""
    start = text.find("{")  # the first JSON object only: Gemini may add text after it (14 December 2026)
    items = json.JSONDecoder().raw_decode(text[start:])[0].get("phrases", []) if start >= 0 else []
    kept = []
    for item in items:
        index, score = int(item.get("id", 0)), int(item.get("score", 0))
        if 1 <= index <= len(batch) and score >= MIN_SCORE and item.get("type") in TYPES:
            kept.append({"id": batch[index - 1]["id"], "score": score, "type": item["type"],
                         "seule": bool(item.get("seule")), "pourquoi": str(item.get("pourquoi", ""))[:120]})
    return kept


def judge_batch(batch: list[dict], model: str, prompt: str, key: str) -> tuple[list[dict], float]:
    """One batch judged, from the cache when the same phrases were already sent with this model and prompt."""
    content = batch_prompt(prompt, batch)
    digest = hashlib.sha256(f"{model}|{PROMPT_VERSION}|{content}".encode()).hexdigest()[:20]
    cached = CACHE / f"{digest}.json"
    if cached.exists():
        record = json.loads(cached.read_text(encoding="utf-8"))
        return record["gardees"], 0.0
    body = {"model": model, "messages": [{"role": "user", "content": content}],
            "response_format": {"type": "json_object"}, "usage": {"include": True}}
    if model.startswith(NO_REASONING_PREFIXES):  # Gemini refuses a disabled reasoning (HTTP 400, 14 December 2026)
        body["reasoning"] = {"enabled": False}
    answer = shot_log.post(body, key)
    text = answer["choices"][0]["message"]["content"] or ""
    kept, cost = parse_answer(text, batch), float(answer.get("usage", {}).get("cost") or 0.0)
    CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps({"modele": model, "gardees": kept, "cout": cost}, ensure_ascii=False), encoding="utf-8")
    return kept, cost


def judge(model: str, limit: int | None) -> None:
    phrases = read_jsonl(PHRASES)
    if not phrases:
        raise SystemExit("aucune phrase : lancer d'abord `extraire`")
    batches = [phrases[i:i + BATCH] for i in range(0, len(phrases), BATCH)][:limit]
    prompt, key = PROMPT_PATH.read_text(encoding="utf-8"), shot_log.read_key()

    def run(batch: list[dict]) -> tuple[list[dict], float]:
        try:
            return judge_batch(batch, model, prompt, key)
        except (RuntimeError, ValueError, KeyError) as e:
            logger.error(f"lot {batch[0]['id']} : {e}")
            return [], 0.0

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(run, batches))
    cost = sum(c for _, c in results)
    logger.info(f"{len(batches)} lots jugés, {sum(len(k) for k, _ in results)} phrases gardées, coût {cost:.3f} $")
    collect()


def collect() -> None:
    """Every kept phrase of every cached batch, joined to its phrase: the cache is the single source."""
    by_id = {p["id"]: p for p in read_jsonl(PHRASES)}
    kept = {}
    for path in sorted(CACHE.glob("*.json")):
        for item in json.loads(path.read_text(encoding="utf-8"))["gardees"]:
            if item["id"] in by_id:
                kept[item["id"]] = by_id[item["id"]] | item
    JUDGED.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in kept.values()), encoding="utf-8")


def clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def write_md() -> None:
    state = load_json(STATE, {})
    judged = [p for p in read_jsonl(JUDGED) if state.get(p["id"], {}).get("statut") != "ecarte"]
    out = ["# Phrases-accroches", "",
           f"Phrases dites pendant les tournages qui pourraient ouvrir un Reel, jugées par un modèle ({len(judged)} "
           "gardées). Le score est un premier tri, jamais un choix : écouter la phrase et regarder le plan avant de "
           "la proposer. Régénéré par `tools/phrases_accroche.py liste`.", ""]
    for kind in TYPES:
        rows = sorted((p for p in judged if p["type"] == kind), key=lambda p: (-p["score"], -p["seule"], p["id"]))
        if not rows:
            continue
        out += [f"## {kind} ({len(rows)})", "", "| Score | Seule | Phrase | Jour, rush, temps | Avant | Statut |",
                "| --- | --- | --- | --- | --- | --- |"]
        for p in rows[:SHOWN_PER_TYPE]:
            mark = state.get(p["id"], {}).get("statut", "")
            out.append(f"| {p['score']} | {'oui' if p['seule'] else 'non'} | « {p['texte']} » | `{p['id']}` "
                       f"({clock(p['debut'])}) | {p['avant'][:80]} | {mark} |")
        out.append("")
    OUT_MD.write_text("\n".join(out), encoding="utf-8")
    logger.info(f"{OUT_MD}")


def mark(pid: str, status: str, note: str) -> None:
    state = load_json(STATE, {})
    state[pid] = {"statut": status, "note": note}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def as_json() -> dict:
    """Read-only view for a dashboard: every kept phrase with the creator's mark (statut « a-trier » when none)."""
    state = load_json(STATE, {})
    phrases = [p | {"statut": state.get(p["id"], {}).get("statut", "a-trier"), "note": state.get(p["id"], {}).get("note", "")}
               for p in read_jsonl(JUDGED)]
    phrases.sort(key=lambda p: (p["statut"] != "a-trier", -p["score"], p["id"]))
    return {"version": JSON_VERSION, "types": list(TYPES), "statuts": ["a-trier", *STATUSES], "phrases": phrases}


def unmark(pid: str) -> None:
    """Back to « a-trier »: the creator's mark is removed (undo of garder or ecarter)."""
    state = load_json(STATE, {})
    if state.pop(pid, None) is None:
        raise SystemExit(f"aucune décision à annuler pour : {pid}")
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("extraire", "juger", "liste", "json", "marquer", "garder", "ecarter", "remettre"))
    parser.add_argument("cible", nargs="*")
    parser.add_argument("--modele", default=DEFAULT_MODEL)
    parser.add_argument("--limite", type=int, help="nombre de lots au plus (juger)")
    parser.add_argument("--note", default="")
    parser.add_argument("--ouvrir", action="store_true")
    args = parser.parse_args()
    if args.action == "extraire":
        extract()
    elif args.action == "juger":
        judge(args.modele, args.limite)
        write_md()
    elif args.action == "liste":
        collect()
        write_md()
        if args.ouvrir:
            subprocess.run(["code", "-r", str(OUT_MD)], check=False, timeout=30)
    elif args.action == "json":
        print(json.dumps(as_json(), ensure_ascii=False, indent=1))
    else:
        decide(args)


def decide(args: argparse.Namespace) -> None:
    """marquer <id> retenu|ecarte, a dashboard's shortcuts garder <id> and ecarter <id>, and remettre <id> (undo)."""
    if args.action == "remettre":
        if len(args.cible) != 1:
            raise SystemExit("remettre <id>")
        unmark(args.cible[0])
        write_md()
        return
    shortcut = {"garder": "retenu", "ecarter": "ecarte"}.get(args.action)
    pid, status = (args.cible[0] if args.cible else "", shortcut) if shortcut else (args.cible + ["", ""])[:2]
    if not pid or status not in STATUSES or (shortcut and len(args.cible) != 1):
        raise SystemExit("marquer <id> retenu|ecarte, garder <id> ou ecarter <id>")
    if pid not in {p["id"] for p in read_jsonl(JUDGED)}:
        raise SystemExit(f"phrase inconnue : {pid}")
    mark(pid, status, args.note)
    write_md()


if __name__ == "__main__":
    main()
