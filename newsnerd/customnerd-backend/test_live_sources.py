from test_weather_day import fixed_clock
"""Tests for live_sources: keyless live data (weather, sports scores) for intent-routed questions.
All HTTP is mocked; integration points (free_news_sources, agentic_engine) are covered at the end."""
import os
import unittest
from unittest import mock

import live_sources as ls


GEO_DELHI = {"results": [{"name": "Delhi", "country": "India", "latitude": 28.65, "longitude": 77.23}]}
FORECAST = {"utc_offset_seconds":19800,"current": {"temperature_2m": 14.2, "relative_humidity_2m": 60, "apparent_temperature": 12.0,
                        "precipitation": 0.0, "weather_code": 0, "wind_speed_10m": 9.5},
            "daily": {"time":["2026-11-24","2026-11-25"], "temperature_2m_max": [22.4,23.4], "temperature_2m_min": [8.1,9.1],
                      "precipitation_probability_max": [10,70], "weather_code": [1,63]}}
WTTR = {"current_condition": [{"temp_C": "14", "FeelsLikeC": "12", "humidity": "60", "windspeedKmph": "9",
                               "weatherDesc": [{"value": "Clear"}], "precipMM": "0.0"}],
        "nearest_area": [{"areaName": [{"value": "Delhi"}], "country": [{"value": "India"}]}],
        "weather": [{"maxtempC": "22", "mintempC": "8"}]}
SCOREBOARD = {"events": [
    {"id": "1", "name": "Detroit Pistons at Atlanta Hawks", "shortName": "DET @ ATL", "date": "2026-11-22T20:30Z",
     "links": [{"href": "https://www.espn.com/nba/game?gameId=401910029"}],
     "competitions": [{"status": {"type": {"description": "Final", "shortDetail": "Final"}},
                       "competitors": [{"homeAway": "home", "team": {"displayName": "Atlanta Hawks"}, "score": "97"},
                                       {"homeAway": "away", "team": {"displayName": "Detroit Pistons"}, "score": "92"}]}]},
    {"id": "2", "name": "Boston Celtics at Los Angeles Lakers", "shortName": "BOS @ LAL", "date": "2026-11-22T21:00Z",
     "links": [{"href": "https://www.espn.com/nba/game?gameId=401910030"}],
     "competitions": [{"status": {"type": {"description": "In Progress", "shortDetail": "Q3 5:12"}},
                       "competitors": [{"homeAway": "home", "team": {"displayName": "Los Angeles Lakers"}, "score": "71"},
                                       {"homeAway": "away", "team": {"displayName": "Boston Celtics"}, "score": "68"}]}]},
    {"id": "3", "name": "Broken event", "date": "", "competitions": [{"status": {}, "competitors": [{"bad": 1}]}]},
]}


def fake_http(mapping):
    """mapping: url-substring -> payload or Exception."""
    def _get(url, timeout=8):
        for k, v in mapping.items():
            if k in url:
                if isinstance(v, Exception):
                    raise v
                return v
        raise RuntimeError("unexpected url: " + url)
    return _get


class PlaceExtraction(unittest.TestCase):
    def test_in_place(self):
        self.assertEqual(ls.extract_place("Will it rain in Delhi tomorrow?"), "Delhi")

    def test_multiword_place(self):
        self.assertEqual(ls.extract_place("What is the weather in New York City?"), "New York City")

    def test_trailing_place_without_preposition(self):
        self.assertEqual(ls.extract_place("How hot is Tokyo today"), "Tokyo")

    def test_question_opener_is_not_a_place(self):
        self.assertEqual(ls.extract_place("Will it rain tomorrow?"), "")
        self.assertEqual(ls.extract_place("How is the weather this week?"), "")

    def test_leading_place(self):
        self.assertEqual(ls.extract_place("Delhi weather today?"), "Delhi")


