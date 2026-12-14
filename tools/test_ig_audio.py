"""Tests de tools/ig_audio.py : champs de publication (son, collaborateurs) et section de la note, sans réseau."""
from __future__ import annotations

import json
import unittest

import ig_audio


class PublishFieldsTest(unittest.TestCase):
    def test_empty_without_options(self) -> None:
        self.assertEqual(ig_audio.publish_fields(None, None, None, None), {})

    def test_audio_and_collaborators(self) -> None:
        fields = ig_audio.publish_fields("587784541076604", 25, 100, ["@a.friend.art"])
        self.assertEqual(json.loads(fields["audio_configuration"]),
                         {"audio_id": "587784541076604", "audio_volume": 25, "video_volume": 100})
        self.assertEqual(json.loads(fields["collaborators"]), ["a.friend.art"])

    def test_rejects_bad_values(self) -> None:
        bad_calls = [("12a", None, None, None), ("1", 0, None, None), ("1", None, 101, None),
                     (None, 20, None, None), (None, None, None, ["a", "b", "c", "d"]), (None, None, None, ["pas bon"])]
        for call in bad_calls:
            with self.subTest(call=call), self.assertRaises(ig_audio.AudioError):
                ig_audio.publish_fields(*call)


class SectionTest(unittest.TestCase):
    NOTE = "# Veille\n\n<!-- veille_reels:rapport:debut -->\nx\n<!-- veille_reels:rapport:fin -->\n\n## Fiches de structure\n"

    def test_inserted_before_fiches_then_replaced(self) -> None:
        once = ig_audio.with_section(self.NOTE, "liste A")
        self.assertLess(once.index(ig_audio.SECTION_TITLE), once.index("## Fiches de structure"))
        twice = ig_audio.with_section(once, "liste B")
        self.assertIn("liste B", twice)
        self.assertNotIn("liste A", twice)
        self.assertEqual(twice.count(ig_audio.SECTION_TITLE), 1)
        self.assertIn("<!-- veille_reels:rapport:debut -->\nx\n", twice)

    def test_seasonal_titles_removed(self) -> None:
        items = [{"title": "Vintage December"}, {"title": "Let It Snow, Let It Snow"}, {"title": "Deck The Halls (Jazz)"},
                 {"title": "Sand Drawing (Slowed + Reverb)", "display_artist": "Judah Earl"}]
        self.assertEqual([i["title"] for i in ig_audio.not_seasonal(items)], ["Sand Drawing (Slowed + Reverb)"])

    def test_table_escapes_pipes(self) -> None:
        table = ig_audio.trend_table([{"title": "A|B", "display_artist": "C", "duration_in_ms": 61500,
                                       "audio_id": "9", "on_platform_audio_preview_link": "https://x"}], "music")
        self.assertIn("| 1 | A/B | C | 62 s | `9` | [écouter](https://x) |", table)


if __name__ == "__main__":
    unittest.main()
