"""Regression tests for two collection-path bugs:

1. extra_sources.fetch_all: a single feed that hangs past `timeout` used to raise
   concurrent.futures.TimeoutError out of the as_completed loop, so the caller lost
   EVERY extra source (agentic_engine.augment then swallowed it and returned the base
   articles unchanged). Now the sweep keeps whatever finished and marks the rest.
2. free_news_sources._topic_matches: anchors were matched as plain substrings, so a
   short anchor like "us" (from a query about "US ...") matched inside "business",
   "Russia" or "status" and the entity gate became a no-op for US queries. Anchors now
   match on word boundaries.
"""
import time
import unittest
from unittest import mock

import extra_sources as es
import free_news_sources as fns


def _item(title, url=None, source="Test"):
    return dict(title=title, url=url or ("https://x.test/" + title.replace(" ", "-")), source=source,
                published="", summary="")


class FetchAllTimeout(unittest.TestCase):
    """Bug 1: one hanging feed must not discard the other sources' results."""

    def _run(self, feed_map, timeout=0.3):
        """feed_map: job-name prefix -> (delay, items). Monkeypatch every fetcher fetch_all submits."""
        def make(name):
            delay, items = feed_map[name]
            def fn(*a, **k):
                if delay:
                    time.sleep(delay)
                return list(items)
            return fn
        with mock.patch.object(es, "bbc_feed", make("bbc")), \
                mock.patch.object(es, "guardian_feed", make("guardian")), \
                mock.patch.object(es, "aljazeera", make("aljazeera")), \
                mock.patch.object(es, "npr", make("npr")), \
                mock.patch.object(es, "wikipedia_search", make("wikipedia")), \
                mock.patch("search_providers.search_all", lambda *a, **k: ([], {})):
            return es.fetch_all("q", ["world"], timeout=timeout)

    def _map(self, hang_feed, hang_items=None):
        m = {n: (0, [_item(n + " story")]) for n in ("bbc", "guardian", "aljazeera", "npr", "wikipedia")}
        m[hang_feed] = (5, hang_items if hang_items is not None else [_item(hang_feed + " late story")])
        return m

    def test_slow_feed_keeps_fast_results(self):
        got, errs = self._run(self._map("aljazeera"))
        self.assertIn("bbc story", {i["title"] for i in got})
        self.assertIn("guardian story", {i["title"] for i in got})

    def test_slow_feed_marked_timed_out(self):
        got, errs = self._run(self._map("npr"))
        self.assertEqual(errs.get("npr"), "TimeoutError")

    def test_slow_feed_items_dropped(self):
        got, errs = self._run(self._map("aljazeera"))
        self.assertNotIn("aljazeera late story", {i["title"] for i in got})

    def test_returns_promptly_without_waiting_for_straggler(self):
        start = time.time()
        self._run(self._map("aljazeera"), timeout=0.3)
        self.assertLess(time.time() - start, 4)

    def test_all_fast_no_errors(self):
        m = {n: (0, [_item(n + " story")]) for n in ("bbc", "guardian", "aljazeera", "npr", "wikipedia")}
        got, errs = self._run(m)
        self.assertEqual(errs, {})
        self.assertEqual(len(got), 5)

    def test_failing_feed_recorded_not_raised(self):
        def boom(*a, **k):
            raise ValueError("feed down")
        with mock.patch.object(es, "bbc_feed", boom), \
                mock.patch.object(es, "guardian_feed", lambda *a, **k: [_item("guardian story")]), \
                mock.patch.object(es, "aljazeera", lambda **k: []), \
                mock.patch.object(es, "npr", lambda **k: []), \
                mock.patch.object(es, "wikipedia_search", lambda *a, **k: []), \
                mock.patch("search_providers.search_all", lambda *a, **k: ([], {})):
            got, errs = es.fetch_all("q", ["world"], timeout=2)
        self.assertEqual(errs.get("bbc:world"), "ValueError")
        self.assertIn("guardian story", {i["title"] for i in got})

    def test_results_still_deduped(self):
        dup = _item("Same story", url="https://x.test/same")
        m = {n: (0, [dup]) for n in ("bbc", "guardian", "aljazeera", "npr", "wikipedia")}
        got, errs = self._run(m)
        self.assertEqual(len(got), 1)

    def test_augment_survives_slow_feed(self):
        """End-to-end: with the agentic engine on, a hanging feed no longer wipes the whole augmentation."""
        import agentic_engine as ae
        def make(name):
            def fn(*a, **k):
                if name == "aljazeera":
                    time.sleep(5)
                # Items share distinctive question words so they pass the relevance gate.
                return [dict(title="%s: senate vote fails in late session" % name, url="https://x.test/" + name,
                             source=name, published="", summary="senate vote fails")]
            return fn
        real_fetch_all = es.fetch_all
        with mock.patch.dict("os.environ", {"NEWSNERD_AGENTIC": "1"}), \
                mock.patch.object(es, "bbc_feed", make("bbc")), \
                mock.patch.object(es, "guardian_feed", make("guardian")), \
                mock.patch.object(es, "aljazeera", make("aljazeera")), \
                mock.patch.object(es, "npr", make("npr")), \
                mock.patch.object(es, "wikipedia_search", make("wikipedia")), \
                mock.patch("search_providers.search_all", lambda *a, **k: ([], {})), \
                mock.patch.object(es, "fetch_all", lambda *a, **k: real_fetch_all(*a, **dict(k, timeout=0.3))):
            out, rep = ae.augment("senate vote fails", [dict(title="Existing senate vote fails story", url="https://x.test/base",
                                                             source="CNN", summary="senate vote fails")], )
        self.assertTrue(rep["used"])
        self.assertGreaterEqual(rep["added"], 1)
        self.assertIn("https://x.test/base", {a["url"] for a in out})


