# 0005. Name every select after a four-digit rush number

- **Status:** accepted
- **Date:** 2026-12-13

## Context

Selects encode their source start in their name so captions and checks can find the speech in rush time. Only DJI file names produced a readable number; phone and action-camera clips got names the tools could not parse, so they could not be captioned.

## Decision

`import_selects.py` names every select `<rush>-<start>-<end>.mp4`: the DJI number, else the last four digits ending the file name (`IMG_8111` → `8111`), else a stable number derived from the name. Word timestamps are stored as `<rush>.json`.

## Consequences

Any camera works with captions and cut checks. Two clips from different cameras could share a number in one project; the provenance file `assets/selects/selects.json` keeps the true source of each select.
