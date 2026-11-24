"""Live data sources for weather and sports questions. Keyless, free, failure-safe.

Weather: Open-Meteo (geocoding + forecast); wttr.in as a fallback when the Open-Meteo
forecast endpoint is unreachable. Sports: ESPN's public scoreboard JSON for the big
leagues. Both answer the question with data, not just more news articles about it.

Items carry both collector alias sets (title/title_original, summary/description_original,
published/publishedAt) so they flow through the RSS pipeline and the agentic engine alike.
Switched on by default: NEWSNERD_LIVE_SOURCES=0 disables both legs,
NEWSNERD_LIVE_WEATHER=0 / NEWSNERD_LIVE_SPORTS=0 gate each one. Never raises.
"""
import json
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta, date

UA = {"User-Agent": "Mozilla/5.0 (compatible; NewsNerd/1.0)"}
TIMEOUT = 8
CACHE_TTL = 300

_cache = {}
_cache_lock = threading.Lock()

WEATHER_RE = re.compile(r"\b(weather|forecast|temperature|rain|raining|snow|snowing|storm|hurricane|typhoon|"
                        r"cyclone|heatwave|heat wave|cold wave|humidity|sunny|cloudy|wind chill)\b", re.I)
LEAGUES = [
    (("nba", "basketball"), "basketball/nba"),
    (("nfl", "american football"), "football/nfl"),
    (("mlb", "baseball"), "baseball/mlb"),
    (("nhl", "hockey"), "hockey/nhl"),
    (("premier league", "epl", "english football", "soccer"), "soccer/eng.1"),
    (("f1", "formula 1", "formula one", "grand prix"), "racing/f1"),
]

WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "icy fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       66: "freezing rain", 67: "heavy freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow",
       77: "snow grains", 80: "light showers", 81: "showers", 82: "heavy showers", 85: "light snow showers",
       86: "heavy snow showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail"}

_PLACE_RE = re.compile(r"\b(?:in|at|for|near)\s+([A-Z][A-Za-z'.-]*(?:\s+[A-Z][A-Za-z'.-]*){0,2})")
_TRAILING = {"today", "tomorrow", "tonight", "now", "this", "week", "weekend", "morning", "evening", "there"}
_OPENERS = set("will how is what does did can could would should was were are tell show check whats what's".split())
_STOP_TEAMS = set("game games score scores result results who won win lose lost match matches last night season "
                  "latest news what when where did do does the a an of in on at for with vs versus "
                  "schedule scheduled tonight today tomorrow yesterday evening morning afternoon recap "
                  "standings table fixtures fixture playoff playoffs week".split())


def _on(name):
    if os.getenv("NEWSNERD_LIVE_SOURCES", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    return os.getenv(name, "1").strip().lower() not in ("0", "false", "no", "off")


def _get_json(url, timeout=TIMEOUT):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _cached(key, fn, valid=None):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL and (valid is None or valid(hit[1])):
            return hit[1]
    value = fn()
    with _cache_lock:
        _cache[key] = (now, value)
    return value


def _item(title, summary, url, published, source):
    return {"title": title, "title_original": title, "summary": summary, "description_original": summary,
            "description": summary, "url": url, "resolved_source_url": url, "published": published,
            "publishedAt": published, "source": source, "source_language": "en", "source_factuality": "high",
            "thumbnail_url": "", "image_url": "", "live_source": True}


def extract_place(question):
    """The place a weather question asks about: 'in New York', 'at Wembley', or a trailing capitalised run."""
    q = question or ""
    m = _PLACE_RE.search(q)
    if m:
        place = m.group(1)
    else:
        words = re.findall(r"[A-Za-z][A-Za-z'.-]*", q)
        if words and words[0].lower() in _OPENERS:
            words = words[1:]  # sentence-initial "Will/How/Is ..." is not a place
        run = []
        for w in reversed(words):
            if w[0].isupper() and w.lower() not in _TRAILING and len(run) < 3:
                run.append(w)
            elif run:
                break
            elif len(words) > 1:
                continue
        place = " ".join(reversed(run))
    words = [w for w in place.split() if w.lower() not in _TRAILING]
    return " ".join(words).strip(" ,.?") or ""


def _wmo(code):
    try:
        return WMO.get(int(code), "weather code %s" % code)
    except Exception:
        return "unknown conditions"


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (ValueError, TypeError):
        return None


def _forecast_day(question):
    q = (question or "").lower()
    # Do not silently substitute today's weather for unsupported horizons.
    if re.search(r"day after tomorrow|\b(yesterday|week|weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\d{4}-\d{2}-\d{2}", q):
        return None
    return 1 if re.search(r"\btomorrow\b", q) else 0


def _provider_date(offset):
    seconds = _number(offset)
    if seconds is None or abs(seconds) > 14 * 3600:
        return None
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).date()


