#!/usr/bin/env python3
"""Build a read-only visual/audio contact sheet for one filming-day directory.

Only derived JPEG/MP3/JSON/CSV/HTML files are written to --out. Source files are
probed and seeked but never copied or modified.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
import subprocess
from pathlib import Path


VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".mkv"}


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, text=True, capture_output=True, check=True)


def probe(path: Path) -> dict:
    result = run([
        "ffprobe", "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(path),
    ])
    return json.loads(result.stdout)


def sample_times(duration: float, count: int) -> list[float]:
    if duration <= 0:
        return []
    return [round(max(0, min(duration - 0.05, duration * (i + 0.5) / count)), 3)
            for i in range(count)]


def sample_frame(source: Path, at: float, target: Path) -> dict:
    metadata = target.with_suffix(".txt")
    result = run([
        "ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", str(at),
        "-i", str(source), "-map", "0:v:0", "-frames:v", "1",
        "-vf", f"scale=480:-2,blurdetect,signalstats,metadata=mode=print:file={metadata}",
        "-q:v", "4", str(target),
    ])
    metrics: dict[str, float] = {}
    match = re.search(r"blur mean:\s*([0-9.]+)", result.stderr)
    if match:
        metrics["blur_edge_width"] = round(float(match.group(1)), 3)
    if metadata.exists():
        for key, value in re.findall(r"lavfi\.signalstats\.(YAVG|YLOW|YHIGH|SATAVG)=([0-9.]+)", metadata.read_text()):
            metrics[key.lower()] = round(float(value), 2)
        metadata.unlink()
    return metrics


def audio_preview(source: Path, at: float, target: Path, seconds: float) -> None:
    run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", str(at), "-i", str(source), "-map", "0:a:0", "-t", str(seconds),
        "-ac", "1", "-ar", "16000", "-b:a", "64k", str(target),
    ])


def gallery(records: list[dict], out: Path) -> None:
    parts = ["""<!doctype html><html lang=\"fr\"><meta charset=\"utf-8\">
