"""The creator's Instagram collection « Inspiration vidéo » as references for the fiches (chantier F, 14 December 2026).

Their own selection of reference videos (121 posts on 13 December) was not read by the viral chain. Three steps:
  - extraire: reads, from an Instagram export zip, ONLY your_instagram_activity/saved/saved_collections.json (the
    collection) and saved_posts.json (the save dates, joined by link); nothing else of the export is read or copied.
    Text is repaired (the export writes UTF-8 decoded as Latin-1). Each post gets the matching clip of the HyperFrames
    app's library (~/Library/Application Support/HyperFrames/inspirations/, downloaded on 9 November) when there is
    one, so fiche_reference.py does not download it again. Writes review/inspiration-video.json.
  - scores: for each owner, the official Business Discovery API (as veille_reels.py, token from the Keychain) pages
    back through the account until the saved Reel is found (MAX_PAGES at most), then score = its views ÷ the median
    of the NEIGHBOURS Reels published around it (an account grows: comparing an old Reel with today's median would
    be unfair). A personal account, a Reel too old or views hidden are written as such (`lecture`), never guessed.
    Stops before USAGE_STOP_PCT of the app's hourly quota; a second run goes on where it stopped.
  - json / top: read-only views (a dashboard reads `json`); `top` prints the best scores for the next fiches.

    python3 -I tools/collection_inspiration.py extraire [--zip ~/Downloads/instagram-….zip]
    python3 -I tools/collection_inspiration.py scores
    python3 -I tools/collection_inspiration.py top [--nombre 5]
    python3 -I tools/collection_inspiration.py json
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import statistics
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
import ig_stats
import veille_reels

logger = logging.getLogger("collection_inspiration")

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "review" / "inspiration-video.json"
COLLECTION = "Inspiration vidéo"
SOURCE = "collection Inspiration vidéo"  # the `source:` of the fiches, read by a dashboard filter
COLLECTIONS_FILE = "your_instagram_activity/saved/saved_collections.json"
SAVED_FILE = "your_instagram_activity/saved/saved_posts.json"
HYPERFRAMES = Path.home() / "Library" / "Application Support" / "HyperFrames" / "inspirations"
CAPTION_CHARS = 500
MAX_PAGES = 8          # 50 posts a page: a Reel older than the account's last 400 posts stays unscored
NEIGHBOURS = 15        # Reels before and after the saved one for the median
MIN_REELS = 8
JSON_VERSION = 1


def repair(text: str) -> str:
    """The export's UTF-8 read as Latin-1 (« vidÃ©o »), back to UTF-8; untouched when it was not."""
    try:
        return text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def shortcode(url: str) -> str:
    found = re.search(r"/(?:reel|reels|p|tv)/([\w-]+)", url)
    return found.group(1) if found else ""


def fields_of(entries: list[dict]) -> dict:
    """URL, Caption and Owner of one saved post (the export's label / dict lists)."""
    out = {}
    for e in entries:
        if e.get("label") in ("URL", "Caption"):
            out[e["label"]] = repair(e.get("value") or "")
        elif e.get("title") == "Owner" and e.get("dict"):
            owner = {x.get("label"): repair(x.get("value") or "") for x in e["dict"][0].get("dict", [])}
            out["Username"], out["Name"] = owner.get("Username", ""), owner.get("Name", "")
    return out


def read_collection(archive: zipfile.ZipFile) -> list[dict]:
    collections = json.loads(archive.read(COLLECTIONS_FILE))
    for c in collections:
        labels = c.get("label_values", [])
        name = repair(next((x.get("value", "") for x in labels if x.get("label") == "Name"), "")).strip()
        if name == COLLECTION:
            return [fields_of(post["dict"]) for block in labels if "dict" in block for post in block["dict"]]
    raise SystemExit(f"collection « {COLLECTION} » absente de l'export")


def save_dates(archive: zipfile.ZipFile) -> dict[str, str]:
    dates = {}
    for post in json.loads(archive.read(SAVED_FILE)):
        url = next((x.get("value", "") for x in post.get("label_values", []) if x.get("label") == "URL"), "")
        if url and post.get("timestamp"):
            dates[shortcode(url)] = datetime.fromtimestamp(post["timestamp"], timezone.utc).date().isoformat()
    return dates


def local_clips() -> dict[str, str]:
    index = HYPERFRAMES / "inspirations.json"
    if not index.exists():
        return {}
    clips = {}
    for item in json.loads(index.read_text(encoding="utf-8")):
        clip = HYPERFRAMES / "clips" / f"{item['id']}.mp4"
        if clip.exists():
            clips[shortcode(item.get("url", ""))] = str(clip)
    return clips


