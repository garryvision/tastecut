# Give feedback, and turn it into rules and checks

Your feedback is the only thing that teaches the system your taste. You do not need to know where anything lives: say it, the agent files it. This page shows what happens behind.

## 1. Say it, in your words

Watch the video and talk: what works, what bothers you, at which moment. The agent writes your exact words in the video's `REVIEW.md`, with the version, the moment, a verdict and the next correction:

| Verdict | Meaning |
| --- | --- |
| `valide` | Postable as it is |
| `correction` | A small change, same angle |
| `refaire` | The angle or the shots go back to orchestration |

A verdict other than `valide` names its cause: one or more feedback families (`--cause technique moment-mort`). `registre.py --causes` counts them, so you see which kind of refusal costs the most versions.

For a review session with several videos:

```bash
python3 -I tools/revue.py liste      # versions waiting for you
python3 -I tools/revue.py debut      # start the clock, open the first one
python3 -I tools/revue.py suivante   # next one
python3 -I tools/revue.py fin        # stop the clock: minutes per video, registry updated
python3 -I tools/revue.py transcrire <memo.m4a>   # a voice memo, transcribed locally
```

`tools/timeline_review.py` opens an editing table (the video above tracks of rectangles) when pointing at a moment is easier than describing it.

## 2. A remark that comes back becomes a rule

One remark corrects one video. The same remark on another video becomes a numbered rule in `profile/RULES.md`, with its reason and the video that taught it. The adversarial check reads these rules before every version you see. Untested stylistic ideas go under "Hypotheses", so the checker does not treat them as law.

## 3. A rule that can be measured becomes a check

If a rule can be measured on the plan or the media (a duration, a position, a level, a word boundary), it becomes a function in `tools/edit_lint.py`. A check appends a finding with its rule number:

```python
def check_my_rule(plan: dict, shots: list[dict], out: list[tuple]) -> None:
    """Rule 21: a talking shot lasts at least 2 s."""
    for shot in shots:
        if shot.get("note", "").startswith("parole") and shot["dur"] < 2.0:
            out.append(("ATTENTION", 21, f"{shot['id']}: talking shot of {shot['dur']:.1f} s"))
```

Then call it from `lint()`. Use `ERREUR` only for what must never reach you; `ATTENTION` asks the agent for a look. Ask the agent to write the check and a test for it.

## 4. Is it learning?

```bash
python3 -I tools/retours.py                 # every remark, sorted into families, counted by month
python3 -I tools/retours.py --famille gout  # the quotes of one family
python3 -I tools/registre.py                # rewrite the registry in ROADMAP.md
```

Two numbers matter: the share of first versions you could post (goal: one in two) and the versions per validated video (goal: two at most). A family of remarks that persists after its rule was written is a rule the agent does not apply: make it a check.

## Feedback by kind

| Kind | Typical remark | Where it ends |
| --- | --- | --- |
| Cut | "it jumps", "starts too late" | In/out points, rule 1 and 7, stability check |
| Rhythm | "too long", "a sentence on every shot" | Durations, silence check, rules 14, 15, 17 |
| Framing | "the canvas is cut" | Crop or layout, rule 2 |
| Sound | "too loud", "saturated", "the voice is buried" | Master options, `son` list, voice chain |
| Captions | "wrong word", "too fast" | `lexique.json`, caption speed check |
| Music | "no music" | Removed; the lint blocks music you did not choose |
| Kind of video | "this works", "this never works" | Preset status in `presets.json` |
| Taste | anything else | `REVIEW.md`, then a rule once it repeats |
