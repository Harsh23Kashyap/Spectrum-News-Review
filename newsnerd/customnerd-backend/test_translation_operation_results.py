"""Completed translations must not depend on surviving in a shared LRU cache."""
import importlib.util
import json
import os
from pathlib import Path
import socket
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('translation_results_under_test', Path(__file__).with_name('openai_translation.py'))
ot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ot)


class OperationResultsTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'NEWSNERD_TRANSLATION_MODEL': 'fixture-model'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.net = patch.object(socket.socket, 'connect', side_effect=AssertionError('Network forbidden'))
        self.net.start()
        self.addCleanup(self.net.stop)
        self.calls = []
        ot._cache.clear()
        for key in ot._usage:
            ot._usage[key] = 0

        def create(model, messages, response_format=None, **kwargs):
            self.calls.append(messages[-1]['content'])
            text = messages[-1]['content']
            content = json.dumps({'translations': ['translated:' + x for x in json.loads(text)['items']]}) if response_format else 'translated:' + text
            return NS(usage=NS(prompt_tokens=2, completion_tokens=1), choices=[NS(message=NS(content=content))])
        self.client = patch.object(ot, '_client', return_value=NS(chat=NS(completions=NS(create=create))))
        self.client.start()
        self.addCleanup(self.client.stop)

    def small_cache(self, count):
        p = patch.object(ot, 'MAX_CACHE', count)
        p.start()
        self.addCleanup(p.stop)

    def evict_after_put(self):
        original = ot.cache_put
        def put(*args, **kwargs):
            original(*args, **kwargs)
            # Deterministic interleaving of another request clearing/evicting
            # entries between this operation's insertion and result collection.
            with ot._cache_lock:
                ot._cache.clear()
        p = patch.object(ot, 'cache_put', put)
        p.start()
        self.addCleanup(p.stop)

    def test_batch_outgrows_lru(self):
        self.small_cache(1)
        self.assertEqual(ot.translate_batch(['a', 'b', 'c']), ['translated:a', 'translated:b', 'translated:c'])

    def test_batch_duplicates_survive_eviction(self):
        self.small_cache(1)
        self.assertEqual(ot.translate_batch(['a', 'b', 'a']), ['translated:a', 'translated:b', 'translated:a'])

    def test_batch_empty_neighbors_survive_eviction(self):
        self.small_cache(1)
        self.assertEqual(ot.translate_batch(['', 'a', ' ', 'b']), ['', 'translated:a', ' ', 'translated:b'])

    def test_queries_outgrow_lru(self):
        self.small_cache(1)
        self.assertEqual(ot.translate_queries(['a', 'b']), ['translated:a', 'translated:b'])

    def test_queries_duplicates_survive_eviction(self):
        self.small_cache(1)
        self.assertEqual(ot.translate_queries(['a', 'b', 'a']), ['translated:a', 'translated:b', 'translated:a'])

    def test_queries_empty_neighbors_survive_eviction(self):
        self.small_cache(1)
        self.assertEqual(ot.translate_queries([' ', 'a', '', 'b']), ['', 'translated:a', '', 'translated:b'])

    def test_batch_completed_result_survives_interleaved_eviction(self):
        self.evict_after_put()
        self.assertEqual(ot.translate_batch(['a']), ['translated:a'])

    def test_query_completed_result_survives_interleaved_eviction(self):
        self.evict_after_put()
        self.assertEqual(ot.translate_queries(['a']), ['translated:a'])

    def test_batch_existing_hit_survives_miss_eviction(self):
        self.small_cache(1)
        ot.cache_put('hit', 'auto', 'en', 'from-cache')
        self.assertEqual(ot.translate_batch(['hit', 'a', 'b']), ['from-cache', 'translated:a', 'translated:b'])

    def test_query_existing_hit_survives_miss_eviction(self):
        self.small_cache(1)
        ot.cache_put('hit', 'auto', 'query:en', 'from-cache')
        self.assertEqual(ot.translate_queries(['hit', 'a', 'b']), ['from-cache', 'translated:a', 'translated:b'])

    def test_batch_fallback_does_not_depend_on_cache(self):
        self.small_cache(1)
        with patch.object(ot, '_translate_chunk', return_value=None):
            self.assertEqual(ot.translate_batch(['a', 'b']), ['translated:a', 'translated:b'])
        self.assertEqual(len(self.calls), 2)

    def test_query_failure_retains_existing_hit(self):
        ot.cache_put('hit', 'auto', 'query:en', 'from-cache')
        with patch.object(ot, '_translate_chunk', return_value=None):
            self.assertEqual(ot.translate_queries(['hit', 'a']), ['from-cache', None])

    def test_batch_still_limits_lru(self):
        self.small_cache(2)
        ot.translate_batch(['a', 'b', 'c', 'd'])
        self.assertLessEqual(len(ot._cache), 2)

    def test_batch_same_input_is_only_requested_once(self):
        self.small_cache(1)
        ot.translate_batch(['a', 'b', 'a'])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(json.loads(self.calls[0])['items'], ['a', 'b'])

    def test_normal_same_model_reuses_cache(self):
        self.assertEqual(ot.translate_batch(['a']), ['translated:a'])
        self.assertEqual(ot.translate_batch(['a']), ['translated:a'])
        self.assertEqual(len(self.calls), 1)


if __name__ == '__main__':
    unittest.main()