def extract(zip_path: Path) -> list[dict]:
    with zipfile.ZipFile(zip_path) as archive:
        posts, dates = read_collection(archive), save_dates(archive)
    clips = local_clips()
    previous = {p["code"]: p for p in load()["posts"]}
    out = []
    for p in posts:
        code = shortcode(p.get("URL", ""))
        entry = {"code": code, "lien": p.get("URL", ""), "compte": p.get("Username", ""), "nom": p.get("Name", ""),
                 "legende": p.get("Caption", "")[:CAPTION_CHARS], "enregistre_le": dates.get(code),
                 "clip_local": clips.get(code)}
        out.append(previous.get(code, {}) | entry)  # a new export keeps the scores already read
    save({"version": JSON_VERSION, "collection": COLLECTION, "export": zip_path.name, "posts": out})
    logger.info(f"{len(out)} posts, {sum(1 for p in out if p['clip_local'])} avec un clip local → {OUT}")
    return out


def load() -> dict:
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"posts": []}


def save(data: dict) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def find_and_score(code: str, reels: list[dict]) -> dict:
    """Views of the saved Reel ÷ median of its NEIGHBOURS on each side (same account, by publication date)."""
    reels = sorted(reels, key=lambda r: r["timestamp"])
    index = next((i for i, r in enumerate(reels) if shortcode(r.get("permalink", "")) == code), None)
    if index is None:
        return {"lecture": f"Reel introuvable dans les {MAX_PAGES * veille_reels.PAGE_SIZE} derniers posts"}
    target = reels[index]
    key = "view_count" if "view_count" in target else "like_count"
    kind = target.get("media_product_type")  # neighbours of the same kind that carry the same metric
    same = [r for r in reels if r.get("media_product_type") == kind and key in r]
    at = next(i for i, r in enumerate(same) if r is target)
    around = [r[key] for r in same[max(0, at - NEIGHBOURS):at + NEIGHBOURS + 1] if r is not target]
    value = target.get(key, 0)
    result = {"metrique": "vues" if key == "view_count" else "likes", "valeur": value,
              "publie_le": target["timestamp"][:10], "type": kind}
    if len(around) < MIN_REELS or not statistics.median(around):
        return result | {"lecture": "trop peu de Reels autour"}
    median = statistics.median(around)
    return result | {"mediane": median, "score": round(value / median, 2),
                     "lecture": "lisible" if key == "view_count" else "vues masquées"}


def account_reels(username: str, code: str, token: str) -> list[dict]:
    """Every post of one account (Reels are sometimes typed FEED), paged back until the saved one has NEIGHBOURS
    older posts after it, or MAX_PAGES. Business Discovery gives an `after` cursor but no `next` key (14 Dec. 2026)."""
    posts, after = [], None
    for _ in range(MAX_PAGES):
        media = veille_reels.discovery_page(username, token, after).get("media", {})
        data = media.get("data", [])
        posts += data
        codes = [shortcode(r.get("permalink", "")) for r in posts]
        after = media.get("paging", {}).get("cursors", {}).get("after")
        if (code in codes and len(codes) - codes.index(code) > NEIGHBOURS) or not after or not data:
            break
    return posts


def scores() -> None:
    data = load()
    token = ig_stats.read_token()
    todo = sorted((p for p in data["posts"] if "lecture" not in p and p["compte"]),  # recent saves first: cheaper
                  key=lambda p: p["enregistre_le"] or "", reverse=True)
    logger.info(f"{len(todo)} posts à lire sur {len(data['posts'])}")
    for p in todo:
        try:
            p |= find_and_score(p["code"], account_reels(p["compte"], p["code"], token))
        except ig_stats.ApiError as error:
            p["lecture"] = f"compte illisible par l'API ({str(error)[:80]})"
        except veille_reels.QuotaReached as error:
            logger.warning(f"arrêt : {error} ; relancer plus tard, la lecture reprend où elle s'est arrêtée")
            break
        save(data)
    readable = [p for p in data["posts"] if "score" in p]
    logger.info(f"{len(readable)} posts avec un score ; {sum(1 for p in data['posts'] if 'lecture' not in p)} à lire")


def top(count: int) -> list[dict]:
    """Best scores first (views only, then likes), the fiche command ready to paste."""
    scored = sorted((p for p in load()["posts"] if "score" in p), key=lambda p: (p["metrique"] != "vues", -p["score"]))
    for p in scored[:count]:
        print(f"{p['score']:>7} {p['metrique']:5} {p['valeur']:>10} @{p['compte']:24} {p['lien']}")
        print(f'        python3 -I tools/fiche_reference.py "{p["lien"]}" --compte {p["compte"]} --score {p["score"]} '
              f'--source "{SOURCE}"')
    return scored[:count]


def latest_zip() -> Path:
    found = sorted((Path.home() / "Downloads").glob("instagram-*.zip"), key=lambda p: p.stat().st_mtime)
    if not found:
        raise SystemExit("aucun export Instagram dans ~/Downloads : passer --zip")
    return found[-1]


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("extraire", "scores", "top", "json"))
    parser.add_argument("--zip", type=Path)
    parser.add_argument("--nombre", type=int, default=5)
    args = parser.parse_args()
    if args.action == "extraire":
        extract((args.zip or latest_zip()).expanduser())
    elif args.action == "scores":
        scores()
    elif args.action == "top":
        top(args.nombre)
    else:
        print(json.dumps(load() | {"version": JSON_VERSION}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
