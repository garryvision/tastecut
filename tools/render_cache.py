#!/usr/bin/env python3
"""Never render the same thing twice (chantier A4, 13 December 2026): a fingerprint of everything a render reads.

The fingerprint covers index.html, the sub-compositions and every local file they name (path, size, modification
time: hashing gigabytes of video would cost more than the render), hyperframes.json and meta.json, the HyperFrames
version and the render options. finish_export.sh asks before rendering; a render with the same fingerprint, under
any name in renders/, is reused (an APFS clone: no extra disk space).

    python3 -I tools/render_cache.py empreinte <projet> [--options "..."]        # print the fingerprint
    python3 -I tools/render_cache.py chercher <projet> <sortie.mp4> [--options ...]  # exit 0 and reuse when found
    python3 -I tools/render_cache.py noter <projet> <sortie.mp4> [--options ...]     # after a render: record it
    python3 -I tools/render_cache.py image <projet> <rendu.mp4> [--options ...]      # exit 0 when only the sound changed

The image fingerprint (13 December 2026) is the same without what only touches the sound: <audio> elements and their
files, data-volume, data-fade-in and data-fade-out, data-has-audio or muted, the volume lanes of data-automation. When
it matches the stamp of an earlier render, finish_export.sh SON_SEUL=<that render> keeps its image and renders only the
sound (1 frame per second): one v02 was rendered 7 times on 13 December, mostly to adjust the sound.

On 13 December two montages were rendered twice with nothing changed (two December montages).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
VERSION_FILE = TOOLS / "templates/hyperframes-version.txt"
SUFFIX = ".empreinte"
REFERENCE = re.compile(r"""(?:src|href|data-composition-src|data-color-grading|data-src)\s*=\s*["']([^"'#?]+)["']|url\(\s*["']?([^"')#?]+)["']?\s*\)""")
EXTRA_FILES = ("hyperframes.json", "meta.json")
AUDIO_TAG = re.compile(r"<audio\b[^>]*>.*?</audio>", re.S)
SOUND_ATTR = re.compile(r'\s(?:data-volume|data-fade-in|data-fade-out)="[^"]*"|\sdata-has-audio="true"|\smuted\b')
AUTOMATION = re.compile(r"\sdata-automation='([^']*)'")
HF_ID = re.compile(r'\sdata-hf-id="[^"]*"')
BARE_PATH = re.compile(r"""(?<![\w/])(?:assets|compositions)/[^"'&\s)<>;,]+""")  # also inside encoded JSON (LUTs)

logger = logging.getLogger("render_cache")


def image_only(text: str) -> str:
    """The page without what only changes the sound (see the docstring)."""
    def keep_image_lanes(m: re.Match) -> str:
        try:
            data = json.loads(m.group(1))
        except ValueError:
            return m.group(0)
        lanes = [lane for lane in data.get("lanes", []) if lane.get("target") != "volume"]
        return f" data-automation='{json.dumps({**data, 'lanes': lanes}, separators=(',', ':'))}'" if lanes else ""
    return AUTOMATION.sub(keep_image_lanes, SOUND_ATTR.sub("", AUDIO_TAG.sub("", text)))


def page_text(page: Path, image: bool) -> str:
    """The page as the render sees it: without the data-hf-id that HyperFrames writes into the source on its own
    (Studio, app), and without the sound for the image fingerprint."""
    text = page.read_text(encoding="utf-8", errors="replace")
    if page.suffix != ".html":
        return text
    text = HF_ID.sub("", text)
    return image_only(text) if image else text


def referenced(project: Path, page: Path, seen: set[Path], image: bool = False) -> None:
    """Add the local files a page names, and the files named by the HTML or CSS pages among them."""
    if page in seen or not page.is_file():
        return
    seen.add(page)
    text = page_text(page, image)
    refs = [(m.group(1) or m.group(2) or "") for m in REFERENCE.finditer(text)] + BARE_PATH.findall(text)
    for ref in refs:
        ref = ref.strip()
        if not ref or "://" in ref or ref.startswith(("data:", "mailto:")):
            continue
        target = (page.parent / ref).resolve()
        if target.is_dir():
            for child in sorted(p for p in target.rglob("*") if p.is_file()):
                seen.add(child)
        elif target.suffix in (".html", ".css"):
            referenced(project, target, seen, image)
        elif target.is_file():
            seen.add(target)


