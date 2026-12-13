# LUTs

This folder is empty on purpose: LUT files usually cannot be redistributed. `build_edit.py` copies it into each project (`assets/luts/`), so keep it, even empty.

- **Log footage** (DJI D-Log M, Apple Log, S-Log…): download the official conversion LUT from your camera maker and put it here. For DJI D-Log M, name it `dji-dlogm-709.cube`; `import_selects.py --dlogm` and `rush_proxy.py` use it.
- **A creative look**: put the `.cube` file here and name it in a look file (see `tools/templates/look-documentaire-v1.json`, key `lut`).
- **No LUT**: nothing to do. The shipped look `documentaire-v1` works without one: `"grade": {"look": "documentaire-v1", "adjust": {"exposure": 0.05}}` in `plan.json`.
