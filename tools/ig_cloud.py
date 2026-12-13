#!/usr/bin/env python3
"""Importe dans l'historique les relevés faits par le Worker Cloudflare quand le Mac était éteint.

Appelé par tools/ig_stats.py. Seule la clé de lecture du Worker est lue dans le trousseau, jamais affichée.
Un échec ici n'empêche pas le relevé local.
"""
from __future__ import annotations

import csv
import json
import logging
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import ig_account

WORKER_URL = __import__("os").environ.get("TASTECUT_STATS_WORKER_URL", "")
ACCOUNT = __import__("os").environ.get("TASTECUT_KEYCHAIN_ACCOUNT", "tastecut")
KEY_SERVICE = "instagram-stats-worker-key"
KPIS_PATH = ig_account.ROOT / "review" / "ig-account-kpis.csv"
KPI_COLUMNS = ["jour", "abonnes", "abonnements", "publications", *ig_account.TOTALS]
TIMEOUT_SECONDS = 30

logger = logging.getLogger("ig_cloud")


def read_key() -> str | None:
    """Clé de lecture du Worker, ou None si le Worker n'est pas configuré."""
    done = subprocess.run(["security", "find-generic-password", "-a", ACCOUNT, "-s", KEY_SERVICE, "-w"],
                          capture_output=True, text=True, check=False)
    return done.stdout.strip() or None


def fetch_snapshots(key: str) -> list[dict]:
    request = urllib.request.Request(WORKER_URL, headers={"Authorization": f"Bearer {key}", "User-Agent": "atelier-ig-stats"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)


def known_rows(path: Path) -> set[tuple[str, str]]:
    if not path.exists():
        return set()
    with path.open(encoding="utf-8", newline="") as handle:
        return {(r["releve"], r["media_id"]) for r in csv.DictReader(handle)}


def import_account(snapshots: list[dict]) -> None:
    """Abonnés, totaux sur 30 jours et courbes par jour. Une valeur absente reste vide, jamais à zéro."""
    followers: dict[str, dict[str, str]] = {}
    kpis: dict[str, dict[str, str]] = {}
    days: dict[str, dict[str, str]] = {}
    for snapshot in snapshots:
        compte = snapshot.get("compte")
        if not compte:
            continue
        day = snapshot["moment"][:10]
        if compte.get("abonnes") is not None:
            followers[day] = {"abonnes": str(compte["abonnes"])}
        values = {"abonnes": compte.get("abonnes"), "abonnements": compte.get("abonnements"), "publications": compte.get("publications"), **compte.get("totaux", {})}
        kpis[day] = {c: str(values[c]) for c in KPI_COLUMNS[1:] if values.get(c) is not None}
        days.update(compte.get("jours", {}))
    if followers:
        ig_account.merge_csv(ig_account.FOLLOWERS_PATH, ["jour", "abonnes"], "jour", followers)
    if kpis:
        ig_account.merge_csv(KPIS_PATH, KPI_COLUMNS, "jour", kpis)
    if days:
        ig_account.merge_csv(ig_account.DAYS_PATH, ["jour", "abonnes_gagnes", "portee"], "jour", days)


def import_snapshots(path: Path, columns: list[str]) -> int:
    """Ajoute à l'historique les lignes du Worker absentes ; retourne leur nombre."""
    key = read_key()
    if key is None:
        logger.info("Worker non configuré : import ignoré.")
        return 0
    try:
        snapshots = fetch_snapshots(key)
    except (urllib.error.URLError, OSError, ValueError) as error:
        logger.warning("Relevés du Worker illisibles : %s", error)
        return 0
    import_account(snapshots)
    known = known_rows(path)
    rows = []
    for snapshot in snapshots:
        if snapshot.get("erreur"):
            logger.warning("Relevé du Worker du %s en échec : %s", snapshot.get("moment"), snapshot["erreur"])
        rows += [{c: r.get(c, "") for c in columns} for r in snapshot.get("rows", [])
                 if not r.get("erreur") and (r["releve"], r["media_id"]) not in known]
    if rows:
        ig_account.append_rows(path, columns, rows)
    logger.info("Worker : %d ligne(s) importée(s).", len(rows))
    return len(rows)