<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">
<title>Audit des rushs</title><style>
body{font:15px system-ui;background:#171717;color:#eee;max-width:1400px;margin:auto;padding:24px}
h1{font-size:24px}h2{font-size:19px;margin:0 0 8px}p{color:#bbb}section{border-top:1px solid #555;padding:20px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
figure{margin:0;background:#282828;padding:8px}.pair{display:flex;gap:6px;height:240px}
img{width:50%;height:100%;object-fit:contain;background:#111}.portrait{object-fit:cover;aspect-ratio:9/16;width:auto;max-width:50%}
figcaption{font-size:12px;color:#ccc;line-height:1.5}audio{width:280px;max-width:100%}
code{overflow-wrap:anywhere}
</style><h1>Audit des rushs — première passe</h1>
<p>Chaque échantillon montre le cadre original et un aperçu 9:16 centré. Ce cadrage automatique est provisoire. Les vignettes ne prouvent pas qu’un plan entier est net. Le score de flou décrit les contours de l’image : comparer seulement des scènes similaires, puis regarder le mouvement à taille téléphone. Écouter les extraits avant de qualifier parole ou musique.</p>"""]
    for rec in records:
        name = html.escape(rec["name"])
        meta = f'{rec["duration_s"]:.1f} s · {rec["width"]} × {rec["height"]} · {"audio" if rec["has_audio"] else "sans audio"}'
        parts.append(f"<section><h2>{name}</h2><p>{html.escape(meta)}<br><code>{html.escape(rec['source'])}</code></p>")
        if rec.get("error"):
            parts.append(f"<p>Erreur : {html.escape(rec['error'])}</p>")
        parts.append('<div class="grid">')
        for sample in rec["samples"]:
            label = f'{sample["at_s"]:.1f} s'
            if "blur_edge_width" in sample["metrics"]:
                label += f' · flou indicatif {sample["metrics"]["blur_edge_width"]:.2f}'
            if "yavg" in sample["metrics"]:
                label += f' · Y {sample["metrics"]["yavg"]:.0f}'
            picture = html.escape(sample["image"])
            parts.append(f'<figure><div class="pair"><img loading="lazy" src="{picture}" alt="cadre original"><img class="portrait" loading="lazy" src="{picture}" alt="aperçu 9:16 centré"></div><figcaption>{html.escape(label)} · original / 9:16 centré</figcaption></figure>')
        parts.append("</div>")
        if rec["audio_previews"]:
            parts.append("<p>Écoutes rapides : ")
            for item in rec["audio_previews"]:
                parts.append(f'{item["at_s"]:.1f} s <audio controls preload="none" src="{html.escape(item["file"])}"></audio> ')
            parts.append("</p>")
        parts.append("</section>")
    parts.append("</html>")
    (out / "index.html").write_text("\n".join(parts), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", type=Path, help="folder containing a filming day")
    parser.add_argument("--out", type=Path, required=True, help="derived output folder outside source")
    parser.add_argument("--samples", type=int, default=8, help="evenly spaced frames per clip")
    parser.add_argument("--max-files", type=int, default=0, help="pilot limit (0 = all videos)")
    parser.add_argument("--name", help="only files whose name contains this text")
    args = parser.parse_args()
    day = args.day.expanduser().resolve()
    out = args.out.expanduser().resolve()
    if not day.is_dir():
        parser.error(f"not a directory: {day}")
    if out == day or day in out.parents:
        parser.error("--out must be outside the source day")
    if not 1 <= args.samples <= 30:
        parser.error("--samples must be between 1 and 30")
    if (out / "selection.csv").exists():
        parser.error(f"selection.csv already exists in {out}; choose a new --out to preserve annotations")
    files = sorted(p for p in day.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES)
    if args.name:
        files = [p for p in files if args.name.casefold() in p.name.casefold()]
    if args.max_files:
        files = files[:args.max_files]
    if not files:
        parser.error("no video files match this day and --name filter")
    out.mkdir(parents=True, exist_ok=True)
    (out / "frames").mkdir(exist_ok=True)
    (out / "audio").mkdir(exist_ok=True)
    records: list[dict] = []
    for number, source in enumerate(files, 1):
        if not day.is_dir():
            print(f"Source déconnectée après {len(records)} fichier(s) ; manifest.json partiel conservé dans {out}", flush=True)
            return 3
        rec: dict = {"source": str(source), "name": source.name, "samples": [], "audio_previews": []}
        try:
            data = probe(source)
            video = next(s for s in data["streams"] if s["codec_type"] == "video")
            duration = float(data["format"].get("duration", video.get("duration", 0)))
            rec.update(duration_s=round(duration, 3), width=video["width"], height=video["height"],
                       has_audio=any(s["codec_type"] == "audio" for s in data["streams"]))
            for index, at in enumerate(sample_times(duration, args.samples), 1):
                rel = f"frames/{number:03d}-{index:02d}.jpg"
                metrics = sample_frame(source, at, out / rel)
                rec["samples"].append({"at_s": at, "image": rel, "metrics": metrics})
            if rec["has_audio"]:
                audio_starts = [0.0] if duration <= 6 else sample_times(duration - 6, 2)
                for index, at in enumerate(audio_starts, 1):
                    rel = f"audio/{number:03d}-{index:02d}.mp3"
                    audio_preview(source, at, out / rel, min(6, duration))
                    rec["audio_previews"].append({"at_s": at, "file": rel})
        except (subprocess.CalledProcessError, KeyError, StopIteration, ValueError) as exc:
            rec["error"] = str(exc)
            rec.setdefault("duration_s", 0)
            rec.setdefault("width", 0)
            rec.setdefault("height", 0)
            rec.setdefault("has_audio", False)
        records.append(rec)
        (out / "manifest.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        gallery(records, out)
        print(f"[{number}/{len(files)}] {source.name}: {len(rec['samples'])} images, {len(rec['audio_previews'])} écoutes", flush=True)
    with (out / "selection.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["source", "at_s", "in_s", "out_s", "sujet_net", "geste", "recadrage_vertical", "fond", "son", "role", "decision", "raison"])
        for rec in records:
            for sample in rec["samples"]:
                writer.writerow([rec["source"], sample["at_s"], "", "", "", "", "", "", "", "", "", "", ""])
    print(f"Galerie : {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
