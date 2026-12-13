#!/usr/bin/env python3
"""Relève les statistiques de tous les Reels par l'API officielle et met à jour reports/instagram-statistics.md.

    /usr/bin/python3 -I tools/ig_stats.py

Sorties : review/reels-api-stats.csv (un relevé daté par Reel, lignes jamais modifiées ; une colonne ajoutée
reste vide pour les anciens relevés), « CONTENT/Statistiques Instagram.md » (note régénérée) et les fichiers
du compte (voir ig_account.py). Les relevés manuels de reel_stats.py restent à part :
ils portent la part d'abonnés et l'état essai ou partagé, que l'API ne donne pas ici.

Lecture seule côté Instagram : ne publie rien, n'affiche jamais le jeton.
"""
from __future__ import annotations

import csv
import json
import logging
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I retire le dossier du script du chemin d'import.

import ig_account  # noqa: E402
import ig_cloud  # noqa: E402
import ig_hebdo  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "review" / "reels-api-stats.csv"
EXPIRY_PATH = ROOT / "review" / "ig-token-expiry.txt"
NOTE_PATH = Path(__file__).resolve().parent.parent / "reports" / "instagram-statistics.md"

BASE_URL = "https://graph.facebook.com/v27.0"
ACCOUNT = __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
IG_USER_ID = __import__("os").environ.get("TASTECUT_IG_USER_ID", "")  # docs/how-to/publish-to-instagram.md
TIMEOUT_SECONDS = 30
PAGE_SIZE = 50
TITLE_LENGTH = 60
TOP_COUNT = 5
EXPIRY_WARNING_DAYS = 14
MS_PER_SECOND = 1000
METRICS = {
    "views": "vues",
    "reach": "portee",
    "likes": "likes",
    "comments": "commentaires",
    "saved": "enregistrements",
    "shares": "partages",
    "ig_reels_avg_watch_time": "temps_moyen_ms",
    "ig_reels_video_view_total_time": "temps_total_ms",
    "reels_skip_rate": "saut_pct",
    "reposts": "reposts",
}
COLUMNS = ["releve", "media_id", "publie_le", "lien", *METRICS.values(), "titre", "publie_a"]
STATE_LINE = re.compile(r"^État : .*$", re.MULTILINE)

NOTE_HEAD = """---
date: 2026-11-06
type: audit
tags: [instagram, statistiques, reels]
status: ACTIVE
source: "API officielle d'Instagram, tools/ig_stats.py"
related:
  - "[[Metrics hebdo]]"
  - "[[01 MONTAGE IA - Roadmap]]"
  - "[[Funnel des Reels - découverte, relation, conversion]]"
projet: MONTAGE IA
area: contenu
---

MOC : [[CONTENU]]
Source : API officielle d'Instagram, `tools/ig_stats.py`
Projets : [[01 MONTAGE IA - Roadmap|MONTAGE IA]]
Casquettes : [[CONTENT - casquette]]
Tags : #instagram #statistiques #reels
Date : 2026-11-06
***

# Statistiques Instagram

Note régénérée à chaque relevé : ne pas la modifier à la main. Historique complet : `review/reels-api-stats.csv`.

"""
NOTE_TAIL = """## Limites

- L'API peut avoir jusqu'à 48 h de retard ; une case vide veut dire que la métrique n'était pas disponible, pas zéro.
- L'API liste aussi des Reels absents du compteur de publications du profil, sans doute des Reels d'essai non partagés : les deux totaux diffèrent.
- Ce relevé ne dit pas si un Reel est en essai ou partagé, ni la part d'abonnés : voir `tools/reel_stats.py`.
- Vues d'un Reel en essai et d'un Reel partagé ne viennent pas du même public : à ne pas comparer directement.

## Références :

- [Meta : statistiques des médias](https://developers.facebook.com/docs/instagram-platform/reference/instagram-media/insights)

## Liens :

- [[Metrics hebdo]]
- [[01 MONTAGE IA - Roadmap]]
- [[Funnel des Reels - découverte, relation, conversion]]
"""

logger = logging.getLogger("ig_stats")


class ApiError(Exception):
    """Réponse d'erreur de l'API Graph."""


