#!/usr/bin/env python3
"""Shot log of a filming day: a cloud video model watches every proxy chunk, with sound.

Reads derush/<day>/proxies.json (rush_proxy.py), sends each chunk to one OpenRouter model and
writes derush/<day>/shotlog-<model>.json: moments on the rush timeline (offset added), with
action, words, sharpness, 9:16, interest and hook. Every answer is cached per chunk, model and
prompt version, so a chunk is never paid twice. The key is read from the Keychain (service
openrouter-api-key, account $TASTECUT_KEYCHAIN_ACCOUNT, default tastecut), else from OPENROUTER_API_KEY.

--transcription (13 December 2026) is for a model that sees but does not hear: the local Whisper words of the chunk
(derush/<day>/words, tools/transcribe_proxies.py) are given with the video, timed from the chunk's start.

    python3 -I tools/shot_log.py --day 2026-04-27 --model google/gemini-3.8-flash
    python3 -I tools/shot_log.py --day 2026-04-27 --model qwen/qwen4-35b-a3b --transcription --limit 1
"""

from __future__ import annotations

import argparse
import base64
import http.client
import json
import logging
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from shot_fallback import is_refusal, rescue

logger = logging.getLogger("shot_log")

ROOT = Path(__file__).resolve().parent.parent
PROMPT_PATH = Path(__file__).resolve().parent / "templates/shotlog_prompt.md"
PROMPT_VERSION = "v1"
ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT_S = 600
RETRIES = 5
RETRY_WAIT_S = 20
WORKERS = 4
MIN_CHUNK_S = 2.0     # shorter rush tails are refused as "too short" by Alibaba (14 December 2026) and hold nothing
KEY_SERVICE, KEY_ACCOUNT = "openrouter-api-key", __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
PHRASE_GAP_S = 1.0   # a silence this long starts a new line of the transcript
TRANSCRIPT_NOTE = ("\n\nTu vois la vidéo sans entendre le son. Voici la transcription de sa parole (Whisper, temps en "
                   "secondes depuis le début de cette vidéo) ; recopie-la dans \"speech\" pour les moments concernés :\n")
RETRYABLE = {408, 429, 500, 502, 503, 504}
FIELDS = ("start", "end", "action", "speech", "subject", "sharpness", "vertical_ok",
          "interest", "hook", "formats", "why")


