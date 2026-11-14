import unittest
from unittest import mock

import helper_functions as h


class GroundNewsReachesCitations(unittest.TestCase):
    """The outlet rating attached at collection must survive the article-text step."""

    def test_reference_article_keeps_groundnews(self):
        rating = {"bias": "Lean Left", "factuality": "Very High", "source_url": "https://ground.news/interest/nbc-news"}
        article = {"title": "Israel orders lockdown", "url": "https://www.nbcnews.com/world/x", "source": "NBC News", "_groundnews": rating}
        with mock.patch.object(h, "url_to_summary", return_value=("full article text " * 50, "full_text")), \
             mock.patch.object(h, "_resolve_canonical_article_url", side_effect=lambda u: u):
            out = h.process_articles_by_url([article])
        self.assertEqual(out[0]["_groundnews"], rating)

    def test_citation_payload_carries_groundnews(self):
        rating = {"factuality": "High", "source_url": "https://ground.news/interest/al-jazeera"}
        art = {"title": "Lockdown ordered", "source": "Al Jazeera", "url": "https://www.aljazeera.com/news/x", "_groundnews": rating}
        answer = 'Fact [1].\n\nReferences:\n[1] "Lockdown ordered", Al Jazeera, 2026'
        with mock.patch.object(h, "_resolve_canonical_article_url", side_effect=lambda u: u), \
             mock.patch.object(h, "_extract_thumbnail_from_url", return_value=""), \
             mock.patch.object(h, "_resolve_article_page_from_search", return_value=""):
            cites = h.print_referenced_articles(answer, [art])
        self.assertEqual(cites[0]["_groundnews"]["factuality"], "High")


if __name__ == "__main__":
    unittest.main()
