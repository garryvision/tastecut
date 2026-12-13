"""Stockage temporaire des vidéos sur Cloudflare R2 pour que Meta les récupère par video_url.

Dépôt privé : seul un lien signé, valable une heure, donne accès au fichier, supprimé dès la fin du bloc.
Identifiants lus dans le trousseau, jamais affichés. Enregistrement : tools/ig_keychain_r2.sh

Garde-fou de coût : palier gratuit de R2 au 6 nov. 2026, 10 Go-mois, 1 million d'opérations A, 10 millions de B.
Le script refuse d'envoyer au-delà de limites très inférieures (voir MAX_*). À ne relever qu'avec l'accord du créateur.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import logging
import secrets
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator
from xml.etree import ElementTree

ACCOUNT = __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
BUCKET = __import__("os").environ.get("TASTECUT_R2_BUCKET", "tastecut-reels")
REGION = "auto"
SERVICE = "s3"
LINK_SECONDS = 3600
UPLOAD_TIMEOUT_SECONDS = 900
REQUEST_TIMEOUT_SECONDS = 60
UNSIGNED_PAYLOAD = "UNSIGNED-PAYLOAD"
BYTES_PER_MB = 1024 * 1024
MAX_VIDEO_BYTES = 300 * BYTES_PER_MB    # limite de Meta pour un Reel
MAX_STORED_BYTES = 1024 * BYTES_PER_MB  # 1 Go déjà présent sur le dépôt : anormal, chaque vidéo y reste quelques minutes
MAX_UPLOADS_PER_MONTH = 100
USAGE_PATH = Path(__file__).resolve().parent.parent / "review" / "ig-r2-usage.json"

logger = logging.getLogger("ig_r2")


class R2Error(Exception):
    """Échec d'une opération sur R2."""


def read_keychain(service: str) -> str:
    """Retourne un identifiant R2 du trousseau."""
    result = subprocess.run(
        ["security", "find-generic-password", "-a", ACCOUNT, "-s", service, "-w"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise R2Error(f"{service} absent du trousseau : lancer tools/ig_keychain_r2.sh")
    return result.stdout.strip()


def sign(key: bytes, message: str) -> bytes:
    """Calcule une étape de signature HMAC-SHA256."""
    return hmac.new(key, message.encode(), hashlib.sha256).digest()


def presign(
    method: str,
    object_key: str,
    credentials: dict[str, str],
    moment: datetime | None = None,
    extra: dict[str, str] | None = None,
    bucket: str = BUCKET,
) -> str:
    """Retourne une adresse signée (AWS Signature Version 4) ; sans objet, elle vise le dépôt."""
    moment = moment or datetime.now(timezone.utc)
    stamp, day = moment.strftime("%Y%m%dT%H%M%SZ"), moment.strftime("%Y%m%d")
    host = f"{credentials['account']}.r2.cloudflarestorage.com"
    scope = f"{day}/{REGION}/{SERVICE}/aws4_request"
    path = f"/{bucket}/{urllib.parse.quote(object_key, safe='-_.~/')}" if object_key else f"/{bucket}"
    params = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{credentials['access_key']}/{scope}",
        "X-Amz-Date": stamp,
        "X-Amz-Expires": str(LINK_SECONDS),
        "X-Amz-SignedHeaders": "host",
        **(extra or {}),
    }
    query = urllib.parse.urlencode(sorted(params.items()), quote_via=urllib.parse.quote, safe="-_.~")
    canonical = "\n".join([method, path, query, f"host:{host}", "", "host", UNSIGNED_PAYLOAD])
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, digest])
    key = f"AWS4{credentials['secret']}".encode()
    for part in (day, REGION, SERVICE, "aws4_request"):
        key = sign(key, part)
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return f"https://{host}{path}?{query}&X-Amz-Signature={signature}"


