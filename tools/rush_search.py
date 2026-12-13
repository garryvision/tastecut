#!/usr/bin/env python3
"""Search a filming day in words, on its light proxies, with a local index (SentrySearch, MLX, nothing leaves the Mac).

Research of 12 December 2026 (vault « Dépôts GitHub pour le système de montage », improvement 3): the transcript sees
what is said, not a silent gesture. This index embeds 8 s windows of the proxies of rush_proxy.py (360p, 2 i/s, already
Rec.709) and answers a sentence such as « mains qui retirent le scotch » with moments on the rush timeline.
It proposes where to look; the shots are still watched in motion and chosen by the editing discussion.

Install (12 December 2026, with the creator's agreement): `brew install uv`, then
`uv tool install --python 3.12 --with "mlx-vlm==0.7.3" "sentrysearch[mlx] @ git+https://github.com/ssrajadh/sentrysearch@526c9d0"`
(mlx-vlm 0.7.3: later versions break its MLX loader). Model ~1.8 GB in ~/.cache/huggingface, index in ~/.sentrysearch/.

    python3 -I tools/rush_search.py index 2026-04-27                        # heavy: waits for tools/heavy.py
    python3 -I tools/rush_search.py cherche "mains qui retirent le scotch" --jour 2026-04-27
    python3 -I tools/rush_search.py insolites --jour 2026-04-27             # most unusual windows of the day
    python3 -I tools/rush_search.py eval 2026-04-27                         # does it find the shots of validated edits?
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from registre import front_matter

ROOT = Path(__file__).resolve().parent.parent
DERUSH = ROOT / "derush"
CHUNK_S, OVERLAP_S = 8, 2
RESULT = re.compile(r"#(\d+)\s+\[([\d.]+)\]\s+(.+?)\s+@\s+(\d+):(\d+)(?::(\d+))?-(\d+):(\d+)(?::(\d+))?")
SELECT = re.compile(r"^(\d{4})-([\d.]+)-([\d.]+)")
FETCH_FACTOR = 4          # the index holds every day: fetch more, keep the asked day
HIT_TOLERANCE_S = 2.0     # a found window this close to the true shot counts as found
NOTE_CHARS = 160          # a shot note is cut to this length to make a query
ENV = {**os.environ, "ANONYMIZED_TELEMETRY": "False"}
LINKS = "recherche"       # derush/<day>/recherche/<day>__<chunk>: sentrysearch prints bare file names, so they carry the day
DAY_PREFIX = re.compile(r"^(\d{4}-\d{2}-\d{2})__(.+)$")

logger = logging.getLogger("rush_search")


def chunk_map() -> dict[str, list[dict]]:
    """Proxy chunk file name → its entries (day, rush, offset in the rush) across every day."""
    found: dict[str, list[dict]] = {}
    for manifest in sorted(DERUSH.glob("*/proxies.json")):
        for entry in json.loads(manifest.read_text(encoding="utf-8")):
            found.setdefault(entry["chunk"], []).append({**entry, "jour": manifest.parent.name})
    return found


def seconds(groups: tuple) -> float:
    """mm:ss or hh:mm:ss as printed by sentrysearch."""
    parts = [int(g) for g in groups if g is not None]
    total = 0
    for part in parts:
        total = total * 60 + part
    return float(total)


def plain_days() -> set[str]:
    """Days indexed under bare chunk names (before the links of LINKS): a bare name can only come from them."""
    stats = json.loads(sentrysearch("stats", "--json") or "[]")
    files = [f for index in stats for f in index.get("source_files", [])]
    return {m.group(1) for f in files if (m := re.search(r"derush/(\d{4}-\d{2}-\d{2})/proxies/", f))}


def parse(output: str, chunks: dict[str, list[dict]], day: str | None) -> list[dict]:
    """Results on the rush timeline: a <day>__ name settles its day; a bare name is matched to the plainly indexed days."""
    moments = []
    plain = None
    for m in RESULT.finditer(output):
        name, start, end = Path(m.group(3)).name, seconds(m.group(4, 5, 6)), seconds(m.group(7, 8, 9))
        prefixed = DAY_PREFIX.match(name)
        if prefixed:
            days, name = {prefixed.group(1)}, prefixed.group(2)
        else:
            plain = plain_days() if plain is None else plain
            days = plain
        entries = [e for e in chunks.get(name, []) if e["jour"] in days and (day is None or e["jour"] == day)]
        for entry in entries:
            moments.append({"rang": int(m.group(1)), "score": float(m.group(2)), "jour": entry["jour"], "rush": entry["rush"],
                            "debut": round(entry["offset"] + start, 1), "fin": round(entry["offset"] + end, 1)})
    return moments


def sentrysearch(*args: str) -> str:
    done = subprocess.run(["sentrysearch", *args], capture_output=True, text=True, env=ENV, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"sentrysearch {args[0]} : {done.stderr.strip()[-400:]}")
    return done.stdout


def search(query: str, day: str | None, count: int) -> list[dict]:
    out = sentrysearch("search", query, "--backend", "mlx", "--results", str(count * FETCH_FACTOR), "--no-trim", "--threshold", "0")
    return parse(out, chunk_map(), day)[:count]


def unusual(day: str | None, count: int) -> list[dict]:
    out = sentrysearch("highlights", "-n", str(count * FETCH_FACTOR), "--no-trim", "--exclude-baseline")
    return parse(out, chunk_map(), day)[:count]


def stamp(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


def show(moments: list[dict]) -> None:
    if not moments:
        logger.info("aucun moment trouvé (journée indexée ? `index <jour>`)")
    for m in moments:
        logger.info(f"{m['score']:.3f}  {m['jour']}  rush {m['rush']}  {stamp(m['debut'])} → {stamp(m['fin'])}")


def index(day: str) -> None:
    proxies = DERUSH / day / "proxies"
    if not proxies.is_dir():
        raise FileNotFoundError(f"pas de proxys pour {day} : lancer d'abord tools/rush_proxy.py")
    links = DERUSH / day / LINKS
    links.mkdir(exist_ok=True)
    for chunk in sorted(proxies.glob("*.mp4")):
        link = links / f"{day}__{chunk.name}"
        if not link.exists():
            link.symlink_to(Path("..") / "proxies" / chunk.name)
    subprocess.run([sys.executable, "-I", str(ROOT / "tools/heavy.py"), "--voie", "ia", "--label", f"index rushs {day}", "--", "sentrysearch", "index",
                    str(links), "--backend", "mlx", "--chunk-duration", str(CHUNK_S), "--overlap", str(OVERLAP_S), "--no-skip-still",
                    "--target-resolution", "360", "--target-fps", "2", "--retry-failed"], env=ENV, check=True)


def validated_shots(day: str) -> list[dict]:
    """Shots of the validated edits of a day, with their note as the query and their place in the rush."""
    shots = []
    for plan_path in sorted((ROOT / "edits").glob(f"{day}-*/plan.json")):
        review = plan_path.parent / "REVIEW.md"
        meta = front_matter(review) if review.exists() else None
        if not meta or meta.get("statut") != "validé" or plan_path.parent.name.endswith("-vertical"):
            continue
        for shot in json.loads(plan_path.read_text(encoding="utf-8"))["shots"]:
            m = SELECT.match(Path(shot["src"]).name)
            if m and shot.get("note"):
                start = float(m.group(2)) + shot["in"]
                shots.append({"montage": plan_path.parent.name, "id": shot["id"], "rush": m.group(1), "debut": start,
                              "fin": start + shot["dur"] * shot.get("rate", 1), "requete": shot["note"][:NOTE_CHARS]})
    return shots


def evaluate(day: str, depth: int) -> None:
    """Recall: share of validated shots found in the first 1, 5 and `depth` results of a query made of their note."""
    shots = validated_shots(day)
    ranks = []
    for shot in shots:
        found = search(shot["requete"], day, depth)
        hit = next((i + 1 for i, m in enumerate(found) if m["rush"] == shot["rush"] and m["debut"] - HIT_TOLERANCE_S <= shot["fin"]
                    and m["fin"] + HIT_TOLERANCE_S >= shot["debut"]), None)
        ranks.append(hit)
        logger.info(f"{shot['montage'][11:]:26} {shot['id']:22} {'rang ' + str(hit) if hit else 'absent'}")
    for k in (1, 5, depth):
        share = sum(1 for r in ranks if r and r <= k) / len(ranks) if ranks else 0
        logger.info(f"trouvé dans les {k} premiers : {share:.0%} ({len(ranks)} plans de montages validés)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("index").add_argument("jour")
    find = commands.add_parser("cherche")
    find.add_argument("texte")
    odd = commands.add_parser("insolites")
    for sub in (find, odd):
        sub.add_argument("--jour")
        sub.add_argument("-n", type=int, default=10)
    ev = commands.add_parser("eval")
    ev.add_argument("jour")
    ev.add_argument("-n", type=int, default=10)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        if args.command == "index":
            index(args.jour)
        elif args.command == "cherche":
            show(search(args.texte, args.jour, args.n))
        elif args.command == "insolites":
            show(unusual(args.jour, args.n))
        else:
            evaluate(args.jour, args.n)
    except (FileNotFoundError, RuntimeError, subprocess.CalledProcessError) as e:
        logger.error(str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
