"""Offline cache identity tests. Fake client only, no external calls."""
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
spec = importlib.util.spec_from_file_location('translation_cache_under_test', Path(__file__).with_name('openai_translation.py'))
ot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ot)

class ModelCacheTests(unittest.TestCase):

    def setUp(self):
        self.env = patch.dict(os.environ, {'NEWSNERD_TRANSLATION_MODEL': 'model-a'})
        self.env.start()
        self.addCleanup(self.env.stop)
        ot._cache.clear()
        for k in ot._usage:
            ot._usage[k] = 0
        self.calls = []
        self.change_during_call = False
        self.fail_batch = False

        def create(model, messages, response_format=None, **kwargs):
            self.calls.append(model)
            if self.change_during_call:
                os.environ['NEWSNERD_TRANSLATION_MODEL'] = 'model-b'
            if response_format and self.fail_batch:
                raise RuntimeError('fake malformed batch')
            value = messages[-1]['content']
            content = json.dumps({'translations': [model + ':' + x for x in json.loads(value)['items']]}) if response_format else model + ':' + value
            return NS(usage=NS(prompt_tokens=2, completion_tokens=1), choices=[NS(message=NS(content=content))])
        self.client = patch.object(ot, '_client', return_value=NS(chat=NS(completions=NS(create=create))))
        self.client.start()
        self.addCleanup(self.client.stop)

    def switch(self):
        os.environ['NEWSNERD_TRANSLATION_MODEL'] = 'model-b'

    def test_single_model_switch_misses(self):
        self.assertEqual(ot.translate_one('hola'), 'model-a:hola')
        self.switch()
        self.assertEqual(ot.translate_one('hola'), 'model-b:hola')

    def test_batch_model_switch_misses(self):
        self.assertEqual(ot.translate_batch(['hola']), ['model-a:hola'])
        self.switch()
        self.assertEqual(ot.translate_batch(['hola']), ['model-b:hola'])

    def test_query_model_switch_misses(self):
        self.assertEqual(ot.translate_queries(['hola']), ['model-a:hola'])
        self.switch()
        self.assertEqual(ot.translate_queries(['hola']), ['model-b:hola'])

    def test_single_same_model_reuses(self):
        ot.translate_one('hola')
        ot.translate_one('hola')
        self.assertEqual(self.calls, ['model-a'])

    def test_batch_same_model_reuses(self):
        ot.translate_batch(['hola'])
        ot.translate_batch(['hola'])
        self.assertEqual(self.calls, ['model-a'])

    def test_query_same_model_reuses(self):
        ot.translate_queries(['hola'])
        ot.translate_queries(['hola'])
        self.assertEqual(self.calls, ['model-a'])

    def test_switch_back_reuses_original_model(self):
        ot.translate_one('hola')
        self.switch()
        ot.translate_one('hola')
        os.environ['NEWSNERD_TRANSLATION_MODEL'] = 'model-a'
        self.assertEqual(ot.translate_one('hola'), 'model-a:hola')
        self.assertEqual(len(self.calls), 2)

    def test_direct_cache_is_model_scoped(self):
        ot.cache_put('hola', 'es', 'en', 'A')
        self.switch()
        self.assertIsNone(ot.cache_get('hola', 'es', 'en'))

    def test_source_identity_unchanged(self):
        ot.translate_one('hola', 'es')
        ot.translate_one('hola', 'fr')
        self.assertEqual(len(self.calls), 2)

    def test_target_identity_unchanged(self):
        ot.translate_one('hola', 'es', 'en')
        ot.translate_one('hola', 'es', 'fr')
        self.assertEqual(len(self.calls), 2)

    def test_query_and_prose_do_not_collide(self):
        ot.translate_one('hola')
        ot.translate_queries(['hola'])
        self.assertEqual(len(self.calls), 2)

    def test_blank_model_uses_default(self):
        os.environ['NEWSNERD_TRANSLATION_MODEL'] = ' '
        ot.translate_one('hola')
        os.environ.pop('NEWSNERD_TRANSLATION_MODEL')
        ot.translate_one('hola')
        self.assertEqual(self.calls, [ot.DEFAULT_MODEL])

    def test_single_inflight_result_not_stored_under_new_model(self):
        self.change_during_call = True
        ot.translate_one('hola')
        self.change_during_call = False
        self.assertEqual(ot.translate_one('hola'), 'model-b:hola')
        self.assertEqual(self.calls, ['model-a', 'model-b'])

    def test_batch_inflight_result_not_stored_under_new_model(self):
        self.change_during_call = True
        self.assertEqual(ot.translate_batch(['hola']), ['model-a:hola'])
        self.change_during_call = False
        self.assertEqual(ot.translate_batch(['hola']), ['model-b:hola'])

    def test_query_inflight_result_not_stored_under_new_model(self):
        self.change_during_call = True
        self.assertEqual(ot.translate_queries(['hola']), ['model-a:hola'])
        self.change_during_call = False
        self.assertEqual(ot.translate_queries(['hola']), ['model-b:hola'])

    def test_batch_single_fallback_keeps_captured_model(self):
        self.fail_batch = True
        self.change_during_call = True
        self.assertEqual(ot.translate_batch(['hola', 'adios']), ['model-a:hola', 'model-a:adios'])
        self.assertEqual(self.calls, ['model-a'] * 3)

    def test_empty_inputs_do_not_call_provider(self):
        self.assertEqual(ot.translate_one(' '), ' ')
        self.assertEqual(ot.translate_batch(['']), [''])
        self.assertEqual(ot.translate_queries(['']), [''])
        self.assertEqual(self.calls, [])
if __name__ == '__main__':
    unittest.main()
