#!/usr/bin/env python3
"""Planifie des Reels d'essai, publiés à la date prévue par le Worker ig-planif, même Mac éteint.
Seulement après le « publie » du créateur sur la version exacte et la date. Son de la bibliothèque et collaborateurs : options de ig_audio.py.

    /usr/bin/python3 -I tools/ig_planif.py ajouter FINAL-api.mp4 --caption-file DESCRIPTION.txt --date "2026-11-12 18:00" --titre "Écran gris"
    /usr/bin/python3 -I tools/ig_planif.py liste
    /usr/bin/python3 -I tools/ig_planif.py annuler CODE
    /usr/bin/python3 -I tools/ig_planif.py synchro   # rapatrie les résultats, annule ce qui a changé depuis la validation
    /usr/bin/python3 -I tools/ig_planif.py montages [--json]   # essai → dossier edits/ (ig_planif_montages.py)
Dates dans le fuseau TASTECUT_TZ (Europe/Paris sans lui). Les fichiers restent sur le dépôt R2 privé jusqu'à la publication.
Plusieurs comptes : TASTECUT_COMPTE choisit le dépôt (reels-planifies-<compte>) et les fiches (review/ig-planif/<compte>/),
avec TASTECUT_KEYCHAIN_ACCOUNT pour son jeton (docs/how-to/publish-to-instagram.md, « Several accounts »).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I retire le dossier du script du chemin d'import

from ig_publish import GRAPH_URL, MAX_CAPTION_LENGTH, PublishError, file_digest, read_token  # noqa: E402
from ig_audio import AudioError, add_publish_options, options_fields  # noqa: E402
from ig_planif_montages import command as montages_command, montage_folder, record_montage  # noqa: E402
from ig_r2 import MAX_UPLOADS_PER_MONTH, MAX_VIDEO_BYTES, R2Error, call, presign, read_credentials, record_upload, uploads_this_month  # noqa: E402
from ig_reglages import SettingsError, compte, planif_bucket, time_zone  # noqa: E402

STATE_DIR = Path(__file__).resolve().parent.parent / "review" / "ig-planif"  # one account; several: STATE_DIR/<compte>
PARIS = ZoneInfo("Europe/Paris")  # default zone, kept for callers
CODE_LENGTH = 8
MIN_DELAY_MINUTES = 15
MAX_DAYS_AHEAD = 45  # le dépôt s'efface au bout de 60 jours
MAX_STORED_BYTES = 8 * 1024 ** 3  # sous les 10 Go gratuits de R2
TIMEOUT_SECONDS = 60
UPLOAD_TIMEOUT_SECONDS = 900
ACCEPTED_CODECS = {"h264", "hevc"}
MAX_WIDTH = 1920
MIN_FPS, MAX_FPS = 23, 60
MIN_SECONDS, MAX_SECONDS = 3, 900
READ_CHUNK_BYTES = 1024 * 1024

logger = logging.getLogger("ig_planif")


def url(method: str, key: str, credentials: dict[str, str], extra: dict[str, str] | None = None) -> str:
    return presign(method, key, credentials, extra=extra, bucket=planif_bucket())


def state_dir() -> Path:
    """Records of the current account: review/ig-planif, or review/ig-planif/<compte> when there are several."""
    name = compte()
    return STATE_DIR / name if name else STATE_DIR


def list_objects(prefix: str, credentials: dict[str, str]) -> dict[str, int]:
    """Retourne {clé: taille} pour un préfixe du dépôt (1 000 objets au plus)."""
    try:
        with urllib.request.urlopen(url("GET", "", credentials, {"list-type": "2", "prefix": prefix}), timeout=TIMEOUT_SECONDS) as response:
            root = ElementTree.fromstring(response.read())
    except urllib.error.HTTPError as error:
        raise R2Error(f"R2 : lecture du dépôt refusée, HTTP {error.code}") from None
    found: dict[str, int] = {}
    for item in (node for node in root if node.tag.endswith("Contents")):
        values = {child.tag.rsplit("}", 1)[-1]: child.text for child in item}
        found[values["Key"]] = int(values["Size"])
    return found


def get_json(key: str, credentials: dict[str, str]) -> dict:
    try:
        with urllib.request.urlopen(url("GET", key, credentials), timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise R2Error(f"R2 : lecture de {key} refusée, HTTP {error.code}") from None


def put_file(key: str, path: Path, content_type: str, credentials: dict[str, str]) -> None:
    with path.open("rb") as handle:
        request = urllib.request.Request(url("PUT", key, credentials), data=handle, method="PUT", headers={"Content-Type": content_type})
        request.add_header("Content-Length", str(path.stat().st_size))
        call(request, UPLOAD_TIMEOUT_SECONDS)


def delete(key: str, credentials: dict[str, str]) -> None:
    call(urllib.request.Request(url("DELETE", key, credentials), method="DELETE"), TIMEOUT_SECONDS)


def md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        while chunk := handle.read(READ_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def check_video(video: Path) -> None:
    """Contrôle le format demandé par Meta, pour échouer maintenant plutôt que le jour J."""
    if not video.is_file() or video.stat().st_size > MAX_VIDEO_BYTES:
        raise PublishError(f"vidéo absente ou de plus de 300 Mo : {video}")
    done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,width,avg_frame_rate:format=duration",
                           "-of", "json", str(video)], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise PublishError(f"vidéo illisible par ffprobe : {done.stderr[:200]}")
    info = json.loads(done.stdout)
    stream, top = info["streams"][0], info["format"]
    numerator, denominator = stream["avg_frame_rate"].split("/")
    fps, seconds = float(numerator) / float(denominator), float(top["duration"])
    if stream["codec_name"] not in ACCEPTED_CODECS or stream["width"] > MAX_WIDTH or not MIN_FPS <= fps <= MAX_FPS or not MIN_SECONDS <= seconds <= MAX_SECONDS:
        raise PublishError(f"format refusé par Meta : {stream['codec_name']}, {stream['width']} px, {fps:.1f} i/s, {seconds:.1f} s")


def parse_date(text: str, now: datetime | None = None) -> datetime:
    """Lit une date dans le fuseau TASTECUT_TZ et vérifie qu'elle tient dans la fenêtre permise."""
    try:
        moment = datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=time_zone())
    except ValueError as error:
        raise PublishError('date attendue au format "2026-11-12 18:00"') from error
    now = now or datetime.now(timezone.utc)
    if not now + timedelta(minutes=MIN_DELAY_MINUTES) <= moment <= now + timedelta(days=MAX_DAYS_AHEAD):
        raise PublishError(f"date à placer entre {MIN_DELAY_MINUTES} minutes et {MAX_DAYS_AHEAD} jours d'ici")
    return moment


