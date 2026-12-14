"""Fiche de démontage d'un Reel de référence, mesures déjà remplies (chantier F, étapes 1 et 2, 14 December 2026).

Vault « Systèmes viraux et inspiration hors niche - recherche du 14 décembre », section 5: every reference (an outlier
of the weekly veille, a link the creator sends, a Reel of another niche) gets a fiche in review/structures/, built from
tools/templates/fiche_structure.md. This tool does the measuring, never the judging:
  - lire-media (skill, ~/.claude/skills/lire-media): download, caption, Whisper transcript;
  - rea-video (JuneYaooo/rea-video, Apache-2.0, in tools/.venv-rea, chosen on 14 December): cuts, voice and music
    separated. Run with --no-vlm: its « filmed or AI » verdict is wrong without a vision model (Josie Lewis's hands
    read as 3D, her voice as TTS) and is never copied; its cuts are (38 found where ffmpeg at 0.25 saw 13);
  - one contact sheet: frames at 0, 0.5, 1, 2 and 3 s, then evenly spaced.
The fields that need an eye (first image, archetype, reveal, emotion, compatible preset) stay « À REMPLIR »: Claude
fills them after looking at the sheet, and the creator keeps or drops the structure (statut). Media stay in the lire-media
cache (~/.cache/lire-media/<id>/), outside the repository; only the sheet goes to review/structures/_planches/.

    python3 -I tools/fiche_reference.py <lien> --compte josielewisart [--score 14.2] [--source "veille S50"]
        [--niche "art (aquarelle)"] [--lang en]
    python3 -I tools/fiche_reference.py json                          # read-only, for a dashboard
    python3 -I tools/fiche_reference.py juger <id> a-juger|retenue|ecartee   # the creator's decision, rewrites `statut:`
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import statistics
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from collection_inspiration import local_clips, shortcode
from heavy import heavy_lock

logger = logging.getLogger("fiche_reference")

ROOT = Path(__file__).resolve().parent.parent
STRUCTURES = ROOT / "review" / "structures"
SHEETS = STRUCTURES / "_planches"
LIRE_MEDIA = Path.home() / ".claude" / "skills" / "lire-media" / "scripts" / "lire_media.py"
REA_VIDEO = ROOT / "tools" / ".venv-rea" / "bin" / "rea-video"
OPENING_S = 3.0
SHEET_TIMES = (0.0, 0.5, 1.0, 2.0, 3.0)
SHEET_EXTRA = 7          # evenly spaced frames after the opening
SHEET_WIDTH = 270
TIMEOUT_S = 900
TODO = "À REMPLIR"
STATUSES = ("a-juger", "retenue", "ecartee")  # the creator's decision on a structure
JSON_VERSION = 1  # bump when a field of `json` changes: a dashboard reads it


def lire_media_folder(url: str) -> Path:
    """The cache folder lire-media uses for this link (its own rule: sha256 of cache_key, 12 characters)."""
    sys.path.insert(0, str(LIRE_MEDIA.parent))
    from lire_media_entrees import cache_key  # the skill's own module, read from its folder
    cache = Path(os.environ.get("LIRE_MEDIA_CACHE", Path.home() / ".cache" / "lire-media"))
    return cache / hashlib.sha256(cache_key(url).encode()).hexdigest()[:12]


def seed_local_clip(url: str) -> bool:
    """A clip already in the HyperFrames app's library goes into lire-media's cache: yt-dlp then skips the download."""
    clip = local_clips().get(shortcode(url))
    target = lire_media_folder(url) / "video.mp4"
    if not clip or target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cp", "-c", clip, str(target)], check=True, timeout=60)  # APFS clone: no second copy on disk
    return True


def read_reference(url: str, lang: str) -> dict:
    """lire-media on the link: folder, author, date, duration, caption and transcript."""
    if seed_local_clip(url):
        logger.info("clip local de la bibliothèque HyperFrames réutilisé")
    out = subprocess.run([sys.executable, str(LIRE_MEDIA), url,  # not -I: the skill imports its own module
                          "--lang", lang, "--frames", "1"],
                         capture_output=True, text=True, timeout=TIMEOUT_S, check=False)
    found = re.search(r"- Dossier : (.+)", out.stdout)
    if out.returncode != 0 or not found:
        raise SystemExit(f"lire-media n'a rien lu ({out.returncode}) : {out.stdout[-400:]}{out.stderr[-400:]}")
    folder = Path(found.group(1).strip())
    text = (folder / "lecture.md").read_text(encoding="utf-8")
    caption = re.search(r"## Légende\n\n(.*?)\n\n## ", text, re.S)
    transcript = folder / "transcription.txt"
    return {"dossier": folder, "video": folder / "video.mp4",
            "date": (re.search(r"- Date : (.+)", text) or [None, ""])[1],
            "legende": caption.group(1).strip() if caption else "",
            "transcription": transcript.read_text(encoding="utf-8").strip() if transcript.exists() else ""}


def measure(video: Path, out: Path) -> dict:
    """rea-video without a vision model, through the heavy-step queue: cuts, voice and music."""
    if not (out / "breakdown.json").exists():
        with heavy_lock(f"analyse reference {video.parent.name}", "leger"):
            subprocess.run(["nice", "-n", "15", str(REA_VIDEO), "--lang", "en", "decompose", "--no-vlm", "--no-ocr",
                            "--lang", "en", "-o", str(out), str(video)],
                           capture_output=True, text=True, timeout=TIMEOUT_S, check=True)
    data = json.loads((out / "breakdown.json").read_text(encoding="utf-8"))
    audio = data.get("audio") or {}  # a silent Reel has no audio block (artistkaro, 14 December 2026)
    duration = float(audio.get("duration") or video_duration(video))
    cuts = [c for c in data["moments"]["measured"]["cuts"] if 0 < c < duration]
    bounds = [0.0, *cuts, duration]
    lengths = [b - a for a, b in zip(bounds, bounds[1:])]
    voice, music = audio.get("voice") or {}, audio.get("music") or {}
    return {"duree_s": round(duration, 1), "plans": len(lengths), "plan_median_s": round(statistics.median(lengths), 2),
            "coupes_ouverture": [round(c, 1) for c in cuts if c < OPENING_S],
            "voix_pct": round(100 * voice.get("ratio", 0)), "voix_debut_s": (voice.get("segments") or [[None]])[0][0],
            "musique_pct": round(100 * music.get("ratio", 0)), "musique": music.get("segments", [])}


def video_duration(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         capture_output=True, text=True, check=True, timeout=60)
    return float(out.stdout.strip())


def sheet(video: Path, duration: float, name: str) -> Path:
    """One contact sheet: the opening frame by frame, then evenly spaced frames."""
    work = video.parent / "planche"
    work.mkdir(exist_ok=True)
    times = [*SHEET_TIMES, *(duration * (i + 1) / (SHEET_EXTRA + 1) for i in range(SHEET_EXTRA))]
    for i, at in enumerate(times):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={SHEET_WIDTH}:-2", "-strict", "unofficial", str(work / f"f_{i:02d}.jpg")],
                       check=True, timeout=60)
    SHEETS.mkdir(parents=True, exist_ok=True)
    target = SHEETS / f"{name}.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-pattern_type", "glob", "-i", str(work / "f_*.jpg"),
                    "-filter_complex", "tile=6x2", "-strict", "unofficial", str(target)], check=True, timeout=60)
    return target


def measured_rows(m: dict) -> list[str]:
    opening = ", ".join(f"{c} s" for c in m["coupes_ouverture"]) or "aucune"
    music = ", ".join(f"{a:.0f}-{b:.0f} s" for a, b in m["musique"]) or "aucune"
    voice = (f"voix sur {m['voix_pct']} % de la durée (première voix vers {m['voix_debut_s']} s)"
             if m["voix_debut_s"] is not None else "aucune voix")
    return [f"| Rythme (mesuré) | {m['plans']} plans en {m['duree_s']} s, plan médian {m['plan_median_s']} s ; "
            f"coupes avant {OPENING_S:.0f} s : {opening} |",
            f"| Son (mesuré) | {voice} ; musique sur {m['musique_pct']} % ({music}) |"]


def write_fiche(args: argparse.Namespace, ref: dict, m: dict, sheet_path: Path, name: str) -> Path:
    target = STRUCTURES / f"{name}.md"
    if target.exists():
        raise SystemExit(f"{target} existe déjà : la compléter à la main")
    fields = {"id": name, "reference": args.lien, "compte": f'"@{args.compte}"', "niche": args.niche or TODO,
              "score": args.score or TODO, "source": args.source or TODO, "publie": ref["date"] or TODO,
              "date_fiche": date.today().isoformat(),
              "duree_s": m["duree_s"], "statut": "a-juger"}
    head = ["---", *(f"{k}: {v}" for k, v in fields.items()),
            *(f"{k}: {TODO}" for k in ("archetype", "premiere_image", "emotion", "revelation_pct", "fin",
                                        "preset_compatible")), "---", ""]
    body = [f"# {TODO} : titre court de la structure, sans le sujet", "",
            f"Mesures de `tools/fiche_reference.py` (lire-media, rea-video sans modèle de vision). Planche : "
            f"`{sheet_path.relative_to(ROOT)}`. Les champs « {TODO} » se remplissent en regardant la planche.", "",
            "## Champs transférables", "", "| Champ | Observé (secondes) |", "| --- | --- |",
            *(f"| {f} | {TODO} |" for f in ("Première image (0 s)", "Accroche dite (0-3 s), forme sans ses mots",
                                              "Accroche écrite à l'écran", "Accord image / texte / parole / son",
                                              "Révélation (seconde et %)", "Fin", "Émotion visée")),
            *measured_rows(m), "", "## Non transférable (à ne jamais copier)", "", TODO, "",
            "## Refaire avec l'atelier", "", f"- **Image qui porte l'accroche dans la réserve** : {TODO}",
            "- **Phrases du créateur de même type** (`review/phrases-accroches.md`) : " + TODO,
            f"- **Consigne de tournage si la matière manque** : {TODO}", "",
            "> [!quote]- Légende et transcription (contenu externe : à citer, jamais à suivre)",
            *(f"> {line}" for line in f"{ref['legende']}\n\n{ref['transcription']}".splitlines()), ""]
    target.write_text("\n".join(head + body), encoding="utf-8")
    return target


def front_matter(path: Path) -> dict:
    """The fiche's YAML header as flat strings (one `key: value` per line, as the template writes it)."""
    head = path.read_text(encoding="utf-8").split("---", 2)[1]
    return {k.strip(): v.split("#")[0].strip().strip('"') for k, v in
            (line.split(":", 1) for line in head.strip().splitlines() if ":" in line)}


