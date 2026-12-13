"""Chiffres d'une semaine Instagram, calculés sur les relevés déjà présents dans review/.

Lecture seule : aucun appel à Instagram. Une semaine va du dimanche au samedi ; elle est bornée par le
dernière valeur connue de chaque Reel au plus tard le dimanche de début, puis le dimanche suivant (jour du bilan).
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REVIEW = ROOT / "review"
SNAPSHOTS_PATH = REVIEW / "reels-api-stats.csv"
DAYS_PATH = REVIEW / "ig-account-days.csv"
FOLLOWERS_PATH = REVIEW / "ig-followers.csv"
FOLLOWS_PATH = REVIEW / "ig-follows-days.csv"
PUBLICATIONS_PATH = REVIEW / "reels-publications.csv"
WEEK_DAYS = 7
HISTORY_WEEKS = 4
TOLERANCE_DAYS = 1  # écart admis entre une borne de la semaine et la date du relevé utilisé


@dataclass
class Sources:
    snapshots: list[dict[str, str]]
    days: list[dict[str, str]]
    followers: list[dict[str, str]]
    follows: list[dict[str, str]]
    publications: list[dict[str, str]]


@dataclass
class Week:
    start: date
    end: date
    views_gained: int | None = None
    reels: list[dict] = field(default_factory=list)
    unmeasured: int = 0
    followers_start: int | None = None
    followers_end: int | None = None
    gained: int | None = None
    lost: int | None = None
    reach: int | None = None
    missing_days: list[date] = field(default_factory=list)


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_sources() -> Sources:
    return Sources(read_rows(SNAPSHOTS_PATH), read_rows(DAYS_PATH), read_rows(FOLLOWERS_PATH),
                   read_rows(FOLLOWS_PATH), read_rows(PUBLICATIONS_PATH))


def as_int(value: str | None) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def views_on_or_before(snapshots: list[dict[str, str]], day: date) -> dict[str, tuple[str, int]]:
    """Dernière valeur de vues connue de chaque Reel au plus tard ce jour-là, avec la date du relevé.

    Les relevés du Worker ne couvrent que les Reels récents : chaque Reel a donc sa propre date de valeur.
    """
    limit = day.isoformat()
    values: dict[str, tuple[str, int]] = {}
    for row in sorted(snapshots, key=lambda item: item["releve"]):
        views = as_int(row["vues"])
        if row["releve"][:10] <= limit and views is not None:
            values[row["media_id"]] = (row["releve"][:10], views)
    return values


def close_enough(value: tuple[str, int] | None, day: date) -> bool:
    return value is not None and value[0] >= (day - timedelta(days=TOLERANCE_DAYS)).isoformat()


def latest_titles(snapshots: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    """Dernier titre, lien et date de publication connus de chaque Reel."""
    info: dict[str, dict[str, str]] = {}
    for row in sorted(snapshots, key=lambda item: item["releve"]):
        known = info.setdefault(row["media_id"], {"titre": ""})
        known.update(lien=row["lien"], publie_le=row["publie_le"])
        if row.get("titre"):
            known["titre"] = row["titre"]
    return info


def reel_gains(week: Week, sources: Sources, bilan_day: date) -> None:
    before = views_on_or_before(sources.snapshots, week.start)
    after = views_on_or_before(sources.snapshots, bilan_day)
    info = latest_titles(sources.snapshots)
    states = {row["lien"]: row["etat"] for row in sources.publications if row.get("lien")}
    for media_id, reel in info.items():
        is_new = week.start.isoformat() <= reel["publie_le"] < bilan_day.isoformat()
        if reel["publie_le"] >= bilan_day.isoformat():
            continue
        start = (week.start.isoformat(), 0) if is_new else before.get(media_id)
        if not (close_enough(after.get(media_id), bilan_day) and close_enough(start, week.start)):
            week.unmeasured += 1
            continue
        views = after[media_id][1]
        week.reels.append({**reel, "vues": views, "gagnees": views - start[1], "nouveau": is_new,
                           "etat": states.get(reel["lien"], "")})
    week.reels.sort(key=lambda item: item["gagnees"], reverse=True)
    week.views_gained = sum(item["gagnees"] for item in week.reels) if week.reels else None


def value_on_or_before(rows: list[dict[str, str]], key: str, day: date) -> int | None:
    known = [row for row in rows if row["jour"] <= day.isoformat() and as_int(row[key]) is not None]
    return as_int(max(known, key=lambda row: row["jour"])[key]) if known else None


def sum_over(rows: list[dict[str, str]], key: str, days: set[str]) -> int | None:
    values = [as_int(row[key]) for row in rows if row["jour"] in days]
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def account_figures(week: Week, sources: Sources) -> None:
    days = {(week.start + timedelta(days=offset)).isoformat() for offset in range(WEEK_DAYS)}
    week.followers_start = value_on_or_before(sources.followers, "abonnes", week.start)
    week.followers_end = value_on_or_before(sources.followers, "abonnes", week.end + timedelta(days=1))
    week.gained = sum_over(sources.follows, "gagnes", days)
    week.lost = sum_over(sources.follows, "partis", days)
    week.reach = sum_over(sources.days, "portee", days)
    seen = {row["releve"][:10] for row in sources.snapshots}
    week.missing_days = sorted(date.fromisoformat(day) for day in days - seen)


def compute_week(sources: Sources, bilan_day: date) -> Week:
    """Semaine des 7 jours qui précèdent le jour du bilan."""
    week = Week(start=bilan_day - timedelta(days=WEEK_DAYS), end=bilan_day - timedelta(days=1))
    if any(row["releve"][:10] <= week.start.isoformat() for row in sources.snapshots):
        reel_gains(week, sources, bilan_day)
    account_figures(week, sources)
    return week


def history(sources: Sources, bilan_day: date) -> list[Week]:
    """Jusqu'à quatre semaines précédentes, la plus récente d'abord, si les relevés les couvrent."""
    weeks = [compute_week(sources, bilan_day - timedelta(days=WEEK_DAYS * rank))
             for rank in range(1, HISTORY_WEEKS + 1)]
    return [week for week in weeks if week.views_gained is not None]
