"""Tests of collection_inspiration.py: only the collection is read from the export, text repaired, neighbour score."""

from __future__ import annotations

import io
import json
import unittest
import zipfile

import collection_inspiration as ci


def post(code: str, user: str, caption: str) -> dict:
    return {"dict": [{"label": "URL", "value": f"https://www.instagram.com/reel/{code}/"},
                     {"label": "Caption", "value": caption}, {"label": "Title", "value": ""},
                     {"dict": [{"dict": [{"label": "Username", "value": user}, {"label": "Name", "value": user}],
                                "title": ""}], "title": "Owner"}], "title": ""}


def mojibake(text: str) -> str:
    return text.encode("utf-8").decode("latin-1")


def fake_export() -> zipfile.ZipFile:
    collections = [
        {"label_values": [{"label": "Name", "value": "Artworks"}, {"dict": [post("A1", "x", "autre")]}]},
        {"label_values": [{"label": "Name", "value": mojibake("Inspiration vidéo ")},
                          {"dict": [post("B1", "josie", mojibake("Peindre à l'aquarelle")), post("B2", "cj", "")]}]},
    ]
    saved = [{"timestamp": 1765000000, "label_values": [{"label": "URL", "value": "https://www.instagram.com/reel/B1/"}]}]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(ci.COLLECTIONS_FILE, json.dumps(collections))
        archive.writestr(ci.SAVED_FILE, json.dumps(saved))
        archive.writestr("your_instagram_activity/messages/inbox.json", "{}")
    return zipfile.ZipFile(io.BytesIO(buffer.getvalue()))


def reel(code: str, day: int, views: int) -> dict:
    return {"permalink": f"https://www.instagram.com/reel/{code}/", "timestamp": f"2026-01-{day:02d}T10:00:00+0000",
            "view_count": views}


class CollectionTest(unittest.TestCase):
    def test_reads_only_the_collection_and_repairs_text(self) -> None:
        archive = fake_export()
        posts = ci.read_collection(archive)
        self.assertEqual([(p["Username"], p["Caption"]) for p in posts], [("josie", "Peindre à l'aquarelle"), ("cj", "")])
        self.assertEqual(ci.save_dates(archive), {"B1": "2025-12-06"})

    def test_repair_leaves_clean_text(self) -> None:
        self.assertEqual(ci.repair("déjà propre"), "déjà propre")

    def test_score_against_neighbours(self) -> None:
        reels = [reel(f"N{i}", i, 100) for i in range(1, 21)] + [reel("T", 21, 1500)]
        result = ci.find_and_score("T", reels)
        self.assertEqual((result["score"], result["mediane"], result["lecture"]), (15.0, 100, "lisible"))

    def test_feed_typed_reel_compared_with_its_own_kind(self) -> None:
        photos = [{"permalink": f"https://www.instagram.com/p/P{i}/", "timestamp": f"2026-01-{i:02d}T09:00:00+0000",
                   "media_product_type": "FEED", "like_count": 5} for i in range(1, 21)]
        videos = [reel(f"N{i}", i, 100) | {"media_product_type": "FEED"} for i in range(1, 21)]
        target = reel("T", 21, 900) | {"media_product_type": "FEED"}
        result = ci.find_and_score("T", photos + videos + [target])
        self.assertEqual((result["score"], result["mediane"], result["type"]), (9.0, 100, "FEED"))

    def test_missing_or_thin_account(self) -> None:
        self.assertIn("introuvable", ci.find_and_score("T", [reel("N1", 1, 100)])["lecture"])
        self.assertEqual(ci.find_and_score("T", [reel("T", 2, 100), reel("N1", 1, 100)])["lecture"],
                         "trop peu de Reels autour")


if __name__ == "__main__":
    unittest.main()
