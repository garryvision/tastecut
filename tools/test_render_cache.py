"""Tests of render_cache.py (chantier A4, 13 December 2026): python3 -I tools/run_tests.py

A fake project in a temporary folder: same inputs reuse the render (also under another name), any changed input,
option or hand-made video forces a new render.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from render_cache import find, fingerprint, write_stamp  # noqa: E402

MTIME_STEP_S = 2   # file times are compared to the second


class RenderCacheTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name)
        (self.project / "assets/luts").mkdir(parents=True)
        (self.project / "renders").mkdir()
        (self.project / "assets/a.mp4").write_bytes(b"video a")
        (self.project / "assets/luts/look.cube").write_text("LUT 1")
        grading = "{&quot;lut&quot;:&quot;assets/luts/look.cube&quot;}"
        (self.project / "index.html").write_text(f'<video src="assets/a.mp4"></video><div data-x="{grading}"></div>')
        self.render = Path("renders/x-etalonne.mp4")
        (self.project / self.render).write_bytes(b"rendered")
        write_stamp(self.project / self.render, fingerprint(self.project))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def touch_later(self, path: Path, content: bytes) -> None:
        path.write_bytes(content)
        later = time.time() + MTIME_STEP_S
        os.utime(path, (later, later))

    def test_same_inputs_reuse_the_render(self) -> None:
        self.assertIsNotNone(find(self.project, self.render, ""))

    def test_reuse_under_another_name_clones_it(self) -> None:
        other = Path("renders/x-v02-etalonne.mp4")
        self.assertIsNotNone(find(self.project, other, ""))
        self.assertEqual((self.project / other).read_bytes(), b"rendered")

    def test_changed_asset_forces_a_render(self) -> None:
        self.touch_later(self.project / "assets/a.mp4", b"video a, recoupee")
        self.assertIsNone(find(self.project, self.render, ""))

    def test_changed_lut_inside_encoded_json_forces_a_render(self) -> None:
        self.touch_later(self.project / "assets/luts/look.cube", b"LUT 2, autre look")
        self.assertIsNone(find(self.project, self.render, ""))

    def test_changed_options_force_a_render(self) -> None:
        self.assertIsNone(find(self.project, self.render, "--gpu"))

    def test_video_rerendered_by_hand_is_not_trusted(self) -> None:
        self.touch_later(self.project / self.render, b"rendu a la main, autre contenu")
        self.assertIsNone(find(self.project, self.render, ""))


if __name__ == "__main__":
    unittest.main()
