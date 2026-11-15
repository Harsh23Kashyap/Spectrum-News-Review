import importlib.util
import json
import os
from pathlib import Path
import socket
import types
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('ot', os.environ.get('TRANSLATION_MODULE', str(Path(__file__).with_name('openai_translation.py'))))
ot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ot)

class IntegrityTests(unittest.TestCase):
    def setUp(self):
        ot._cache.clear()
        self.calls = []
        self.reply = ''
        self.client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=self.create)))
        self.p = patch.object(ot, '_client', return_value=self.client)
        self.p.start()
        self.addCleanup(self.p.stop)
        self.net = patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden'))
        self.net.start()
        self.addCleanup(self.net.stop)
    def create(self, **kwargs):
        self.calls.append(kwargs)
        return types.SimpleNamespace(usage=None, choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=self.reply))])
    def check_rejected(self, original, altered):
        self.reply = altered
        self.assertIsNone(ot.translate_one(original, 'es', 'en'))
        self.assertIsNone(ot.cache_get(original, 'es', 'en', count=False))
        self.assertEqual(len(self.calls), 1)
    def test_batch_keeps_valid_neighbor_without_retry(self):
        self.reply = json.dumps({'translations':['Hello [9]', 'World [2]']})
        self.assertEqual(ot.translate_batch(['Hola [1]', 'Mundo [2]'], 'es', 'en'), [None, 'World [2]'])
        self.assertEqual(len(self.calls), 1)
    def test_invalid_batch_item_is_not_cached(self):
        self.reply = json.dumps({'translations':['Hello https://evil.invalid/a']})
        self.assertEqual(ot.translate_batch(['Hola https://source.invalid/a'], 'es', 'en'), [None])
        self.assertEqual(len(ot._cache),0)
        self.assertEqual(len(self.calls),1)
    def test_valid_translation_cached(self):
        self.reply = 'Hello [1] https://source.invalid/a?x=1&y=2'
        t='Hola [1] https://source.invalid/a?x=1&y=2'
        self.assertEqual(ot.translate_one(t),self.reply)
        self.assertEqual(ot.translate_one(t),self.reply)
        self.assertEqual(len(self.calls),1)
    def test_plain_text_translation(self):
        self.reply='Hello world'
        self.assertEqual(ot.translate_one('Hola mundo'), 'Hello world')
    def test_query_rewrite_unchanged(self):
        self.reply=json.dumps({'translations':['headline terms']})
        self.assertEqual(ot.translate_queries(['términos de titulares']),['headline terms'])

BAD = [
('deleted_citation','Hola [1]','Hello'),
('changed_citation','Hola [1]','Hello [2]'),
('added_citation','Hola','Hello [1]'),
('duplicated_citation','Hola [1]','Hello [1] [1]'),
('reordered_citations','Hola [1] mundo [2]','Hello [2] world [1]'),
('changed_group','Hola [1, 2]','Hello [1, 3]'),
('deleted_group','Hola [1, 2]','Hello [1]'),
('changed_range','Hola [1-3]','Hello [1-4]'),
('deleted_url','Hola https://source.invalid/a','Hello'),
('changed_host','Hola https://source.invalid/a','Hello https://other.invalid/a'),
('changed_path','Hola https://source.invalid/a','Hello https://source.invalid/b'),
('changed_query','Hola https://source.invalid/a?q=1','Hello https://source.invalid/a?q=2'),
('changed_fragment','Hola https://source.invalid/a#one','Hello https://source.invalid/a#two'),
('changed_scheme','Hola https://source.invalid/a','Hello http://source.invalid/a'),
('added_url','Hola','Hello https://other.invalid'),
('markdown_link_target','[Hola](https://source.invalid/a)','[Hello](https://other.invalid/a)'),
('repeated_url','Hola https://source.invalid/a','Hello https://source.invalid/a https://source.invalid/a'),
('encoded_path','Hola https://source.invalid/a%2Fb','Hello https://source.invalid/a/b')]
for name,original,altered in BAD:
    def test(self,o=original,a=altered): self.check_rejected(o,a)
    setattr(IntegrityTests,'test_'+name,test)
if __name__=='__main__':unittest.main()
