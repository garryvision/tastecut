#!/usr/bin/env python3
"""Relève ce que l'API donne sur le compte : abonnés, totaux sur 30 jours, public, photos et carrousels.

Appelé par ig_stats.py à chaque relevé. Lecture seule côté Instagram, n'affiche jamais le jeton.

Sorties :
- review/ig-account.json : dernier état (remplacé à chaque relevé). Une métrique indisponible est absente, jamais à zéro.
- review/ig-account-days.csv : abonnés gagnés et portée par jour. L'API ne garde que 30 jours : ce fichier garde le reste.
- review/ig-followers.csv : nombre d'abonnés relevé chaque jour.
- review/ig-follows-days.csv : arrivées et départs par jour, fichier distinct car le Worker réécrit ig-account-days.csv.
"""
from __future__ import annotations

import csv
import json
import logging
import os
import time
from datetime import date, datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
ACCOUNT_PATH = ROOT / "review" / "ig-account.json"
DAYS_PATH = ROOT / "review" / "ig-account-days.csv"
FOLLOWERS_PATH = ROOT / "review" / "ig-followers.csv"
FOLLOWS_PATH = ROOT / "review" / "ig-follows-days.csv"
FOLLOWS_COLUMNS = ["jour", "gagnes", "partis"]
FOLLOWS_REFRESH_DAYS = 3  # Meta peut compléter un jour jusqu'à 48 h après.
PERIOD_DAYS = 29
SECONDS_PER_DAY = 86400
PAGE_SIZE = 50
TITLE_LENGTH = 60
TOTALS = ["reach", "views", "accounts_engaged", "total_interactions", "likes", "comments", "saves", "shares",
          "replies", "reposts", "profile_views", "website_clicks", "profile_links_taps"]
BREAKDOWNS = {
    "vues_par_format": ("views", "media_product_type"),
    "portee_par_format": ("reach", "media_product_type"),
    "portee_par_relation": ("reach", "follow_type"),
    "vues_par_relation": ("views", "follow_type"),
    "suivis": ("follows_and_unfollows", "follow_type"),
}
AUDIENCES = {"abonnes": "follower_demographics", "touches": "reached_audience_demographics",
             "engages": "engaged_audience_demographics"}
AUDIENCE_CUTS = ["country", "city", "age", "gender"]
POST_METRICS = ["views", "reach", "likes", "comments", "saved", "shares", "total_interactions", "follows", "profile_visits"]


def _period() -> dict[str, str]:
    now = int(time.time())
    return {"period": "day", "since": str(now - PERIOD_DAYS * SECONDS_PER_DAY), "until": str(now)}


def _attempt(label: str, action, error_type):
    """Une métrique refusée ne doit pas priver le relevé des autres."""
    try:
        return action()
    except (error_type, KeyError, IndexError, TypeError) as error:
        logger.info("Compte : %s indisponible (%s).", label, error)
        return None


def _results(row: dict) -> dict[str, int]:
    groups = row["total_value"]["breakdowns"][0]["results"]
    return {item["dimension_values"][0]: item["value"] for item in groups}


def read_totals(user: str, token: str, get, error_type) -> dict:
    totals = {}
    for metric in TOTALS:
        params = {**_period(), "metric": metric, "metric_type": "total_value"}
        value = _attempt(metric, lambda: get(f"{user}/insights", token, params)["data"][0]["total_value"]["value"], error_type)
        if value is not None:
            totals[metric] = value
    return totals


def read_breakdowns(user: str, token: str, get, error_type) -> dict:
    found = {}
    for label, (metric, breakdown) in BREAKDOWNS.items():
        params = {**_period(), "metric": metric, "metric_type": "total_value", "breakdown": breakdown}
        value = _attempt(label, lambda: _results(get(f"{user}/insights", token, params)["data"][0]), error_type)
        if value is not None:
            found[label] = value
    return found


def read_audiences(user: str, token: str, get, error_type) -> dict:
    audiences: dict[str, dict] = {}
    for audience, metric in AUDIENCES.items():
        for cut in AUDIENCE_CUTS:
            params = {"metric": metric, "period": "lifetime", "metric_type": "total_value",
                      "breakdown": cut, "timeframe": "this_month"}
            value = _attempt(f"{audience} {cut}", lambda: _results(get(f"{user}/insights", token, params)["data"][0]), error_type)
            if value is not None:
                audiences.setdefault(audience, {})[cut] = value
    return audiences


def read_days(user: str, token: str, get, error_type) -> dict[str, dict[str, str]]:
    """Abonnés gagnés et portée par jour. La date est celle que donne l'API : le pic suit bien le jour de publication."""
    days: dict[str, dict[str, str]] = {}
    for metric, column in (("follower_count", "abonnes_gagnes"), ("reach", "portee")):
        params = {**_period(), "metric": metric}
        values = _attempt(metric, lambda: get(f"{user}/insights", token, params)["data"][0]["values"], error_type)
        for item in values or []:
            days.setdefault(item["end_time"][:10], {})[column] = str(item["value"])
    return days