def check_token_lasts(moment: datetime) -> None:
    """Refuse une date postérieure à l'expiration du jeton."""
    token = read_token()
    query = urllib.parse.urlencode({"input_token": token})
    request = urllib.request.Request(f"{GRAPH_URL}/debug_token?{query}", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            expires = json.load(response)["data"].get("expires_at", 0)
    except (urllib.error.URLError, KeyError, ValueError):
        logger.warning("Expiration du jeton illisible : à contrôler avec tools/ig_check.py.")
        return
    if expires and moment.timestamp() >= expires:
        raise PublishError(f"le jeton expire avant cette date ({datetime.fromtimestamp(expires, time_zone()):%d/%m/%Y}) : le renouveler d'abord")


def check_budget(extra_bytes: int, credentials: dict[str, str], month: str) -> None:
    if uploads_this_month(month) >= MAX_UPLOADS_PER_MONTH:
        raise R2Error(f"{MAX_UPLOADS_PER_MONTH} envois déjà faits ce mois-ci : refusé pour rester dans le gratuit")
    if sum(list_objects("", credentials).values()) + extra_bytes > MAX_STORED_BYTES:
        raise R2Error("le dépôt dépasserait 8 Go : refusé pour rester dans le gratuit")


def records() -> list[dict]:
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(state_dir().glob("*.json"))]


