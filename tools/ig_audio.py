#!/usr/bin/env python3
"""Sons de la bibliothèque Instagram : les sons tendance de la semaine, et les champs pour publier avec un son.

    python3 -I tools/ig_audio.py tendances              # écrit la liste dans la note de veille de la semaine
    python3 -I tools/ig_audio.py tendances --essai      # affiche seulement
    python3 -I tools/ig_audio.py chercher "fade into you"   # retrouve l'audio_id d'un titre (--type original_sound)

Lecture seule : rien n'est publié ici. `ig_publish.py prepare` reprend publish_fields() pour ses options --audio-id,
--audio-volume, --video-volume et --collaborateur. Sources : documentation Meta « Instagram Audio API » (GET /ig_audio,
audio_configuration) et « IG User Media » (collaborators), lues le 13 décembre 2026 ; liste vérifiée sur le compte le
même jour. Un son ajouté reste sous la licence d'usage personnel de Meta (pas de Reel sponsorisé avec ce son).
Méthode : vault, « Formats viraux pour l'atelier - recherche ».
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I retire le dossier du script du chemin d'import

AUDIO_TYPES = ("music", "original_sound")
MAX_COLLABORATORS = 3
VOLUME_RANGE = (1, 100)
DEFAULT_COUNT = 15
USERNAME = re.compile(r"^[A-Za-z0-9._]{1,30}$")
# Le créateur, 13 déc. 2026 : « Vintage December -> surtout pas, c'est une musique de Noël ». Titres écartés de la liste.
SEASONAL = re.compile(r"christmas|noël|noel|xmas|santa|jingle|sleigh|snow|deck the halls|december|holiday|navidad|"
                      r"weihnacht|hot cocoa|mistletoe|reindeer|winter wonderland", re.I)
SECTION_TITLE = "## Sons tendance"
NEXT_SECTION = "## Fiches de structure"
MARK_START, MARK_END = "<!-- ig_audio:tendances:debut -->", "<!-- ig_audio:tendances:fin -->"
SECTION_INTRO = (
    "Liste de `GET /ig_audio` pour le compte (`tools/ig_audio.py tendances`). Écouter avant de choisir : une musique"
    " ne se pose qu'avec le choix du créateur (règle 15). Pour publier avec un son :"
    " `ig_publish.py prepare … --audio-id <audio_id> --audio-volume 25 --video-volume 100`."
)

logger = logging.getLogger("ig_audio")


class AudioError(Exception):
    """Option ou réponse invalide."""


def publish_fields(audio_id: str | None, audio_volume: int | None, video_volume: int | None,
                   collaborators: list[str] | None) -> dict[str, str]:
    """Champs à ajouter au conteneur du Reel ; vide sans son ni collaborateur."""
    fields: dict[str, str] = {}
    if audio_id:
        if not audio_id.isdigit():
            raise AudioError(f"audio_id attendu en chiffres : {audio_id}")
        config: dict[str, str | int] = {"audio_id": audio_id}
        for key, value in (("audio_volume", audio_volume), ("video_volume", video_volume)):
            if value is not None:
                if not VOLUME_RANGE[0] <= value <= VOLUME_RANGE[1]:
                    raise AudioError(f"{key} entre {VOLUME_RANGE[0]} et {VOLUME_RANGE[1]} : {value}")
                config[key] = value
        fields["audio_configuration"] = json.dumps(config)
    elif audio_volume is not None or video_volume is not None:
        raise AudioError("--audio-volume et --video-volume demandent --audio-id")
    names = [name.lstrip("@") for name in collaborators or []]
    if len(names) > MAX_COLLABORATORS:
        raise AudioError(f"{MAX_COLLABORATORS} collaborateurs au plus")
    bad = [name for name in names if not USERNAME.match(name)]
    if bad:
        raise AudioError(f"pseudo invalide : {', '.join(bad)}")
    if names:
        fields["collaborators"] = json.dumps(names)
    return fields


def fetch(audio_type: str, search: str | None = None) -> list[dict]:
    """Sons de l'API : sans recherche, les sons tendance du moment pour le compte."""
    import ig_publish  # import tardif : ig_publish importe ce module

    params = {"audio_type": audio_type, "user_id": ig_publish.IG_USER_ID}
    if search:
        params["search_query"] = search
    url = f"{ig_publish.GRAPH_URL}/ig_audio?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {ig_publish.read_token()}"})
    return ig_publish.send(request).get("audio", [])


