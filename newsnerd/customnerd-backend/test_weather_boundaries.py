from test_weather_day import fixed_clock
from datetime import datetime, timezone
from unittest.mock import patch
import live_sources as m
from test_live_sources import GEO_DELHI, FORECAST
from copy import deepcopy

def call(data):
    m._cache.clear()
    with patch.object(m, '_get_json', side_effect=[GEO_DELHI,data,{}]):
        return m.weather_items('Weather in Delhi tomorrow')

def test_unordered_daily_dates_use_target_date():
    data=deepcopy(FORECAST)
    for values in data['daily'].values(): values.reverse()
    item=call(data)[0]
    assert '2026-11-25' in item['summary']
    assert '9.1–23.4' in item['summary']

def test_missing_offset_abstains():
    data=deepcopy(FORECAST);del data['utc_offset_seconds']
    assert call(data)==[]

def test_stale_dates_abstain():
    data=deepcopy(FORECAST);data['daily']['time']=['2026-11-22','2026-11-23']
    assert call(data)==[]

def test_duplicate_dates_abstain():
    data=deepcopy(FORECAST);data['daily']['time']=['2026-11-25','2026-11-25']
    assert call(data)==[]

def test_midnight_revalidates_cache(fixed_clock):
    m._cache.clear()
    fixed_clock.instant=datetime(2026,11,24,18,29,59,tzinfo=timezone.utc)
    next_day=deepcopy(FORECAST);next_day['daily']['time']=['2026-11-25','2026-11-26']
    with patch.object(m,'_get_json',side_effect=[GEO_DELHI,FORECAST,GEO_DELHI,next_day]) as get:
        a=m.weather_items('Weather in Delhi tomorrow')
        fixed_clock.instant=datetime(2026,11,24,18,30,1,tzinfo=timezone.utc)
        b=m.weather_items('Weather in Delhi tomorrow')
    assert get.call_count==4
    assert '2026-11-25' in a[0]['summary']
    assert '2026-11-26' in b[0]['summary']
    assert not any(k.startswith('_weather_') for k in b[0])

def test_provider_day_not_utc_day(fixed_clock):
    fixed_clock.instant=datetime(2026,11,24,20,0,tzinfo=timezone.utc)
    data=deepcopy(FORECAST);data['daily']['time']=['2026-11-25','2026-11-26']
    assert '2026-11-26' in call(data)[0]['summary']

def test_unverifiable_fallback_not_cached():
    m._cache.clear()
    data={'current_condition':[{'temp_C':'14'}]}
    with patch.object(m,'_get_json',side_effect=[ValueError('offline'),data,ValueError('offline'),data]) as get:
        assert m.weather_items('Weather in Delhi today')
        assert m.weather_items('Weather in Delhi today')
    assert get.call_count==4
