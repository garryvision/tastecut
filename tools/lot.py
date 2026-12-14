#!/usr/bin/env python3
"""Batch of rendered montages for a validation app (contract lot/1, tools/schemas/lot-1.json). Optional.

When the creator validates on another app instead of saying "publish" here, the agent adds each rendered version to the
day's batch, then sends it. Nothing is published by this tool: the app decides, and publishing still needs the creator's
gesture on the exact file (the md5 of each final render travels with it).

    python3 -I tools/lot.py ajouter edits/<video> --compte <compte> --legende-file DESCRIPTION.txt [--trend …] [--piece …]
    python3 -I tools/lot.py pousser [--date 2026-12-15]
    python3 -I tools/lot.py etat [--date 2026-12-15]

Batch of the day (TASTECUT_TZ) in review/lots/<date>.json, what has already arrived in review/lots/<date>.envoi.json.
`pousser` sends each file once (final render, a light 720p preview, the cover) to $TASTECUT_OS_URL/api/lots/fichiers/<key>,
then posts the batch to $TASTECUT_OS_URL/api/lots, partial (complet false) until every file has arrived; a cut send is
resumed by running it again. The machine token is read from the keychain (service tastecut-os-machine, account
$TASTECUT_KEYCHAIN_ACCOUNT) and sent in a header only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I retire le dossier du script du chemin d'import

import schema_check  # noqa: E402
from ig_publish import MAX_CAPTION_LENGTH  # noqa: E402
from ig_reglages import SettingsError, slug, time_zone  # noqa: E402
from lot_envoi import LotError, app_url, post_batch, read_machine_token, upload  # noqa: E402

TOOLS = Path(__file__).resolve().parent
LOT_DIR = TOOLS.parent / "review" / "lots"
SCHEMA = json.loads((TOOLS / "schemas" / "lot-1.json").read_text(encoding="utf-8"))
ID_LENGTH = 12
PREVIEW_HEIGHT = 720
READ_CHUNK_BYTES = 1024 * 1024

logger = logging.getLogger("lot")


def today(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(time_zone()).date().isoformat()


def md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as handle:
        while chunk := handle.read(READ_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, data: dict) -> None:
    """Written beside then renamed: a cut never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def load(date: str) -> tuple[dict, dict]:
    def read(path: Path, default: dict) -> dict:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default
    return (read(LOT_DIR / f"{date}.json", {"schema": "lot/1", "date": date, "complet": False, "attendus": 0, "reels": []}),
            read(LOT_DIR / f"{date}.envoi.json", {"fichiers": {}, "sources": {}}))


def save(batch: dict, sent: dict) -> None:
    problems = schema_check.errors(batch, SCHEMA)
    if problems:
        raise LotError(f"lot refusé par lot-1.json : {problems[0]}")
    write_json(LOT_DIR / f"{batch['date']}.envoi.json", sent)
    write_json(LOT_DIR / f"{batch['date']}.json", batch)


def final_render(project: Path) -> Path:
    """Latest final render of the montage, never a draft nor a passage."""
    finals = [p for p in (project / "renders").glob("*-final.mp4") if "-brouillon-" not in p.name and "-passage-" not in p.name]
    if not finals:
        raise LotError(f"aucun rendu final dans {project / 'renders'} (tools/finish_export.sh)")
    return max(finals, key=lambda p: p.stat().st_mtime)


def duration(video: Path) -> float:
    done = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)],
                          capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise LotError(f"vidéo illisible par ffprobe : {video}")
    return round(float(json.loads(done.stdout)["format"]["duration"]), 2)


def run_lint(plan: Path) -> tuple[int, str]:
    done = subprocess.run([sys.executable, "-I", str(TOOLS / "edit_lint.py"), plan.name], cwd=plan.parent,
                          capture_output=True, text=True, check=False)
    return done.returncode, done.stdout + done.stderr


def checks_fresh(project: Path) -> bool:
    """True when tools/avant_rendu.py checked the montage as it is now."""
    from avant_rendu import load as last_check  # noqa: PLC0415 (heavy imports, only when adding)
    from render_cache import fingerprint  # noqa: PLC0415
    return last_check(project).get("empreinte") == fingerprint(project)


def checks(project: Path) -> dict[str, list[str]]:
    """Errors and warnings of edit_lint, plus an error when the pre-render check is out of date. Never hidden."""
    plan = project / "plan.json"
    if not plan.is_file():
        return {"erreurs": ["plan.json absent : montage non contrôlé"], "avertissements": []}
    code, output = run_lint(plan)
    found: dict[str, list[str]] = {"erreurs": [], "avertissements": []}
    for line in output.splitlines():
        level, _, message = line.partition(" ")
        if level in {"ERREUR", "ATTENTION"}:
            found["erreurs" if level == "ERREUR" else "avertissements"].append(message.strip())
    if code != 0 and not found["erreurs"]:
        found["erreurs"].append(f"edit_lint en échec (code {code}) : {output.strip()[-200:]}")
    if not checks_fresh(project):
        found["erreurs"].append("contrôle avant rendu pas à jour : lancer tools/avant_rendu.py")
    return found


