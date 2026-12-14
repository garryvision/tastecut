"""Rescue of a chunk the provider's content filter refused (shot_log.py).

A filter refusal is often a false positive set off by a few seconds. In order:
1. cut the chunk in halves and send each half again to the same model;
2. a half still refused goes to FALLBACK_MODEL, its moments marked "timing": "approx"
   (Gemini describes well but places times loosely, measured on 27 April);
3. a half nobody would watch becomes an "unanalyzed" moment, so the gap stays visible
   in the shot log and Opus can look at its frames himself.
"""

from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path

logger = logging.getLogger("shot_log")

FALLBACK_MODEL = "google/gemini-3.8-flash"
REFUSAL_MARKERS = ("data_inspection_failed", "inappropriate content", "content_filter",
                   "fin_en_erreur")  # answer cut by the provider, finish_reason "error" (shot_log.watch_chunk)


def is_refusal(error: Exception) -> bool:
    text = str(error).lower()
    return any(marker in text for marker in REFUSAL_MARKERS)


def split_chunk(chunk: dict, proxies: Path) -> list[dict]:
    """Two halves of the proxy, cut without re-encoding the sound or the picture twice."""
    half = chunk["duration"] / 2
    halves = []
    for index, start in enumerate((0.0, half)):
        name = f"{Path(chunk['chunk']).stem}-{'ab'[index]}.mp4"
        dst = proxies / name
        if not dst.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{half:.3f}",
                            "-i", str(proxies / chunk["chunk"]), "-c:v", "libx264", "-preset", "veryfast",
                            "-c:a", "aac", "-ac", "1", str(dst)], check=True)
        halves.append({**chunk, "chunk": name, "offset": round(chunk["offset"] + start, 3),
                       "duration": round(half, 3)})
    return halves


def unanalyzed(chunk: dict) -> list[dict]:
    return [{"rush": chunk["rush"], "start": chunk["offset"],
             "end": round(chunk["offset"] + chunk["duration"], 2),
             "action": "NON ANALYSÉ : refusé par les filtres des fournisseurs, à regarder",
             "speech": "", "interest": None, "unanalyzed": True}]


def watch_half(half: dict, model: str, prompt: str, key: str, cache_dir: Path) -> tuple[list[dict], float]:
    from shot_log import model_slug, to_rush_timeline, watch_chunk
    try:
        record = watch_chunk(half, model, prompt, key, cache_dir)
        return to_rush_timeline(half, record), float(record["usage"].get("cost") or 0)
    except (RuntimeError, ValueError, json.JSONDecodeError, KeyError) as e:
        if not is_refusal(e):
            raise
        logger.warning(f"{half['chunk']} : encore refusé, essai avec {FALLBACK_MODEL}")
    backup_dir = cache_dir.parent / f"{model_slug(FALLBACK_MODEL)}-fallback-{cache_dir.name.rsplit('-', 1)[-1]}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    try:
        record = watch_chunk(half, FALLBACK_MODEL, prompt, key, backup_dir)
    except (RuntimeError, ValueError, json.JSONDecodeError, KeyError) as e:
        logger.error(f"{half['chunk']} : non analysé ({e})")
        return unanalyzed(half), 0.0
    moments = [{**m, "timing": "approx", "model": FALLBACK_MODEL} for m in to_rush_timeline(half, record)]
    return moments, float(record["usage"].get("cost") or 0)


def rescue(chunk: dict, model: str, prompt: str, key: str, cache_dir: Path) -> tuple[list[dict], float]:
    """Moments for a refused chunk, on the rush timeline, and what they cost."""
    proxies = Path(cache_dir).parents[1] / "proxies"
    moments, cost = [], 0.0
    for half in split_chunk(chunk, proxies):
        half_moments, half_cost = watch_half(half, model, prompt, key, cache_dir)
        moments.extend(half_moments)
        cost += half_cost
    logger.info(f"{chunk['chunk']} : repêché en deux moitiés, {len(moments)} moments")
    return moments, cost
