#!/usr/bin/env python3
"""Run every test of tools/ (unittest, standard library only): python3 -I tools/run_tests.py [-v].

Tests: test_heavy.py (heavy-step queue), test_build_edit.py (build_edit and edit_lint on frozen templates),
test_ig_hebdo.py (weekly Instagram summary), test_shared_write.py (shared files written without loss),
test_heavy_notify.py (no notification sound during a quiet Focus).
Run before committing a change to a tool; UPDATE_GOLDEN=1 rewrites the references of test_build_edit.py.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent


def main() -> int:
    sys.path.insert(0, str(TOOLS))
    suite = unittest.defaultTestLoader.discover(str(TOOLS), pattern="test_*.py", top_level_dir=str(TOOLS))
    result = unittest.TextTestRunner(verbosity=2 if "-v" in sys.argv else 1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
