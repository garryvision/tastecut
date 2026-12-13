# Create your own kinds of videos

A **preset** is a kind of video, triggered by what was filmed: "a strong sentence to camera", "a gesture then its result", "the steps of a work". It combines when to use it, a layout, a length and a structure. Presets are what the agent proposes when it reads a day of footage. They live in `tools/templates/presets.json`.

## See what exists

```bash
python3 -I tools/presets.py list    # triggers, layouts, length and status of every preset
python3 -I tools/presets.py bilan   # versions and postable first versions per preset
```

## Add one

Add an object to the `presets` list:

```json
{
 "id": "recipe-in-three-moves",
 "nom": "Recipe in three moves",
 "statut": "a_tester",
 "quand": "a dish made in front of the camera, with a visible start, a key gesture and the result",
 "a_verifier": "each step readable at phone size; the result shown whole",
 "mises_en_page": ["plein-9-16"],
 "plans": [3, 8],
 "duree_s": [12, 30],
 "structure": ["the raw ingredients", "the key gesture, in real time", "the finished dish, held 2 s"],
 "regles": ["no sped-up gesture", "the dish stays whole in the frame"],
 "variantes": []
}
```

| Field | Meaning |
| --- | --- |
| `quand` | What must have been filmed for this preset to apply. The agent matches it against the day. |
| `a_verifier` | What to check on the footage before choosing it |
| `mises_en_page` | Allowed layouts (see below) |
| `plans`, `duree_s` | Ranges of shots and seconds; leaving them is a warning, never a block |
| `structure`, `regles` | The shape of the video and its specific rules |
| `variantes` | Close ideas, each with its own `id`, `statut`, `quand` and `structure` |
| `statut` | `a_tester` (idea), `propose` (seen working, not confirmed), `valide` (confirmed by you), `a_coder` (needs code) |

Keep the catalogue short: past fifteen presets, merge close ideas into variants. Each video names its preset in the front matter of its `REVIEW.md` (`preset: recipe-in-three-moves`, or `aucun`), which is how `presets.py bilan` knows what each preset has given.

## Layouts

Layouts are listed in the same file under `mises_en_page`: `plein-9-16`, `plein-16-9`, `16-9-dans-9-16` (a landscape image kept whole in a vertical frame), `carnet-coins` (corner legends), `capsule` (three 16:9 windows stacked). A new layout is first an idea (`a_tester`), then `a_coder` until `tools/build_edit.py` knows how to draw it. Ask the agent to code it: the format specs and the dressing (`tools/habillage.py`) are the places to change.

## Dressing a video

Titles, impact words, inserts, frames and film burns are plan keys, not presets: see `docs/reference/plan-json.md`. A dressing you use on every video belongs in your preset's `structure` and `regles`.
