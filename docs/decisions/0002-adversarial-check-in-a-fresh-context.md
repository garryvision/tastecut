# 0002. Check each edit with a fresh Claude that looks for reasons to reject

- **Status:** accepted
- **Date:** 2026-11-01

## Context

The agent that cut a video keeps the assumptions that produced its mistakes. Asking it to double-check is two optimists agreeing. The creator was finding the same kinds of mistakes again and again.

## Decision

`verify_edit.py` hands a fresh Claude only the plan, the render, frames at each cut, the lint output and `profile/RULES.md`, with one job: find the reasons to refuse this version. It may read and probe media; it repairs nothing.

## Consequences

Fewer obvious mistakes reach the creator. The verdict stays advisory until it is calibrated against the creator's own reviews; choices the creator made on purpose are recorded so the checker stops flagging them.
