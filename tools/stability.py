#!/usr/bin/env python3
"""Is a handheld passage stable? Measure, judge each shot of a plan, stabilise a doubtful select.

Method (vault: MONTAGE IA/2 RECHERCHES/Stabilité des plans à la main - recherche): 30 frames/s with the short
side at 360 px, 300 points tracked by optical flow, robust global motion per frame pair (RANSAC: translation
and rotation), camera path smoothed over SMOOTH_S. Two numbers per instant:
- dérive : the smoothed (intended) motion, in % of the short side per second;
- tremblement : distance from the smoothed path, in px at 360 px short side (the shake the eye sees).
A still image or a frame difference never says this: a rich texture "changes" with the slightest move.

    python3 -I tools/stability.py analyse <video> [--start S --dur D]      # per-second table + stable windows
    python3 -I tools/stability.py plan edits/<projet>/plan.json            # verdict per shot -> review/stabilite.json
    python3 -I tools/stability.py stabilise <select.mp4> --start S --dur D   # smooth that part, crop just enough

Thresholds are a starting point (12 November 2026), to calibrate on the creator's feedback. Needs OpenCV and numpy.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from heavy import heavy_lock  # noqa: E402  one heavy step at a time on the Mac

try:  # optional: edit_lint imports RESULTS only
    import cv2
    import numpy as np
except ImportError:
    cv2 = np = None

FPS = 30
SHORT = 360              # analysis short side, px
SMOOTH_S = 0.5           # intended motion = path smoothed over this window
STABLE_DRIFT = 5.0       # % of short side per s: under this, the frame holds still
STABLE_TREMBLE = 1.0     # px @360: under this, no visible shake
SHAKE_TREMBLE = 3.0      # px @360: over this, a jolt; recut rather than stabilise
LEAVING_DRIFT = 15.0     # % / s at a shot edge: the camera is arriving or leaving
EDGE_S = 0.3             # shot edges checked for arriving / leaving camera
MIN_WINDOW_S = 1.5       # shortest stable window worth reporting
ROLL_S = 0.3             # stable windows judged on this rolling mean
STAB_SIGMA_S = 0.25      # stabilisation: gaussian smoothing of the path (0.4 s cropped 1.15x on 0009)
MAX_ZOOM = 1.15          # stabilisation refused above this crop (a 9:16 select from 4K keeps >= 1080 px up to 1.12)
RESULTS = "review/stabilite.json"

logger = logging.getLogger("stability")


def probe(video: Path) -> tuple[int, int, bool]:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json",
                          str(video)], capture_output=True, text=True, check=True).stdout
    streams = json.loads(out)["streams"]
    v = next(s for s in streams if s["codec_type"] == "video")
    return int(v["width"]), int(v["height"]), any(s["codec_type"] == "audio" for s in streams)


def read_frames(video: Path, start: float, dur: float, width: int, height: int, gray: bool):
    """Yield frames as numpy arrays from ffmpeg, resampled to FPS."""
    fmt, depth = ("gray", 1) if gray else ("bgr24", 3)
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video),
           "-vf", f"scale={width}:{height},format={fmt}", "-r", str(FPS), "-f", "rawvideo", "-"]
    size = width * height * depth
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        while len(chunk := proc.stdout.read(size)) == size:
            yield np.frombuffer(chunk, np.uint8).reshape((height, width) if gray else (height, width, 3))


def pair_motion(prev, cur) -> tuple[float, float, float]:
    """Global dx, dy (px) and rotation (rad) between two gray frames; zero when tracking fails."""
    pts = cv2.goodFeaturesToTrack(prev, 300, 0.01, 8)
    if pts is None or len(pts) < 20:
        return 0.0, 0.0, 0.0
    nxt, status, _ = cv2.calcOpticalFlowPyrLK(prev, cur, pts, None)
    ok = status.ravel() == 1
    if ok.sum() < 20:
        return 0.0, 0.0, 0.0
    m, _ = cv2.estimateAffinePartial2D(pts[ok], nxt[ok], method=cv2.RANSAC)
    if m is None:
        return 0.0, 0.0, 0.0
    return float(m[0, 2]), float(m[1, 2]), float(np.arctan2(m[1, 0], m[0, 0]))


def analysis_size(video: Path) -> tuple[int, int]:
    w, h = probe(video)[:2]
    scale = SHORT / min(w, h)
    return round(w * scale / 2) * 2, round(h * scale / 2) * 2


def measure(video: Path, start: float, dur: float):
    """Per-frame [time, dérive %/s, tremblement px] over the interval."""
    w, h = analysis_size(video)
    moves, prev = [], None
    for frame in read_frames(video, start, dur, w, h, gray=True):
        if prev is not None:
            moves.append(pair_motion(prev, frame))
        prev = frame
    m = np.array(moves) if moves else np.zeros((1, 3))
    path = np.cumsum(m[:, :2], axis=0)
    smooth = smooth_path(path, SMOOTH_S * FPS, box=True)
    drift = np.linalg.norm(np.diff(smooth, axis=0, prepend=smooth[:1]), axis=1) * FPS / SHORT * 100
    tremble = np.linalg.norm(path - smooth, axis=1)
    times = start + (np.arange(len(m)) + 1) / FPS
    return np.column_stack([times, drift, tremble])


def smooth_path(path, width: float, box: bool):
    """Moving average (box) or gaussian smoothing of each column, edges padded."""
    radius = max(1, int(width / 2 if box else 3 * width))
    kernel = np.ones(2 * radius + 1) if box else np.exp(-0.5 * (np.arange(-radius, radius + 1) / width) ** 2)
    kernel /= kernel.sum()
    cols = [np.convolve(np.pad(path[:, i], radius, mode="edge"), kernel, "valid") for i in range(path.shape[1])]
    return np.column_stack(cols)


def stable_windows(data) -> list[tuple[float, float]]:
    """Longest runs where the frame holds still and does not shake (judged over ROLL_S, not frame by frame:
    tracking noise on a single frame does not break a still passage)."""
    rolled = smooth_path(data[:, 1:3], ROLL_S * FPS, box=True)
    ok = (rolled[:, 0] < STABLE_DRIFT) & (rolled[:, 1] < STABLE_TREMBLE)
    windows, begin = [], None
    for t, good in zip(data[:, 0], ok):
        if good and begin is None:
            begin = t
        elif not good and begin is not None:
            windows.append((begin, t))
            begin = None
    if begin is not None:
        windows.append((begin, data[-1, 0]))
    return [(a, b) for a, b in windows if b - a >= MIN_WINDOW_S]


def verdict(data) -> dict:
    """Judge one shot: ok, mouvement voulu, à stabiliser, or à recouper (edges or jolts)."""
    edge = max(1, int(EDGE_S * FPS))
    data = data.copy()
    data[:, 1:3] = smooth_path(data[:, 1:3], ROLL_S * FPS, box=True)
    held = data[data[:, 1] < LEAVING_DRIFT]  # shake is seen where the frame holds, not inside a fast intended move
    tremble_p90 = float(np.percentile((held if len(held) >= FPS // 2 else data)[:, 2], 90))
    leaving = [side for side, part in (("début", data[:edge]), ("fin", data[-edge:])) if part[:, 1].mean() > LEAVING_DRIFT]
    if leaving or tremble_p90 > SHAKE_TREMBLE:
        label = "à recouper"
    elif tremble_p90 > STABLE_TREMBLE:
        label = "à stabiliser"
    elif float(np.percentile(data[:, 1], 90)) > STABLE_DRIFT:
        label = "mouvement voulu"
    else:
        label = "ok"
    return {"verdict": label, "bords_en_mouvement": leaving, "tremblement_p90": round(tremble_p90, 2),
            "derive_p90": round(float(np.percentile(data[:, 1], 90)), 1),
            "part_stable": round(float(((data[:, 1] < STABLE_DRIFT) & (data[:, 2] < STABLE_TREMBLE)).mean()), 2)}


def cmd_analyse(args: argparse.Namespace) -> None:
    video = args.video.expanduser().resolve()
    dur = args.dur or float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                            str(video)], capture_output=True, text=True, check=True).stdout) - args.start
    data = measure(video, args.start, dur)
    logger.info("seconde  dérive(%/s)  tremblement(px@360)")
    for second in range(int(args.start), int(args.start + dur)):
        part = data[(data[:, 0] > second) & (data[:, 0] <= second + 1)]
        if len(part):
            logger.info(f"{second:7d}  {part[:, 1].mean():10.1f}  {np.sqrt((part[:, 2] ** 2).mean()):10.2f}")
    windows = stable_windows(data)
    logger.info("passages stables : " + (", ".join(f"{a:.1f}-{b:.1f} s ({b - a:.1f} s)" for a, b in windows) or "aucun"))


def judge_shot(project: Path, shot: dict) -> dict:
    """Verdict on the shown interval, plus the stable windows of the whole select to recut from."""
    video, start, span = project / shot["src"], float(shot["in"]), float(shot["dur"]) * shot.get("rate", 1)
    whole = measure(video, 0, start + span + 2.0)
    shown = whole[(whole[:, 0] > start) & (whole[:, 0] <= start + span)]
    result = verdict(shown) if len(shown) else {"verdict": "non mesuré"}
    result.update({"src": shot["src"], "in": shot["in"], "dur": shot["dur"],
                   "passages_stables_du_select": [[round(a, 2), round(b, 2)] for a, b in stable_windows(whole)]})
    return result


def cmd_plan(args: argparse.Namespace) -> None:
    plan_path = args.plan.expanduser().resolve()
    project = plan_path.parent
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    results = {}
    for shot in plan["shots"]:
        if shot.get("grade") == "none" or "ramp" in shot:
            continue  # finished exports and speed ramps are not handheld rushes
        results[shot["id"]] = res = judge_shot(project, shot)
        windows = ", ".join(f"{a:.1f}-{b:.1f}" for a, b in res["passages_stables_du_select"]) or "aucun"
        edges = f", bord en mouvement : {' et '.join(res['bords_en_mouvement'])}" if res.get("bords_en_mouvement") else ""
        logger.info(f"{shot['id']:14} {res['verdict']:16} tremblement p90 {res.get('tremblement_p90', 0):.2f} px, "
                    f"dérive p90 {res.get('derive_p90', 0):.1f} %/s, {res.get('part_stable', 0):.0%} stable{edges} ; "
                    f"stable dans le select (s) : {windows} (plan : in {shot['in']:g}, fin {shot['in'] + shot['dur']:g})")
    out = project / RESULTS
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    logger.info(f"verdicts : {out}")


def correction(video: Path, start: float, dur: float, w: int, h: int, sigma_s: float):
    """Per-frame correction (dx, dy, da) at full size that brings the path onto its smoothed version."""
    aw, ah = analysis_size(video)
    moves, prev = [], None
    for frame in read_frames(video, start, dur, aw, ah, gray=True):
        moves.append(pair_motion(prev, frame) if prev is not None else (0.0, 0.0, 0.0))
        prev = frame
    path = np.cumsum(np.array(moves), axis=0)
    path[:, :2] *= w / aw
    return smooth_path(path, sigma_s * FPS, box=False) - path


def zoom_for(corr, w: int, h: int) -> float:
    """Smallest centred zoom that hides the borders uncovered by the correction."""
    shift = max(np.abs(corr[:, 0]).max() / w, np.abs(corr[:, 1]).max() / h) * 2
    turn = np.abs(corr[:, 2]).max() * (w + h) / min(w, h)
    return 1.0 + float(shift + turn) + 0.005


def stabilised_name(video: Path, start: float, dur: float) -> str:
    """<rush>-<source start>-<source end>-stab.mp4, the select convention read by build_edit and edit_lint."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_edit import SELECT_NAME
    found = SELECT_NAME.match(video.name)
    if not found:
        return f"{video.stem}-{start:g}-{start + dur:g}-stab.mp4"
    base = float(found.group(2))
    return f"{found.group(1)}-{round(base + start, 2):g}-{round(base + start + dur, 2):g}-stab.mp4"


