#!/usr/bin/env python3
"""Check a plan.json against the creator's measurable editing rules, before any render.

Rules come from the vault note « Montage Reels - boucle de retours HyperFrames ». Each finding names
its rule. ERREUR blocks the render (exit 1), ATTENTION asks for a look. Taste is not checked here:
a clean lint is not an editorial approval.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python3 -I ignores the script's own folder
from build_edit import CORNERS, FORMATS, anchor_time, caption_max_chars, caption_segments, place_shots, source_of
from caption_groups import build_lines
from lexicon import correct_words
from audio_cuts import check_span, voice_source, wav_for
from presets import check_preset
from stability import RESULTS as STABILITY_RESULTS
from faits import check_facts

CUT_SAFE_S = 0.40       # silence after a cut that is surely clean (video-use measurements)
CUT_MIN_S = 0.15        # under this, the next word's attack is heard at the cut
MIN_SHOT_S = 0.5        # lowered from NOWNESS's 1 s: the creator asked for fast cuts (8 November 2026)
REUSE_MIN_S = 0.2       # shared source time above which two shots show the same passage
MAX_SILENT_S = 4.0      # no voice for longer: blocked (rules 14 and 17)
MAX_WIDE_ACCELERATED_S = 1.5
ACCELERATED = re.compile(r"-x\d+\.mp4$")
SOUND_TAG = re.compile(r"^[*\[(].*[*\])][.,;:!?…]*$")  # Whisper's « *mimics* », « [musique] », « (rires) » (14 December 2026)
STATIC_END_MAX_S = 2.5  # rule 12 : a still final shot stays short (about 2 s)
REELS_BOTTOM_PX = 420   # portrait : caption and buttons of the Reels interface
REELS_TOP_PX = 220
# Measured on the creator's iPhone (31 October 2026, review/zones/iphone/, tools/safe_zones.py), in video pixels, main
# Reels feed (stricter than the profile view): account + description start 418 px from the bottom, the button
# column covers x >= 885 from y 826, and 96 px are cropped on each side (full-screen scale).
SAFE_BOTTOM_PX = 430     # 418 measured + margin; the charter's 440 passes
BUTTONS_X_PX = 870       # centred caption lines must end left of the button column
SIDE_CROP_PX = 96
CAPTION_CHAR_PX = 20     # Jost 400 at 48 px, mean advance (0.42 em) measured on a render
CAPTION_MAX_CPS = 20     # Netflix adult ceiling; 17 is the comfortable target
CURRENT_LOOK = "documentaire-v1"  # chosen by the creator on 30 October 2026 (charter, section Image)
FONT_FILES = ("jost-latin-400-normal.woff2", "jost-latin-ext-400-normal.woff2")

logger = logging.getLogger("edit_lint")


def load_words(words_dir: Path, rush: str) -> list[dict]:
    """Timed words of a rush, without Whisper's sound tags (« *mimics* », « [musique] »): no speech to caption or cut around."""
    path = words_dir / f"{rush}.json"
    if not path.exists():
        return []
    words = correct_words(json.loads(path.read_text(encoding="utf-8"))["words"])
    return [w for w in words if not SOUND_TAG.match(w["text"].strip())]


def check_cut(shot: dict, words: list[dict], out: list[tuple]) -> None:
    """Rule 8 : a cut falls after the last word, not inside a word nor on the next word's attack.

    A shot with "voix_suite": "<shot id>" hands its sentence to that shot (a J cut: the next shot's file carries
    the same voice from the cut onwards), so its exit is not a voice cut and only its entry is checked.
    """
    _, src_in = source_of(shot["src"], shot["in"])
    src_out = src_in + shot["dur"] * shot.get("rate", 1)
    if shot.get("voix_suite"):
        words = [w for w in words if w["end"] <= src_in or w["start"] < src_in]
    for w in words:
        if w["start"] < src_out < w["end"]:
            out.append(("ERREUR", 8, f"{shot['id']} : la coupe de sortie ({src_out:.2f} s) tombe dans le mot « {w['text']} »"))
        if w["start"] < src_in < w["end"]:
            out.append(("ERREUR", 8, f"{shot['id']} : l'entrée ({src_in:.2f} s) tombe dans le mot « {w['text']} »"))
    after = [w["start"] - src_out for w in words if w["start"] >= src_out]
    spoke = any(src_in <= w["start"] < src_out for w in words)
    if spoke and after and min(after) < CUT_MIN_S:
        out.append(("ERREUR", 8, f"{shot['id']} : le mot suivant commence {min(after) * 1000:.0f} ms après la coupe (minimum {CUT_MIN_S * 1000:.0f} ms)"))
    elif spoke and after and min(after) < CUT_SAFE_S:
        out.append(("ATTENTION", 8, f"{shot['id']} : {min(after) * 1000:.0f} ms de silence après la coupe, écouter le raccord"))


