#!/usr/bin/env python3
"""Review page for one shooting day: every Reel of the day on one page, for the creator.

For each Reel: the finished video, played in the page; the four covers with the preselected one
marked; the description proposals with the preselected one marked; « valider », « corriger » (with a
note) or « rejeter ». One button copies every decision at once, to paste back to Claude Code.
Internal checks (edit_lint, approval sheet) happen before: this page only shows finished videos.

Input: a JSON manifest {journee, reels: [{id, titre, videos: [paths], couvertures: [paths],
couverture: index, descriptions: [texts], description: index}]}. `--from-day` builds it from the
day folder on the disk and the Reel notes (reels/).
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

TEMPLATE = Path(__file__).resolve().parent / "templates/review.html"
REELS_NOTES = Path(__file__).resolve().parent.parent / "reels"
PROPOSAL = re.compile(r"\*\*(★ )?(\d+)\.\*\*\n\n((?:>.*\n)+)")

logger = logging.getLogger("review_queue")


def url(path: str) -> str:
    return "file://" + quote(str(Path(path).resolve()))


def proposals(note: Path) -> tuple[list[str], int]:
    """Description proposals of a Reel note, and the index of the preselected (★) one."""
    texts, star = [], 0
    for i, m in enumerate(PROPOSAL.finditer(note.read_text(encoding="utf-8"))):
        texts.append("\n".join(l[2:] if l.startswith("> ") else "" for l in m.group(3).rstrip("\n").split("\n")))
        if m.group(1):
            star = i
    return texts, star


def from_day(exports: Path, notes_dir: Path, journee: str) -> dict:
    """Manifest from EXPORTS/<NN sujet>/{FINAL, PROPOSITIONS COUVERTURE} and the matching notes."""
    reels = []
    for folder in sorted(p for p in exports.iterdir() if p.is_dir()):
        sujet = folder.name.split(" ", 1)[1]
        videos = sorted(str(v) for v in (folder / "FINAL").glob("*.mp4"))
        props = folder / "PROPOSITIONS COUVERTURE"
        covers = sorted(str(c) for c in props.glob("*couverture [0-9]*.png")) or sorted(str(c) for c in (folder / "FINAL").glob("*.png"))
        note = next((n for n in notes_dir.glob("*.md") if sujet in n.stem.lower().replace("é", "e")), None)
        texts, star = proposals(note) if note else ([], 0)
        titre = note.stem.split(" - ")[1] if note and note.stem.count(" - ") >= 2 else sujet  # accented name from the vault note
        reels.append({"id": folder.name, "titre": titre, "videos": videos, "couvertures": covers, "couverture": next((i for i, p in enumerate(covers) if "★" in Path(p).name), 0),
                      "descriptions": texts, "description": star})
    return {"journee": journee, "reels": reels}


def reel_block(r: dict) -> str:
    videos = "".join(f'<video controls preload="metadata" src="{url(v)}"></video>' for v in r["videos"])
    covers = "".join(f'<button class="cover{" on" if i == r["couverture"] else ""}" data-i="{i + 1}"><img src="{url(c)}" alt="couverture {i + 1}"><span>{i + 1}</span></button>'
                     for i, c in enumerate(r["couvertures"]))
    descs = "".join(f'<label class="desc"><input type="radio" name="d-{html.escape(r["id"])}" value="{i + 1}"{" checked" if i == r["description"] else ""}>'
                    f'<span>{html.escape(t).replace(chr(10), "<br>")}</span></label>' for i, t in enumerate(r["descriptions"]))
    return f'''  <section class="reel" data-id="{html.escape(r["id"])}">
    <h2>{html.escape(r["titre"])}</h2>
    <div class="videos">{videos}</div>
    <h3>Couverture</h3><div class="covers">{covers}</div>
    <h3>Description</h3><div class="descs">{descs or "<p class='muted'>aucune proposition</p>"}</div>
    <div class="decision">
      <button class="act" data-v="valider">Valider</button><button class="act" data-v="corriger">Corriger</button><button class="act" data-v="rejeter">Rejeter</button>
      <textarea class="note" placeholder="ce qu'il faut corriger ; sous-titre faux : « mot entendu » → « bon mot »"></textarea>
    </div>
  </section>'''


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="manifeste JSON de la journée")
    parser.add_argument("--from-day", type=Path, help="dossier EXPORTS d'une journée sur le disque")
    parser.add_argument("--notes", type=Path, help="dossier des notes des Reels (reels/)")
    parser.add_argument("--journee", default="", help="libellé de la journée, ex. « 26 avril 2026 »")
    parser.add_argument("--out", type=Path, required=True, help="page HTML à écrire")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.manifest:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    else:
        manifest = from_day(args.from_day, args.notes, args.journee)
        args.out.with_suffix(".json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    page = TEMPLATE.read_text(encoding="utf-8").replace("{journee}", html.escape(manifest["journee"]))
    page = page.replace("{count}", str(len(manifest["reels"]))).replace("{reels}", "\n".join(reel_block(r) for r in manifest["reels"]))
    args.out.write_text(page, encoding="utf-8")
    logger.info(f"{args.out} : {len(manifest['reels'])} Reels")
    subprocess.run(["open", str(args.out)], check=False)


if __name__ == "__main__":
    main()
