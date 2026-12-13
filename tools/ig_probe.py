#!/usr/bin/env python3
"""Explore en lecture seule ce que l'API expose sur les Reels, pour distinguer un Reel d'essai d'un post normal.

N'affiche jamais le jeton. Ne publie rien.
"""
from __future__ import annotations

import csv
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = "https://graph.facebook.com/v27.0"
ACCOUNT = __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
IG_USER_ID = __import__("os").environ.get("TASTECUT_IG_USER_ID", "")  # docs/how-to/publish-to-instagram.md
TIMEOUT_SECONDS = 30
# Liens courts issus du relevé et des relevés manuels : essais non partagés et Reels partagés aux abonnés.
SAMPLES = {"essai odeur 16:9": "DfKGJVUNNu9", "partagé odeur 9:16": "DfKF5-zNliK"}
CANDIDATE_FIELDS = [
    "is_trial", "trial_params", "is_trial_reel", "trial_status", "graduation_strategy", "is_shared_to_feed",
    "is_comment_enabled", "media_product_type", "shortcode", "boost_eligibility_info", "copyright_check_information",
    "video_status", "status_code", "status",
]


def read_token() -> str:
    """Retourne le jeton du trousseau."""
    result = subprocess.run(
        ["security", "find-generic-password", "-a", ACCOUNT, "-s", "instagram-api-token", "-w"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def get(path: str, token: str, params: dict[str, str]) -> dict:
    """GET sur l'API Graph, avec le jeton dans l'en-tête."""
    url = f"{BASE_URL}/{path}?{urllib.parse.urlencode(params)}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        message = json.loads(error.read() or b"{}").get("error", {}).get("message", "")
        return {"erreur": f"{error.code} {message[:120]}"}


def media_ids() -> dict[str, str]:
    """Associe les liens courts du relevé à leur identifiant média."""
    with (ROOT / "review" / "reels-api-stats.csv").open(encoding="utf-8", newline="") as handle:
        return {row["lien"].rstrip("/").rsplit("/", 1)[-1]: row["media_id"] for row in csv.DictReader(handle)}


def main() -> None:
    token = read_token()
    ids = media_ids()
    for label, short_code in SAMPLES.items():
        media_id = ids[short_code]
        print(f"\n=== {label} ===")
        metadata = get(media_id, token, {"metadata": "1"}).get("metadata", {})
        print("Champs annoncés :", [field.get("name") for field in metadata.get("fields", [])])
        print("Connexions :", sorted(metadata.get("connections", {})))
        for field in CANDIDATE_FIELDS:
            answer = get(media_id, token, {"fields": field})
            answer.pop("id", None)
            print(f"  {field} -> {json.dumps(answer, ensure_ascii=False)[:150]}")


if __name__ == "__main__":
    main()