class AnchorWordBoundary(unittest.TestCase):
    """Bug 2: short anchors must match as words, not substrings."""

    def test_us_anchor_does_not_match_russia(self):
        item = {"title_original": "Russia Ukraine talks stall again", "description_original": ""}
        self.assertFalse(fns._topic_matches(item, ["election", "results"], ["us"]))

    def test_us_anchor_does_not_match_business(self):
        item = {"title_original": "Business status update from the central bank", "description_original": ""}
        self.assertFalse(fns._topic_matches(item, ["election", "results"], ["us"]))

    def test_us_anchor_matches_us_as_word(self):
        item = {"title_original": "US election results: latest counts", "description_original": ""}
        self.assertTrue(fns._topic_matches(item, ["election", "results"], ["us"]))

    def test_anchor_case_insensitive_word_match(self):
        item = {"title_original": "Houston voters head to the polls", "description_original": ""}
        self.assertTrue(fns._topic_matches(item, ["election"], ["houston"]))

    def test_anchor_does_not_match_longer_word(self):
        item = {"title_original": "Houstonia plant fair opens", "description_original": ""}
        self.assertFalse(fns._topic_matches(item, ["gardening"], ["houston"]))

    def test_multiple_anchors_any_word_match_keeps(self):
        item = {"title_original": "NHL board meets over expansion fees", "description_original": ""}
        self.assertTrue(fns._topic_matches(item, ["expansion"], ["nhl", "houston"]))

    def test_multiword_anchor_phrase_still_matches(self):
        item = {"title_original": "New Delhi weather office issues alert", "description_original": ""}
        self.assertTrue(fns._topic_matches(item, ["alert"], ["new delhi"]))

    def test_special_regex_chars_in_anchor_are_escaped(self):
        item = {"title_original": "C++ standard committee meets", "description_original": ""}
        # Must not raise, and must match literally.
        self.assertTrue(fns._topic_matches(item, ["committee"], ["c++"]))
        self.assertFalse(fns._topic_matches({"title_original": "C standard committee meets", "description_original": ""},
                                            ["committee"], ["c++"]))

    def test_no_anchors_falls_back_to_two_terms_unchanged(self):
        item = {"title_original": "Climate report released today", "description_original": ""}
        self.assertTrue(fns._topic_matches(item, ["climate", "report"], []))
        self.assertFalse(fns._topic_matches({"title_original": "Climate news", "description_original": ""},
                                            ["climate", "report"], []))

    def test_collect_free_items_us_query_drops_russia_story(self):
        """Integration through collect_free_items: a US query no longer keeps a Russia story from topic feeds."""
        fns._cache.clear()
        def fake_extract(text, source, lang, factuality):
            return [{"title_original": t, "description_original": "", "url": "https://x.test/" + t.replace(" ", "-"),
                     "publishedAt": "", "source": source, "source_language": lang, "source_factuality": factuality,
                     "thumbnail_url": "", "image_url": "", "resolved_source_url": ""} for t in text.split("|") if t]
        def fake_get(url, **kw):
            r = mock.Mock(); r.text = "Russia Ukraine talks stall|US Senate passes budget bill"
            r.raise_for_status = lambda: None
            return r
        with mock.patch.object(fns, "_get", fake_get), mock.patch.object(fns, "gdelt", lambda q, d=7: []), \
                mock.patch.dict("os.environ", {"NEWSNERD_FREE_SOURCES": "1", "NEWSNERD_FREE_BING": "0", "NEWSNERD_FREE_HN": "0"}):
            items, stats = fns.collect_free_items(["US Senate budget bill"], fake_extract)
        titles = {i["title_original"] for i in items}
        self.assertIn("US Senate passes budget bill", titles)
        self.assertNotIn("Russia Ukraine talks stall", titles)


if __name__ == "__main__":
    unittest.main()