def _weather_cache_valid(items):
    return bool(items) and all(
        item.get("_weather_local_date") == str(_provider_date(item.get("_weather_offset")))
        for item in items
    )


def _daily_value(daily, name, day):
    values = daily.get(name)
    return values[day] if isinstance(values, list) and len(values) > day else None


def _open_meteo(place, day=0):
    geo = _get_json("https://geocoding-api.open-meteo.com/v1/search?" +
                    urllib.parse.urlencode(dict(name=place, count=1, language="en", format="json")))
    results = geo.get("results") or []
    if not results:
        return []
    g = results[0]
    label = g.get("name", place) + (", " + g["country"] if g.get("country") else "")
    fc = _get_json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(dict(
        latitude=g["latitude"], longitude=g["longitude"],
        current="temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
        daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        timezone="auto", forecast_days=2)))
    daily = fc.get("daily") or {}
    local_date = _provider_date(fc.get("utc_offset_seconds"))
    target = str(local_date + timedelta(days=day)) if local_date else None
    dates = daily.get("time") or []
    index = dates.index(target) if target in dates and dates.count(target) == 1 else None
    day_index = index if index is not None else len(dates)
    hi = _number(_daily_value(daily, "temperature_2m_max", day_index))
    lo = _number(_daily_value(daily, "temperature_2m_min", day_index))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    url = "https://open-meteo.com/en/docs#latitude=%s&longitude=%s" % (g["latitude"], g["longitude"])
    if day:
        if index is None or hi is None or lo is None:
            return []
        parts = ["%s–%s°C" % (lo, hi)]
        pop = _number(_daily_value(daily, "precipitation_probability_max", day_index))
        if pop is not None:
            parts.append("precipitation probability %s%%" % pop)
        code = _daily_value(daily, "weather_code", day_index)
        if code is not None:
            parts.append(_wmo(code))
        title = "Weather forecast in %s for tomorrow (%s)" % (label, target)
        summary = "Forecast for %s in %s (provider local date): %s." % (target, label, "; ".join(parts))
    else:
        cur = fc.get("current") or {}
        temperature = _number(cur.get("temperature_2m"))
        if temperature is None:
            return []
        parts = ["%s°C" % temperature]
        if cur.get("weather_code") is not None:
            parts.append(_wmo(cur["weather_code"]))
        if _number(cur.get("relative_humidity_2m")) is not None:
            parts.append("humidity %s%%" % cur["relative_humidity_2m"])
        if _number(cur.get("wind_speed_10m")) is not None:
            parts.append("wind %s km/h" % cur["wind_speed_10m"])
        title = "Weather in %s: %s" % (label, "; ".join(parts))
        summary = "Current conditions in %s: %s." % (label, ", ".join(parts))
        if target and hi is not None and lo is not None:
            summary += " Today (%s, provider local date): %s–%s°C." % (target, lo, hi)
    item = _item(title, summary, url, now, "Open-Meteo")
    if local_date:
        item.update(_weather_local_date=str(local_date), _weather_offset=fc["utc_offset_seconds"])
    return [item]


def _wttr(place, day=0):
    d = _get_json("https://wttr.in/%s?format=j1" % urllib.parse.quote(place))
    area = ", ".join(a.get("value", "") for a in (d.get("nearest_area") or [{}])[0].get("areaName", [])) or place
    country = ", ".join(c.get("value", "") for c in (d.get("nearest_area") or [{}])[0].get("country", []))
    label = area + (", " + country if country else "")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    if day:
        # This response has no reliable timezone offset for validating tomorrow.
        # Current-only fallback is safer than labelling a stale date as tomorrow.
        return []
    else:
        cur = (d.get("current_condition") or [{}])[0]
        temperature = _number(cur.get("temp_C"))
        if temperature is None:
            return []
        desc = ", ".join(w.get("value", "") for w in cur.get("weatherDesc", []))
        parts = ["%s°C" % temperature]
        if desc:
            parts.append(desc)
        title = "Weather in %s: %s" % (label, "; ".join(parts))
        summary = "Current conditions in %s: %s." % (label, ", ".join(parts))
        today = (d.get("weather") or [{}])[0]
        if _number(today.get("mintempC")) is not None and _number(today.get("maxtempC")) is not None:
            summary += " Today: %s–%s°C." % (today["mintempC"], today["maxtempC"])
    return [_item(title, summary, "https://wttr.in/" + urllib.parse.quote(place), now, "wttr.in")]


