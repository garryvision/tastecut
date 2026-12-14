#!/usr/bin/env python3
"""Relie chaque Reel d'essai programmé à son dossier de montage (étape 10 B du dashboard, 14 décembre 2026).

Une fiche review/ig-planif/<code>.json ne désigne pas son montage, seulement `source_video`, un chemin sur le disque.
Ce module reconstruit review/ig-planif-montages.json ({code: "edits/<dossier>"}) sans jamais toucher une fiche
(synchro annulerait l'essai) ni appeler R2, le Worker ou Instagram :
- une fiche qui porte `montage` (écrit par `ig_planif.py ajouter --montage`) garde ce montage ;
- un rendu rangé dans edits/<dossier>/ donne ce dossier si son format (9x16 ou 16x9, lu dans le nom du fichier et
  dans le titre) est celui du montage, sinon la seule déclinaison du même sujet (<sujet> ou <sujet>-vertical) à ce
  format (14/12 : « Rectangle du soleil 9:16 » était rendu dans le dossier 16:9) ;
- un export du disque (…/<lot>/EXPORTS/<NN nom>/…) donne, parmi les montages de la ligne « Montage : » de la seule note
  de Reel qui cite ce dossier d'export, celui qui a le format de l'export.
Un essai sans correspondance sûre (aucune ou plusieurs) reste absent du fichier et listé avec sa raison.

    python3 -I tools/ig_planif.py montages           # réécrit review/ig-planif-montages.json
    python3 -I tools/ig_planif.py montages --json    # le même calcul en JSON, sans rien écrire
"""

from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ig_publish import PublishError  # noqa: E402
from sujets import VERTICAL_SUFFIX, montage_format, subject_of  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LINKS_FILE = ROOT / "review" / "ig-planif-montages.json"
REEL_NOTES = Path(__file__).resolve().parent.parent / "reels"
FILE_FORMAT = re.compile(r"(?<!\d)(9x16|16x9)(?!\d)")
TITLE_FORMAT = re.compile(r"(?<!\d)(9:16|16:9)(?!\d)")
MONTAGE_LINE = re.compile(r"^Montages? ?:(.*)$", re.M)
EDIT_NAME = re.compile(r"edits/([A-Za-z0-9._-]+)")

logger = logging.getLogger("ig_planif")


def montage_folder(value: str) -> str:
    """Valide l'option --montage : un dossier qui existe directement sous edits/ ; rend « edits/<nom> »."""
    path = Path(value).expanduser()
    folder = path if path.is_absolute() else ROOT / path if path.parts[:1] == ("edits",) else ROOT / "edits" / path
    folder = folder.resolve()
    if folder.parent != (ROOT / "edits").resolve() or not folder.is_dir():
        raise PublishError(f"--montage : dossier introuvable directement sous edits/ : {value}")
    return f"edits/{folder.name}"


def declared_format(record: dict) -> str | None:
    """Format annoncé par le nom du fichier et par le titre ; None s'ils se contredisent ou se taisent."""
    found = set(FILE_FORMAT.findall(Path(record.get("source_video", "")).name))
    found |= {f.replace(":", "x") for f in TITLE_FORMAT.findall(record.get("titre", ""))}
    return found.pop() if len(found) == 1 else None


def pick(candidates: list[str], wanted: str | None) -> tuple[str | None, str]:
    """Le seul montage au format voulu parmi les candidats, ou None et la raison."""
    existing = [name for name in dict.fromkeys(candidates) if (ROOT / "edits" / name).is_dir()]
    if not existing:
        return None, "aucun montage existant"
    if wanted is None:
        return (existing[0], "") if len(existing) == 1 else (None, "format inconnu et plusieurs montages")
    fitting = [name for name in existing if montage_format(ROOT / "edits" / name) == wanted]
    if len(fitting) == 1:
        return fitting[0], ""
    return None, f"{len(fitting)} montage(s) au format {wanted} parmi {', '.join(existing)}"


