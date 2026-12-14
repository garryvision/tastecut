#!/usr/bin/env python3
"""Settings shared by the publishing tools: the time zone of dates and the Instagram account worked on.

Both are read from the environment at each call, so one shell can switch account or zone without restarting anything.

    TASTECUT_TZ       IANA time zone of every date typed or shown (default Europe/Paris), e.g. Asia/Ho_Chi_Minh
    TASTECUT_COMPTE   short name of the account when there are several (default: none, one account)
                      it names the scheduling bucket (reels-planifies-<compte>), its records
                      (review/ig-planif/<compte>/), the Workers (ig-planif-<compte>, ig-stats-releve-<compte>)
                      and the daily job (com.tastecut.instagram-stats.<compte>)

    python3 -I tools/ig_reglages.py      # prints the settings in force
"""
from __future__ import annotations

import logging
import os
import re
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_ZONE = "Europe/Paris"
PLANIF_BUCKET = "reels-planifies"
ACCOUNT_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")

logger = logging.getLogger("ig_reglages")


class SettingsError(ValueError):
    """A setting of the environment that cannot be used."""


def time_zone() -> ZoneInfo:
    """Zone of TASTECUT_TZ, Europe/Paris without it."""
    name = os.environ.get("TASTECUT_TZ", "").strip() or DEFAULT_ZONE
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise SettingsError(f"TASTECUT_TZ inconnu : « {name} » (nom IANA attendu, par exemple Asia/Ho_Chi_Minh)") from None


def slug(handle: str) -> str:
    """Instagram handle → name usable for a bucket or a Worker: lower case, dots and underscores as hyphens."""
    name = re.sub(r"[._]+", "-", handle.strip().lstrip("@").lower()).strip("-")
    if not ACCOUNT_PATTERN.fullmatch(name):
        raise SettingsError(f"TASTECUT_COMPTE invalide : « {handle} » (lettres, chiffres, points, tirets)")
    return name


def compte() -> str | None:
    """Account of TASTECUT_COMPTE, or None for the single account of a creator."""
    handle = os.environ.get("TASTECUT_COMPTE", "").strip()
    return slug(handle) if handle else None


def planif_bucket() -> str:
    """R2 bucket of the scheduling Worker of the current account."""
    name = compte()
    return f"{PLANIF_BUCKET}-{name}" if name else PLANIF_BUCKET


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        logger.info(f"fuseau : {time_zone().key}")
        logger.info(f"compte : {compte() or '(un seul compte)'}")
        logger.info(f"dépôt de planification : {planif_bucket()}")
    except SettingsError as error:
        logger.error(f"Échec : {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
