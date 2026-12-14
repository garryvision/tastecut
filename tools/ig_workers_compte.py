#!/usr/bin/env python3
"""Writes the Wrangler configuration of both Workers for one more Instagram account: one Worker of each per account.

From tools/ig_planif_worker/wrangler.toml and tools/ig_stats_worker/wrangler.toml, writes wrangler.<compte>.toml next to
each (ignored by Git): Workers ig-planif-<compte> and ig-stats-releve-<compte>, buckets reels-planifies-<compte> and
ig-stats-releves-<compte>, and the time zone of TASTECUT_TZ (Europe/Paris without it). The account id is not written:
it is a secret of each Worker (`npx wrangler secret put IG_USER_ID -c wrangler.<compte>.toml`).

    python3 -I tools/ig_workers_compte.py mybrand
    cd tools/ig_planif_worker && npx wrangler deploy -c wrangler.mybrand.toml
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I retire le dossier du script du chemin d'import

from ig_reglages import SettingsError, slug, time_zone  # noqa: E402

TOOLS = Path(__file__).resolve().parent
WORKERS = {"ig_planif_worker": ("ig-planif", "reels-planifies"), "ig_stats_worker": ("ig-stats-releve", "ig-stats-releves")}

logger = logging.getLogger("ig_workers_compte")


def account_config(base: str, worker: str, bucket: str, name: str, zone: str) -> str:
    """The base configuration with the names of one account and its time zone."""
    text = re.sub(r'^name = ".*"$', f'name = "{worker}-{name}"', base, count=1, flags=re.M)
    text = text.replace(f'"{bucket}"', f'"{bucket}-{name}"')
    if "[vars]" not in text:
        text += "\n[vars]\n"
    return re.sub(r"^\[vars\]\n", f'[vars]\nTASTECUT_TZ = "{zone}"\n', text, count=1, flags=re.M)


def write_configs(handle: str, zone: str, tools: Path = TOOLS) -> list[Path]:
    """Writes wrangler.<compte>.toml in both Worker folders and returns their paths."""
    name = slug(handle)
    written = []
    for folder, (worker, bucket) in WORKERS.items():
        base = (tools / folder / "wrangler.toml").read_text(encoding="utf-8")
        path = tools / folder / f"wrangler.{name}.toml"
        path.write_text(account_config(base, worker, bucket, name, zone), encoding="utf-8")
        written.append(path)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("compte", help="nom court du compte (lettres, chiffres, points, tirets)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        for path in write_configs(args.compte, time_zone().key):
            logger.info(f"écrit : {path.relative_to(TOOLS.parent)}")
    except (SettingsError, OSError) as error:
        logger.error(f"Échec : {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
