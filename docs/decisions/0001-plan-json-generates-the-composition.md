# 0001. Plan the edit in JSON, generate the HTML

- **Status:** accepted
- **Date:** 2026-10-30

## Context

Edits were first written by hand as HyperFrames HTML. Every version drifted a little: positions, caption styles and start times were retyped, and two versions of the same idea could not be compared.

## Decision

The agent writes `plan.json` (shots, captions, cards, legends, grade); `build_edit.py` generates `index.html`. Start times are computed from durations and snapped to the frame grid. Format specs live in one place.

## Consequences

Edits are reproducible and testable: three validated videos were regenerated from their plans and matched the approved renders frame by frame (SSIM 0.977 to 1.000). A new visual idea now needs code in `build_edit.py` before it can be used, which is a deliberate brake.
