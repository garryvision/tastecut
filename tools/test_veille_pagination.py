"""Test of veille_reels.fetch_account paging: Business Discovery gives an `after` cursor but never a `next` key."""

from __future__ import annotations

import unittest
from unittest import mock

import veille_reels as vr


def page(start: int, after: str | None) -> dict:
    data = [{"id": str(start + i), "media_product_type": "REELS"} for i in range(10)]
    return {"media": {"data": data, "paging": {"cursors": {"after": after}} if after else {}}}


class PaginationTest(unittest.TestCase):
    def test_follows_the_cursor_without_next(self) -> None:
        pages = {None: page(0, "a"), "a": page(10, "b"), "b": page(20, None)}
        with mock.patch.object(vr, "discovery_page", side_effect=lambda user, token, after: pages[after]):
            _, reels = vr.fetch_account("compte", "jeton")
        self.assertEqual(len(reels), 30)


class ReelKindTest(unittest.TestCase):
    def test_feed_videos_count_photos_do_not(self) -> None:
        self.assertTrue(vr.is_reel({"media_product_type": "REELS", "media_type": "VIDEO"}))
        self.assertTrue(vr.is_reel({"media_product_type": "FEED", "media_type": "VIDEO"}))
        self.assertFalse(vr.is_reel({"media_product_type": "FEED", "media_type": "CAROUSEL_ALBUM"}))
        self.assertFalse(vr.is_reel({"media_product_type": "FEED", "media_type": "IMAGE"}))


if __name__ == "__main__":
    unittest.main()
