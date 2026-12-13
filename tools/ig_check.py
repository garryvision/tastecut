"""Vérifie en lecture seule le jeton Meta : autorisations, Pages et compte Instagram.

N'affiche jamais le jeton ni la clé secrète, seulement leur longueur. Ne publie rien.
"""
import json
import subprocess
import urllib.error
import urllib.request

BASE_URL = "https://graph.facebook.com/v27.0"
ACCOUNT = __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
TIMEOUT_SECONDS = 30
EXPECTED = {
    "instagram_basic",
    "instagram_content_publish",
    "instagram_manage_insights",
    "pages_show_list",
    "pages_read_engagement",
}
IGNORED = {"public_profile"}


def read_keychain(service: str) -> str:
    """Retourne une valeur du trousseau, ou une chaîne vide si elle est absente."""
    result = subprocess.run(
        ["security", "find-generic-password", "-a", ACCOUNT, "-s", service, "-w"],
        capture_output=True,
        text=True,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def get(path: str, token: str) -> dict:
    """Appelle l'API Graph avec le jeton dans l'en-tête, jamais dans l'adresse."""
    request = urllib.request.Request(f"{BASE_URL}/{path}", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = json.loads(error.read() or b"{}").get("error", {}).get("message", "")
        return {"erreur_http": error.code, "detail": detail[:200]}


def main() -> None:
    token = read_keychain("instagram-api-token")
    print(f"Longueur du jeton : {len(token)}")
    print(f"Longueur de la clé secrète : {len(read_keychain('instagram-app-secret'))}")
    if not token:
        print("Aucun jeton dans le trousseau.")
        return

    print(f"Compte : {json.dumps(get('me?fields=id,name', token), ensure_ascii=False)}")

    permissions = get("me/permissions", token)
    granted = {p["permission"] for p in permissions.get("data", []) if p.get("status") == "granted"}
    print(f"Manquantes : {sorted(EXPECTED - granted) or 'aucune'}")
    print(f"En trop : {sorted(granted - EXPECTED - IGNORED) or 'aucune'}")

    accounts = get("me/accounts?fields=name,instagram_business_account{id,username}", token)
    for page in accounts.get("data", []):
        page.pop("access_token", None)
    print(f"Pages : {json.dumps(accounts, ensure_ascii=False)[:800]}")


if __name__ == "__main__":
    main()
