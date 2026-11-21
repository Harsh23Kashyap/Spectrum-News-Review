"""Regression tests: concurrent_organize_database_articles must return
articles in input order.

Bug: results were appended in as_completed (completion) order, so article
order depended on per-article fetch/LLM latency. The reference numbering
([1], [2], ...) downstream follows this list, making citation order unstable
across identical runs.

Offline: organize_database_articles is monkeypatched; no network, no keys.
Run as `python3 test_concurrent_organize_order.py` or under pytest.
"""
import time
import unittest
from unittest import mock

import helper_functions as hf


def _fake_organize(article, user_query, return_timing=False):
    # Later input positions finish first, so completion order is the reverse
    # of input order: the exact shuffle the bug produced.
    position = article["pos"]
    time.sleep(max(0.0, (10 - position)) * 0.01)
    organized = {"title": article["title"], "pos": position}
    if return_timing:
        timing = {
            "parse_seconds": 0.01,
            "clean_seconds": 0.01,
            "summarize_seconds": 0.01,
            "merge_dedup_seconds": 0.0,
            "cache_hit": position % 2 == 0,
        }
        return organized, timing
    return organized


def _batch(n):
    return [{"title": "article-%d" % i, "pos": i} for i in range(n)]


class OrderPreserved(unittest.TestCase):
    def test_input_order_preserved(self):
        with mock.patch.object(hf, "organize_database_articles", side_effect=_fake_organize):
            out = hf.concurrent_organize_database_articles(_batch(8), "q")
        self.assertEqual([a["pos"] for a in out], list(range(8)))

    def test_input_order_preserved_with_timing(self):
        with mock.patch.object(hf, "organize_database_articles", side_effect=_fake_organize):
            out, diag = hf.concurrent_organize_database_articles(_batch(8), "q", True)
        self.assertEqual([a["pos"] for a in out], list(range(8)))

    def test_large_batch_order(self):
        with mock.patch.object(hf, "organize_database_articles", side_effect=_fake_organize):
            out = hf.concurrent_organize_database_articles(_batch(40), "q")
        self.assertEqual([a["pos"] for a in out], list(range(40)))

    def test_diagnostics_still_aggregated(self):
        with mock.patch.object(hf, "organize_database_articles", side_effect=_fake_organize):
            _out, diag = hf.concurrent_organize_database_articles(_batch(8), "q", True)
        self.assertEqual(diag["article_count"], 8)
        self.assertEqual(diag["processed_count"], 8)
        self.assertEqual(diag["error_count"], 0)
        self.assertEqual(diag["cache_hits"], 4)
        self.assertGreater(diag["substeps_seconds"]["parse_seconds"], 0.0)

    def test_failed_article_skipped_order_kept(self):
        def flaky(article, user_query, return_timing=False):
            if article["pos"] == 3:
                raise RuntimeError("boom")
            return _fake_organize(article, user_query, return_timing)
        with mock.patch.object(hf, "organize_database_articles", side_effect=flaky):
            out, diag = hf.concurrent_organize_database_articles(_batch(6), "q", True)
        self.assertEqual([a["pos"] for a in out], [0, 1, 2, 4, 5])
        self.assertEqual(diag["error_count"], 1)

    def test_all_fail_returns_empty(self):
        with mock.patch.object(hf, "organize_database_articles", side_effect=RuntimeError("x")):
            out = hf.concurrent_organize_database_articles(_batch(4), "q")
        self.assertEqual(out, [])

    def test_empty_input(self):
        self.assertEqual(hf.concurrent_organize_database_articles([], "q"), [])

    def test_empty_input_with_timing(self):
        out, diag = hf.concurrent_organize_database_articles([], "q", True)
        self.assertEqual(out, [])
        self.assertEqual(diag["article_count"], 0)

    def test_single_article(self):
        with mock.patch.object(hf, "organize_database_articles", side_effect=_fake_organize):
            out = hf.concurrent_organize_database_articles(_batch(1), "q")
        self.assertEqual([a["pos"] for a in out], [0])

    def test_duplicate_payloads_keep_positions(self):
        dup = [dict(_batch(2)[0]), dict(_batch(2)[0])]
        dup[1]["pos"] = 1
        with mock.patch.object(hf, "organize_database_articles", side_effect=_fake_organize):
            out = hf.concurrent_organize_database_articles(dup, "q")
        self.assertEqual([a["pos"] for a in out], [0, 1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
