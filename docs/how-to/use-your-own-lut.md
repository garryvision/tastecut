# Use your own LUTs and looks

Colour works in three layers, applied in this order:

1. **Log conversion** (only for log footage): turns flat log images into normal Rec.709, before anything else.
2. **Primary correction**, measured for each filming session: `grade.adjust` in `plan.json`.
3. **Look**, the same for every video of a profile: colour wheels, grain and an optional creative LUT, defined in a look file.

## Log footage (DJI D-Log M, Apple Log, S-Log…)

1. Download the official conversion LUT from your camera maker (a `.cube` file).
2. For DJI D-Log M, save it as `tools/templates/luts/dji-dlogm-709.cube`. `import_selects.py --dlogm` and `rush_proxy.py` apply it when they cut your selects and proxies.
3. For another log format, put its LUT in the same folder and ask the agent to point `--dlogm` at it (one constant, `DLOGM_LUT`, in `tools/import_selects.py` and `tools/rush_proxy.py`).

The lint warns when a select was not converted ("conversion D-Log M → Rec.709 non prouvée"). Ignore it for footage that was never log, such as most phone video.

## A creative look

A look file lives in `tools/templates/` and is named in the plan. The shipped one, `look-documentaire-v1.json`:

```json
{
 "adjust_delta": {"contrast": -0.08, "blacks": 0.05, "saturation": -0.06},
 "wheels": {
  "shadows": {"hue": 200, "amount": 0.05, "level": 0},
  "highlights": {"hue": 40, "amount": 0.03, "level": 0}
 },
 "details": {"grain": 0.1}
}
```

- `adjust_delta` is added to the session's primary correction; the other keys replace.
- `wheels` tint shadows and highlights (hue in degrees, amount from 0 to 1).
- `details.grain` adds film grain.
- To use a LUT, add `"lut": {"file": "my-look.cube", "intensity": 0.3}` and put `my-look.cube` in `tools/templates/luts/`. `build_edit.py` copies that folder into each project.

To make your own: copy the file to `look-<name>-v1.json`, change the values, then use it in a plan:

```json
"grade": {"look": "<name>-v1", "adjust": {"exposure": 0.08, "whites": 0.05}}
```

## Measuring the primary correction

Ask the agent to measure it on frames of the session: same paper or wall level from shot to shot, blacks drawn but not crushed, neutral skin, no tint forced on the work. The values go in `grade.adjust` for every video of that session. They are HyperFrames settings, not interchangeable with DaVinci Resolve values.

## Licences

Most commercial LUT packs forbid redistribution. Keep yours out of any public fork: `*.cube` files are ignored by Git in this repository.