class WeatherItems(unittest.TestCase):
    def setUp(self):
        ls._cache.clear()

    def test_non_weather_question_makes_no_http_call(self):
        with mock.patch.object(ls, "_get_json", side_effect=AssertionError("no http expected")):
            self.assertEqual(ls.weather_items("Who won the senate vote?"), [])

    def test_open_meteo_item_shape(self):
        with mock.patch.object(ls, "_get_json", fake_http({"geocoding-api": GEO_DELHI, "v1/forecast": FORECAST})):
            items = ls.weather_items("Will it rain in Delhi tomorrow?")
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertIn("Delhi, India", it["title"])
        self.assertIn("tomorrow (2026-11-25)", it["title"])
        self.assertIn("rain", it["summary"])
        self.assertEqual(it["source"], "Open-Meteo")
        self.assertTrue(it["live_source"])
        for key in ("title", "title_original", "summary", "description_original", "url",
                    "published", "publishedAt", "source", "source_factuality"):
            self.assertIn(key, it)
        self.assertIn("9.1–23.4°C", it["summary"])
        self.assertIn("precipitation probability 70.0%", it["summary"])

    def test_wmo_code_text(self):
        fc = dict(FORECAST); fc["current"] = dict(FORECAST["current"], weather_code=95)
        with mock.patch.object(ls, "_get_json", fake_http({"geocoding-api": GEO_DELHI, "v1/forecast": fc})):
            items = ls.weather_items("storm in Delhi?")
        self.assertIn("thunderstorm", items[0]["title"])

    def test_wttr_fallback_when_open_meteo_fails(self):
        with mock.patch.object(ls, "_get_json",
                               fake_http({"geocoding-api": GEO_DELHI, "v1/forecast": RuntimeError("hang"),
                                          "wttr.in": WTTR})):
            items = ls.weather_items("weather in Delhi?")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "wttr.in")
        self.assertIn("Clear", items[0]["summary"])
        self.assertIn("8–22°C", items[0]["summary"])

    def test_both_sources_down_returns_empty(self):
        with mock.patch.object(ls, "_get_json", side_effect=RuntimeError("down")):
            self.assertEqual(ls.weather_items("weather in Delhi?"), [])

    def test_no_place_returns_empty_without_http(self):
        with mock.patch.object(ls, "_get_json", side_effect=AssertionError("no http expected")):
            self.assertEqual(ls.weather_items("will it rain tomorrow?"), [])

    def test_switch_off(self):
        with mock.patch.dict("os.environ", {"NEWSNERD_LIVE_SOURCES": "0"}), \
                mock.patch.object(ls, "_get_json", side_effect=AssertionError("no http expected")):
            self.assertEqual(ls.weather_items("weather in Delhi?"), [])

    def test_weather_leg_off_alone(self):
        with mock.patch.dict("os.environ", {"NEWSNERD_LIVE_WEATHER": "0"}), \
                mock.patch.object(ls, "_get_json", side_effect=AssertionError("no http expected")):
            self.assertEqual(ls.weather_items("weather in Delhi?"), [])

    def test_cache_avoids_second_call(self):
        calls = []
        def counting(url, timeout=8):
            calls.append(url)
            return fake_http({"geocoding-api": GEO_DELHI, "v1/forecast": FORECAST})(url, timeout)
        with mock.patch.object(ls, "_get_json", counting):
            ls.weather_items("weather in Delhi?")
            ls.weather_items("is Delhi sunny?")
        self.assertEqual(len(calls), 2)  # geo + forecast once, second answer from cache


