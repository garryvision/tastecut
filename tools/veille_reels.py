#!/usr/bin/env python3
"""Veille Reels : repère les Reels qui sortent du lot chez les comptes suivis, par l'API officielle (Business Discovery).

    python3 -I tools/veille_reels.py                 # passage complet, écrit dans reports/
    python3 -I tools/veille_reels.py --essai         # rien n'est écrit, résultat affiché
    python3 -I tools/veille_reels.py --comptes account_one account_two --essai

Pour chaque compte de profile/watched-accounts.md (statut suivi ou proposé) et pour le tien : les 30 derniers
Reels de plus de trois jours, leur médiane de vues, puis le score de chaque Reel récent = vues ÷ médiane. Un Reel
de 3 à 45 jours à ×3 ou plus, jamais vu, est un outlier. Quand un compte masque ses vues, le score se calcule sur
les likes (colonne métrique). Moins de 8 Reels : pas de score.

Sorties : review/veille-reels.csv (un outlier par ligne, jamais modifiée ; c'est aussi la mémoire de ce qui a déjà
été vu), le bloc d'état de la liste des comptes et la note « CONTENT/Veille Reels/Veille Reels - AAAA-Snn.md ».
Lecture seule côté Instagram ; jeton lu dans le trousseau par ig_stats.py, jamais affiché. S'arrête si l'usage
de l'application dépasse 75 % de son quota horaire. Méthode : vault, « Veille Reels - systèmes, outils et architecture ».
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I retire le dossier du script du chemin d'import.

import ig_stats  # noqa: E402
import veille_reels_note as note  # noqa: E402

logger = logging.getLogger("veille_reels")

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "review" / "veille-reels.csv"
COLUMNS = ["releve", "compte", "media_id", "publie_le", "lien", "metrique", "valeur", "mediane", "score",
           "likes", "commentaires", "legende"]
MEDIA_FIELDS = "id,media_type,media_product_type,timestamp,permalink,view_count,like_count,comments_count,caption"
PAGE_SIZE = 50
MAX_PAGES = 3
TARGET_REELS = 30
MIN_REELS = 8
MIN_AGE_DAYS = 3
MAX_AGE_DAYS = 45
THRESHOLD = 3.0
USAGE_STOP_PCT = 75
SECONDS_PER_DAY = 86400


class QuotaReached(Exception):
    """L'usage de l'application approche la limite horaire de Meta."""


def discovery_page(username: str, token: str, after: str | None) -> dict:
    """Un appel Business Discovery : profil et une page de posts."""
    cursor = f".after({after})" if after else ""
    fields = (f"business_discovery.username({username}){{username,name,followers_count,"
              f"media{cursor}.limit({PAGE_SIZE}){{{MEDIA_FIELDS}}}}}")
    url = f"{ig_stats.BASE_URL}/{ig_stats.IG_USER_ID}?{urllib.parse.urlencode({'fields': fields})}"
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=ig_stats.TIMEOUT_SECONDS) as response:
            usage = json.loads(response.headers.get("x-app-usage") or "{}").get("call_count", 0)
            data = json.load(response)
    except urllib.error.HTTPError as error:
        detail = json.loads(error.read() or b"{}").get("error", {}).get("message", "")
        raise ig_stats.ApiError(detail[:120]) from error
    if usage >= USAGE_STOP_PCT:
        raise QuotaReached(f"usage de l'application à {usage} %")
    return data["business_discovery"]


def is_reel(media: dict) -> bool:
    """A Reel, or a video typed FEED: some accounts' Reels come back as FEED (@creatoearn, 14 December 2026)."""
    return media.get("media_product_type") == "REELS" or media.get("media_type") == "VIDEO"


def fetch_account(username: str, token: str) -> tuple[dict, list[dict]]:
    """Profil et Reels d'un compte, en remontant jusqu'à 30 Reels ou trois pages."""
    reels: list[dict] = []
    after, profile = None, {}
    for _ in range(MAX_PAGES):
        profile = discovery_page(username, token, after)
        media = profile.get("media", {})
        reels += [m for m in media.get("data", []) if is_reel(m)]
        after = media.get("paging", {}).get("cursors", {}).get("after")
        if len(reels) >= TARGET_REELS or not after or not media.get("data"):  # Meta gives `after`, never `next`
            break
    return profile, reels


