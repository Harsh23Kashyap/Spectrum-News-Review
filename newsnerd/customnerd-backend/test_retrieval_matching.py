"""Regression tests for retrieval matching and recency-window correctness.

Bugs covered:
1. Diacritic gap: queries typed without accents ("Bogota", "Sao Paulo",
   "Zurich") scored 0 against Spanish/Portuguese/French/German articles that
   carry the accents ("Bogotá", "São Paulo", "Zürich"), so relevant articles
   were dropped by the relevance filter. The same gap broke the LATAM intent
   score for articles about "México" and "Panamá".
2. Future dates: feeds with broken clocks stamp articles far in the future;
   max(0, ...) aging counted them as brand new, so they passed every recency
   window.
3. Date formats: "November 21, 2026" and "2026/11/21 ..." style feed dates
   parsed as None, so those articles were dropped as undated.

Offline: no network, no API keys. Run as `python3 test_retrieval_matching.py`
or under pytest.
"""
import unittest
from datetime import datetime, timedelta, timezone

import user_search_apis as usa


def _score(query, article_text):
    terms = usa._build_query_terms([query])
    return terms, usa._score_item_match(usa._normalize_text(article_text), terms)


class DiacriticMatching(unittest.TestCase):
    def test_unaccented_query_matches_accented_article(self):
        terms, (score, hs, _ls) = _score(
            "Bogota protests",
            "Miles marchan en Bogotá durante las protestas nacionales",
        )
        self.assertIn("bogota", terms)
        self.assertGreaterEqual(score, 1)
        self.assertGreaterEqual(hs, 1)

    def test_accented_query_matches_unaccented_article(self):
        _terms, (score, _hs, _ls) = _score(
            "São Paulo floods",
            "Sao Paulo declares emergency after record floods",
        )
        self.assertEqual(score, 3)

    def test_german_umlaut_both_directions(self):
        _t1, (s1, _h, _l) = _score("Zurich banking", "Zürich banking sector updates")
        _t2, (s2, _h2, _l2) = _score("Zürich banking", "Zurich banking sector updates")
        self.assertGreaterEqual(s1, 2)
        self.assertGreaterEqual(s2, 2)

    def test_spanish_enye(self):
        _terms, (score, _hs, _ls) = _score("el nino weather", "El Niño drives storms")
        self.assertGreaterEqual(score, 1)

    def test_filter_keeps_accented_article_for_unaccented_query(self):
        terms = usa._build_query_terms(["Bogota protests"])
        article = {"title_original": "Protestas en Bogotá", "description_original": "marchas"}
        text = usa._normalize_text("Protestas en Bogotá marchas")
        scored = [(article, *usa._score_item_match(text, terms))]
        self.assertEqual(len(usa._filter_scored_items(scored, terms)), 1)

    def test_cjk_matching_unchanged(self):
        terms = usa._build_query_terms(["経済 news"])
        self.assertIn("経済", terms)
        hit = usa._score_item_match(usa._normalize_text("日本の経済ニュース"), terms)
        miss = usa._score_item_match(usa._normalize_text("スポーツニュース"), terms)
        self.assertGreaterEqual(hit[0], 1)
        self.assertEqual(miss[0], 0)

    def test_cyrillic_stem_matching_unchanged(self):
        terms = usa._build_query_terms(["экономика"])
        hit = usa._score_item_match(usa._normalize_text("экономики страны"), terms)
        self.assertGreaterEqual(hit[0], 1)
        # Folding must not turn Cyrillic into something else entirely.
        self.assertEqual(usa._fold_latin_diacritics("экономика"), "экономика")

    def test_devanagari_tokens_preserved(self):
        # Folding must never strip Indic vowel signs; tokens stay intact.
        self.assertEqual(usa._fold_latin_diacritics("दिल्ली"), "दिल्ली")
        terms = usa._build_query_terms(["दिल्ली चुनाव"])
        hit = usa._score_item_match(usa._normalize_text("दिल्ली चुनाव नतीजे"), terms)
        self.assertGreaterEqual(hit[0], 1)

    def test_turkish_dotted_capital_i(self):
        _terms, (score, _hs, _ls) = _score("istanbul mayor", "İstanbul mayor race tightens")
        self.assertGreaterEqual(score, 2)

    def test_lam_score_for_accented_country_names(self):
        terms = usa._build_query_terms(["election"])
        _s, _h, latam = usa._score_item_match(usa._normalize_text("Elección en México: resultados"), terms)
        self.assertGreaterEqual(latam, 1)
        _s2, _h2, latam2 = usa._score_item_match(usa._normalize_text("Crisis en Panamá continúa"), terms)
        self.assertGreaterEqual(latam2, 1)

    def test_lam_filter_keeps_accented_latam_article(self):
        terms = usa._build_query_terms(["Mexico election"])
        article = {"title_original": "Elección en México: resultados", "description_original": ""}
        scored = [(article, *usa._score_item_match(usa._normalize_text("Elección en México: resultados"), terms))]
        kept = usa._filter_scored_items(scored, terms, requires_latam_match=True)
        self.assertEqual(len(kept), 1)


class RecencyWindow(unittest.TestCase):
    def test_far_future_article_dropped(self):
        future = (datetime.now(timezone.utc) + timedelta(days=400)).isoformat()
        kept, stats = usa._filter_articles_by_recency_window(
            [{"publishedAt": future, "title": "broken clock story"}],
            recency_days_max=2,
        )
        self.assertEqual(len(kept), 0)
        self.assertEqual(stats["missing_or_unparsed_count"], 1)

    def test_moderate_future_skew_still_accepted(self):
        # Real feeds can run ahead of UTC (up to UTC+14 plus drift).
        soon = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
        kept, _stats = usa._filter_articles_by_recency_window(
            [{"publishedAt": soon, "title": "fresh story"}],
            recency_days_max=2,
        )
        self.assertEqual(len(kept), 1)

    def test_normal_recent_article_kept(self):
        recent = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        kept, _stats = usa._filter_articles_by_recency_window(
            [{"publishedAt": recent, "title": "yesterday story"}],
            recency_days_max=2,
        )
        self.assertEqual(len(kept), 1)

    def test_old_article_still_dropped(self):
        old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        kept, stats = usa._filter_articles_by_recency_window(
            [{"publishedAt": old, "title": "old story"}],
            recency_days_max=2,
        )
        self.assertEqual(len(kept), 0)
        self.assertEqual(stats["too_old_count"], 1)

    def test_article_age_days_future_guard(self):
        future = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
        self.assertIsNone(usa._article_age_days(future))


class FeedDateFormats(unittest.TestCase):
    def test_full_month_name_us_order(self):
        dt = usa._parse_article_datetime("November 21, 2026")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day), (2026, 11, 21))

    def test_full_month_name_eu_order(self):
        dt = usa._parse_article_datetime("21 November 2026")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day), (2026, 11, 21))

    def test_slash_separated_datetime(self):
        dt = usa._parse_article_datetime("2026/11/21 13:06:08")
        self.assertIsNotNone(dt)
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour), (2026, 11, 21, 13))

    def test_garbage_still_unparseable(self):
        self.assertIsNone(usa._parse_article_datetime("not a date at all"))
        self.assertIsNone(usa._parse_article_datetime(""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