def call(request: urllib.request.Request, timeout: int) -> None:
    """Envoie une requête à R2 ; l'erreur ne reprend ni l'adresse signée ni les identifiants."""
    try:
        with urllib.request.urlopen(request, timeout=timeout):
            return
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:200]
        raise R2Error(f"R2 {request.get_method()} refusé : HTTP {error.code} {detail}") from None
    except urllib.error.URLError as error:
        raise R2Error(f"R2 injoignable : {error.reason}") from None


def read_credentials() -> dict[str, str]:
    """Lit les trois identifiants R2."""
    return {
        "account": read_keychain("instagram-r2-account"),
        "access_key": read_keychain("instagram-r2-access-key"),
        "secret": read_keychain("instagram-r2-secret"),
    }


def stored_bytes(credentials: dict[str, str]) -> int:
    """Retourne le volume déjà présent sur le dépôt, d'après ses 1 000 premiers objets."""
    url = presign("GET", "", credentials, extra={"list-type": "2"})
    try:
        with urllib.request.urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            root = ElementTree.fromstring(response.read())
    except urllib.error.HTTPError as error:
        raise R2Error(f"R2 : lecture du dépôt refusée, HTTP {error.code}") from None
    except urllib.error.URLError as error:
        raise R2Error(f"R2 injoignable : {error.reason}") from None
    return sum(int(node.text or 0) for node in root.iter() if node.tag.endswith("Size"))


def uploads_this_month(month: str) -> int:
    """Retourne le nombre d'envois déjà faits ce mois-ci, d'après le compteur local."""
    if not USAGE_PATH.exists():
        return 0
    return json.loads(USAGE_PATH.read_text(encoding="utf-8")).get(month, 0)


def check_budget(video: Path, credentials: dict[str, str], month: str) -> None:
    """Refuse l'envoi s'il sort des limites choisies, largement sous le palier gratuit."""
    if video.stat().st_size > MAX_VIDEO_BYTES:
        raise R2Error("vidéo de plus de 300 Mo : envoi refusé")
    if uploads_this_month(month) >= MAX_UPLOADS_PER_MONTH:
        raise R2Error(f"{MAX_UPLOADS_PER_MONTH} envois déjà faits ce mois-ci : envoi refusé pour rester dans le gratuit")
    stored = stored_bytes(credentials)
    if stored > MAX_STORED_BYTES:
        raise R2Error(f"{stored // BYTES_PER_MB} Mo déjà sur le dépôt, anormal : envoi refusé, vider le dépôt d'abord")


def record_upload(month: str) -> None:
    """Ajoute un envoi au compteur local."""
    usage = json.loads(USAGE_PATH.read_text(encoding="utf-8")) if USAGE_PATH.exists() else {}
    usage[month] = usage.get(month, 0) + 1
    USAGE_PATH.write_text(json.dumps(usage, indent=2), encoding="utf-8")


@contextlib.contextmanager
def temporary_url(video: Path, content_type: str = "video/mp4", suffix: str = ".mp4") -> Iterator[str]:
    """Dépose la vidéo sur R2 et donne un lien signé, puis supprime le fichier à la fin du bloc."""
    credentials = read_credentials()
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    check_budget(video, credentials, month)
    object_key = f"{secrets.token_urlsafe(24)}{suffix}"
    size = video.stat().st_size
    with video.open("rb") as handle:
        upload = urllib.request.Request(presign("PUT", object_key, credentials), data=handle, method="PUT")
        upload.add_header("Content-Length", str(size))
        upload.add_header("Content-Type", content_type)
        call(upload, UPLOAD_TIMEOUT_SECONDS)
    record_upload(month)
    logger.info("Vidéo déposée sur R2 (%.1f Mo).", size / BYTES_PER_MB)
    try:
        yield presign("GET", object_key, credentials)
    finally:
        removal = urllib.request.Request(presign("DELETE", object_key, credentials), method="DELETE")
        try:
            call(removal, REQUEST_TIMEOUT_SECONDS)
            logger.info("Vidéo supprimée de R2.")
        except R2Error:
            logger.exception("Suppression R2 impossible : la règle d'expiration du dépôt la retirera.")
