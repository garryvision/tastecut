#!/usr/bin/env python3
"""Diagnostique l'accès à R2 : longueur des identifiants, puis lecture, dépôt et suppression d'un petit fichier.

N'affiche ni les identifiants ni les adresses signées.
"""
from __future__ import annotations

import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ig_r2 import presign, read_credentials  # noqa: E402

EXPECTED_LENGTHS = {"account": 32, "access_key": 32, "secret": 64}
TIMEOUT_SECONDS = 30
TEST_KEY = "diagnostic.txt"


def attempt(label: str, request: urllib.request.Request) -> None:
    """Exécute une requête et affiche seulement son code."""
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            print(f"{label} : OK ({response.status})")
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        code = re.search(r"<Code>(.*?)</Code>", body)
        print(f"{label} : HTTP {error.code} {code.group(1) if code else ''}")


def main() -> None:
    credentials = read_credentials()
    for name, expected in EXPECTED_LENGTHS.items():
        print(f"Longueur {name} : {len(credentials[name])} (attendu {expected})")
    listing = presign("GET", "", credentials, extra={"list-type": "2"})
    attempt("Lecture du dépôt", urllib.request.Request(listing))
    attempt("Dépôt d'un petit fichier", urllib.request.Request(presign("PUT", TEST_KEY, credentials), data=b"test", method="PUT"))
    attempt("Suppression", urllib.request.Request(presign("DELETE", TEST_KEY, credentials), method="DELETE"))


if __name__ == "__main__":
    main()