def save_record(record: dict) -> None:
    state_dir().mkdir(parents=True, exist_ok=True)
    (state_dir() / f"{record['code']}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")


def job_key(record: dict) -> str:
    return f"jobs/{record['date_epoch']}-{record['code']}.json"


def build_job(args: argparse.Namespace, video: Path, cover: Path | None, caption: str, moment: datetime, digest: str) -> dict:
    code = (hashlib.sha256(f"{digest}:{args.audio_id or ''}:{args.date}".encode()).hexdigest() if args.doublon else digest)[:CODE_LENGTH]
    return {
        "code": code, "titre": args.titre, "date_epoch": int(moment.timestamp()), "paris": f"{moment:%d/%m à %H:%M}", "etat": "planifie",
        "caption": caption, "thumb_offset_ms": args.thumb_offset_ms, **options_fields(args),
        "video_key": f"videos/{code}.mp4", "video_md5": md5(video),
        "cover_key": f"covers/{code}.jpg" if cover else None, "cover_md5": md5(cover) if cover else None,
    }


def add(args: argparse.Namespace) -> int:
    """Dépose la version validée et l'inscrit au planning. Le travail est écrit en dernier : pas de Reel à moitié déposé."""
    video = Path(args.video).resolve()
    caption_file = Path(args.caption_file).resolve()
    caption = caption_file.read_text(encoding="utf-8").strip()
    cover = Path(args.cover).resolve() if args.cover else None
    montage = montage_folder(args.montage) if args.montage else None  # refusé avant tout envoi
    if not caption or len(caption) > MAX_CAPTION_LENGTH:
        raise PublishError(f"description vide ou de plus de {MAX_CAPTION_LENGTH} caractères")
    if cover and (not cover.is_file() or cover.suffix.lower() not in {".jpg", ".jpeg"}):
        raise PublishError(f"couverture absente ou pas en JPEG : {cover}")
    check_video(video)
    moment = parse_date(args.date)
    check_token_lasts(moment)
    digest = file_digest(video)
    pending = [r for r in records() if r["suivi"] == "en_file" and (r["sha256"] == digest or r["source_video"] == str(video))]
    if pending and not args.doublon:  # --doublon : même vidéo voulue deux fois (ex. avec et sans son, 13/12/2026)
        raise PublishError(f"cette vidéo est déjà au planning ({pending[0]['code']}) : l'annuler d'abord")
    credentials = read_credentials()
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    check_budget(video.stat().st_size + (cover.stat().st_size if cover else 0), credentials, month)
    job = build_job(args, video, cover, caption, moment, digest)
    put_file(job["video_key"], video, "video/mp4", credentials)
    record_upload(month)
    if cover:
        put_file(job["cover_key"], cover, "image/jpeg", credentials)
    request = urllib.request.Request(url("PUT", job_key(job), credentials), data=json.dumps(job, ensure_ascii=False).encode(), method="PUT")
    call(request, TIMEOUT_SECONDS)
    save_record({**job, "suivi": "en_file", "sha256": digest, "source_video": str(video), "source_caption": str(caption_file),
                 "source_cover": str(cover) if cover else None, "cover_sha256": file_digest(cover) if cover else None, "montage": montage})
    record_montage(job["code"], montage)
    logger.info("Planifié : %s, le %s, en Reel d'essai. Code %s.", args.titre, job["paris"], job["code"])
    return 0


def drift(record: dict) -> str | None:
    """Dit ce qui a changé depuis la validation, ou None. Un fichier introuvable (disque débranché) n'est pas un changement."""
    video, caption = Path(record["source_video"]), Path(record["source_caption"])
    if video.is_file() and file_digest(video) != record["sha256"]:
        return "vidéo modifiée"
    if caption.is_file() and caption.read_text(encoding="utf-8").strip() != record["caption"]:
        return "description modifiée"
    cover = Path(record["source_cover"]) if record.get("source_cover") else None
    if cover and cover.is_file() and file_digest(cover) != record["cover_sha256"]:
        return "couverture modifiée"
    return None


