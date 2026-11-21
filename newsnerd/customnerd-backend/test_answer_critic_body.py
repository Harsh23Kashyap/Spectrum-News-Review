"""Regression tests for answer_critic.check citation and number handling.

Bugs covered:
1. Reference-list inflation: a trailing "References:" section enumerates
   every source as "[n] outlet"; those markers were counted as citations, so
   a body with zero inline [n] markers escaped the no_citations check and
   every listed outlet looked cited.
2. Number formatting false positives: "1,000" in the answer vs "1000" in the
   source (or "3.50" vs "3.5") was flagged unsupported_number against a
   correct answer. Years like 1998 were flagged (only 20xx was exempt).

Offline: no network, no keys. Run `python3 test_answer_critic_body.py` or
under pytest.
"""
import unittest

import answer_critic as ac

PAD = "word " * 70


def _articles(summaries, source="Reuters"):
    return [{"source": source if i == 0 else "AP", "title": "", "summary": s, "text": ""}
            for i, s in enumerate(summaries)]


def _codes(issues):
    return [i["code"] for i in issues]


class ReferenceSectionExclusion(unittest.TestCase):
    def test_reference_list_does_not_count_as_citations(self):
        arts = _articles(["one", "two", "three"])
        answer = "Officials confirmed the details on Monday. " + PAD + "\n\nReferences:\n[1] Reuters\n[2] AP\n[3] BBC"
        self.assertIn("no_citations", _codes(ac.check(answer, arts, {"need": [], "verify": []})))

    def test_inline_citations_still_count(self):
        arts = _articles(["one", "two"])
        answer = "Officials confirmed [1] the details [2]. " + PAD + "\n\nReferences:\n[1] Reuters\n[2] AP"
        self.assertNotIn("no_citations", _codes(ac.check(answer, arts, {"need": [], "verify": []})))

    def test_reference_list_does_not_broaden_outlets(self):
        arts = _articles(["one", "two"])
        answer = "Only one outlet is used [1] and again [1]. " + PAD + "\n\nReferences:\n[1] Reuters\n[2] AP"
        codes = _codes(ac.check(answer, arts, {"need": [], "verify": []}))
        self.assertIn("thin_outlets", codes)

    def test_sources_heading_variant(self):
        arts = _articles(["one"])
        answer = "Body text without markers. " + PAD + "\n\nSources\n[1] Reuters"
        self.assertIn("no_citations", _codes(ac.check(answer, arts, {"need": [], "verify": []})))

    def test_answer_without_reference_section_unchanged(self):
        arts = _articles(["one"])
        answer = "Body text with a marker [1]. " + PAD
        self.assertEqual(ac._answer_body(answer), answer)


class NumberSupport(unittest.TestCase):
    def test_thousands_separator_not_flagged(self):
        arts = _articles(["Officials reported 1000 cases and 50 deaths.", "second"])
        answer = "Cases reached 1,000 across the region [1]. " + PAD
        codes = _codes(ac.check(answer, arts, {"need": [], "verify": ["numbers"]}))
        self.assertNotIn("unsupported_number", codes)

    def test_trailing_zero_decimal_not_flagged(self):
        arts = _articles(["Growth came in at 3.5 percent.", "second"])
        answer = "Growth reached 3.50 percent [1]. " + PAD
        codes = _codes(ac.check(answer, arts, {"need": [], "verify": ["numbers"]}))
        self.assertNotIn("unsupported_number", codes)

    def test_reversed_formatting_not_flagged(self):
        arts = _articles(["The tally was 1,250 events.", "second"])
        answer = "Organizers counted 1250 events [1]. " + PAD
        codes = _codes(ac.check(answer, arts, {"need": [], "verify": ["numbers"]}))
        self.assertNotIn("unsupported_number", codes)

    def test_truly_unsupported_number_still_flagged(self):
        arts = _articles(["Officials reported 1000 cases.", "second"])
        answer = "Cases reached 2,400 across the region [1]. " + PAD
        codes = _codes(ac.check(answer, arts, {"need": [], "verify": ["numbers"]}))
        self.assertIn("unsupported_number", codes)

    def test_1900s_years_exempt(self):
        arts = _articles(["Background on the conflict.", "second"])
        answer = "The accord dates to 1998 [1]. " + PAD
        codes = _codes(ac.check(answer, arts, {"need": [], "verify": ["numbers"]}))
        self.assertNotIn("unsupported_number", codes)

    def test_reference_list_numbers_ignored(self):
        arts = _articles(["The report spans 2019 to 2024.", "second"])
        answer = "The report covers recent years [1]. " + PAD + "\n\nReferences:\n[1] Reuters 9999 special bulletin"
        codes = _codes(ac.check(answer, arts, {"need": [], "verify": ["numbers"]}))
        self.assertNotIn("unsupported_number", codes)

    def test_normalize_helper(self):
        self.assertEqual(ac._normalize_numeric_token("1,000"), "1000")
        self.assertEqual(ac._normalize_numeric_token("3.50"), "3.5")
        self.assertIsNone(ac._normalize_numeric_token("abc"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
