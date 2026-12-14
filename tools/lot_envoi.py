#!/usr/bin/env python3
"""Sending of a batch to the validation app (tools/lot.py pousser): its address, the machine token, the HTTP calls.

The address is $TASTECUT_OS_URL, https only (http allowed on this machine, for tests and a local app). The machine token
lives in the keychain (service tastecut-os-machine, account $TASTECUT_KEYCHAIN_ACCOUNT) and travels in a header, never in
a URL nor in a message. Files go to <address>/api/lots/fichiers/<key> with their Content-MD5; the batch to <address>/api/lots.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

KEYCHAIN_SERVICE = "tastecut-os-machine"
TIMEOUT_SECONDS = 60
UPLOAD_TIMEOUT_SECONDS = 900
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class LotError(RuntimeError):
    """A batch that cannot be written or sent."""


def read_machine_token() -> str:
    account = os.environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
    done = subprocess.run(["security", "find-generic-password", "-a", account, "-s", KEYCHAIN_SERVICE, "-w"],
                          capture_output=True, text=True, check=False)
    if done.returncode != 0 or not done.stdout.strip():
        raise LotError(f"jeton machine illisible dans le trousseau (service {KEYCHAIN_SERVICE}, compte {account})")
    return done.stdout.strip()


def app_url() -> str:
    """Address of the validation app, checked at the boundary: https, or http on this machine only."""
    url = os.environ.get("TASTECUT_OS_URL", "").strip().rstrip("/")
    if not url:
        raise LotError("TASTECUT_OS_URL absent : adresse de l'app qui reçoit les lots")
    parts = urllib.parse.urlsplit(url)
    if not (parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOCAL_HOSTS)) or parts.query:
        raise LotError(f"TASTECUT_OS_URL refusé : https attendu (http seulement sur cette machine) : {url}")
    return url


def send(request: urllib.request.Request, timeout: int) -> None:
    try:
        with urllib.request.urlopen(request, timeout=timeout):
            pass
    except urllib.error.HTTPError as error:
        error.close()
        raise LotError(f"envoi refusé par l'app, HTTP {error.code} : relancer lot.py pousser") from None
    except (urllib.error.URLError, OSError) as error:
        raise LotError(f"envoi coupé ({error}) : relancer lot.py pousser, rien ne repartira deux fois") from None


def upload(url: str, token: str, key: str, path: Path, digest: str) -> None:
    content_type = "image/jpeg" if key.endswith(".jpg") else "video/mp4"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": content_type, "Content-Length": str(path.stat().st_size),
               "Content-MD5": base64.b64encode(bytes.fromhex(digest)).decode()}
    with path.open("rb") as handle:
        request = urllib.request.Request(f"{url}/api/lots/fichiers/{urllib.parse.quote(key)}", data=handle, method="PUT", headers=headers)
        send(request, UPLOAD_TIMEOUT_SECONDS)


def post_batch(url: str, token: str, batch: dict, arrived: list[dict]) -> None:
    """The batch as the app sees it: the Reels whose files arrived, complete only when they all did."""
    body = {**batch, "complet": len(arrived) == len(batch["reels"]), "attendus": len(batch["reels"]), "reels": arrived}
    send(urllib.request.Request(f"{url}/api/lots", data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
                                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}), TIMEOUT_SECONDS)