def check_captions(plan: dict, shots: list[dict], words_dir: Path, out: list[tuple]) -> None:
    """Rule 6 : every shot whose sound is heard and that contains speech has its captions."""
    caps = plan.get("captions", {})
    named = {s["shot"] for s in caps.get("segments", []) if "shot" in s}
    explicit = [s for s in caps.get("segments", []) if "shot" not in s]
    for shot in shots:
        if not shot.get("audio", True) or shot["id"] in named:
            continue
        rush, src_in = source_of(shot["src"], shot["in"])
        src_out = src_in + shot["dur"] * shot.get("rate", 1)
        spoken = [w for w in load_words(words_dir, rush) if src_in <= w["start"] < src_out]
        covered = any(seg["rush"] == rush and seg["in"] <= src_in + 0.5 and seg["out"] >= src_out - 0.5 for seg in explicit)
        if spoken and not covered:
            out.append(("ERREUR", 6, f"{shot['id']} : {len(spoken)} mots entendus sans sous-titres (« {' '.join(w['text'] for w in spoken[:6])} … »)"))


def check_structure(plan: dict, shots: list[dict], out: list[tuple]) -> None:
    """Rules 5 and 12, shot floor, and shots that ask for more media than the select holds."""
    first, last = shots[0], shots[-1]
    if 2 <= len(shots) < 5 and first["src"] == last["src"] and abs(first["in"] - last["in"]) < 2:
        out.append(("ERREUR", 5, "le plan d'ouverture revient à la fin d'un montage de moins de cinq plans"))
    if not last.get("audio", True) or "fin" in last.get("note", "") or last["id"] == "final":
        if last["dur"] > STATIC_END_MAX_S:
            out.append(("ATTENTION", 12, f"plan final de {last['dur']:.2f} s : s'il est fixe, environ 2 s suffisent"))
    for s in shots:
        if s["dur"] < MIN_SHOT_S:
            out.append(("ATTENTION", 0, f"{s['id']} : plan de {s['dur']:.2f} s, sous le plancher de {MIN_SHOT_S:g} s"))
        name = Path(s["src"]).stem.split("-")
        if len(name) >= 3 and name[2].replace(".", "").isdigit():
            length = float(name[2]) - float(name[1])
            if s["in"] + s["dur"] * s.get("rate", 1) > length + 0.05:
                out.append(("ERREUR", 0, f"{s['id']} : demande {s['in'] + s['dur'] * s.get('rate', 1):.2f} s d'un extrait de {length:g} s"))


def check_layout(plan: dict, project: Path, out: list[tuple]) -> None:
    """Text outside the Reels interface (portrait), and the charter's fonts present in the project."""
    spec = FORMATS[plan.get("format", "landscape")]
    if plan.get("format") == "portrait":
        if spec["caption_bottom"] < REELS_BOTTOM_PX:
            out.append(("ERREUR", 13, f"sous-titres à {spec['caption_bottom']} px du bas, sous la zone de l'interface Reels"))
        if plan.get("legends") and spec["legend_top"] < REELS_TOP_PX:
            out.append(("ERREUR", 13, "légendes du haut sous le bandeau de l'interface Reels"))
        check_safe_zones(plan, spec, out)
    check_no_time_legend(plan, out)
    for f in FONT_FILES:
        if not (project / "assets/fonts" / f).exists():
            out.append(("ERREUR", 0, f"police absente : assets/fonts/{f} (le texte sortirait dans une autre police)"))


