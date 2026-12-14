"""Tests of phrases_accroche.py: which phrases are sent to the model, exclusions, and how its answer is read."""

from __future__ import annotations

import unittest

import phrases_accroche as pa

RULES = {"jours": [{"jour": "2025-TIKTOK GROWTH", "raison": "t"}],
         "plages": [{"jour": "2026-10-27", "rushs": ["0047", "0094"], "raison": "t"}],
         "mots_exclus": [{"motif": "t-?shirt", "raison": "t"}]}


def words(text: str, start: float, step: float = 0.3, p: float = 0.9) -> list[dict]:
    out = []
    for i, token in enumerate(text.split()):
        out.append({"text": token, "start": start + i * step, "end": start + (i + 1) * step, "p": p})
    return out


class PhrasesTest(unittest.TestCase):
    def test_keeps_a_clear_short_phrase_with_its_neighbours(self) -> None:
        w = words("Bon on commence.", 0) + words("Je n'ai aucune idée de ce que je fais.", 3) + words("On y va.", 8)
        kept = pa.rush_phrases("2026-03-01", "0059", w, RULES)
        self.assertEqual([p["texte"] for p in kept], ["Je n'ai aucune idée de ce que je fais."])
        self.assertEqual(kept[0]["avant"], "Bon on commence.")
        self.assertEqual(kept[0]["apres"], "On y va.")
        self.assertEqual(kept[0]["id"], "2026-03-01/0059@3.0")

    def test_drops_badly_heard_and_too_long_phrases(self) -> None:
        mumbled = words("je sais pas trop quoi dire.", 0, p=0.2)
        too_long = words(" ".join(["mot"] * 40) + ".", 5)
        self.assertEqual(pa.rush_phrases("2026-03-01", "0001", mumbled + too_long, RULES), [])

    def test_exclusions(self) -> None:
        self.assertTrue(pa.excluded("2025-TIKTOK GROWTH", "0001", "texte", RULES))
        self.assertTrue(pa.excluded("2026-10-27", "0050", "texte", RULES))
        self.assertTrue(pa.excluded("2026-09-01", "0001", "le T-shirt est prêt", RULES))
        self.assertFalse(pa.excluded("2026-10-27", "0100", "texte", RULES))

    def test_answer_keeps_known_types_and_scores_from_three(self) -> None:
        batch = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        answer = ('{"phrases": [{"id": 1, "score": 5, "type": "aveu", "seule": true, "pourquoi": "x"},'
                  '{"id": 2, "score": 2, "type": "aveu", "seule": true},'
                  '{"id": 3, "score": 4, "type": "slogan", "seule": true},'
                  '{"id": 9, "score": 5, "type": "question", "seule": true}]}')
        kept = pa.parse_answer(answer, batch)
        self.assertEqual([(k["id"], k["score"], k["type"]) for k in kept], [("a", 5, "aveu")])

    def test_answer_followed_by_text(self) -> None:
        answer = '{"phrases": [{"id": 1, "score": 4, "type": "enjeu", "seule": true}]}\n{"note": "fin"}'
        self.assertEqual(len(pa.parse_answer(answer, [{"id": "a"}])), 1)


if __name__ == "__main__":
    unittest.main()