class SportsItems(unittest.TestCase):
    def setUp(self):
        ls._cache.clear()

    def test_league_detection(self):
        self.assertEqual(ls.detect_league("Who won the Lakers NBA game?"), "basketball/nba")
        self.assertEqual(ls.detect_league("premier league results"), "soccer/eng.1")
        self.assertEqual(ls.detect_league("f1 grand prix qualifying"), "racing/f1")
        self.assertEqual(ls.detect_league("NFL playoff picture"), "football/nfl")
        self.assertEqual(ls.detect_league("cricket world cup squad"), "")
        self.assertEqual(ls.detect_league("senate vote"), "")

    def test_scoreboard_item_shape(self):
        with mock.patch.object(ls, "_get_json", fake_http({"espn.com": SCOREBOARD})):
            items = ls.sports_items("NBA results last night")
        titles = [i["title"] for i in items]
        self.assertIn("Detroit Pistons 92 at Atlanta Hawks 97 (Final)", titles)
        self.assertIn("Boston Celtics 68 at Los Angeles Lakers 71 (Q3 5:12)", titles)
        it = items[0]
        self.assertEqual(it["source"], "ESPN")
        self.assertTrue(it["live_source"])
        self.assertTrue(it["url"].startswith("https://www.espn.com/nba/game"))

    def test_team_filter_keeps_named_team(self):
        with mock.patch.object(ls, "_get_json", fake_http({"espn.com": SCOREBOARD})):
            items = ls.sports_items("Did the Lakers win their NBA game?")
        self.assertEqual(len(items), 1)
        self.assertIn("Lakers", items[0]["title"])

    def test_team_filter_drops_unrelated_games(self):
        with mock.patch.object(ls, "_get_json", fake_http({"espn.com": SCOREBOARD})):
            self.assertEqual(ls.sports_items("Did the Warriors play in the NBA?"), [])

    def test_malformed_events_skipped_name_only_events_kept(self):
        """Events without competitor rows (F1 races) keep their name; structurally broken ones are dropped."""
        board = {"events": SCOREBOARD["events"] + [{"id": "4", "name": "Abu Dhabi Grand Prix", "date": "2026-11-22T14:00Z",
                                                    "links": [], "competitions": "notalist"}]}
        with mock.patch.object(ls, "_get_json", fake_http({"espn.com": board})):
            items = ls.sports_items("NBA results")
        titles = " ".join(i["title"] for i in items)
        self.assertNotIn("Abu Dhabi", titles)  # broken competitions payload dropped
        self.assertEqual(len(items), 3)  # two scored games + the name-only "Broken event" fallback

    def test_team_only_question_scans_leagues(self):
        """'Did the Pistons win?' names no league: scan the major leagues for a matching event."""
        with mock.patch.object(ls, "_get_json", fake_http({"espn.com": SCOREBOARD})):
            items = ls.sports_items("Did the Pistons win?")
        self.assertEqual(len(items), 1)
        self.assertIn("Pistons", items[0]["title"])

    def test_team_only_question_without_sports_intent_returns_empty(self):
        with mock.patch.object(ls, "_get_json", side_effect=AssertionError("no http expected")):
            self.assertEqual(ls.sports_items("What is the Pistons mascot?"), [])

    def test_team_only_unknown_team_returns_empty(self):
        with mock.patch.object(ls, "_get_json", fake_http({"espn.com": SCOREBOARD})):
            self.assertEqual(ls.sports_items("Did the Zebrafinches win?"), [])

    def test_scheduled_game_hides_placeholder_scores(self):
        board = {"events": [{"id": "6", "name": "Oklahoma City Thunder at Miami Heat", "date": "2026-11-22T23:00Z",
                             "links": [{"href": "https://www.espn.com/nba/game?gameId=6"}],
                             "competitions": [{"status": {"type": {"state": "pre", "shortDetail": "6:00 PM EST"}},
                                               "competitors": [{"homeAway": "home", "team": {"displayName": "Miami Heat"}, "score": "0"},
                                                               {"homeAway": "away", "team": {"displayName": "Oklahoma City Thunder"}, "score": "0"}]}]}]}
        with mock.patch.object(ls, "_get_json", fake_http({"espn.com": board})):
            items = ls.sports_items("NBA schedule tonight")
        self.assertEqual(items[0]["title"], "Oklahoma City Thunder at Miami Heat (6:00 PM EST)")

    def test_name_only_event_kept(self):
        board = {"events": [{"id": "5", "name": "Abu Dhabi Grand Prix", "date": "2026-11-22T14:00Z",
                             "links": [{"href": "https://www.espn.com/f1/race/_/id/5"}],
                             "competitions": [{"status": {"type": {"description": "Scheduled"}}, "competitors": []}]}]}
        with mock.patch.object(ls, "_get_json", fake_http({"espn.com": board})):
            items = ls.sports_items("f1 grand prix schedule")
        self.assertEqual(items[0]["title"], "Abu Dhabi Grand Prix (Scheduled)")
        self.assertEqual(items[0]["url"], "https://www.espn.com/f1/race/_/id/5")

    def test_espn_down_returns_empty(self):
        with mock.patch.object(ls, "_get_json", side_effect=RuntimeError("down")):
            self.assertEqual(ls.sports_items("NBA results"), [])

    def test_no_league_no_http(self):
        with mock.patch.object(ls, "_get_json", side_effect=AssertionError("no http expected")):
            self.assertEqual(ls.sports_items("senate vote results"), [])

    def test_switch_off(self):
        with mock.patch.dict("os.environ", {"NEWSNERD_LIVE_SPORTS": "0"}), \
                mock.patch.object(ls, "_get_json", side_effect=AssertionError("no http expected")):
            self.assertEqual(ls.sports_items("NBA results"), [])