def _known_days(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with path.open(encoding="utf-8", newline="") as handle:
        return {row["jour"] for row in csv.DictReader(handle)}


def _follows_of_day(user: str, token: str, start: int, get, error_type) -> dict[str, str] | None:
    """Une fenêtre d'un jour : leur somme retombe sur le total 30 jours (vérifié le 9 novembre 2026)."""
    params = {"period": "day", "since": str(start), "until": str(start + SECONDS_PER_DAY),
              "metric": "follows_and_unfollows", "metric_type": "total_value", "breakdown": "follow_type"}
    values = _attempt("arrivées et départs", lambda: _results(get(f"{user}/insights", token, params)["data"][0]), error_type)
    if values is None:
        return None
    return {"gagnes": str(values.get("FOLLOWER", 0)), "partis": str(values.get("NON_FOLLOWER", 0))}


def read_follow_days(user: str, token: str, get, error_type, known: set[str]) -> dict[str, dict[str, str]]:
    """Jours complets absents du fichier, plus les derniers jours que Meta peut encore corriger."""
    midnight = int(time.time()) // SECONDS_PER_DAY * SECONDS_PER_DAY
    found: dict[str, dict[str, str]] = {}
    for age in range(1, PERIOD_DAYS + 2):
        start = midnight - age * SECONDS_PER_DAY
        day = datetime.fromtimestamp(start, timezone.utc).date().isoformat()
        if day in known and age > FOLLOWS_REFRESH_DAYS:
            continue
        row = _follows_of_day(user, token, start, get, error_type)
        if row:
            found[day] = row
    return found


def _title(caption: object) -> str:
    return " ".join(str(caption or "").split())[:TITLE_LENGTH]


def read_posts(user: str, token: str, get, error_type) -> list[dict]:
    """Photos et carrousels : leurs statistiques donnent aussi abonnés gagnés et visites du profil, pas celles des Reels."""
    posts: list[dict] = []
    params = {"fields": "id,media_product_type,media_type,timestamp,permalink,caption", "limit": str(PAGE_SIZE)}
    while True:
        page = get(f"{user}/media", token, params)
        for item in page.get("data", []):
            if item.get("media_product_type") == "FEED":
                post = {"publie_le": item["timestamp"][:10], "lien": item["permalink"], "titre": _title(item.get("caption")),
                        "type": item.get("media_type", "")}
                for metric in POST_METRICS:
                    query = {"metric": metric}
                    value = _attempt(f"post {metric}", lambda: get(f"{item['id']}/insights", token, query)["data"][0]["values"][0]["value"], error_type)
                    if value is not None:
                        post[metric] = value
                posts.append(post)
        after = page.get("paging", {}).get("cursors", {}).get("after")
        if not after or "next" not in page.get("paging", {}):
            return posts
        params = {**params, "after": after}


def merge_csv(path: Path, columns: list[str], key: str, rows: dict[str, dict[str, str]]) -> None:
    """Ajoute ou met à jour les lignes par clé, sans perdre les jours que l'API ne donne plus."""
    merged: dict[str, dict[str, str]] = {}
    if path.exists():
        with path.open(encoding="utf-8", newline="") as handle:
            merged = {row[key]: row for row in csv.DictReader(handle)}
    for value, row in rows.items():
        merged.setdefault(value, {key: value}).update(row)
    write_atomic(path, lambda handle: _write_rows(handle, columns, [merged[value] for value in sorted(merged)]))


def _write_rows(handle, columns: list[str], rows: list[dict[str, str]]) -> None:
    writer = csv.DictWriter(handle, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)


def write_atomic(path: Path, write) -> None:
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        write(handle)
    temporary.replace(path)


def append_rows(path: Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    """Ajoute des relevés à l'historique. Une colonne nouvelle reste vide sur les anciennes lignes : inconnu, pas zéro."""
    if path.exists():
        with path.open(encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            old_rows = list(reader)
            current = reader.fieldnames
        if current != columns:
            write_atomic(path, lambda handle: _write_rows(handle, columns, old_rows))
    is_new = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)


def collect(user: str, token: str, profile: dict, moment: str, get, error_type) -> None:
    """Écrit les trois fichiers. L'appelant décide quoi faire si tout échoue."""
    account = {
        "releve": moment,
        "profil": {"username": profile.get("username"), "abonnes": profile.get("followers_count"),
                   "abonnements": profile.get("follows_count"), "publications": profile.get("media_count")},
        "periode_jours": PERIOD_DAYS + 1,
        "totaux": read_totals(user, token, get, error_type),
        **read_breakdowns(user, token, get, error_type),
        "public": read_audiences(user, token, get, error_type),
        "publications_fil": read_posts(user, token, get, error_type),
    }
    write_atomic(ACCOUNT_PATH, lambda handle: json.dump(account, handle, ensure_ascii=False, indent=1))
    merge_csv(DAYS_PATH, ["jour", "abonnes_gagnes", "portee"], "jour", read_days(user, token, get, error_type))
    merge_csv(FOLLOWS_PATH, FOLLOWS_COLUMNS, "jour", read_follow_days(user, token, get, error_type, _known_days(FOLLOWS_PATH)))
    if isinstance(profile.get("followers_count"), int):
        merge_csv(FOLLOWERS_PATH, ["jour", "abonnes"], "jour",
                  {date.today().isoformat(): {"abonnes": str(profile["followers_count"])}})
