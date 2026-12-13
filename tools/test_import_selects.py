"""Select names from any camera must be readable by build_edit.py (13 December 2026).

    python3 -I tools/run_tests.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_edit import SELECT_NAME  # noqa: E402
from import_selects import rush_id  # noqa: E402


class RushIdTest(unittest.TestCase):
    def test_dji(self) -> None:
        self.assertEqual(rush_id("DJI_20260427121749_0002_D"), "0002")

    def test_phone_and_action_cameras(self) -> None:
        self.assertEqual(rush_id("IMG_8111"), "8111")
        self.assertEqual(rush_id("GX010758"), "0758")

    def test_any_name_gets_a_stable_number(self) -> None:
        name = "ScreenRecording_12-05-2026 18-50-46_1"
        self.assertRegex(rush_id(name), r"^\d{4}$")
        self.assertEqual(rush_id(name), rush_id(name))

    def test_build_edit_reads_the_name(self) -> None:
        for stem in ("DJI_20260427121749_0002_D", "IMG_8111", "vidéo du lac"):
            match = SELECT_NAME.match(f"{rush_id(stem)}-1.5-6.mp4")
            self.assertIsNotNone(match, stem)
            self.assertEqual(match.group(2), "1.5")


if __name__ == "__main__":
    unittest.main()
