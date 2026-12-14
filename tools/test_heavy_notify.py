"""Tests of the quiet Focus check of heavy_notify.py (no sound while Sleep or Do Not Disturb is on)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from heavy_notify import APPLE_EPOCH, quiet_focus

NOW = 1_797_000_000.0


def assertions(mode: str, end: float | None = None) -> dict:
    details = {"assertionDetailsModeIdentifier": mode}
    if end is not None:
        details["assertionDetailsUserVisibleEndDate"] = end - APPLE_EPOCH
    return {"data": [{"storeAssertionRecords": [{"assertionDetails": details}]}]}


class QuietFocusTest(unittest.TestCase):
    def check(self, content: dict | str) -> str | None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Assertions.json"
            path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
            return quiet_focus(NOW, path)

    def test_sleep_on(self) -> None:
        self.assertEqual(self.check(assertions("com.apple.sleep.sleep-mode", NOW + 3600)), "com.apple.sleep.sleep-mode")

    def test_sleep_past_its_end(self) -> None:
        self.assertIsNone(self.check(assertions("com.apple.sleep.sleep-mode", NOW - 60)))

    def test_work_focus_keeps_the_sound(self) -> None:
        self.assertIsNone(self.check(assertions("com.apple.focus.work")))

    def test_unreadable_file_keeps_the_sound(self) -> None:
        self.assertIsNone(self.check("pas du json"))
        self.assertIsNone(quiet_focus(NOW, Path("/nonexistent/Assertions.json")))


if __name__ == "__main__":
    unittest.main()
