#!/usr/bin/env python3
"""Registry of the Reels tests and verdict per variable (protocol of the research « Tests A-B avec peu de vues »,
vault, 31 October 2026; hypothesis to try during the volume phase).

One row per publication in review/registre-tests.csv. A Reel is one observation: views are compared to the
median of the 10 previous trial Reels, in log; action rates are smoothed per 1 000 views. A test counts when its
gap passes the noise band (×1.5 for views, ±20 % for rates); a variable becomes a lead at 3 of 3, a rule at 5 of 5 or 7 of 8 with p < 0.05
(sign test), and is dropped after 8 tests without a verdict. Only the 7-day reading enters the verdict.

    python3 -I tools/ab_registry.py init
    python3 -I tools/ab_registry.py verdict [<variable>] [--metric vues|relation|saut]
"""

from __future__ import annotations

import argparse
import csv
import logging
import math
from pathlib import Path
from statistics import mean, median, stdev

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "review" / "registre-tests.csv"
COLUMNS = ["id_test", "variable", "variante", "plan", "date", "heure", "reel", "etage", "duree_s", "format", "essai",
           "vues_24h", "vues_72h", "vues_7j", "saut_3s_pct", "duree_moy_s", "partages_7j", "enregistrements_7j",
           "commentaires_7j", "abonnes_7j", "visites_profil_7j", "messages_7j", "exclu", "note", "lien"]
NOISE_BAND = {"vues": math.log(1.5), "relation": math.log(1.2), "saut": math.log(1.2)}  # views ×1.5, rates ±20 %
BASELINE_WINDOW = 10         # previous trial Reels for the median
BASELINE_MIN = 3
LEAD_MIN = 3
RULE_MIN = 5
DROP_AFTER = 8
P_RULE = 0.05
SMOOTHING = 0.5              # added to action counts so a zero stays usable in log

logger = logging.getLogger("ab_registry")


def number(value: str) -> float | None:
    try:
        return float(value.replace(",", "."))
    except (AttributeError, ValueError):
        return None


def load(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f"registre absent : {path} (lancer init)")
    with path.open(newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("exclu", "").strip().lower() != "oui"]
    return sorted(rows, key=lambda r: (r["date"], r["heure"]))


def add_scores(rows: list[dict]) -> None:
    """vues: log of 7-day views over the running median; relation: log of (shares + saves) per 1 000 views;
    saut: log of the share of viewers who stay past 3 s (higher is better)."""
    history: list[float] = []
    for r in rows:
        views = number(r["vues_7j"])
        if not views:
            r["vues"] = r["relation"] = r["saut"] = None
            continue
        base = median(history[-BASELINE_WINDOW:]) if len(history) >= BASELINE_MIN else None
        r["vues"] = math.log(views / base) if base else None
        if r.get("essai", "").strip().lower() == "oui":
            history.append(views)
        actions = (number(r["partages_7j"]) or 0) + (number(r["enregistrements_7j"]) or 0)
        r["relation"] = math.log((actions + SMOOTHING) / (views + 1) * 1000)
        skip = number(r["saut_3s_pct"])
        r["saut"] = math.log(max(100 - skip, 1) / 100) if skip is not None else None


def gaps(rows: list[dict], variable: str, metric: str) -> list[float]:
    out = []
    for test in sorted({r["id_test"] for r in rows if r["variable"] == variable}):
        group = [r for r in rows if r["id_test"] == test and r[metric] is not None]
        a = [r[metric] for r in group if r["variante"].strip().upper() == "A"]
        b = [r[metric] for r in group if r["variante"].strip().upper() == "B"]
        if a and b:
            out.append(mean(b) - mean(a))
    return out


def verdict(rows: list[dict], variable: str, metric: str) -> dict:
    e = gaps(rows, variable, metric)
    n = len(e)
    band = NOISE_BAND[metric]
    k = max(sum(g > band for g in e), sum(g < -band for g in e)) if n else 0
    p = sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n if n else 1.0
    if n >= RULE_MIN and k >= max(RULE_MIN, n - 1) and p < P_RULE:
        status = "règle (à confirmer par le créateur)"
    elif n >= LEAD_MIN and k == n:
        status = "piste"
    elif n >= DROP_AFTER:
        status = "abandon : effet trop faible à notre échelle"
    else:
        status = "en cours"
    side = "B mieux" if e and mean(e) > 0 else "A mieux"
    return {"variable": variable, "metric": metric, "tests": n, "concordants": k, "p_hasard": round(p, 3),
            "ecart_moyen_x": round(math.exp(mean(e)), 2) if e else None, "sens": side if e else None,
            "bruit": round(stdev(e), 2) if n > 1 else None, "statut": status}


def init(path: Path) -> None:
    if path.exists():
        raise SystemExit(f"registre déjà présent : {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(COLUMNS)
    logger.info(f"registre créé : {path}")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--registry", type=Path, default=REGISTRY)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    p = sub.add_parser("verdict")
    p.add_argument("variable", nargs="?")
    p.add_argument("--metric", choices=["vues", "relation", "saut"], default="vues")
    a = ap.parse_args()
    if a.cmd == "init":
        init(a.registry)
        return
    rows = load(a.registry)
    add_scores(rows)
    for variable in [a.variable] if a.variable else sorted({r["variable"] for r in rows if r["variable"]}):
        v = verdict(rows, variable, a.metric)
        logger.info(f"{v['variable']} ({v['metric']}) : {v['statut']} ; {v['concordants']} concordant(s) sur "
                    f"{v['tests']}, écart moyen ×{v['ecart_moyen_x']} ({v['sens']}), hasard p = {v['p_hasard']}, "
                    f"bruit {v['bruit']}")


if __name__ == "__main__":
    main()