def write_stabilised(video: Path, out: Path, start: float, dur: float, corr, zoom: float) -> None:
    w, h, has_audio = probe(video)
    enc = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
           "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(video), "-map", "0:v"]
    enc += (["-map", "1:a", "-c:a", "aac", "-b:a", "160k"] if has_audio else [])
    enc += ["-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-shortest", str(out)]
    with subprocess.Popen(enc, stdin=subprocess.PIPE) as proc:
        for i, frame in enumerate(read_frames(video, start, dur, w, h, gray=False)):
            dx, dy, da = corr[min(i, len(corr) - 1)]
            # estimateAffinePartial2D angles are counter-clockwise in image coordinates, getRotationMatrix2D's clockwise
            m = cv2.getRotationMatrix2D((w / 2, h / 2), -np.degrees(da), zoom)
            m[:, 2] += (dx * zoom, dy * zoom)
            proc.stdin.write(cv2.warpAffine(frame, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).tobytes())
        proc.stdin.close()


def cmd_stabilise(args: argparse.Namespace) -> None:
    video = args.video.expanduser().resolve()
    w, h, _ = probe(video)
    out = (args.out or video.with_name(stabilised_name(video, args.start, args.dur))).resolve()
    corr = correction(video, args.start, args.dur, w, h, args.sigma)
    zoom = zoom_for(corr, w, h)
    if zoom > MAX_ZOOM:
        sys.exit(f"stabilisation refusée : il faudrait recadrer de {zoom:.2f}×, recouper le plan plutôt (stability.py plan)")
    write_stabilised(video, out, args.start, args.dur, corr, zoom)
    record_select(video, out, zoom, args.start, args.dur, args.sigma)
    logger.info(f"{out.name} : stabilisé, recadrage {zoom:.3f}× ; vérifier : stability.py analyse {out}")


