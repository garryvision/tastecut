"""Tests of rush_proxy.py --tout (2025 folders): which videos are taken and their rush ids, on a fake folder."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import rush_proxy


class AllVideosTest(unittest.TestCase):
    def test_select_every_video(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("IMG_1.MOV", "DJI_20250101100000_0003_D.MP4", "note.jpg", "._IMG_1.MOV",
                         "27-08-25/rush/IMG_9.MOV", "02-stop clients/0811 (1).mov"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(b"x")
            found, ids = rush_proxy.select(root, every=True)
            self.assertEqual(sorted(ids.values()), ["0003", "02-stop-clients-0811-1", "27-08-25-rush-IMG_9", "IMG_1"])
            only_mp4, _ = rush_proxy.select(root, every=False)
            self.assertEqual([p.name for p in only_mp4], ["DJI_20250101100000_0003_D.MP4"])


if __name__ == "__main__":
    unittest.main()
