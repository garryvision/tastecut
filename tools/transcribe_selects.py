#!/usr/bin/env python3
"""Transcribe selected HyperFrames clips locally with whisper.cpp and VAD."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from lexicon import whisper_prompt


def run(args: list[str]) -> None:
    result = subprocess.run(args, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"{' '.join(args[:2])} failed: {result.stderr[-700:]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--model", type=Path, default=Path.home() / ".cache/whisper-models/ggml-large-v3-turbo.bin")
    parser.add_argument("--vad-model", type=Path, default=Path.home() / ".cache/whisper-models/ggml-silero-v5.1.2.bin")
    parser.add_argument("--language", default="fr", help="Whisper language, or auto")
    args = parser.parse_args()
    project = args.project.expanduser().resolve()
    ledger_path = project / "assets/selects/selects.json"
    if not ledger_path.is_file():
        parser.error(f"missing {ledger_path}; run import_selects.py first")
    if not args.model.is_file() or not args.vad_model.is_file():
        parser.error("Whisper or VAD model not found; supply --model and --vad-model")
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    out = project / "assets/selects/transcripts"
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for row in ledger:
        asset = project / row["asset"]
        if not row["has_audio"]:
            summary.append({"asset": row["asset"], "status": "no_audio_stream"})
            continue
        stem = asset.stem
        wav = out / f"{stem}.wav"
        prefix = out / stem
        try:
            run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(asset),
                 "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
            run(["whisper-cli", "-m", str(args.model), "-vm", str(args.vad_model), "--vad",
                 "-l", args.language, *whisper_prompt(), "-oj", "-of", str(prefix), "-f", str(wav)])
            transcript = json.loads(Path(str(prefix) + ".json").read_text(encoding="utf-8"))
            segments = transcript.get("transcription", [])
            summary.append({"asset": row["asset"], "status": "possible_speech" if segments else "no_speech_detected",
                            "segments": segments, "note": "Whisper may hallucinate on music/noise; verify by listening."})
            print(f"{asset.name}: {len(segments)} segment(s) à écouter", flush=True)
        finally:
            wav.unlink(missing_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Transcripts : {out / 'summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