def age_days(item: dict, now: datetime) -> float:
    """Âge d'un post en jours."""
    published = datetime.strptime(item["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
    return (now - published).total_seconds() / SECONDS_PER_DAY


def score_account(username: str, profile: dict, reels: list[dict], now: datetime) -> tuple[dict, list[dict]]:
    """Résumé du compte et outliers récents (tous, vus ou non)."""
    mature = sorted((r for r in reels if age_days(r, now) >= MIN_AGE_DAYS), key=lambda r: r["timestamp"], reverse=True)
    mature = mature[:TARGET_REELS]
    metric_key, metric = ("view_count", "vues") if any("view_count" in r for r in mature) else ("like_count", "likes")
    values = [r.get(metric_key, 0) for r in mature]
    summary = {"username": username, "followers": profile.get("followers_count"), "reels": len(mature),
               "metric": metric, "last": max((r["timestamp"][:10] for r in reels), default="")}
    if len(values) < MIN_REELS or not statistics.median(values):
        summary["lecture"] = "peu de Reels" if len(values) < MIN_REELS else "aucune vue lisible"
        return summary, []
    median = statistics.median(values)
    summary.update(median=median, lecture="lisible" if metric == "vues" else "vues masquées")
    outliers = [{"compte": username, "item": r, "metrique": metric, "valeur": r.get(metric_key, 0),
                 "mediane": median, "score": r.get(metric_key, 0) / median}
                for r in mature if age_days(r, now) <= MAX_AGE_DAYS and r.get(metric_key, 0) / median >= THRESHOLD]
    return summary, outliers


def seen_ids() -> set[str]:
    """Identifiants des Reels déjà retenus lors d'un passage précédent."""
    if not CSV_PATH.exists():
        return set()
    with CSV_PATH.open(encoding="utf-8", newline="") as handle:
        return {row["media_id"] for row in csv.DictReader(handle)}


def to_row(outlier: dict, day: str) -> dict[str, str]:
    """Ligne du CSV pour un outlier."""
    item = outlier["item"]
    return {"releve": day, "compte": outlier["compte"], "media_id": item["id"], "publie_le": item["timestamp"][:10],
            "lien": item.get("permalink", ""), "metrique": outlier["metrique"], "valeur": str(outlier["valeur"]),
            "mediane": f"{outlier['mediane']:.0f}", "score": f"{outlier['score']:.2f}",
            "likes": str(item.get("like_count", "")), "commentaires": str(item.get("comments_count", "")),
            "legende": " ".join((item.get("caption") or "").split())}


def append_rows(rows: list[dict[str, str]]) -> None:
    """Ajoute les nouveaux outliers au CSV."""
    new_file = not CSV_PATH.exists()
    with CSV_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        if new_file:
            writer.writeheader()
        writer.writerows(rows)


def week_rows(day: datetime) -> list[dict[str, str]]:
    """Outliers relevés pendant la semaine ISO du jour donné."""
    if not CSV_PATH.exists():
        return []
    week = day.isocalendar()[:2]
    with CSV_PATH.open(encoding="utf-8", newline="") as handle:
        return [r for r in csv.DictReader(handle)
                if datetime.strptime(r["releve"], "%Y-%m-%d").isocalendar()[:2] == week]


def collect(accounts: list[str], token: str, now: datetime) -> tuple[list[dict], list[dict]]:
    """Lit chaque compte ; un compte illisible n'arrête pas le passage, le quota si."""
    summaries, outliers = [], []
    for username in accounts:
        try:
            profile, reels = fetch_account(username, token)
        except ig_stats.ApiError as error:
            logger.warning(f"@{username} illisible : {error}")
            summaries.append({"username": username, "lecture": "illisible"})
            continue
        except QuotaReached as error:
            logger.error(f"arrêt avant @{username} : {error}")
            break
        summary, found = score_account(username, profile, reels, now)
        logger.info(f"@{username} : {summary['lecture']}, {len(found)} au-dessus de ×{THRESHOLD:g}")
        summaries.append(summary)
        outliers += found
    return summaries, outliers


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--essai", action="store_true", help="n'écrit rien, affiche les outliers")
    parser.add_argument("--comptes", nargs="+", help="lire seulement ces pseudos (sans @)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    now = datetime.now(timezone.utc)
    day = now.date().isoformat()
    accounts = args.comptes or [ig_stats.ACCOUNT, *note.followed_accounts()]
    summaries, outliers = collect(accounts, ig_stats.read_token(), now)
    known = seen_ids()
    new_rows = [to_row(o, day) for o in sorted(outliers, key=lambda o: -o["score"]) if o["item"]["id"] not in known]
    logger.info(f"{len(summaries)} comptes lus, {len(new_rows)} nouveaux outliers")
    if args.essai:
        for row in new_rows:
            logger.info(f"  ×{float(row['score']):5.1f}  @{row['compte']}  {row['publie_le']}  {row['lien']}")
        return 0
    append_rows(new_rows)
    if not args.comptes:
        note.write_state(summaries, day)
    path = note.write_report(week_rows(now), now.date(), THRESHOLD, ig_stats.ACCOUNT)
    logger.info(f"rapport : {path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
