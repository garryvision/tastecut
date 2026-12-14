"""Tests of journee_usages: archive dates in the creator's titles, days of a montage from its selects."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import journee_usages as ju


class ArchiveDates(unittest.TestCase):
    def test_title_formats(self) -> None:
        self.assertEqual(ju.archive_day("22 avril"), "2026-04-22")
        self.assertEqual(ju.archive_day("09 AVRIL"), "2026-04-09")
        self.assertEqual(ju.archive_day("01 MARS"), "2026-03-01")
        self.assertEqual(ju.archive_day("06/02"), "2026-02-06", "jour/mois")
        self.assertEqual(ju.archive_day("02/25"), "2026-02-25", "mois/jour quand le second nombre dépasse 12")
        self.assertIsNone(ju.archive_day("Atelier"))

    def test_rows_of_the_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            note = Path(tmp) / "stats.md"
            note.write_text("| 2026-08-04 | [ARCHIVE du 22 avril](https://www.instagram.com/reel/A/) | 1 |\n"
                            "| 2026-08-05 | [ARCHIVE 22 avril](https://www.instagram.com/reel/B/) | 1 |\n"
                            "| 2026-04-17 | [ARCHIVE Atelier 06/02](https://www.instagram.com/reel/C/) | 1 |\n", encoding="utf-8")
            found = ju.archives_by_day(note)
        self.assertEqual(found["2026-04-22"], ["https://www.instagram.com/reel/A/", "https://www.instagram.com/reel/B/"])
        self.assertEqual(found["2026-02-06"], ["https://www.instagram.com/reel/C/"])


class MontageDays(unittest.TestCase):
    def test_folder_date_and_selects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "2026-07-01-porte"
            (folder / "assets" / "selects").mkdir(parents=True)
            raw = "/Volumes/D/2. CASQUETTES/CONTENT/01_RAW/2026/07/07_05/DJI_20260705_0015_D.MP4"
            (folder / "assets" / "selects" / "selects.json").write_text(json.dumps([{"source": raw}]), encoding="utf-8")
            (folder / "BRIEF.md").write_text("# Brief", encoding="utf-8")
            self.assertEqual(ju.days_of(folder), {"2026-07-01", "2026-07-05"})
            self.assertEqual(ju.status_of(folder), "brief")


if __name__ == "__main__":
    unittest.main()