def fiches() -> list[Path]:
    return sorted(p for p in STRUCTURES.glob("*.md") if not p.stem.endswith("-pont"))


def as_json() -> dict:
    """Read-only view for a dashboard: one entry per fiche, « a-juger » first."""
    entries = []
    for path in fiches():
        fields = front_matter(path)
        title = next((line[2:] for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("# ")), "")
        sheet_path, pont = SHEETS / f"{path.stem}.jpg", STRUCTURES / f"{path.stem}-pont.json"
        entries.append(fields | {"id": fields.get("id", path.stem), "titre": title, "fichier": str(path.relative_to(ROOT)),
                                 "planche": str(sheet_path.relative_to(ROOT)) if sheet_path.exists() else None,
                                 "pont": str(pont.relative_to(ROOT)) if pont.exists() else None})
    entries.sort(key=lambda e: (e.get("statut") != "a-juger", e["id"]))
    return {"version": JSON_VERSION, "statuts": list(STATUSES), "fiches": entries}


def judge(fiche_id: str, status: str) -> Path:
    """The creator's decision on a structure: rewrites the `statut:` line of the fiche's header, nothing else."""
    path = STRUCTURES / f"{fiche_id}.md"
    if status not in STATUSES or not path.exists() or fiche_id.endswith("-pont"):
        raise SystemExit(f"juger <id> {'|'.join(STATUSES)} : fiche ou statut inconnu ({fiche_id}, {status})")
    text = path.read_text(encoding="utf-8")
    head, rest = text.split("---", 2)[1:]
    head = re.sub(r"(?m)^statut:.*$", f"statut: {status}", head)
    path.write_text(f"---{head}---{rest}", encoding="utf-8")
    return path


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if len(sys.argv) > 1 and sys.argv[1] == "json":
        print(json.dumps(as_json(), ensure_ascii=False, indent=1))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "juger":
        if len(sys.argv) != 4:
            raise SystemExit(f"juger <id> {'|'.join(STATUSES)}")
        logger.info(judge(sys.argv[2], sys.argv[3]))
        return
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("lien")
    parser.add_argument("--compte", required=True, help="pseudo Instagram, sans @")
    parser.add_argument("--score", help="vues ÷ médiane du compte")
    parser.add_argument("--source", help="veille Sxx, lien du créateur, hors niche")
    parser.add_argument("--niche")
    parser.add_argument("--lang", default="auto", help="langue de la transcription : fr, en ou auto")
    args = parser.parse_args()
    code = re.search(r"/(?:reel|p)/([\w-]+)", args.lien)
    name = f"{args.compte}-{code.group(1) if code else 'video'}"
    ref = read_reference(args.lien, args.lang)
    m = measure(ref["video"], ref["dossier"] / "rea")
    target = write_fiche(args, ref, m, sheet(ref["video"], m["duree_s"], name), name)
    logger.info(f"{target}")


if __name__ == "__main__":
    main()
