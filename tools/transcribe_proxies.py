#!/usr/bin/env python3
"""Word timestamps of whole rushes from the audio of their light proxies, one rush at a time.

For scouting only (sound is 48 kbps): subtitles are transcribed again from the selected clips.
Existing JSON files are kept, so the run can be resumed. Run it under nice, alone.

    nice -n 15 python3 -I tools/transcribe_proxies.py 2026-10-28 --out review/bloc-demenagement/words
    nice -n 15 python3 -I tools/transcribe_proxies.py 2026-10-27 --rushes 0097 0098 --out ...
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger("transcribe_proxies")

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_RATE = 16000


def rush_wav(chunks: list[dict], proxies: Path, wav: Path) -> None:
    """Join the audio of a rush's chunks into one mono 16 kHz WAV."""
    listing = wav.with_suffix(".txt")
    listing.write_text("".join(f"file '{proxies / c['chunk']}'\n" for c in chunks), encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), str(wav)], check=True)


def transcribe(chunks: list[dict], day: str, out: Path) -> None:
    proxies = ROOT / "derush" / day / "proxies"
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "rush.wav"
        rush_wav(chunks, proxies, wav)
        subprocess.run([sys.executable, "-I", str(ROOT / "tools/word_timestamps.py"), "--wav", str(wav), "--out", str(out)],
                       check=True, capture_output=True)


def shared_rushes(days: list[str]) -> set[str]:
    """Rush numbers found on several of these days: their files get the day in front."""
    seen: dict[str, int] = {}
    for day in days:
        with (ROOT / "derush" / day / "proxies.json").open(encoding="utf-8") as handle:
            for rush in {c["rush"] for c in json.load(handle)}:
                seen[rush] = seen.get(rush, 0) + 1
    return {rush for rush, count in seen.items() if count > 1}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("days", nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rushes", nargs="*")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args.out.mkdir(parents=True, exist_ok=True)
    shared = shared_rushes(args.days)
    for day in args.days:
        with (ROOT / "derush" / day / "proxies.json").open(encoding="utf-8") as handle:
            manifest = json.load(handle)
        rushes: dict[str, list[dict]] = {}
        for chunk in manifest:
            rushes.setdefault(chunk["rush"], []).append(chunk)
        for rush, chunks in rushes.items():
            out = args.out / (f"{day}-{rush}.json" if rush in shared else f"{rush}.json")
            if out.exists() or (args.rushes and rush not in args.rushes):
                continue
            try:
                transcribe(chunks, day, out)
            except (subprocess.CalledProcessError, OSError) as e:
                logger.exception(f"{rush} : échec ({e})")
                continue
            logger.info(f"{rush} : fait")


if __name__ == "__main__":
    main()