def read_token() -> str:
    """Retourne le jeton du trousseau."""
    result = subprocess.run(
        ["security", "find-generic-password", "-a", ACCOUNT, "-s", "instagram-api-token", "-w"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise ApiError("jeton illisible dans le trousseau")
    return result.stdout.strip()


def get(path: str, token: str, params: dict[str, str] | None = None) -> dict:
    """Appelle l'API Graph, avec le jeton dans l'en-tête et jamais dans l'adresse."""
    query = f"?{urllib.parse.urlencode(params)}" if params else ""
    request = urllib.request.Request(f"{BASE_URL}/{path}{query}", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = json.loads(error.read() or b"{}").get("error", {}).get("message", "")
        raise ApiError(f"HTTP {error.code} : {detail[:200]}") from error


def fetch_reels(token: str) -> list[dict]:
    """Retourne tous les Reels du compte, par pagination curseur."""
    reels: list[dict] = []
    params = {"fields": "id,media_product_type,timestamp,permalink,caption", "limit": str(PAGE_SIZE)}
    while True:
        page = get(f"{IG_USER_ID}/media", token, params)
        reels.extend(item for item in page.get("data", []) if item.get("media_product_type") == "REELS")
        after = page.get("paging", {}).get("cursors", {}).get("after")
        if not after or "next" not in page.get("paging", {}):
            return reels
        params = {**params, "after": after}


def read_insights(media_id: str, metrics: list[str], token: str) -> dict[str, int]:
    """Retourne des métriques d'un média sous leur nom API."""
    rows = get(f"{media_id}/insights", token, {"metric": ",".join(metrics)}).get("data", [])
    return {row["name"]: row["values"][0]["value"] for row in rows}


def fetch_insights(media_id: str, token: str) -> dict[str, int]:
    """Lit toutes les métriques ; si l'appel groupé échoue, les lit une à une et garde celles disponibles."""
    try:
        return read_insights(media_id, list(METRICS), token)
    except ApiError as error:
        logger.warning("Média %s, appel groupé refusé (%s), lecture une à une.", media_id, error)
    values: dict[str, int] = {}
    for metric in METRICS:
        try:
            values.update(read_insights(media_id, [metric], token))
        except ApiError:
            logger.info("Média %s : %s indisponible.", media_id, metric)
    return values


def build_rows(reels: list[dict], token: str, moment: str) -> list[dict[str, str]]:
    """Construit une ligne de relevé par Reel."""
    rows = []
    for reel in reels:
        insights = fetch_insights(reel["id"], token)
        row = {"releve": moment, "media_id": reel["id"], "publie_le": reel["timestamp"][:10], "lien": reel["permalink"],
               "titre": clean_title(reel.get("caption")), "publie_a": reel["timestamp"]}
        row.update({label: str(insights.get(name, "")) for name, label in METRICS.items()})
        rows.append(row)
    return rows


def previous_views() -> dict[str, str]:
    """Retourne les vues du dernier relevé enregistré pour chaque média."""
    if not CSV_PATH.exists():
        return {}
    with CSV_PATH.open(encoding="utf-8", newline="") as handle:
        return {row["media_id"]: row["vues"] for row in csv.DictReader(handle)}


def collect_account(token: str, profile: dict, moment: str) -> None:
    """Le compte passe après les Reels : son échec ne doit pas faire perdre le relevé du jour."""
    try:
        ig_account.collect(IG_USER_ID, token, profile, moment, get, ApiError)
    except (ApiError, OSError, ValueError, KeyError) as error:
        logger.warning("Relevé du compte impossible : %s", error)


def clean_title(caption: str | None) -> str:
    """Retourne la première ligne de la description, utilisable dans un tableau et un lien Markdown."""
    lines = (caption or "").strip().splitlines()
    title = lines[0] if lines else "Sans description"
    return re.sub(r"[|\[\]]", " ", title)[:TITLE_LENGTH].strip()


def as_int(value: str) -> int:
    """Convertit une valeur de relevé, vide si la métrique manquait."""
    return int(value) if value else 0


def table_line(row: dict[str, str], title: str, delta: str) -> str:
    """Retourne une ligne de tableau pour un Reel."""
    watch = f"{as_int(row['temps_moyen_ms']) / MS_PER_SECOND:.1f}" if row["temps_moyen_ms"] else ""
    cells = [
        row["publie_le"], f"[{title}]({row['lien']})", row["vues"], delta, row["portee"], row["likes"],
        row["commentaires"], row["enregistrements"], row["partages"], watch,
    ]
    return f"| {' | '.join(cells)} |"


def expiry_warning() -> str:
    """Retourne une alerte si le jeton expire bientôt."""
    if not EXPIRY_PATH.exists():
        return ""
    expiry = date.fromisoformat(EXPIRY_PATH.read_text(encoding="utf-8").strip())
    remaining = (expiry - date.today()).days
    if remaining > EXPIRY_WARNING_DAYS:
        return ""
    return f"\n> [!warning] Le jeton Instagram expire le {expiry.isoformat()} : à renouveler avec `tools/ig_renew.py`.\n"


def render_note(rows: list[dict[str, str]], reels: list[dict], before: dict[str, str], profile: dict, moment: str) -> str:
    """Construit la note des statistiques."""
    titles = {reel["id"]: clean_title(reel.get("caption")) for reel in reels}
    header = "| Publié le | Reel | Vues | Depuis le relevé précédent | Portée | Likes | Commentaires | Enregistrements | Partages | Temps moyen (s) |"
    separator = f"|{' --- |' * header.count(' | ')} --- |"

    def lines_for(selection: list[dict[str, str]]) -> str:
        lines = []
        for row in selection:
            old = before.get(row["media_id"])
            delta = f"+{as_int(row['vues']) - as_int(old)}" if old and row["vues"] else ""
            lines.append(table_line(row, titles[row["media_id"]], delta))
        return "\n".join(lines)

    latest_first = sorted(rows, key=lambda row: row["publie_le"], reverse=True)
    top = sorted(rows, key=lambda row: as_int(row["vues"]), reverse=True)[:TOP_COUNT]
    today = date.today().isoformat()
    summary = (
        f"État : relevé réussi le {moment.replace('T', ' à ')}.\n{expiry_warning()}\n"
        f"**@{profile.get('username', ACCOUNT)}** : {profile.get('followers_count', '?')} abonnés, "
        f"{profile.get('media_count', '?')} publications au profil, {len(rows)} Reels lus par l'API, au {today}.\n\n"
    )
    top_section = f"## Les {TOP_COUNT} Reels les plus vus\n\n{header}\n{separator}\n{lines_for(top)}\n\n"
    all_section = f"## Tous les Reels\n\n{header}\n{separator}\n{lines_for(latest_first)}\n\n"
    return NOTE_HEAD + summary + top_section + all_section + NOTE_TAIL


def write_note(content: str) -> None:
    """Remplace la note en une seule opération, pour ne jamais laisser un fichier à moitié écrit."""
    temporary = NOTE_PATH.with_suffix(".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(NOTE_PATH)


def report_failure(error: Exception, moment: str) -> None:
    """Signale l'échec en tête de la note existante, sans toucher aux derniers chiffres."""
    logger.exception("Relevé impossible.")
    if NOTE_PATH.exists():
        message = f"État : ⚠️ dernier relevé en échec le {moment.replace('T', ' à ')} ({error}). Chiffres ci-dessous non mis à jour."
        write_note(STATE_LINE.sub(lambda _: message, NOTE_PATH.read_text(encoding="utf-8"), count=1))


def write_weekly_bilan() -> None:
    """Bilan du dimanche, s'il manque ; son échec ne fait pas échouer le relevé."""
    try:
        ig_hebdo.write_due(date.today())
    except (OSError, ValueError, KeyError):
        logger.exception("Bilan hebdomadaire impossible.")


def write_stage_json() -> None:
    """review/etages.json for a dashboard (tools/etages.py); its failure does not fail the reading."""
    try:
        import etages
        etages.write_json()
    except (OSError, ValueError, KeyError, ImportError):
        logger.exception("Bilan par étage impossible.")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    moment = datetime.now().isoformat(timespec="minutes")
    try:
        token = read_token()
        profile = get(IG_USER_ID, token, {"fields": "username,media_count,followers_count,follows_count"})
        reels = fetch_reels(token)
        rows = build_rows(reels, token, moment)
        ig_cloud.import_snapshots(CSV_PATH, COLUMNS)
        before = previous_views()
        ig_account.append_rows(CSV_PATH, COLUMNS, rows)
        write_note(render_note(rows, reels, before, profile, moment))
        collect_account(token, profile, moment)
    except (ApiError, OSError, ValueError, KeyError) as error:
        report_failure(error, moment)
        return 1
    logger.info("Relevé réussi : %d Reels.", len(rows))
    write_weekly_bilan()
    write_stage_json()
    return 0


if __name__ == "__main__":
    sys.exit(main())
