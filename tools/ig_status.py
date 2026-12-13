"""Lit en lecture seule le quota de publication, les derniers médias et les statistiques d'un Reel.

N'affiche jamais le jeton. Ne publie rien.
"""
import json
import subprocess
import urllib.error
import urllib.request

BASE_URL = "https://graph.facebook.com/v27.0"
ACCOUNT = __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
IG_USER_ID = __import__("os").environ.get("TASTECUT_IG_USER_ID", "")  # docs/how-to/publish-to-instagram.md
TIMEOUT_SECONDS = 30
MEDIA_LIMIT = 10
REEL_METRICS = "views,reach,likes,comments,saved,shares,ig_reels_avg_watch_time,ig_reels_video_view_total_time"


def read_token() -> str:
    """Retourne le jeton du trousseau."""
    result = subprocess.run(
        ["security", "find-generic-password", "-a", ACCOUNT, "-s", "instagram-api-token", "-w"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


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
    token = read_token()
    profile = get(f"{IG_USER_ID}?fields=username,media_count,followers_count", token)
    print(f"Profil : {json.dumps(profile, ensure_ascii=False)}")

    limit = get(f"{IG_USER_ID}/content_publishing_limit?fields=config,quota_usage", token)
    print(f"Quota : {json.dumps(limit, ensure_ascii=False)}")

    fields = "id,media_product_type,timestamp,permalink"
    media = get(f"{IG_USER_ID}/media?fields={fields}&limit={MEDIA_LIMIT}", token)
    items = media.get("data", [])
    if not items:
        print(f"Médias : {json.dumps(media, ensure_ascii=False)}")
        return

    reels = [item for item in items if item.get("media_product_type") == "REELS"]
    print(f"Derniers médias : {len(items)}, dont {len(reels)} Reels")
    if reels:
        reel = reels[0]
        print(f"Dernier Reel : {reel['timestamp']} {reel['permalink']}")
        insights = get(f"{reel['id']}/insights?metric={REEL_METRICS}", token)
        rows = {row["name"]: row["values"][0]["value"] for row in insights.get("data", [])}
        print(f"Statistiques : {json.dumps(rows or insights, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