class Integration(unittest.TestCase):
    def setUp(self):
        ls._cache.clear()

    def test_free_sources_collect_includes_live_items(self):
        import free_news_sources as fns
        fns._cache.clear()
        live = [ls._item("Weather in Delhi: 14°C", "Current conditions in Delhi.", "https://wttr.in/Delhi",
                         "2026-11-23T00:00:00Z", "wttr.in")]
        def fake_get(url, **kw):
            r = mock.Mock(); r.text = "Unrelated feed story"; r.raise_for_status = lambda: None
            return r
        def fake_extract(text, source, lang, factuality):
            return [{"title_original": "Unrelated feed story", "description_original": "",
                     "url": "https://x.test/feed", "publishedAt": "", "source": source, "source_language": lang,
                     "source_factuality": factuality, "thumbnail_url": "", "image_url": "", "resolved_source_url": ""}]
        with mock.patch.object(fns, "_get", fake_get), mock.patch.object(fns, "gdelt", lambda q, d=7: []), \
                mock.patch.object(ls, "_get_json", fake_http({"wttr.in": WTTR})), \
                mock.patch.dict("os.environ", {"NEWSNERD_FREE_SOURCES": "1", "NEWSNERD_FREE_BING": "0",
                                               "NEWSNERD_FREE_HN": "0", "NEWSNERD_FREE_TOPIC_FEEDS": "0"}):
            items, stats = fns.collect_free_items(["weather in Delhi?"], fake_extract)
        self.assertEqual(stats["counts"].get("live"), 1)
        self.assertIn("wttr.in", {i.get("source") for i in items})

    def test_augment_weather_question_gets_live_item(self):
        import agentic_engine as ae
        import extra_sources as es
        with mock.patch.dict("os.environ", {"NEWSNERD_AGENTIC": "1"}), \
                mock.patch.object(es, "fetch_all", lambda *a, **k: ([], {})), \
                mock.patch.object(ls, "_get_json", fake_http({"geocoding-api": GEO_DELHI, "v1/forecast": FORECAST})):
            out, rep = ae.augment("Will it rain in Delhi tomorrow?",
                                  [dict(title="Monsoon patterns shift", url="https://x.test/m", source="BBC",
                                        summary="rain delhi monsoon")])
        self.assertTrue(rep["used"])
        live = [a for a in out if a.get("live_source")]
        self.assertEqual(len(live), 1)
        self.assertIn("Delhi, India", live[0]["title"])

    def test_augment_politics_question_gets_no_live_item(self):
        import agentic_engine as ae
        import extra_sources as es
        with mock.patch.dict("os.environ", {"NEWSNERD_AGENTIC": "1"}), \
                mock.patch.object(es, "fetch_all", lambda *a, **k: ([], {})), \
                mock.patch.object(ls, "_get_json", side_effect=AssertionError("no http expected")):
            out, rep = ae.augment("Who won the senate vote?", [dict(title="Senate vote passes", url="https://x/1",
                                                                     source="BBC", summary="senate vote")])
        self.assertFalse(any(a.get("live_source") for a in out))

    def test_augment_light_mode_keeps_live_item(self):
        """Light mode caps news extras at 3; the live item must survive the cap."""
        import agentic_engine as ae
        import extra_sources as es
        extras = [dict(title="rain delhi monsoon %d" % i, url="https://x.test/%d" % i, source="S%d" % i,
                       summary="rain delhi monsoon weather") for i in range(5)]
        with mock.patch.dict("os.environ", {"NEWSNERD_AGENTIC": "1"}), \
                mock.patch.object(es, "fetch_all", lambda *a, **k: (extras, {})), \
                mock.patch.object(ls, "_get_json", fake_http({"geocoding-api": GEO_DELHI, "v1/forecast": FORECAST})):
            out, rep = ae.augment("rain in Delhi?", [])
        live = [a for a in out if a.get("live_source")]
        self.assertEqual(len(live), 1)


if __name__ == "__main__":
    unittest.main()
