from datetime import datetime, timezone
import pytest

@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    import live_sources
    import test_weather_day
    class Clock(datetime):
        instant = datetime(2026, 11, 24, 8, 0, tzinfo=timezone.utc)
        @classmethod
        def now(cls, tz=None):
            return cls.instant.astimezone(tz) if tz else cls.instant.replace(tzinfo=None)
    monkeypatch.setattr(live_sources, 'datetime', Clock)
    monkeypatch.setattr(test_weather_day.m, 'datetime', Clock)
    return Clock

import importlib.util, os, unittest
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('live_sources',os.environ.get('WEATHER_SOURCE',str(Path(__file__).with_name('live_sources.py'))));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
GEO={'results':[{'name':'Delhi','country':'India','latitude':28,'longitude':77}]}
def forecast():return {'utc_offset_seconds':19800,'current':{'temperature_2m':99,'weather_code':0},'daily':{'time':['2026-11-24','2026-11-25'],'temperature_2m_max':[100,21],'temperature_2m_min':[90,11],'precipitation_probability_max':[0,80],'weather_code':[0,63]}}
class WeatherDay(unittest.TestCase):
 def setUp(self):m._cache.clear()
 def call(self,data=None,q='Will it rain in Delhi tomorrow?'):
  with patch.object(m,'_get_json',side_effect=[GEO,data if data is not None else forecast()]):return m.weather_items(q)
 def test_tomorrow_not_current(self):
  item=self.call()[0];self.assertIn('2026-11-25',item['summary']);self.assertIn('11.0–21.0',item['summary']);self.assertNotIn('99',item['summary']);self.assertNotIn('Today',item['summary'])
 def test_today_current(self):self.assertIn('99',self.call(q='Weather in Delhi today')[0]['summary'])
 def test_day_caches_separate(self):
  with patch.object(m,'_get_json',side_effect=[GEO,forecast(),GEO,forecast()]) as get:
   a=m.weather_items('Weather in Delhi today');b=m.weather_items('Weather in Delhi tomorrow');self.assertNotEqual(a,b);self.assertEqual(get.call_count,4)
 def test_same_day_cached(self):
  with patch.object(m,'_get_json',side_effect=[GEO,forecast()]) as get:
   self.assertEqual(m.weather_items('Weather in Delhi tomorrow'),m.weather_items('Rain in Delhi tomorrow'));self.assertEqual(get.call_count,2)
 def test_missing_tomorrow_no_today(self):
  d=forecast();d['daily']={}
  with patch.object(m,'_get_json',side_effect=[GEO,d,{}]):self.assertEqual(m.weather_items('Weather in Delhi tomorrow'),[])
 def test_missing_current_no_zero(self):
  d=forecast();d['current']={}
  with patch.object(m,'_get_json',side_effect=[GEO,d,{}]):self.assertEqual(m.weather_items('Weather in Delhi today'),[])
 def test_missing_code_no_clear(self):
  d=forecast();del d['current']['weather_code'];self.assertNotIn('clear sky',self.call(d,q='Weather in Delhi today')[0]['summary'])
 def test_infinite_no_weather(self):
  d=forecast();d['current']['temperature_2m']=float('inf')
  with patch.object(m,'_get_json',side_effect=[GEO,d,{}]):self.assertEqual(m.weather_items('Weather in Delhi today'),[])
 def test_fallback_tomorrow_abstains_without_timezone(self):
  with patch.object(m,'_get_json',side_effect=[ValueError('offline'),{'current_condition':[{'temp_C':'99'}]}]):
   self.assertEqual(m.weather_items('Weather in Delhi tomorrow'),[])
 def test_disabled_no_call(self):
  with patch.dict(os.environ,{'NEWSNERD_LIVE_WEATHER':'0'}),patch.object(m,'_get_json') as get:self.assertEqual(m.weather_items('Weather in Delhi tomorrow'),[]);get.assert_not_called()
 def test_missing_place_no_call(self):
  with patch.object(m,'_get_json') as get:self.assertEqual(m.weather_items('Will it rain tomorrow?'),[]);get.assert_not_called()
for horizon in ['next week','this weekend','Monday','yesterday','2026-12-01','day after tomorrow']:
 def case(self,horizon=horizon):
  with patch.object(m,'_get_json') as get:self.assertEqual(m.weather_items('Weather in Delhi '+horizon),[]);get.assert_not_called()
 setattr(WeatherDay,'test_unsupported_'+horizon.replace(' ','_'),case)
if __name__=='__main__':unittest.main(verbosity=2)