def add(args: argparse.Namespace) -> int:
    """Adds a rendered montage to the day's batch; the same render for the same account stays one entry."""
    project = Path(args.dossier).resolve()
    video = Path(args.video).resolve() if args.video else final_render(project)
    cover = Path(args.couverture).resolve() if args.couverture else None
    caption = Path(args.legende_file).read_text(encoding="utf-8").strip()
    if not caption or len(caption) > MAX_CAPTION_LENGTH:
        raise LotError(f"légende vide ou de plus de {MAX_CAPTION_LENGTH} caractères")
    if cover and (not cover.is_file() or cover.suffix.lower() not in {".jpg", ".jpeg"}):
        raise LotError(f"couverture absente ou pas en JPEG : {cover}")
    compte, date, digest = slug(args.compte), args.date or today(), md5(video)
    reel_id = hashlib.sha256(f"{digest}:{compte}".encode()).hexdigest()[:ID_LENGTH]
    batch, sent = load(date)
    if any(r["id"] == reel_id for r in batch["reels"]):
        logger.info(f"déjà au lot du {date} : {project.name} ({reel_id})")
        return 0
    found = checks(project)
    for error in found["erreurs"]:
        logger.warning(f"ERREUR {project.name} : {error} (ajouté avec cette erreur, l'app le bloquera)")
    base = f"lots/{date}/{reel_id}"
    batch["reels"].append({
        "id": reel_id, "compte": compte, "trend": args.trend, "piece": args.piece, "accroche": args.accroche,
        "video_key": f"{base}/final.mp4", "video_md5": digest, "apercu_key": f"{base}/apercu.mp4",
        "couverture_key": f"{base}/couverture.jpg" if cover else None, "legende": caption,
        "son": {"bibliotheque": args.son_bibliotheque}, "controles": found, "duree_s": duration(video)})
    sent["sources"][reel_id] = {"video": str(video), "couverture": str(cover) if cover else None, "dossier": str(project)}
    batch.update({"attendus": len(batch["reels"]), "complet": False})
    save(batch, sent)
    logger.info(f"ajouté au lot du {date} : {project.name} pour {compte} ({reel_id}), {len(found['avertissements'])} attention(s)")
    return 0


def make_preview(source: Path, target: Path) -> None:
    """A light preview to watch on a phone: 720 px high, one ffmpeg pass."""
    done = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(source), "-vf", f"scale=-2:{PREVIEW_HEIGHT}",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-c:a", "aac", "-b:a", "96k",
                           "-movflags", "+faststart", str(target)], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise LotError(f"aperçu impossible : {done.stderr[:200]}")






def files_of(reel: dict, sent: dict, date: str) -> list[tuple[str, Path]]:
    source = sent["sources"][reel["id"]]
    preview = LOT_DIR / date / "apercus" / f"{reel['id']}.mp4"
    if not preview.is_file():
        preview.parent.mkdir(parents=True, exist_ok=True)
        make_preview(Path(source["video"]), preview)
    files = [(reel["video_key"], Path(source["video"])), (reel["apercu_key"], preview)]
    return files + ([(reel["couverture_key"], Path(source["couverture"]))] if reel["couverture_key"] else [])



def push(args: argparse.Namespace) -> int:
    """Sends what has not arrived yet, reel by reel, and posts the batch after each one; complete only at the end."""
    date = args.date or today()
    batch, sent = load(date)
    if not batch["reels"]:
        raise LotError(f"lot du {date} vide : lot.py ajouter d'abord")
    url, token = app_url(), read_machine_token()
    arrived: list[dict] = []
    for reel in batch["reels"]:
        for key, path in files_of(reel, sent, date):
            digest = md5(path)
            if key == reel["video_key"] and digest != reel["video_md5"]:
                raise LotError(f"rendu modifié depuis l'ajout au lot : {path} (le rajouter)")
            if sent["fichiers"].get(key) != digest:
                upload(url, token, key, path, digest)
                sent["fichiers"][key] = digest
                save(batch, sent)  # what arrived is never sent again, even if the next file is cut
        arrived.append(reel)
        post_batch(url, token, batch, arrived)
    batch["complet"] = True
    save(batch, sent)
    logger.info(f"lot du {date} envoyé : {len(batch['reels'])} Reel(s), complet")
    return 0


def show(args: argparse.Namespace) -> int:
    date = args.date or today()
    batch, sent = load(date)
    logger.info(f"lot du {date} : {len(batch['reels'])} Reel(s), {'complet' if batch['complet'] else 'pas encore complet'}")
    for reel in batch["reels"]:
        up = sum(1 for k in (reel["video_key"], reel["apercu_key"], reel["couverture_key"]) if k and k in sent["fichiers"])
        errors = len(reel["controles"]["erreurs"])
        logger.info(f"  {reel['id']}  {reel['compte']}  {reel['trend'] or '-'}  fichiers arrivés : {up}"
                    f"{f'  ⚠️ {errors} erreur(s)' if errors else ''}")
    return 0


def day(text: str) -> str:
    """A --date checked at the boundary: a real day, written 2026-12-15 (it also names files)."""
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"date attendue au format 2026-12-15 : {text}") from None


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("ajouter", help="ajoute un montage rendu au lot du jour")
    new.add_argument("dossier", help="dossier de montage edits/<vidéo>")
    new.add_argument("--compte", required=True, help="nom court du compte Instagram visé")
    new.add_argument("--legende-file", required=True)
    new.add_argument("--video", help="rendu à envoyer (par défaut le dernier renders/*-final.mp4)")
    new.add_argument("--couverture", help="couverture JPEG")
    for field in ("--trend", "--piece", "--accroche"):
        new.add_argument(field)
    new.add_argument("--son-bibliotheque", action="store_true", help="dépend d'un son de la bibliothèque Instagram")
    new.add_argument("--date", type=day, help="jour du lot (par défaut aujourd'hui dans TASTECUT_TZ)")
    new.set_defaults(handler=add)
    for name, handler in (("pousser", push), ("etat", show)):
        commands.add_parser(name).add_argument("--date", type=day)
        commands.choices[name].set_defaults(handler=handler)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return args.handler(args)
    except (LotError, SettingsError, OSError, KeyError, ValueError) as error:
        logger.error(f"Échec : {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