TIME_TEXT = re.compile(r"\b\d{1,2}\s?[hH]\s?\d{2}\b|\b\d{1,2}:\d{2}\b|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b")


def check_no_time_legend(plan: dict, out: list[tuple]) -> None:
    """No hour or date written on screen (the creator, 13 December 2026: « enlève les heures partout »); spoken hours stay
    in the captions. Plans made before keep theirs with "legacy_legendes": true."""
    if plan.get("legacy_legendes"):
        return
    for lg in plan.get("legends", []):
        if TIME_TEXT.search(lg.get("text", "")):
            out.append(("ERREUR", 4, f"légende « {lg['text']} » : pas d'heure ni de date à l'écran (le créateur, 13 décembre 2026)"))


def check_safe_zones(plan: dict, spec: dict, out: list[tuple]) -> None:
    """Warnings from the safe-zone research: hypotheses until two screenshots of the creator's iPhone confirm them."""
    if spec["caption_bottom"] < SAFE_BOTTOM_PX:
        out.append(("ATTENTION", 13, f"sous-titres à {spec['caption_bottom']} px du bas, dans la zone morte mesurée "
                                     f"dans le fil Reels sur l'iPhone du créateur (sous {SAFE_BOTTOM_PX} px)"))
    legends = plan.get("legends", [])
    if any("bas" in CORNERS[lg["corner"]] for lg in legends) and spec["legend_bottom"] < SAFE_BOTTOM_PX:
        out.append(("ATTENTION", 13, f"légendes du bas à {spec['legend_bottom']} px du bas : sous le nom du compte "
                                     "et les boutons de l'interface"))
    if legends and spec["legend_side"] < SIDE_CROP_PX:
        out.append(("ATTENTION", 13, f"légendes à {spec['legend_side']} px du bord : le fil Reels en rogne {SIDE_CROP_PX}"))


