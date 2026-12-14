#!/usr/bin/env python3
"""Publishing block in each Reel note (reels/), so the creator can match video, cover and description.

After AirDrop, Photos lists every video then every cover: the note must say which file is which.
For each Reel folder of a day (EXPORTS/<NN sujet>/FINAL, NN = publication order), the block gives
the full path of each video with its format and the duration Photos shows, the retained cover with
its text (or a short description when it has none), small thumbnails of both, and the description
to paste. The block sits between two markers in the note and is rewritten on each run.

Cover text and image description come from `publication.json` next to EXPORTS:
{"01 revelation": {"texte": "une vision / archive 26 avril", "image": "gros plan de la plaque grise"}}
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import unicodedata
from pathlib import Path

START, END = "<!-- publier:debut -->", "<!-- publier:fin -->"
THUMB_WIDTH = 360
THUMB_AT_SECONDS = 0.5  # Photos shows a frame from the very start of the video
VIGNETTES = "_vignettes"
DESCRIPTION = re.compile(r"## Description à publier\n\n(.+?)(?:\n## |\Z)", re.S)

logger = logging.getLogger("publish_sheet")


def probe(video: Path) -> tuple[str, str]:
    """Format (« 9:16 » or « 16:9 ») and duration as Photos displays it (« 0:46 »)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:format=duration", "-of", "json", str(video)],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    stream = data["streams"][0]
    seconds = round(float(data["format"]["duration"]))
    fmt = "9:16 (vertical)" if stream["height"] > stream["width"] else "16:9 (horizontal)"
    return fmt, f"{seconds // 60}:{seconds % 60:02d}"


def thumbnail(src: Path, dest: Path, at: float | None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    seek = ["-ss", str(at)] if at is not None else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", *seek, "-i", str(src), "-frames:v", "1",
                    "-vf", f"scale={THUMB_WIDTH}:-2", "-q:v", "4", str(dest)], check=True)


def simple(text: str) -> str:
    """Lower case without accents, so « 05 evening with a friend » finds « … the evening with a friend - IA »."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def find_note(notes_dir: Path, sujet: str) -> Path | None:
    return next((n for n in notes_dir.glob("*.md") if simple(sujet) in simple(n.stem)), None)


def video_lines(videos: list[Path], thumbs: Path, folder: str) -> tuple[list[str], list[str]]:
    lines, embeds = [], []
    for video in videos:
        fmt, duration = probe(video)
        thumb = thumbs / f"{folder} - video {fmt[:4].replace(':', 'x')}.jpg"
        thumbnail(video, thumb, THUMB_AT_SECONDS)
        embeds.append(f"![[{thumb.name}\\|160]]")
        lines += [f"- **Vidéo {fmt}**, **{duration}** dans Photos : `{video.name}`",
                  f"  `{video}`"]
    if len(videos) > 1:
        lines.append("  > [!question] Deux formats validés : choisir lequel publier (le 9:16 remplit l'écran du Reel).")
    return lines, embeds


def block(folder: Path, order: int, total: int, info: dict, description: str, thumbs: Path) -> str:
    videos = sorted((folder / "FINAL").glob("*.mp4"))
    cover = next(iter(sorted((folder / "FINAL").glob("*RETENUE*.png"))), None)
    lines, embeds = video_lines(videos, thumbs, folder.name)
    if cover:
        cover_thumb = thumbs / f"{folder.name} - couverture.jpg"
        thumbnail(cover, cover_thumb, None)
        embeds.append(f"![[{cover_thumb.name}\\|160]]")
        texte = info.get("texte") or "aucun texte"
        lines += [f"- **Couverture**, texte : « {texte} » ; image : {info.get('image', 'à décrire')}",
                  f"  `{cover}`"]
    else:
        lines.append("- **Couverture** : aucune couverture RETENUE dans FINAL")
    heads = " | ".join(["Vidéo"] * len(videos) + (["Couverture"] if cover else []))
    table = [f"| {heads} |", "|" + "---|" * len(embeds), f"| {' | '.join(embeds)} |"]
    quoted = "\n".join(f"> {l}" if l else ">" for l in description.split("\n")) if description else "> à choisir"
    return "\n".join([START, f"## Publier : Reel {order} sur {total}", "", *table, "", *lines, "",
                      "**Description à coller** :", "", quoted, END])


def write_block(note: Path, new_block: str) -> None:
    text = note.read_text(encoding="utf-8")
    if START in text:
        text = re.sub(re.escape(START) + ".*?" + re.escape(END), lambda _: new_block, text, flags=re.S)
    else:
        text = text.replace("***\n", f"***\n\n{new_block}\n", 1)
    note.write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exports", type=Path, required=True, help="dossier EXPORTS d'une journée sur le disque")
    parser.add_argument("--notes", type=Path, required=True, help="dossier des notes des Reels de la journée")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    infos_path = args.exports.parent / "publication.json"
    infos = json.loads(infos_path.read_text(encoding="utf-8")) if infos_path.exists() else {}
    folders = sorted(p for p in args.exports.iterdir() if p.is_dir())
    for order, folder in enumerate(folders, 1):
        note = find_note(args.notes, folder.name.split(" ", 1)[1])
        if note is None:
            logger.error(f"{folder.name} : aucune note trouvée dans {args.notes}")
            continue
        found = DESCRIPTION.search(note.read_text(encoding="utf-8"))
        description = found.group(1).strip() if found else ""
        write_block(note, block(folder, order, len(folders), infos.get(folder.name, {}), description,
                                args.notes / VIGNETTES))
        logger.info(f"{note.name} : Reel {order} sur {len(folders)}")


if __name__ == "__main__":
    main()
