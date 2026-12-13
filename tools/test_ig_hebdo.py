"""Tests du bilan hebdomadaire : /usr/bin/python3 -I -m unittest discover -s tools -p 'test_ig_hebdo.py'."""
from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ig_hebdo  # noqa: E402
import ig_hebdo_data as data  # noqa: E402


def snap(moment: str, media: str, published: str, views: int) -> dict[str, str]:
    return {"releve": moment, "media_id": media, "publie_le": published, "vues": str(views),
            "lien": f"https://x/{media}", "titre": f"Reel {media}"}


SOURCES = data.Sources(
    snapshots=[snap("2026-11-15T09:00", "old", "2026-10-01", 100), snap("2026-11-15T09:00", "gone", "2026-09-01", 50),
               snap("2026-11-22T09:00", "old", "2026-10-01", 160), snap("2026-11-22T09:00", "new", "2026-11-18", 300)],
    days=[{"jour": "2026-11-16", "abonnes_gagnes": "1", "portee": "40"}, {"jour": "2026-11-17", "abonnes_gagnes": "0", "portee": "60"}],
    followers=[{"jour": "2026-11-15", "abonnes": "1000"}, {"jour": "2026-11-22", "abonnes": "1003"}],
    follows=[{"jour": "2026-11-16", "gagnes": "4", "partis": "1"}],
    publications=[{"lien": "https://x/new", "etat": "essai"}])


class LastSundayTest(unittest.TestCase):
    def test_sunday_is_itself_and_monday_points_back(self) -> None:
        self.assertEqual(ig_hebdo.last_sunday(date(2026, 11, 22)), date(2026, 11, 22))
        self.assertEqual(ig_hebdo.last_sunday(date(2026, 11, 24)), date(2026, 11, 22))


class WeekTest(unittest.TestCase):
    def setUp(self) -> None:
        self.week = data.compute_week(SOURCES, date(2026, 11, 22))

    def test_views_gained_counts_new_and_old_reels(self) -> None:
        self.assertEqual(self.week.views_gained, 360)
        self.assertEqual([reel["gagnees"] for reel in self.week.reels], [300, 60])

    def test_reel_without_end_value_is_excluded_not_zero(self) -> None:
        self.assertEqual(self.week.unmeasured, 1)

    def test_account_figures(self) -> None:
        self.assertEqual((self.week.followers_start, self.week.followers_end), (1000, 1003))
        self.assertEqual((self.week.gained, self.week.lost, self.week.reach), (4, 1, 100))

    def test_render_states_new_reel_share(self) -> None:
        text = ig_hebdo.render(self.week, [], date(2026, 11, 22))
        self.assertIn("83 % des vues gagnées", text)
        self.assertIn("| essai |", text)


if __name__ == "__main__":
    unittest.main()