def add_publish_options(parser: argparse.ArgumentParser) -> None:
    """Options --audio-id, --audio-volume, --video-volume et --collaborateur, communes à ig_publish et ig_planif."""
    parser.add_argument("--audio-id", help="son de la bibliothèque Instagram (tools/ig_audio.py)")
    parser.add_argument("--audio-volume", type=int, help="volume du son ajouté, 1 à 100")
    parser.add_argument("--video-volume", type=int, help="volume du son de la vidéo, 1 à 100")
    parser.add_argument("--collaborateur", action="append", help="pseudo invité en collaborateur (répétable)")


def options_fields(args: argparse.Namespace) -> dict[str, str]:
    """Champs du conteneur tirés des options communes."""
    return publish_fields(args.audio_id, args.audio_volume, args.video_volume, args.collaborateur)


def not_seasonal(items: list[dict]) -> list[dict]:
    """Retire les titres de Noël et de fêtes (titre ou artiste)."""
    return [item for item in items if not SEASONAL.search(f"{item.get('title', '')} {item.get('display_artist', '')}")]


def cell(text: object) -> str:
    """Texte sûr dans une cellule de tableau Markdown."""
    return str(text or "").replace("|", "/").replace("\n", " ").strip()


def trend_table(items: list[dict], audio_type: str) -> str:
    """Tableau Markdown d'une liste de sons."""
    who = "Artiste" if audio_type == "music" else "Compte"
    lines = [f"| # | Titre | {who} | Durée | audio_id | Aperçu |", "|---|---|---|---|---|---|"]
    for rank, item in enumerate(items, start=1):
        author = item.get("display_artist") or (f"@{item['ig_username']}" if item.get("ig_username") else "")
        seconds = round((item.get("duration_in_ms") or 0) / 1000)
        link = item.get("on_platform_audio_preview_link")
        lines.append(f"| {rank} | {cell(item.get('title'))} | {cell(author)} | {seconds} s | `{cell(item.get('audio_id'))}`"
                     f" | {f'[écouter]({link})' if link else ''} |")
    return "\n".join(lines)


def section_content(music: list[dict], original: list[dict], day: date) -> str:
    """Contenu du bloc : la date du relevé, les musiques, puis les sons originaux."""
    return (f"Relevé du {day.isoformat()}, titres de Noël écartés. {SECTION_INTRO}\n\n### Musiques\n\n{trend_table(music, 'music')}\n\n"
            f"### Sons originaux\n\n{trend_table(original, 'original_sound')}")


def with_section(text: str, content: str) -> str:
    """Ajoute la section si elle manque (avant les fiches de structure), puis remplace son bloc."""
    if text.count(MARK_START) != 1 or text.count(MARK_END) != 1:
        if MARK_START in text or MARK_END in text:
            raise AudioError("balises des sons tendance en double ou incomplètes dans la note")
        block = f"{SECTION_TITLE}\n\n{MARK_START}\n{MARK_END}\n\n"
        text = text.replace(NEXT_SECTION, block + NEXT_SECTION, 1) if NEXT_SECTION in text else f"{text.rstrip()}\n\n{block}"
    head, rest = text.split(MARK_START)
    _, tail = rest.split(MARK_END)
    return f"{head}{MARK_START}\n{content.strip()}\n{MARK_END}{tail}"


def write_note(content: str, day: date) -> Path:
    """Écrit le bloc dans la note de veille de la semaine, créée au gabarit de la veille si elle manque."""
    import veille_reels_note as note
    from ecriture_partagee import locked_edit
    from veille_reels import THRESHOLD

    path = note.report_path(day)
    if not path.exists():
        year, week, _ = day.isocalendar()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(note.REPORT_HEAD.format(day=day.isoformat(), week=f"{year}-S{week:02d}", threshold=f"{THRESHOLD:g}"),
                        encoding="utf-8")
    locked_edit(path, lambda text: with_section(text, content))
    return path


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Lit la ligne de commande."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    trends = commands.add_parser("tendances", help="sons tendance du moment")
    trends.add_argument("--essai", action="store_true", help="affiche sans écrire la note")
    trends.add_argument("--nombre", type=int, default=DEFAULT_COUNT, help="sons gardés par type")
    find = commands.add_parser("chercher", help="retrouver un son par son titre")
    find.add_argument("recherche")
    find.add_argument("--type", choices=AUDIO_TYPES, default="music")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.command == "chercher":
            logger.info(trend_table(fetch(args.type, args.recherche), args.type))
            return 0
        music, original = (not_seasonal(fetch(kind))[: args.nombre] for kind in AUDIO_TYPES)
        content = section_content(music, original, date.today())
        if args.essai:
            logger.info(content)
            return 0
        logger.info(f"note : {write_note(content, date.today()).name}")
        return 0
    except Exception as error:  # noqa: BLE001 — erreur réseau, API ou fichier : message lisible, sans jeton
        logger.exception(f"Échec : {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