def check_caption_rate(plan: dict, shots: list[dict], out: list[tuple]) -> None:
    """Reading speed of every caption group, in characters per second."""
    caps = plan.get("captions")
    if not caps:
        return
    by_id = {s["id"]: s for s in shots}
    lines = build_lines(Path(caps["words_dir"]), caps.get("fixes", {}), caption_segments(caps, by_id),
                        caps.get("style", "documentaire"), caption_max_chars(plan))
    fast = [(start, len(text) / dur, text) for start, dur, text in lines if dur > 0 and len(text) / dur > CAPTION_MAX_CPS]
    for start, cps, text in fast:
        out.append(("ATTENTION", 0, f"sous-titre à {start:.2f} s lu à {cps:.0f} car./s (plafond {CAPTION_MAX_CPS}) : « {text} »"))
    if plan.get("format") == "portrait":
        max_chars = 2 * (BUTTONS_X_PX - FORMATS["portrait"]["w"] // 2) // CAPTION_CHAR_PX
        for start, _, text in lines:
            if len(text) > max_chars:
                out.append(("ATTENTION", 13, f"sous-titre à {start:.2f} s de {len(text)} caractères : passe sous les boutons "
                                             f"(au plus {max_chars}) : « {text} »"))


def check_grade(plan: dict, project: Path, out: list[tuple]) -> None:
    """The charter's look on every new edit, on selects converted from D-Log M. `legacy_grade: true` keeps the
    former grade of an edit validated before 30 October."""
    if plan.get("legacy_grade"):
        return
    look = plan.get("grade", {}).get("look")
    if look != CURRENT_LOOK:
        out.append(("ERREUR", 0, f"étalonnage sans le look de la charte : mettre \"grade\": {{\"look\": \"{CURRENT_LOOK}\", "
                                 "\"adjust\": <primaire mesurée pour la séance>}"))
    ledger_path = project / "assets/selects/selects.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else []
    converted = {Path(e["asset"]).name for e in ledger if e.get("dlogm_to_709")}
    for src in sorted({s["src"] for s in plan["shots"]}):
        if Path(src).name not in converted:
            out.append(("ATTENTION", 0, f"{src} : conversion D-Log M → Rec.709 non prouvée (import_selects.py --dlogm, "
                                        "ou lut3d DJI à la coupe manuelle) ; sans elle le look part d'une image log"))


def check_sound_cuts(plan: dict, shots: list[dict], words_dir: Path, out: list[tuple]) -> None:
    """Rule 8 on the intake WAV: whisper's word times can be late, the sound is not."""
    spans = []
    for shot in shots:
        if shot.get("audio", True) and shot.get("rate", 1) == 1:
            rush, src_in = source_of(shot["src"], shot["in"])
            spans.append((shot["id"], rush, src_in, src_in + shot["dur"]))
    for voice in plan.get("voice", []):
        found = voice_source(voice["src"], voice["in"])
        if found:
            spans.append((voice["id"], found[0], found[1], found[1] + voice["dur"]))
    for label, rush, src_in, src_out in spans:
        wav = wav_for(words_dir, rush)
        if wav is None:
            out.append(("ATTENTION", 8, f"{label} : pas de WAV d'intake pour le rush {rush}, coupe non vérifiée au son"))
            continue
        check_span(label, wav, src_in, src_out, out)


def check_reused_footage(shots: list[dict], out: list[tuple]) -> None:
    """The same passage of a rush used twice. A warning only: a return can be deliberate."""
    spans = []
    for shot in shots:
        try:
            rush, src_in = source_of(shot["src"], shot["in"])
        except ValueError:  # a whole file (export, archive) is not a dated extract of a rush
            continue
        spans.append((shot["id"], rush, src_in, src_in + shot["dur"] * shot.get("rate", 1)))
    for index, (first, rush, start, end) in enumerate(spans):
        for second, other, other_start, other_end in spans[index + 1:]:
            shared = min(end, other_end) - max(start, other_start)
            if rush == other and shared > REUSE_MIN_S:
                out.append(("ATTENTION", 0, f"{first} et {second} : {shared:.2f} s communes du rush {rush}, même passage utilisé deux fois"))


def check_attention(plan: dict, shots: list[dict], out: list[tuple]) -> None:
    """Rules 14, 15, 17 (the creator, 8 November 2026): no long stretch without a voice, no unchosen music."""
    by_id = {s["id"]: s for s in shots}
    spoken = [(s["start"], s["start"] + s["dur"]) for s in shots if s.get("audio", True)]
    spoken += [(anchor_time(v, by_id), anchor_time(v, by_id) + v["dur"]) for v in plan.get("voice", []) if "ambiance" not in v["src"] and v["id"] != "musique"]
    reached = 0.0
    total = shots[-1]["start"] + shots[-1]["dur"]
    for start, end in sorted(spoken) + [(total, total)]:
        if start - reached > MAX_SILENT_S:
            why = justified_silence(plan, by_id, reached, start)
            if why:
                out.append(("ATTENTION", 17, f"{start - reached:.1f} s sans voix de {reached:.1f} à {start:.1f} s, justifié : {why}"))
            else:
                out.append(("ERREUR", 14, f"{start - reached:.1f} s sans voix de {reached:.1f} à {start:.1f} s : couper, ou choisir une phrase des rushs"))
        reached = max(reached, end)
    for s in shots:
        if ("ramp" in s or ACCELERATED.search(s["src"])) and "zoom" not in s and s["dur"] > MAX_WIDE_ACCELERATED_S:
            out.append(("ATTENTION", 14, f"{s['id']} : accéléré large de {s['dur']:.1f} s, sujet petit dans le cadre"))
    if any(v["id"] == "musique" for v in plan.get("voice", [])) and not plan.get("musique_choisie_par_le_createur"):
        out.append(("ERREUR", 15, "musique posée sans le choix du créateur"))
    check_accelerated(plan, shots, out)


def justified_silence(plan: dict, by_id: dict[str, dict], start: float, end: float) -> str:
    """Rule 17 says « plus de 4 s sans voix : à justifier ». A plan justifies a stretch with
    "silences_justifies": [{"de": <shot id>, "a": <shot id>, "raison": "…"}], from the start of the first shot to the
    end of the second (13 December 2026, variante lieu-d-art: the place breathes, its own sound, no speech).
    Returns the reason when one entry covers the whole stretch, else an empty string."""
    for entry in plan.get("silences_justifies", []):
        first, last = by_id.get(entry.get("de")), by_id.get(entry.get("a"))
        if first and last and entry.get("raison") and first["start"] <= start + 0.05 and end <= last["start"] + last["dur"] + 0.05:
            return entry["raison"]
    return ""


def is_accelerated(shot: dict) -> bool:
    return shot.get("rate", 1) > 1 or "ramp" in shot or bool(ACCELERATED.search(shot["src"]))


def check_accelerated(plan: dict, shots: list[dict], out: list[tuple]) -> None:
    """Rules 10 and 20 (chantier B5, 13 December 2026): no speed-up of the creator's gestures, none right after their words."""
    if plan.get("acceleres_valides"):   # a speed-up the creator asked for (a timelapse the creator chose), listed by shot id
        allowed = set(plan["acceleres_valides"])
    else:
        allowed = set()
    for previous, shot in zip([None] + shots[:-1], shots):
        if not is_accelerated(shot) or shot["id"] in allowed:
            continue
        out.append(("ATTENTION", 20, f"{shot['id']} : accéléré ; pas d'accéléré sur les gestes du créateur (« je ressemble à "
                                     "Charlie Chaplin »), sauf s'il l'a demandé (\"acceleres_valides\")"))
        if previous is not None and previous.get("audio", True) and not is_accelerated(previous):
            out.append(("ATTENTION", 10, f"{shot['id']} : accéléré juste après le plan parlé {previous['id']} ; un propos "
                                         "réfléchi ne se casse pas par un plan accéléré"))


def check_stability(project: Path, shots: list[dict], out: list[tuple]) -> None:
    """For edit_lint: each handheld shot measured with its current in/dur, and judged usable."""
    path = project / STABILITY_RESULTS
    results = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for shot in shots:
        if shot.get("grade") == "none" or "ramp" in shot:
            continue
        res = results.get(shot["id"])
        if not res or (res["src"], res["in"], res["dur"]) != (shot["src"], shot["in"], shot["dur"]):
            out.append(("ATTENTION", 0, f"{shot['id']} : stabilité non mesurée pour ce in/dur (tools/stability.py plan)"))
        elif res["verdict"] in ("à recouper", "à stabiliser"):
            edges = f", bord en mouvement : {' et '.join(res['bords_en_mouvement'])}" if res["bords_en_mouvement"] else ""
            out.append(("ATTENTION", 0, f"{shot['id']} : {res['verdict']} (tremblement p90 {res['tremblement_p90']} px{edges})"))


def lint(plan_path: Path) -> list[tuple]:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    project = plan_path.resolve().parent
    shots = place_shots(plan["shots"])
    words_dir = Path(plan.get("captions", {}).get("words_dir", ""))
    out: list[tuple] = []
    for shot in shots:
        if shot.get("audio", True) and shot.get("rate", 1) == 1:
            check_cut(shot, load_words(words_dir, source_of(shot["src"], shot["in"])[0]), out)
    check_sound_cuts(plan, shots, words_dir, out)
    check_captions(plan, shots, words_dir, out)
    check_structure(plan, shots, out)
    check_reused_footage(shots, out)
    check_attention(plan, shots, out)
    check_layout(plan, project, out)
    check_caption_rate(plan, shots, out)
    check_grade(plan, project, out)
    check_preset(project, shots, out)
    check_stability(project, shots, out)
    check_facts(plan, project, out)  # chronology, one work, reserved rushes, tone, context (tools/faits.py)
    try:  # needs numpy; the lint keeps working without it
        from opening_check import check_opening
        check_opening(project, plan, out)
    except ImportError as e:
        out.append(("ATTENTION", 0, f"ouverture : contrôle indisponible ({e})"))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    findings = lint(args.plan)
    for level, rule, msg in findings:
        logger.info(f"{level:9} {'règle ' + str(rule) if rule else 'contrôle':9} {msg}")
    errors = sum(1 for f in findings if f[0] == "ERREUR")
    logger.info(f"{args.plan} : {errors} erreur(s), {len(findings) - errors} attention(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
