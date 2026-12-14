#!/usr/bin/env python3
"""Publie un Reel par l'API officielle, en deux temps, sans jamais afficher le jeton.

    # 1. Envoie la vidéo à Meta sans rien rendre visible (Reel d'essai par défaut, partage aux abonnés manuel)
    /usr/bin/python3 -I tools/ig_publish.py prepare VIDEO --caption-file DESCRIPTION.txt --thumb-offset-ms 12000

    En essai, Meta récupère la vidéo par un lien temporaire vers un dépôt R2 privé (tools/ig_r2.py) :
    trial_params n'est documenté que pour video_url, et il a été ignoré sur l'envoi local le 6 nov. 2026.

    # 2. Publie, seulement avec le code affiché par prepare, une fois la version exacte validée par le créateur
    /usr/bin/python3 -I tools/ig_publish.py publish --code CODE

Un conteneur non publié expire au bout de 24 h chez Meta et reste invisible.
Son de la bibliothèque et collaborateurs (13 déc. 2026) : --audio-id (tools/ig_audio.py tendances ou chercher),
--audio-volume, --video-volume, --collaborateur (3 au plus, chacun doit accepter). Avec un son, pas d'aperçu chez Meta.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Iterator

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I retire le dossier du script du chemin d'import

from ig_audio import AudioError, add_publish_options, options_fields  # noqa: E402
from ig_r2 import R2Error, temporary_url  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "review" / "ig-publications"
API_VERSION = "v27.0"
GRAPH_URL = f"https://graph.facebook.com/{API_VERSION}"
ACCOUNT = __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
IG_USER_ID = __import__("os").environ.get("TASTECUT_IG_USER_ID", "")  # docs/how-to/publish-to-instagram.md
REQUEST_TIMEOUT_SECONDS = 60
UPLOAD_TIMEOUT_SECONDS = 900
POLL_SECONDS = 15
MAX_POLLS = 40
MAX_FILE_BYTES = 300 * 1024 * 1024
MAX_CAPTION_LENGTH = 2200
CODE_LENGTH = 8
READ_CHUNK_BYTES = 1024 * 1024
TRIAL_PARAMS = {"graduation_strategy": "MANUAL"}

logger = logging.getLogger("ig_publish")


class PublishError(Exception):
    """Échec d'une étape de publication."""


