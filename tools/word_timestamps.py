#!/usr/bin/env python3
"""Mots horodatés en local : VAD Silero pour les zones de parole, whisper.cpp + DTW pour les mots.

Pourquoi ce montage en deux temps : dans whisper-cli 1.8, avec --vad, les temps
des jetons (et le DTW) restent exprimés dans l'audio compressé par le VAD, pas
dans le temps du rush. On découpe donc soi-même l'audio selon les segments VAD,
on transcrit chaque morceau avec DTW (flash attention coupée, sinon DTW est
désactivé), puis on recale chaque mot sur le temps d'origine.

Exemple :
    python3 -I tools/word_timestamps.py --wav review/intake/transcripts/0039.wav \
        --out review/bloc/words/0039.json
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import tempfile
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from lexicon import whisper_prompt

MODELS = Path.home() / ".cache/whisper-models"
WHISPER_MODEL = MODELS / "ggml-large-v3-turbo.bin"
VAD_MODEL = MODELS / "ggml-silero-v5.1.2.bin"
DTW_PRESET = "large.v3.turbo"
MERGE_GAP_S = 1.5        # segments VAD plus proches fusionnés dans un même morceau
MAX_CHUNK_S = 25.0       # reste sous la fenêtre de 30 s de Whisper
PAD_S = 0.4              # marge audio autour de chaque morceau
MAX_WORD_S = 1.2         # durée maximale prêtée à un mot isolé
VAD_TOLERANCE_S = 0.5    # un mot qui commence hors parole détectée est écarté
SEGMENT_LINE = re.compile(r"start = ([0-9.]+), end = ([0-9.]+)")
PUNCTUATION = set(".,?!…;:")
HALLUCINATIONS = re.compile(r"sous-titr|ST' ?501|amara|merci d'avoir regard", re.IGNORECASE)

logger = logging.getLogger("word_timestamps")


def run(command: list[str]) -> str:
    result = subprocess.run(command, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"{command[0]} a échoué : {result.stderr[-500:]}")
    return result.stdout


def vad_segments(wav: Path) -> list[tuple[float, float]]:
    """Zones de parole en secondes (Silero, réglages par défaut de whisper.cpp)."""
    out = run(["whisper-vad-speech-segments", "-vm", str(VAD_MODEL), "-f", str(wav)])
    return [(float(a) / 100, float(b) / 100) for a, b in SEGMENT_LINE.findall(out)]


def chunks_from(segments: list[tuple[float, float]], duration: float) -> list[tuple[float, float]]:
    """Fusionne les segments proches en morceaux de moins de MAX_CHUNK_S, avec marge."""
    merged: list[list[float]] = []
    for start, end in segments:
        if merged and start - merged[-1][1] < MERGE_GAP_S and end - merged[-1][0] < MAX_CHUNK_S:
            merged[-1][1] = end
        else:
            merged.append([start, end])
    return [(max(0.0, a - PAD_S), min(duration, b + PAD_S)) for a, b in merged]


def wav_duration(wav: Path) -> float:
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)]))


def transcribe_chunks(wav: Path, chunks: list[tuple[float, float]], tmp: Path) -> list[dict]:
    """Découpe l'audio et transcrit tous les morceaux en un seul appel whisper-cli."""
    files = []
    for index, (start, end) in enumerate(chunks):
        target = tmp / f"chunk{index:03d}.wav"
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(wav),
             "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-c:a", "pcm_s16le", str(target)])
        files.append(target)
    command = ["whisper-cli", "-m", str(WHISPER_MODEL), "-nfa", "--dtw", DTW_PRESET, "-l", "fr", "-ojf", *whisper_prompt()]
    for target in files:
        command += ["-f", str(target)]
    run(command)
    return [{"offset_s": start, "end_s": end, "whisper": json.loads(Path(f"{target}.json").read_text(encoding="utf-8"))}
            for (start, end), target in zip(chunks, files)]


def words_from_chunk(chunk: dict) -> list[dict]:
    """Assemble les jetons en mots ; début = temps DTW du premier jeton."""
    words: list[dict] = []
    for segment in chunk["whisper"].get("transcription", []):
        if HALLUCINATIONS.search(segment["text"]):
            logger.warning(f"hallucination écartée : {segment['text'].strip()}")
            continue
        for token in segment.get("tokens", []):
            text = token["text"]
            if text.startswith("[_"):
                continue
            dtw = token.get("t_dtw", -1)
            time = (dtw if dtw >= 0 else token["offsets"]["from"] / 10) / 100 + chunk["offset_s"]
            stripped = text.strip()
            if words and (stripped in PUNCTUATION or not text.startswith(" ")):
                words[-1]["text"] += stripped
                words[-1]["probs"].append(token["p"])
                continue
            words.append({"text": stripped, "start": time, "probs": [token["p"]]})
    return words


def finalize(words: list[dict], segments: list[tuple[float, float]]) -> tuple[list[dict], list[dict]]:
    """Calcule les fins de mots et écarte ceux qui tombent hors parole détectée."""
    kept, rejected = [], []
    for word in words:
        zone = next(((a, b) for a, b in segments if a - VAD_TOLERANCE_S <= word["start"] <= b + VAD_TOLERANCE_S), None)
        probs = word.pop("probs")
        word["p"] = round(min(probs), 3)  # le jeton le moins sûr signale le mot douteux
        (kept if zone else rejected).append({**word, "zone_end": zone[1] if zone else None})
    kept.sort(key=lambda w: w["start"])
    for index, word in enumerate(kept):
        next_start = kept[index + 1]["start"] if index + 1 < len(kept) else word["start"] + MAX_WORD_S
        end = min(next_start, word["start"] + MAX_WORD_S, max(word["zone_end"], word["start"] + 0.1))
        word["start"], word["end"] = round(word["start"], 2), round(max(end, word["start"] + 0.05), 2)
        word.pop("zone_end")
    return kept, rejected


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wav", type=Path, required=True, help="WAV mono 16 kHz du rush")
    parser.add_argument("--out", type=Path, required=True, help="JSON de sortie")
    args = parser.parse_args()
    segments = vad_segments(args.wav)
    chunks = chunks_from(segments, wav_duration(args.wav))
    logger.info(f"{args.wav.name} : {len(segments)} segments VAD, {len(chunks)} morceaux")
    raw = []
    if chunks:  # no speech detected: an empty word list, not a whisper-cli call without input (13 December 2026)
        with tempfile.TemporaryDirectory() as tmp:
            raw = transcribe_chunks(args.wav, chunks, Path(tmp))
    words: list[dict] = []
    for chunk in raw:
        words += words_from_chunk(chunk)
    kept, rejected = finalize(words, segments)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"source": str(args.wav), "method": f"whisper-cli -nfa --dtw {DTW_PRESET} -l fr par morceau VAD",
               "vad_segments": [[round(a, 2), round(b, 2)] for a, b in segments],
               "words": kept, "rejected_outside_vad": rejected, "chunks": raw}
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    logger.info(f"{len(kept)} mots gardés, {len(rejected)} écartés -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