def from_render(name: str, wanted: str | None) -> tuple[str | None, str]:
    if wanted is None or montage_format(ROOT / "edits" / name) == wanted:
        return name, "rendu du montage"
    base = subject_of(name)
    hit, reason = pick([base, base + VERTICAL_SUFFIX], wanted)
    return hit, "rendu, déclinaison au bon format" if hit else reason


def notes_citing(export: str) -> list[Path]:
    return [note for note in sorted(REEL_NOTES.rglob("*.md")) if export in note.read_text(encoding="utf-8", errors="replace")]


def from_export(source: Path, wanted: str | None) -> tuple[str | None, str]:
    parts = source.parts
    at = parts.index("EXPORTS")
    if at + 1 >= len(parts) - 1:
        return None, "chemin d'export incomplet"
    export = f"{parts[at - 1]}/EXPORTS/{parts[at + 1]}/"
    notes = notes_citing(export)
    if len(notes) != 1:
        return None, f"{len(notes)} note(s) de Reel citent {export}"
    names = []
    for line in MONTAGE_LINE.findall(notes[0].read_text(encoding="utf-8")):
        cited = [n for n in EDIT_NAME.findall(line) if not n.endswith("couvertures")]
        names += cited + ([cited[0] + VERTICAL_SUFFIX] if cited and f"`{VERTICAL_SUFFIX}`" in line else [])
    if not names:
        return None, f"pas de ligne « Montage : » dans {notes[0].name}"
    hit, reason = pick(names, wanted)
    return hit, f"export cité par {notes[0].stem}" if hit else reason


def link(record: dict) -> tuple[str | None, str]:
    """Le dossier edits/ d'un essai et la règle qui l'a trouvé, ou None et la raison."""
    if record.get("montage"):
        return record["montage"], "option --montage"
    source = Path(record.get("source_video") or "")
    wanted = declared_format(record)
    edits = ROOT / "edits"
    if source.is_relative_to(edits) and len(source.relative_to(edits).parts) > 1:
        hit, rule = from_render(source.relative_to(edits).parts[0], wanted)
    elif "EXPORTS" in source.parts:
        hit, rule = from_export(source, wanted)
    else:
        return None, "vidéo hors de edits/ et des exports"
    return (f"edits/{hit}", rule) if hit else (None, rule)


def build(records: list[dict]) -> dict:
    linked, missing = {}, []
    for record in sorted(records, key=lambda r: r["code"]):
        folder, rule = link(record)
        entry = {"code": record["code"], "titre": record.get("titre"), "suivi": record.get("suivi")}
        if folder:
            linked[record["code"]] = {**entry, "montage": folder, "regle": rule}
        else:
            missing.append({**entry, "raison": rule, "source_video": record.get("source_video")})
    return {"version": 1, "essais": len(records), "relies": len(linked),
            "montages": {code: item["montage"] for code, item in linked.items()},
            "details": list(linked.values()), "non_relies": missing}


def write_links(mapping: dict[str, str]) -> None:
    LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = LINKS_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(dict(sorted(mapping.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    temporary.replace(LINKS_FILE)


def record_montage(code: str, folder: str | None) -> None:
    """Ajoute le lien d'un essai qui vient d'être programmé avec --montage (rien sans --montage)."""
    if not folder:
        return
    current = json.loads(LINKS_FILE.read_text(encoding="utf-8")) if LINKS_FILE.is_file() else {}
    write_links({**current, code: folder})


def command(records: list[dict], as_json: bool) -> int:
    """`montages` : réécrit le fichier ; `montages --json` : le même calcul affiché, rien d'écrit."""
    data = build(records)
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0
    write_links(data["montages"])
    logger.info("%s essai(s) reliés sur %s : %s", data["relies"], data["essais"], LINKS_FILE.name)
    for item in data["non_relies"]:
        logger.info("  non relié : %s %s (%s)", item["code"], item["titre"], item["raison"])
    return 0