def read_token() -> str:
    """Retourne le jeton du trousseau."""
    result = subprocess.run(
        ["security", "find-generic-password", "-a", ACCOUNT, "-s", "instagram-api-token", "-w"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise PublishError("jeton illisible dans le trousseau")
    return result.stdout.strip()


def send(request: urllib.request.Request, timeout: int = REQUEST_TIMEOUT_SECONDS) -> dict:
    """Envoie une requête et retourne le JSON, ou lève une erreur lisible sans secret."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise PublishError(f"HTTP {error.code} : {error.read().decode('utf-8', 'replace')[:400]}") from error


def graph_post(path: str, token: str, fields: dict[str, str]) -> dict:
    """POST sur l'API Graph, jeton dans l'en-tête."""
    data = urllib.parse.urlencode(fields).encode()
    return send(urllib.request.Request(f"{GRAPH_URL}/{path}", data=data, headers={"Authorization": f"Bearer {token}"}))


def graph_get(path: str, token: str, fields: str) -> dict:
    """GET sur l'API Graph, jeton dans l'en-tête."""
    query = urllib.parse.urlencode({"fields": fields})
    return send(urllib.request.Request(f"{GRAPH_URL}/{path}?{query}", headers={"Authorization": f"Bearer {token}"}))


def file_digest(path: Path) -> str:
    """Retourne le SHA-256 du fichier, qui lie la validation à la version exacte."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(READ_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def upload(video: Path, uri: str, token: str) -> None:
    """Envoie le fichier local à Meta."""
    size = video.stat().st_size
    headers = {"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)}
    with video.open("rb") as handle:
        request = urllib.request.Request(uri, data=handle, headers=headers, method="POST")
        request.add_header("Content-Length", str(size))
        result = send(request, timeout=UPLOAD_TIMEOUT_SECONDS)
    if not result.get("success"):
        raise PublishError(f"envoi refusé : {json.dumps(result)[:400]}")


def wait_until_ready(container_id: str, token: str) -> dict:
    """Attend la fin du traitement du conteneur et retourne son état."""
    logger.info("Conteneur %s, attente du traitement...", container_id)
    for _ in range(MAX_POLLS):
        time.sleep(POLL_SECONDS)
        try:
            state = graph_get(container_id, token, "status_code,status")
        except PublishError as error:
            if not str(error).startswith("HTTP 5"):
                raise
            logger.warning("Erreur passagère de Meta, nouvel essai : %s", str(error)[:120])
            continue
        code = state.get("status_code")
        if code == "FINISHED":
            return state
        if code in {"ERROR", "EXPIRED"}:
            raise PublishError(f"conteneur en échec : {json.dumps(state, ensure_ascii=False)[:400]}")
    raise PublishError("traitement trop long, relancer plus tard")


@contextlib.contextmanager
def cover_url(cover: Path | None) -> Iterator[str | None]:
    """Lien temporaire R2 vers la couverture JPEG, ou None sans couverture en fichier."""
    if cover is None:
        yield None
        return
    with temporary_url(cover, "image/jpeg", ".jpg") as url:
        yield url


def prepare(args: argparse.Namespace) -> int:
    """Crée le conteneur et envoie la vidéo, sans publier."""
    video = Path(args.video).resolve()
    caption = Path(args.caption_file).read_text(encoding="utf-8").strip()
    if not video.is_file() or video.stat().st_size > MAX_FILE_BYTES:
        raise PublishError(f"vidéo absente ou de plus de 300 Mo : {video}")
    if not caption or len(caption) > MAX_CAPTION_LENGTH:
        raise PublishError(f"description vide ou de plus de {MAX_CAPTION_LENGTH} caractères")

    cover = Path(args.cover).resolve() if args.cover else None
    if cover and (not cover.is_file() or cover.suffix.lower() not in {".jpg", ".jpeg"}):
        raise PublishError(f"couverture absente ou pas en JPEG : {cover}")
    if cover and args.followers:
        raise PublishError("--cover n'est prévu que pour un Reel d'essai")
    token = read_token()
    digest = file_digest(video)
    fields = {"media_type": "REELS", "caption": caption, "thumb_offset": str(args.thumb_offset_ms)}
    fields.update(options_fields(args))
    if args.followers:
        fields["upload_type"] = "resumable"
        container = graph_post(f"{IG_USER_ID}/media", token, fields)
        upload(video, container["uri"], token)
        state = wait_until_ready(container["id"], token)
    else:
        fields["trial_params"] = json.dumps(TRIAL_PARAMS)
        with temporary_url(video) as url, cover_url(cover) as cover_link:
            fields["video_url"] = url
            if cover_link:
                fields["cover_url"] = cover_link
                del fields["thumb_offset"]
            container = graph_post(f"{IG_USER_ID}/media", token, fields)
            state = wait_until_ready(container["id"], token)

    code = digest[:CODE_LENGTH]
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    record = {
        "container_id": container["id"],
        "video": str(video),
        "sha256": digest,
        "caption": caption,
        "thumb_offset_ms": args.thumb_offset_ms,
        "couverture": str(cover) if cover else None,
        "couverture_sha256": file_digest(cover) if cover else None,
        "essai": not args.followers,
        "son": fields.get("audio_configuration"),
        "collaborateurs": fields.get("collaborators"),
        "envoi": "resumable" if args.followers else "video_url",
        "prepare_le": datetime.now().isoformat(timespec="minutes"),
        "etat": state,
    }
    (STATE_DIR / f"{code}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Prêt, rien de visible sur Instagram. Mode : %s.", "Reel d'essai" if not args.followers else "abonnés")
    logger.info("Code de publication : %s (valable 24 h)", code)
    return 0


def publish(args: argparse.Namespace) -> int:
    """Publie un conteneur préparé, après avoir revérifié qu'il correspond au fichier validé."""
    path = STATE_DIR / f"{args.code}.json"
    if not path.is_file():
        raise PublishError(f"code inconnu : {args.code}")
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("essai") and record.get("envoi") != "video_url":
        # Le 6 nov. 2026, un Reel envoyé avec trial_params par envoi local est parti en post normal.
        raise PublishError("essai par envoi local : publication bloquée, refaire prepare")
    if file_digest(Path(record["video"])) != record["sha256"]:
        raise PublishError("la vidéo a changé depuis la préparation : refaire prepare")
    if record.get("couverture") and file_digest(Path(record["couverture"])) != record["couverture_sha256"]:
        raise PublishError("la couverture a changé depuis la préparation : refaire prepare")

    token = read_token()
    state = graph_get(record["container_id"], token, "status_code")
    if state.get("status_code") != "FINISHED":
        raise PublishError(f"conteneur non publiable : {state.get('status_code')}")
    result = graph_post(f"{IG_USER_ID}/media_publish", token, {"creation_id": record["container_id"]})
    media = graph_get(result["id"], token, "permalink,timestamp,is_shared_to_feed")
    record.update({"media_id": result["id"], "lien": media.get("permalink"), "publie_le": media.get("timestamp")})
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Publié : %s", media.get("permalink"))
    if record.get("essai") and media.get("is_shared_to_feed") is not False:
        logger.error("⚠️ is_shared_to_feed = %s : probablement PAS un Reel d'essai. À vérifier et retirer tout de suite.", media.get("is_shared_to_feed"))
        return 2
    logger.info("is_shared_to_feed = %s. Indice seulement : vérifier la mention d'essai dans l'app.", media.get("is_shared_to_feed"))
    return 0


def status(args: argparse.Namespace) -> int:
    """Affiche l'état d'un conteneur préparé, sans rien modifier."""
    path = STATE_DIR / f"{args.code}.json"
    if not path.is_file():
        raise PublishError(f"code inconnu : {args.code}")
    record = json.loads(path.read_text(encoding="utf-8"))
    state = graph_get(record["container_id"], read_token(), "status_code,copyright_check_status")
    logger.info("État : %s", json.dumps(state, ensure_ascii=False))
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Lit la ligne de commande."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare", help="envoyer sans publier")
    prep.add_argument("video")
    prep.add_argument("--caption-file", required=True)
    prep.add_argument("--thumb-offset-ms", type=int, default=0)
    prep.add_argument("--cover", help="couverture JPEG (Reel d'essai) ; remplace --thumb-offset-ms")
    prep.add_argument("--followers", action="store_true", help="post normal au lieu d'un Reel d'essai")
    add_publish_options(prep)
    prep.set_defaults(handler=prepare)
    pub = commands.add_parser("publish", help="publier un conteneur préparé")
    pub.add_argument("--code", required=True)
    pub.set_defaults(handler=publish)
    stat = commands.add_parser("status", help="voir l'état d'un conteneur préparé")
    stat.add_argument("--code", required=True)
    stat.set_defaults(handler=status)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return args.handler(args)
    except (PublishError, AudioError, R2Error, OSError, KeyError) as error:
        logger.error("Échec : %s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
