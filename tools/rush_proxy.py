#!/usr/bin/env python3
"""Light proxies of a filming day, cut in chunks, for a cloud video model to watch.

Each rush becomes chunks of at most CHUNK_S seconds: 360p, 2 frames per second, D-Log M
converted to Rec.709 with the official DJI LUT, mono sound. The manifest keeps every chunk's
offset in its rush, so the model's local times can be put back on the rush timeline.
Sources are only read. Existing chunks are kept (the work is cached).

    python3 -I tools/rush_proxy.py "~/Movies/Rushes/2026/04/04_27" --day 2026-04-27
    python3 -I tools/rush_proxy.py "/Volumes/.../01_RAW/2025/ASIE DERUSH ALAN" --day "2025-ASIE DERUSH ALAN" --tout

--tout (14 December 2026, the 2025 folders: iPhone .MOV, DaVinci exports, one sub-folder per session) takes every video
the rush map counts (carte_rushs.rushes: .mp4 and .mov, up to two sub-folders down) and applies the D-Log M LUT only to
DJI_*.MP4 files. A file in a sub-folder gets its path as rush id (« 27-08-25-rush-IMG_1791 »), a file at the root its
name, as without --tout.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from carte_rushs import rushes as all_videos  # noqa: E402

logger = logging.getLogger("rush_proxy")

ROOT = Path(__file__).resolve().parent.parent
DLOGM_LUT = Path(__file__).resolve().parent / "templates/luts/dji-dlogm-709.cube"
CHUNK_S = 120.0
HEIGHT = 360
FPS = 2
VIDEO_KBPS = 250
AUDIO_KBPS = 48
MIN_RUSH_S = 1.0
RUSH_ID = re.compile(r"_(\d{4})_D\.MP4$", re.IGNORECASE)


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        text=True, capture_output=True, check=True).stdout.strip()
    return float(out or 0)


def rush_id(path: Path) -> str:
    match = RUSH_ID.search(path.name)
    return match.group(1) if match else path.stem


def encode_chunk(src: Path, dst: Path, start: float, length: float, dlogm: bool) -> None:
    # Fewer frames and pixels first: the LUT then runs on 360p, not on 4K.
    filters = [f"fps={FPS}", f"scale=-2:{HEIGHT}"]
    if dlogm:
        filters.append(f"lut3d=file='{DLOGM_LUT}':interp=tetrahedral")
    cmd = ["ffmpeg", "-v", "error", "-y", "-hwaccel", "videotoolbox",
           "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(src),
           "-vf", ",".join(filters), "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{VIDEO_KBPS}k",
           "-c:a", "aac", "-ac", "1", "-b:a", f"{AUDIO_KBPS}k", "-movflags", "+faststart", str(dst)]
    subprocess.run(cmd, check=True)


def path_id(path: Path, folder: Path) -> str:
    """--tout: the rush id of a file in a sub-folder is its relative path, without spaces or slashes."""
    parts = path.relative_to(folder).with_suffix("").parts
    return rush_id(path) if len(parts) == 1 else re.sub(r"[^A-Za-z0-9_-]+", "-", "-".join(parts)).strip("-")


def select(folder: Path, every: bool) -> tuple[list[Path], dict[Path, str]]:
    if not every:
        found = sorted(p for p in folder.iterdir() if p.suffix.lower() == ".mp4" and not p.name.startswith("._"))
        return found, unique_ids(found)
    found = all_videos(folder)
    return found, {p: path_id(p, folder) for p in found}


def unique_ids(rushes: list[Path]) -> dict[Path, str]:
    """Rush numbers restart when the camera's counter resets: a repeated number gets its time."""
    ids = [rush_id(p) for p in rushes]
    stamp = re.compile(r"_\d{8}(\d{6})_")
    out = {}
    for path, rid in zip(rushes, ids):
        match = stamp.search(path.name)
        out[path] = f"{rid}-{match.group(1)}" if ids.count(rid) > 1 and match else rid
    return out


def chunk_bounds(duration: float) -> list[tuple[float, float]]:
    bounds, start = [], 0.0
    while start < duration - 0.05:
        bounds.append((start, min(CHUNK_S, duration - start)))
        start += CHUNK_S
    return bounds


def proxy_rush(src: Path, rid: str, out_dir: Path, dlogm: bool) -> list[dict]:
    duration = probe_duration(src)
    if duration < MIN_RUSH_S:
        logger.warning(f"{src.name} : {duration:.2f} s, ignoré")
        return []
    chunks = []
    for index, (start, length) in enumerate(chunk_bounds(duration)):
        dst = out_dir / f"{rid}-c{index:02d}.mp4"
        if not dst.exists():
            encode_chunk(src, dst, start, length, dlogm)
        chunks.append({"rush": rid, "source": str(src), "chunk": dst.name,
                       "offset": round(start, 3), "duration": round(length, 3),
                       "rush_duration": round(duration, 3)})
    return chunks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("day_dir", type=Path, help="dossier de rushs d'une journée")
    parser.add_argument("--day", required=True, help="journée, ex. 2026-04-27")
    parser.add_argument("--no-dlogm", action="store_true", help="rushs déjà en Rec.709")
    parser.add_argument("--tout", action="store_true", help="toutes les vidéos, .mov et sous-dossiers compris")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if not args.day_dir.is_dir():
        raise SystemExit(f"dossier introuvable : {args.day_dir}")
    out_dir = ROOT / "derush" / args.day / "proxies"
    out_dir.mkdir(parents=True, exist_ok=True)
    rushes, ids = select(args.day_dir, args.tout)
    manifest = []
    for src in rushes:
        logger.info(f"{src.name} -> {ids[src]}")
        dlogm = not args.no_dlogm and (not args.tout or src.name.upper().startswith("DJI_") and src.suffix.lower() == ".mp4")
        manifest.extend(proxy_rush(src, ids[src], out_dir, dlogm))
    manifest_path = out_dir.parent / "proxies.json"
    with manifest_path.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=1)
    size = sum((out_dir / c["chunk"]).stat().st_size for c in manifest)
    logger.info(f"{len(rushes)} rushs, {len(manifest)} morceaux, {size / 1e6:.0f} Mo -> {manifest_path}")


if __name__ == "__main__":
    main()
