# 0004. Keep feedback word for word; a rule needs a repetition

- **Status:** accepted
- **Date:** 2026-10-26

## Context

Summarised feedback lost the part that mattered, and one-off remarks hardened into rules that did not hold on the next video.

## Decision

Every remark goes into the video's `REVIEW.md` as said, with the version, the moment and a verdict. A remark that comes back becomes a numbered rule in `profile/RULES.md`, with its reason. A rule that can be measured becomes a lint check. `retours.py` sorts remarks into families; `registre.py` measures first versions that could be posted.

## Consequences

Learning is visible: a family of remarks that persists after its rule was written is a rule nobody applies. The cost is discipline: writing the exact words at the moment they are said.
