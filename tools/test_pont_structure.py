"""Tests of pont_structure.py: reading a fiche and grouping phrases and moments of one day into units."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pont_structure as ps

FICHE = """---
id: x-1
preset_compatible: recit-voix-sur-gestes
---

# Titre

| Champ | Observé |

## Proposition du pont (à ne pas envoyer)

ma proposition

## Refaire avec l'atelier

piste

> [!quote]- Légende et transcription
> texte externe à ne pas envoyer
"""


def moment(day: str, rush: str, ouv: int, corps: int) -> dict:
    return {"jour": day, "rush": rush, "debut": 1.0, "fin": 2.0, "id": f"{day}/{rush}@1.0", "ouverture": ouv,
            "corps": corps, "action": "geste"}


class PontTest(unittest.TestCase):
    def test_fiche_without_its_quoted_transcript(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x-1.md"
            path.write_text(FICHE, encoding="utf-8")
            fields, body = ps.fiche_text(path)
        self.assertEqual(fields["preset_compatible"], "recit-voix-sur-gestes")
        self.assertIn("# Titre", body)
        self.assertNotIn("texte externe", body)
        self.assertNotIn("ma proposition", body)
        self.assertIn("## Refaire avec l'atelier", body)

    def test_units_keep_days_with_a_phrase_and_moments_best_first(self) -> None:
        phrases = [{"jour": "2026-03-20", "id": "a"}, {"jour": "2026-03-01", "id": "b"}, {"jour": "2026-05-05", "id": "c"}]
        moments = [moment("2026-03-20", "0001", 4, 4), moment("2026-03-01", "0002", 5, 5),
                   moment("2026-03-01", "0003", 4, 0), moment("2026-06-01", "0004", 5, 5)]
        result = ps.units(phrases, moments)
        self.assertEqual([day for day, _, _ in result], ["2026-03-01", "2026-03-20"])
        self.assertEqual([p["id"] for p in result[0][1]], ["b"])
        self.assertEqual(len(result[0][2]), 2)


if __name__ == "__main__":
    unittest.main()