def weather_items(question, max_items=1):
    """Weather for today/current or tomorrow only, without changing the requested day."""
    if not _on("NEWSNERD_LIVE_WEATHER") or not WEATHER_RE.search(question or ""):
        return []
    day = _forecast_day(question)
    place = extract_place(question)
    if day is None or not place:
        return []

    def run():
        try:
            items = _open_meteo(place, day)
            if items:
                return items
        except Exception:
            pass
        try:
            return _wttr(place, day)
        except Exception:
            return []
    items = _cached(("weather", place.lower(), day), run, valid=_weather_cache_valid)
    return [{key: value for key, value in item.items() if not key.startswith("_weather_")}
            for item in items[:max_items]]


def detect_league(question):
    q = " " + (question or "").lower() + " "
    for keys, path in LEAGUES:
        for k in keys:
            if re.search(r"\b%s\b" % re.escape(k), q):
                return path
    return ""


def _team_words(question):
    words = re.findall(r"[A-Za-z][A-Za-z'.-]*", question or "")
    return [w.lower() for w in words if len(w) > 3 and w.lower() not in _STOP_TEAMS and
            not any(w.lower() == k for keys, _ in LEAGUES for k in keys)]


def _espn_events(league_path, limit=10):
    d = _get_json("https://site.api.espn.com/apis/site/v2/sports/%s/scoreboard" % league_path)
    out = []
    for e in d.get("events", [])[:limit]:
        try:
            comp = (e.get("competitions") or [{}])[0]
            status = (comp.get("status") or {}).get("type") or {}
            state = status.get("shortDetail") or status.get("description") or ""
            pre = status.get("state") == "pre"  # scheduled: scores are 0-0 placeholders, not results
            teams = {}
            for c in comp.get("competitors", []):
                teams[c.get("homeAway", "?")] = ((c.get("team") or {}).get("displayName", ""), c.get("score", ""))
            away, home = teams.get("away", ("", "")), teams.get("home", ("", ""))
            if home[0] and away[0]:
                if pre:
                    title = "%s at %s" % (away[0], home[0])
                else:
                    title = "%s %s at %s %s" % (away[0], away[1], home[0], home[1])
                title = re.sub(r"\s+", " ", title).strip()
                if state:
                    title += " (%s)" % state
            else:
                title = (e.get("name") or "").strip() + ((" (%s)" % state) if state else "")
            link = ""
            for l in e.get("links") or []:
                if l.get("href"):
                    link = l["href"]; break
            names = " ".join([e.get("name", ""), e.get("shortName", ""), away[0], home[0]]).lower()
            out.append(dict(title=title, url=link or "https://www.espn.com/", date=e.get("date", ""),
                            state=state, names=names,
                            summary="%s. %s, %s." % (e.get("name", title), state or "scheduled", e.get("date", ""))))
        except Exception:
            continue
    return out


_SPORTS_INTENT_RE = re.compile(r"\b(win|won|beat|score|scored|game|play|played|playing|vs|versus|result)\b", re.I)
_ALL_LEAGUES = [path for _, path in LEAGUES]


def sports_items(question, max_items=4):
    """Live/recent scoreboard items for the league the question names. When the question names
    teams or players, only events mentioning them are kept; if none do, return [] rather than
    flooding the evidence pool with unrelated games. A team-only question ("Did the Pistons win?")
    scans the major leagues for a matching event instead of giving up."""
    if not _on("NEWSNERD_LIVE_SPORTS"):
        return []
    league = detect_league(question)
    teams = _team_words(question)
    if not league:
        if not (teams and _SPORTS_INTENT_RE.search(question or "")):
            return []
        events = []
        for path in _ALL_LEAGUES:  # first league with a matching team event wins
            matched = [e for e in _cached(("espn", path), lambda p=path: _fetch_events_quiet(p))
                       if any(t in e["names"] for t in teams)]
            if matched:
                events = matched
                break
        return [_item(e["title"], e["summary"], e["url"], e["date"], "ESPN") for e in events[:max_items]]

    events = _cached(("espn", league), lambda: _fetch_events_quiet(league))
    if teams:
        events = [e for e in events if any(t in e["names"] for t in teams)]
    return [_item(e["title"], e["summary"], e["url"], e["date"], "ESPN") for e in events[:max_items]]


def _fetch_events_quiet(league_path):
    try:
        return _espn_events(league_path)
    except Exception:
        return []


def collect_live_items(question):
    """Dispatcher for the collection paths: weather + sports items for this question (may be empty)."""
    if not _on("NEWSNERD_LIVE_SOURCES"):
        return []
    items = []
    try:
        items += weather_items(question)
    except Exception:
        pass
    try:
        items += sports_items(question)
    except Exception:
        pass
    return items