def model_slug(model: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", model.lower()).strip("-")


PROVIDER: str | None = None   # --fournisseur: one OpenRouter provider (the cheapest may serve a 4-bit model)
NO_REASONING = False          # --sans-reflexion: the model answers without thinking first (faster, cheaper)


def request_body(model: str, chunk_path: Path, prompt: str, processing: str | None = None) -> dict:
    data = base64.b64encode(chunk_path.read_bytes()).decode("ascii")
    content = [{"type": "text", "text": prompt},
               {"type": "video_url", "video_url": {"url": f"data:video/mp4;base64,{data}"}}]
    if processing:  # Gemini only: "static" samples at a fixed rate, "agentic" navigates the timeline
        content[1]["processing"] = processing
    body = {"model": model, "messages": [{"role": "user", "content": content}],
            "response_format": {"type": "json_object"}, "usage": {"include": True}}
    if PROVIDER:
        body["provider"] = {"order": [PROVIDER], "allow_fallbacks": False}
    if NO_REASONING:
        body["reasoning"] = {"enabled": False}
    return body


def post(body: dict, key: str) -> dict:
    payload = json.dumps(body).encode("utf-8")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
               "X-Title": "tastecut derush"}
    for attempt in range(1, RETRIES + 1):
        req = urllib.request.Request(ENDPOINT, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8", "replace")[:300]
            except (OSError, ValueError, http.client.HTTPException):  # body cut short by the server
                detail = e.reason
            if e.code not in RETRYABLE or attempt == RETRIES:
                raise RuntimeError(f"HTTP {e.code} : {detail}") from e
            logger.warning(f"HTTP {e.code}, nouvel essai dans {RETRY_WAIT_S * attempt} s")
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as e:
            # URLError, timeout, connection reset or body cut short while reading, empty body (14 December 2026)
            if attempt == RETRIES:
                raise RuntimeError(f"réseau : {e}") from e
            logger.warning(f"réseau ({e}), nouvel essai")
        time.sleep(RETRY_WAIT_S * attempt)
    raise RuntimeError("échec après plusieurs essais")


def parse_moments(text: str) -> list[dict]:
    """Validate the model's JSON at the boundary; tolerate code fences around it."""
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    data = json.loads(cleaned)
    moments = data.get("moments") if isinstance(data, dict) else data
    if not isinstance(moments, list):
        raise ValueError("pas de liste « moments »")
    valid = []
    for m in moments:
        if isinstance(m, dict) and isinstance(m.get("start"), (int, float)) \
                and isinstance(m.get("end"), (int, float)) and m["end"] > m["start"]:
            valid.append({k: m.get(k) for k in FIELDS})
    return valid


def watch_chunk(chunk: dict, model: str, prompt: str, key: str, cache_dir: Path,
                processing: str | None = None) -> dict:
    cache = cache_dir / f"{Path(chunk['chunk']).stem}.json"
    if cache.exists():
        with cache.open(encoding="utf-8") as handle:
            return json.load(handle)
    proxy = ROOT / "derush" / chunk["day"] / "proxies" / chunk["chunk"]
    started = time.monotonic()
    answer = post(request_body(model, proxy, prompt, processing), key)
    choice = answer["choices"][0]
    if choice.get("finish_reason") == "error":
        # Alibaba cuts some chunks mid-answer at no cost (14 December 2026): rescued like a filter refusal
        raise RuntimeError(f"fin_en_erreur chez le fournisseur ({choice.get('native_finish_reason')})")
    text = choice["message"].get("content") or ""
    record = {"chunk": chunk["chunk"], "model": answer.get("model", model),
              "seconds": round(time.monotonic() - started, 1), "usage": answer.get("usage", {}),
              "moments": parse_moments(text), "raw": text}
    with cache.open("w", encoding="utf-8") as handle:
        json.dump(record, handle, ensure_ascii=False, indent=1)
    logger.info(f"{chunk['chunk']} : {len(record['moments'])} moments, "
                f"{record['usage'].get('cost', '?')} $, {record['seconds']} s")
    return record


def to_rush_timeline(chunk: dict, record: dict) -> list[dict]:
    out = []
    for m in record["moments"]:
        start = max(0.0, min(m["start"], chunk["duration"]))
        end = max(start, min(m["end"], chunk["duration"]))
        out.append({**m, "rush": chunk["rush"], "start": round(chunk["offset"] + start, 2),
                    "end": round(chunk["offset"] + end, 2)})
    return out


def read_key() -> str:
    found = subprocess.run(["security", "find-generic-password", "-a", KEY_ACCOUNT, "-s", KEY_SERVICE, "-w"],
                           capture_output=True, text=True, check=False)
    key = found.stdout.strip() if found.returncode == 0 else os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise SystemExit(f"clé OpenRouter absente : security add-generic-password -a {KEY_ACCOUNT} -s {KEY_SERVICE} -w")
    return key


def chunk_transcript(chunk: dict) -> str:
    """Whisper words of the chunk's rush that fall inside it, in lines split at silences, timed from its start."""
    words_dir = ROOT / "derush" / chunk["day"] / "words"
    path = next((p for p in (words_dir / f"{chunk['rush']}.json", words_dir / f"{chunk['day']}-{chunk['rush']}.json")
                 if p.exists()), None)
    if not path:
        return ""
    words = [w for w in json.loads(path.read_text(encoding="utf-8"))["words"]
             if chunk["offset"] <= w["start"] < chunk["offset"] + chunk["duration"]]
    lines, current = [], []
    for w in words:
        if current and w["start"] - current[-1]["end"] > PHRASE_GAP_S:
            lines.append(current)
            current = []
        current.append(w)
    lines += [current] if current else []
    return "\n".join(f"[{l[0]['start'] - chunk['offset']:.1f}-{l[-1]['end'] - chunk['offset']:.1f}] "
                     + " ".join(w["text"] for w in l) for l in lines)


def run_day(day: str, model: str, limit: int | None, processing: str | None = None, transcript: bool = False,
            workers: int | None = None) -> Path:
    key = read_key()
    with (ROOT / "derush" / day / "proxies.json").open(encoding="utf-8") as handle:
        chunks = [{**c, "day": day} for c in json.load(handle)][:limit]
    skipped = [c["chunk"] for c in chunks if c["duration"] < MIN_CHUNK_S]
    if skipped:
        logger.info(f"morceaux de moins de {MIN_CHUNK_S} s sautés : {', '.join(skipped)}")
    chunks = [c for c in chunks if c["duration"] >= MIN_CHUNK_S]
    prompt = PROMPT_PATH.read_text(encoding="utf-8")
    variant = f"{model_slug(model)}{'-' + processing if processing else ''}{'-transcription' if transcript else ''}{'-sans-reflexion' if NO_REASONING else ''}"
    cache_dir = ROOT / "derush" / day / "cache" / f"{variant}-{PROMPT_VERSION}"
    cache_dir.mkdir(parents=True, exist_ok=True)
    moments, cost, failures = [], 0.0, []
    with ThreadPoolExecutor(max_workers=workers or WORKERS) as pool:
        futures = {pool.submit(watch_chunk, c, model, prompt + (TRANSCRIPT_NOTE + (chunk_transcript(c) or "(aucune parole)")
                                                                  if transcript else ""), key, cache_dir, processing): c
                   for c in chunks}
        for future, chunk in futures.items():
            try:
                record = future.result()
            except (RuntimeError, ValueError, json.JSONDecodeError, KeyError) as e:
                if is_refusal(e):
                    rescued, rescue_cost = rescue(chunk, model, prompt, key, cache_dir)
                    moments.extend(rescued)
                    cost += rescue_cost
                    continue
                logger.error(f"{chunk['chunk']} : {e}")
                failures.append(chunk["chunk"])
                continue
            moments.extend(to_rush_timeline(chunk, record))
            cost += float(record["usage"].get("cost") or 0)
    moments.sort(key=lambda m: (m["rush"], m["start"]))
    out = ROOT / "derush" / day / f"shotlog-{variant}.json"
    with out.open("w", encoding="utf-8") as handle:
        json.dump({"day": day, "model": model, "prompt": PROMPT_VERSION, "cost_usd": round(cost, 4),
                   "failed_chunks": failures, "moments": moments}, handle, ensure_ascii=False, indent=1)
    logger.info(f"{len(moments)} moments, {cost:.4f} $, {len(failures)} échecs -> {out}")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--day", required=True)
    parser.add_argument("--model", required=True, help="identifiant OpenRouter")
    parser.add_argument("--limit", type=int, help="ne traiter que les N premiers morceaux (essai)")
    parser.add_argument("--processing", choices=("static", "agentic"), help="mode vidéo de Gemini")
    parser.add_argument("--transcription", action="store_true", help="donner la transcription Whisper (modèle sans son)")
    parser.add_argument("--fournisseur", help="un seul fournisseur OpenRouter, par exemple Alibaba")
    parser.add_argument("--sans-reflexion", action="store_true", help="désactiver la réflexion du modèle")
    parser.add_argument("--paralleles", type=int, help=f"appels en même temps (défaut {WORKERS})")
    args = parser.parse_args()
    global PROVIDER, NO_REASONING
    PROVIDER, NO_REASONING = args.fournisseur, args.sans_reflexion
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    run_day(args.day, args.model, args.limit, args.processing, args.transcription, args.paralleles)


if __name__ == "__main__":
    main()
