import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location('preview', Path(__file__).with_name('locale_feed_preview.py'))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def record(**changes):
    item = dict(url='https://example.test/news', title='Saved headline', source='Test outlet', source_language='en', source_factuality='high')
    item.update(changes)
    return ('run.json', {'result': {'citations_obj': [item]}})


class PreviewTests(unittest.TestCase):
    def test_url_https(self): self.assertEqual(p.safe_url('https://example.test/a'), 'https://example.test/a')
    def test_url_fragment_removed(self): self.assertEqual(p.safe_url('https://example.test/a#one'), 'https://example.test/a')
    def test_url_query_kept(self): self.assertEqual(p.safe_url('https://example.test/a?q=1'), 'https://example.test/a?q=1')
    def test_javascript_rejected(self): self.assertEqual(p.safe_url('javascript:alert(1)'), '')
    def test_data_rejected(self): self.assertEqual(p.safe_url('data:text/html,test'), '')
    def test_credentials_rejected(self): self.assertEqual(p.safe_url('https://a:b@example.test/'), '')
    def test_whitespace_rejected(self): self.assertEqual(p.safe_url('https://example.test/a\nb'), '')
    def test_invalid_port_rejected(self): self.assertEqual(p.safe_url('https://example.test:no/'), '')
    def test_scalar_record(self): self.assertEqual(p.normalize([('x', None)])['rejected'], 1)
    def test_bad_citations_shape(self): self.assertEqual(p.normalize([('x', {'citations_obj': {}})])['rejected'], 1)
    def test_invalid_items_counted(self): self.assertEqual(p.normalize([('x', {'citations_obj': [None, {'url': 'bad'}]})])['rejected'], 2)
    def test_locale_never_inferred(self): self.assertEqual(p.normalize([record(source='Mexico Spanish News', source_language='es')])['items'][0]['locale'], p.UNMAPPED)
    def test_mapping_needs_evidence(self): self.assertEqual(p.normalize([record()], {'example.test': {'label': 'Testland'}})['items'][0]['locale'], p.UNMAPPED)
    def test_explicit_mapping(self): self.assertEqual(p.normalize([record()], {'example.test': {'label': 'Testland', 'evidence_url': 'https://example.test/about'}})['items'][0]['locale'], 'Testland')
    def test_mapping_wrong_host(self): self.assertEqual(p.normalize([record()], {'other.test': {'label': 'Other', 'evidence_url': 'https://other.test/about'}})['items'][0]['locale'], p.UNMAPPED)
    def test_unknown_not_mixed(self): self.assertEqual(p.normalize([record(source_factuality='unknown')])['items'][0]['factuality'], 'unknown')
    def test_unrecognized_rating_unknown(self): self.assertEqual(p.normalize([record(source_factuality='totally reliable')])['items'][0]['factuality'], 'unknown')
    def test_mixed_kept(self): self.assertEqual(p.normalize([record(source_factuality='Mixed')])['items'][0]['factuality'], 'mixed')
    def test_visits_not_run_filter(self):
        origin, d = record(); d['result']['readership_min_daily'] = 1000000
        self.assertIsNone(p.normalize([(origin,d)])['items'][0]['daily_visits'])
    def test_nonfinite_visits(self): self.assertIsNone(p.normalize([record(daily_visits_snapshot=float('nan'))])['items'][0]['daily_visits'])
    def test_bool_visits(self): self.assertIsNone(p.normalize([record(daily_visits_snapshot=True)])['items'][0]['daily_visits'])
    def test_visits_zero(self): self.assertEqual(p.normalize([record(daily_visits_snapshot=0)])['items'][0]['daily_visits'], 0)
    def test_dedup_keeps_provenance(self):
        a = record(); b = ('two.json', a[1]); result = p.normalize([a,b,a])['items']
        self.assertEqual(len(result), 1); self.assertEqual(result[0]['saved_in'], ['run.json','two.json'])
    def test_query_variants_not_collapsed(self): self.assertEqual(len(p.normalize([record(url='https://example.test/a?q=1'),record(url='https://example.test/a?q=2')])['items']), 2)
    def test_escaping_script_breakout(self):
        page = p.render(p.normalize([record(title='</script><img src=x onerror=alert(1)>')]))
        self.assertNotIn('</script><img', page); self.assertIn('\\u003c/script', page)
    def test_empty(self): self.assertEqual(p.normalize([])['items'], [])
    def test_order_preserved(self): self.assertEqual([i['number'] for i in p.normalize([record(url='https://b.test'),record(url='https://a.test')])['items']], [1,2])
    def test_zip_reads_without_extracting(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'a.zip'
            with zipfile.ZipFile(path,'w') as z: z.writestr('../outside.json', json.dumps(record()[1]))
            self.assertEqual(len(p.load_records([path])),1)
            self.assertFalse((Path(root)/'outside.json').exists())
    def test_oversize_zip_member(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'large.zip'
            with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z: z.writestr('large.json', b' '* (p.MAX_BYTES+1))
            with self.assertRaises(ValueError): p.load_records([path])
    def test_mapping_bad_evidence_rejected(self): self.assertEqual(p.normalize([record()], {'example.test': {'label': 'X','evidence_url':'javascript:alert(1)'}})['items'][0]['locale'], p.UNMAPPED)

if __name__ == '__main__': unittest.main()
