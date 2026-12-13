# 0003. One orchestration discussion, then one discussion per video

- **Status:** accepted
- **Date:** 2026-11-08

## Context

Editing several videos in one long conversation made every message more expensive, and the automatic summary of long conversations dropped details the next version needed.

## Decision

One discussion inventories the day, chooses the angles with the creator and writes one brief per video (`brief.py new`). Each video is then edited in its own fresh discussion, started from its brief.

## Consequences

Context stays small and focused. The brief must stand alone, so it carries the angle, the material and the traps. After three rejected versions, the angle goes back to orchestration instead of being corrected forever.
