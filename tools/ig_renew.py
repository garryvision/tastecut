"""Échange le jeton Meta du trousseau contre un jeton longue durée et le réenregistre.

N'affiche jamais le jeton ni la clé secrète. Ne publie rien.
"""
import json
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

EXPIRY_PATH = Path(__file__).resolve().parent.parent / "review" / "ig-token-expiry.txt"
BASE_URL = "https://graph.facebook.com/v27.0"
ACCOUNT = __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
APP_ID = __import__("os").environ.get("TASTECUT_META_APP_ID", "")
TOKEN_SERVICE = "instagram-api-token"
SECRET_SERVICE = "instagram-app-secret"
TIMEOUT_SECONDS = 30
SECONDS_PER_DAY = 86400


def read_keychain(service: str) -> str:
    """Retourne une valeur du trousseau."""
    result = subprocess.run(
        ["security", "find-generic-password", "-a", ACCOUNT, "-s", service, "-w"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def exchange(token: str, secret: str) -> dict:
    """Demande à Meta un jeton longue durée."""
    query = urllib.parse.urlencode(
        {
            "grant_type": "fb_exchange_token",
            "client_id": APP_ID,
            "client_secret": secret,
            "fb_exchange_token": token,
        }
    )
    try:
        with urllib.request.urlopen(f"{BASE_URL}/oauth/access_token?{query}", timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = json.loads(error.read() or b"{}").get("error", {}).get("message", "")
        return {"erreur_http": error.code, "detail": detail[:200]}


def main() -> int:
    result = exchange(read_keychain(TOKEN_SERVICE), read_keychain(SECRET_SERVICE))
    new_token = result.get("access_token")
    if not new_token:
        print(f"Échec de l'échange : {json.dumps(result, ensure_ascii=False)}")
        return 1

    subprocess.run(
        ["security", "add-generic-password", "-a", ACCOUNT, "-s", TOKEN_SERVICE, "-U", "-w", new_token],
        check=True,
    )
    expires_in = result.get("expires_in")
    validity = f"{expires_in // SECONDS_PER_DAY} jours" if expires_in else "durée non indiquée par Meta"
    if expires_in:
        expiry = date.today() + timedelta(seconds=expires_in)
        EXPIRY_PATH.write_text(f"{expiry.isoformat()}\n", encoding="utf-8")
    print(f"Jeton longue durée enregistré ({len(new_token)} caractères), validité : {validity}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