def fingerprint(project: Path, options: str = "", image: bool = False) -> str:
    project = project.resolve()
    files: set[Path] = set()
    referenced(project, project / "index.html", files, image)
    files |= {project / name for name in EXTRA_FILES if (project / name).is_file()}
    digest = hashlib.sha256()
    digest.update(f"hyperframes {VERSION_FILE.read_text(encoding='utf-8').strip()}\noptions {options}\n".encode())
    for path in sorted(files):
        if path.suffix in (".html", ".css", ".json"):
            digest.update(f"{path.name}\n".encode() + page_text(path, image).encode())
        else:
            stat = path.stat()
            digest.update(f"{path.relative_to(project) if path.is_relative_to(project) else path} {stat.st_size} "
                          f"{int(stat.st_mtime)}\n".encode())
    return digest.hexdigest()


def stamp_of(render: Path) -> Path:
    return render.with_name(render.name + SUFFIX)


def video_identity(video: Path) -> str:
    stat = video.stat()
    return f"{stat.st_size} {int(stat.st_mtime)}"


def write_stamp(video: Path, wanted: str, image: str = "") -> None:
    """Fingerprint plus the video's size and date (a video re-rendered by hand no longer matches its old stamp),
    then the image fingerprint."""
    stamp_of(video).write_text(f"{wanted}\n{video_identity(video)}\n{image}\n", encoding="utf-8")


def same_image(project: Path, render: Path, options: str) -> bool:
    """True when the render's stamp carries the image fingerprint of the project as it is now."""
    stamp = stamp_of(render)
    if not stamp.is_file() or not render.is_file():
        return False
    lines = stamp.read_text(encoding="utf-8").split("\n")
    return (len(lines) >= 3 and lines[1] == video_identity(render)
            and lines[2] == fingerprint(project, options, image=True))


def stamp_matches(stamp: Path, video: Path, wanted: str) -> bool:
    lines = stamp.read_text(encoding="utf-8").split("\n")
    return video.is_file() and len(lines) >= 2 and lines[0] == wanted and lines[1] == video_identity(video)


def find(project: Path, output: Path, options: str) -> Path | None:
    """A render of this project with the same fingerprint, cloned to `output` when its name differs."""
    wanted = fingerprint(project, options)
    target = project / output
    for stamp in sorted(target.parent.glob(f"*{SUFFIX}")):
        video = stamp.with_name(stamp.name[: -len(SUFFIX)])
        if stamp_matches(stamp, video, wanted):
            if video.resolve() != target.resolve():
                subprocess.run(["cp", "-c", str(video), str(target)], check=True)  # APFS clone
                write_stamp(target, wanted, fingerprint(project, options, image=True))
            return video
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("empreinte", "chercher", "noter", "image"))
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path, nargs="?", help="rendu, relatif au projet (renders/x-etalonne.mp4)")
    parser.add_argument("--options", default="", help="options du rendu, comptées dans l'empreinte")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.action == "empreinte":
        logger.info(fingerprint(args.project, args.options))
        return 0
    if args.output is None:
        parser.error("sortie manquante")
    if args.action == "noter":
        write_stamp(args.project / args.output, fingerprint(args.project, args.options),
                    fingerprint(args.project, args.options, image=True))
        return 0
    if args.action == "image":
        if same_image(args.project, args.project / args.output, args.options):
            logger.info(f"seul le son a changé depuis {args.output.name} : son seul possible")
            return 0
        logger.info(f"l'image a changé depuis {args.output.name}, ou ce rendu n'a pas d'empreinte d'image : rendu complet")
        return 1
    found = find(args.project, args.output, args.options)
    if found:
        logger.info(f"rendu identique déjà fait ({found.name}) : réutilisé, pas de nouveau rendu")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