def record_select(src: Path, out: Path, zoom: float, start: float, dur: float, sigma_s: float) -> None:
    """Add the stabilised select to selects.json, keeping the source's provenance (D-Log M conversion)."""
    ledger_path = src.parent / "selects.json"
    if not ledger_path.exists():
        return
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    parent = next((e for e in ledger if Path(e["asset"]).name == src.name), {})
    entry = {**parent, "asset": str(Path(parent.get("asset", src.name)).with_name(out.name)),
             "stabilise": {"depuis": src.name, "debut_s": start, "duree_s": dur, "recadrage": round(zoom, 3),
                           "sigma_s": sigma_s}}
    if "in_s" in parent:
        entry.update({"in_s": round(parent["in_s"] + start, 3), "out_s": round(parent["in_s"] + start + dur, 3)})
    ledger = [e for e in ledger if Path(e["asset"]).name != out.name] + [entry]
    ledger_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("analyse", help="tableau par seconde et passages stables")
    a.add_argument("video", type=Path)
    a.add_argument("--start", type=float, default=0.0)
    a.add_argument("--dur", type=float, default=0.0)
    p = sub.add_parser("plan", help="verdict par plan, écrit review/stabilite.json")
    p.add_argument("plan", type=Path)
    s = sub.add_parser("stabilise", help="stabilise un extrait (recadrage minimal)")
    s.add_argument("video", type=Path)
    s.add_argument("--start", type=float, required=True, help="début dans l'extrait, s")
    s.add_argument("--dur", type=float, required=True, help="durée à stabiliser, s")
    s.add_argument("--sigma", type=float, default=STAB_SIGMA_S, help="lissage de la trajectoire, s (plus court : garde les mouvements voulus)")
    s.add_argument("--out", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if cv2 is None:
        sys.exit("OpenCV manquant : ce script tourne avec le python3 du PATH qui a cv2 et numpy")
    if args.command == "plan":
        cmd_plan(args)
        return
    lane = "leger" if args.command == "analyse" else "encodage"  # analyse reads at 360 px, stabilise re-encodes
    with heavy_lock(f"stability-{args.command} {args.video.name}", lane):
        {"analyse": cmd_analyse, "stabilise": cmd_stabilise}[args.command](args)


if __name__ == "__main__":
    main()
