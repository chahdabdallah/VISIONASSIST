import json
import unittest

from backend.scripts.ai_smoke_demo import render_answer


class AnswerValidationTests(unittest.TestCase):
    def response(self, fields):
        return {"response": json.dumps(fields)}

    def test_english_labels(self):
        answer = render_answer(self.response({
            "evidence": "TEST 27",
            "uncertainty": "Location unknown.",
        }), "en")
        self.assertEqual(
            answer,
            "Visible evidence: TEST 27\nUnknown or unverified: Location unknown.",
        )

    def test_french_labels(self):
        answer = render_answer(self.response({
            "evidence": "TEST 27",
            "uncertainty": "Lieu inconnu.",
        }), "fr")
        self.assertEqual(
            answer,
            "\u00c9l\u00e9ments visibles: TEST 27\nIncertitudes: Lieu inconnu.",
        )

    def test_malformed_json(self):
        with self.assertRaises(SystemExit):
            render_answer({"response": "not JSON"}, "en")

    def test_truncated_response(self):
        with self.assertRaises(SystemExit):
            render_answer({
                "response": "{}",
                "done_reason": "length",
            }, "en")

    def test_invalid_fields(self):
        cases = [
            {},
            {"evidence": "TEST 27"},
            {"evidence": "TEST 27", "uncertainty": ""},
            {"evidence": "TEST 27", "uncertainty": 123},
            {"evidence": "TEST 27", "uncertainty": "Unknown", "extra": True},
            [],
        ]
        for fields in cases:
            with self.subTest(fields=fields):
                with self.assertRaises(SystemExit):
                    render_answer(self.response(fields), "en")


if __name__ == "__main__":
    unittest.main()