def remove_from_queue(record: dict, credentials: dict[str, str], reason: str) -> None:
    """Retire un Reel du planning, puis ses fichiers. Une préparation déjà faite chez Meta expire seule, invisible."""
    delete(job_key(record), credentials)
    delete(record["video_key"], credentials)
    if record.get("cover_key"):
        delete(record["cover_key"], credentials)
    record.update({"suivi": "annule", "motif": reason})
    save_record(record)
    logger.info("Annulé : %s (%s), %s.", record["titre"], record["code"], reason)


def show(_args: argparse.Namespace) -> int:
    """Affiche le planning, sans rien modifier."""
    credentials = read_credentials()
    live = list_objects("jobs/", credentials)
    for record in sorted((r for r in records() if r["suivi"] == "en_file"), key=lambda r: r["date_epoch"]):
        state = get_json(job_key(record), credentials)["etat"] if job_key(record) in live else "terminé, lancer synchro"
        warning = drift(record)
        logger.info("%s  %s  %s  [%s]%s", record["paris"], record["code"], record["titre"], state, f"  ⚠️ {warning}" if warning else "")
    return 0


def cancel(args: argparse.Namespace) -> int:
    path = state_dir() / f"{args.code}.json"
    if not path.is_file():
        raise PublishError(f"code inconnu : {args.code}")
    record = json.loads(path.read_text(encoding="utf-8"))
    credentials = read_credentials()
    if record["suivi"] != "en_file" or job_key(record) not in list_objects("jobs/", credentials):
        raise PublishError("ce Reel n'est plus au planning : lancer synchro")
    if get_json(job_key(record), credentials)["etat"] == "publication":
        raise PublishError("publication en cours : trop tard pour annuler")
    remove_from_queue(record, credentials, "annulé à la demande")
    return 0


def sync(_args: argparse.Namespace) -> int:
    """Rapatrie les résultats du Worker et fait tomber la validation de ce qui a changé."""
    credentials = read_credentials()
    done, live = list_objects("done/", credentials), list_objects("jobs/", credentials)
    for record in (r for r in records() if r["suivi"] == "en_file"):
        result_key = f"done/{record['code']}.json"
        if result_key in done:
            result = get_json(result_key, credentials)
            record.update({"suivi": "termine", **{k: result.get(k) for k in ("etat", "lien", "media_id", "publie_le", "detail", "is_shared_to_feed")}})
            save_record(record)
            logger.info("%s : %s. %s", record["titre"], result["etat"], result.get("detail", ""))
        elif job_key(record) in live and (reason := drift(record)) and get_json(job_key(record), credentials)["etat"] == "planifie":
            remove_from_queue(record, credentials, f"validation tombée : {reason}")
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("ajouter")
    new.add_argument("video")
    new.add_argument("--caption-file", required=True)
    new.add_argument("--date", required=True, help='dans le fuseau TASTECUT_TZ (Europe/Paris sans lui), "2026-11-12 18:00"')
    new.add_argument("--titre", required=True)
    new.add_argument("--thumb-offset-ms", type=int, default=0)
    new.add_argument("--cover", help="couverture JPEG ; remplace --thumb-offset-ms")
    add_publish_options(new)
    new.add_argument("--doublon", action="store_true", help="autoriser une vidéo déjà au planning (variante voulue)")
    new.add_argument("--montage", help="dossier edits/… dont vient la vidéo (relie l'essai à son montage)")
    new.set_defaults(handler=add)
    commands.add_parser("liste").set_defaults(handler=show)
    remove = commands.add_parser("annuler")
    remove.add_argument("code")
    remove.set_defaults(handler=cancel)
    commands.add_parser("synchro").set_defaults(handler=sync)
    links = commands.add_parser("montages", help="relie les essais à leur montage, sans toucher aux fiches")
    links.add_argument("--json", action="store_true", help="afficher le calcul sans rien écrire")
    links.set_defaults(handler=lambda a: montages_command(records(), a.json))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return args.handler(args)
    except (PublishError, AudioError, R2Error, SettingsError, OSError, KeyError, urllib.error.URLError) as error:
        logger.error("Échec : %s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
