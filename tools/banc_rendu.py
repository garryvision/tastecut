#!/usr/bin/env python3
"""Render test bench (chantier A5, 13 December 2026): which `hyperframes render` options to use by default.

Renders one montage with each variant, one after the other through the encodage lane (heavy.py, label
« banc-rendu <variante> », so real render estimates stay clean), outside the project's renders/. Then compares each
variant with the default render: duration, CPU, peak memory (review/heavy-journal.jsonl), file size, and image
fidelity (SSIM over the whole film, 1 = identical; PSNR in dB). Writes review/banc-rendu-<date>.md.

    python3 -I tools/banc_rendu.py edits/<projet>        # about 5 renders: start it with run_in_background
    python3 -I tools/banc_rendu.py edits/<projet> --variantes workers-2 workers-3 --passe 2   # a control pass

The renders stay in review/banc-rendu-<date>/ for the creator to watch side by side; the choice of default is theirs.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import subprocess
import sys
import time
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from heavy_journal import entries  # noqa: E402

VARIANTS = {
    "defaut": [],
    "gpu": ["--gpu"],
    "draft": ["--quality", "draft"],
    "gpu-draft": ["--gpu", "--quality", "draft"],
    "workers-3": ["--workers", "3"],
    "workers-2": ["--workers", "2"],
    "workers-4": ["--workers", "4"],
    "gpu-workers-3": ["--gpu", "--workers", "3"],
}
FIRST_PASS = ("defaut", "gpu", "draft", "gpu-draft", "workers-3")
REFERENCE = "defaut"
SSIM_RE = re.compile(r"All:([\d.]+)")
PSNR_RE = re.compile(r"average:([\d.inf]+)")
MB = 1024 * 1024

logger = logging.getLogger("banc_rendu")


def render(project: Path, name: str, options: list[str], out: Path) -> int:
    version = (TOOLS / "templates/hyperframes-version.txt").read_text(encoding="utf-8").strip()
    cmd = [sys.executable, "-I", str(TOOLS / "heavy.py"), "--voie", "encodage", "--label", f"banc-rendu {name}", "--",
           "npx", "--yes", f"hyperframes@{version}", "render", *options, "-o", str(out)]
    with (out.parent / f"{name}.log").open("w", encoding="utf-8") as log:
        return subprocess.run(cmd, cwd=project, stdout=log, stderr=subprocess.STDOUT, check=False).returncode


def compare(video: Path, reference: Path) -> tuple[float | None, float | None]:
    """SSIM and PSNR of `video` against `reference`, over every frame."""
    out = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-i", str(reference),
                          "-lavfi", "[0:v][1:v]ssim;[0:v][1:v]psnr", "-f", "null", "-"],
                         text=True, capture_output=True, check=False).stderr
    ssim, psnr = SSIM_RE.search(out), PSNR_RE.search(out)
    return (float(ssim.group(1)) if ssim else None,
            float(psnr.group(1)) if psnr and psnr.group(1) != "inf" else None)


def measure_of(name: str, since: float) -> dict:
    found = [e for e in entries() if e.get("label") == f"banc-rendu {name}" and e.get("fin", 0) >= since]
    return found[-1] if found else {}


def table(rows: list[dict]) -> list[str]:
    lines = ["| Variante | Options | Durée | CPU moyen | Mémoire max | Poids | SSIM | PSNR |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        m = r["mesure"]
        lines.append(f"| {r['nom']} | `{' '.join(r['options']) or '(aucune)'}` | {m.get('duree_s', '?')} s | "
                     f"{m.get('cpu_moy_pct', '?')} % | {m.get('ram_max_mo', '?')} Mo | {r['poids_mo']:.1f} Mo | "
                     f"{r['ssim'] if r['ssim'] is not None else '?'} | {r['psnr'] if r['psnr'] is not None else '?'} |")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", type=Path)
    parser.add_argument("--variantes", nargs="+", choices=list(VARIANTS), default=list(FIRST_PASS),
                        help="variantes à rendre (la référence est toujours rendue en premier)")
    parser.add_argument("--passe", default="1", help="numéro de passe, dans les noms de fichiers")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    project = args.project.resolve()
    day = time.strftime("%Y-%m-%d") + ("" if args.passe == "1" else f"-passe{args.passe}")
    folder = ROOT / f"review/banc-rendu-{day}"
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    chosen = [REFERENCE] + [v for v in args.variantes if v != REFERENCE]
    for name, options in ((n, VARIANTS[n]) for n in chosen):
        out, started = folder / f"{name}.mp4", time.time()
        code = render(project, name, options, out)
        logger.info(f"{name} : code {code}")
        rows.append({"nom": name, "options": options, "code": code, "mesure": measure_of(name, started),
                     "poids_mo": out.stat().st_size / MB if out.exists() else 0.0, "video": out})
    reference = folder / f"{REFERENCE}.mp4"
    for row in rows:
        row["ssim"], row["psnr"] = compare(row["video"], reference) if row["video"].exists() and reference.exists() else (None, None)
    report = [f"# Banc d'essai du rendu, {day}", "", f"Montage : `{project.relative_to(ROOT)}`. Référence : `{REFERENCE}`.",
              "SSIM 1 = image identique à la référence ; au-dessus de 0,98 la différence est en général invisible à l'œil.",
              "Vidéos : `" + str(folder.relative_to(ROOT)) + "/`.", ""] + table(rows)
    (ROOT / f"review/banc-rendu-{day}.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    (folder / "resultats.json").write_text(json.dumps([{k: v for k, v in r.items() if k != "video"} for r in rows],
                                                      ensure_ascii=False, indent=1), encoding="utf-8")
    for line in table(rows):
        logger.info(line)
    return 0 if all(r["code"] == 0 for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
