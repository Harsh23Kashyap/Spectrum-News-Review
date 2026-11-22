"""Free news sources for NewsNerd. No API keys, no paid services.

Added on top of the existing RSS and Google News collectors:
- Bing News RSS search (query based)
- Hacker News Algolia search (tech queries)
- GDELT DOC 2.0 article search (query based, rate limited, cached)
- Topic feeds picked from the query: world, US, politics, sports, business, tech, science,
  health, entertainment, climate, India. Direct publisher RSS (BBC, Guardian, NYT, Al Jazeera,
  CBS, Sky, Politico, Ars Technica, NASA, WHO and more).

Everything is switched on by default and can be turned off with NEWSNERD_FREE_SOURCES=0.
Individual sources: NEWSNERD_FREE_BING, NEWSNERD_FREE_HN, NEWSNERD_FREE_GDELT, NEWSNERD_FREE_TOPIC_FEEDS (all default 1).
"""
import html
import os
import re
import time
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, quote_plus, urlparse

try:
    import requests
except Exception:  # pragma: no cover
    requests = None

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; NewsNerd/1.0; +http://127.0.0.1)",
    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, application/json;q=0.8, */*;q=0.5",
}
TIMEOUT = 12

TOPIC_FEEDS = {
    "world": [
        ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("Guardian World", "https://www.theguardian.com/world/rss"),
        ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
        ("France 24", "https://www.france24.com/en/rss"),
        ("Sky News World", "https://feeds.skynews.com/feeds/rss/world.xml"),
        ("CBS World", "https://www.cbsnews.com/latest/rss/world"),
        ("ABC Australia", "https://www.abc.net.au/news/feed/2942460/rss.xml"),
        ("The Hindu", "https://www.thehindu.com/news/international/feeder/default.rss"),
        ("Times of India World", "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms"),
    ],
    "us": [
        ("NBC News", "https://feeds.nbcnews.com/nbcnews/public/news"),
        ("CBS US", "https://www.cbsnews.com/latest/rss/us"),
        ("ABC News", "https://abcnews.go.com/abcnews/topstories"),
        ("Guardian US", "https://www.theguardian.com/us-news/rss"),
        ("NYT Home", "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml"),
    ],
    "politics": [
        ("BBC Politics", "https://feeds.bbci.co.uk/news/politics/rss.xml"),
        ("Guardian Politics", "https://www.theguardian.com/politics/rss"),
        ("NYT Politics", "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml"),
        ("Politico", "https://rss.politico.com/politics-news.xml"),
        ("The Hill", "https://thehill.com/news/feed/"),
        ("CBS Politics", "https://www.cbsnews.com/latest/rss/politics"),
    ],
    "sports": [
        ("BBC Sport", "https://feeds.bbci.co.uk/sport/rss.xml"),
        ("Guardian Sport", "https://www.theguardian.com/sport/rss"),
        ("Sky Sports", "https://www.skysports.com/rss/12040"),
        ("CBS Sports", "https://www.cbssports.com/rss/headlines/"),
        ("Yahoo Sports", "https://sports.yahoo.com/rss/"),
    ],
    "business": [
        ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
        ("Guardian Business", "https://www.theguardian.com/business/rss"),
        ("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
        ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
        ("NYT Business", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
    ],
    "tech": [
        ("BBC Tech", "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
        ("The Verge", "https://www.theverge.com/rss/index.xml"),
        ("Wired", "https://www.wired.com/feed/rss"),
        ("TechCrunch", "https://techcrunch.com/feed/"),
        ("Hacker News", "https://hnrss.org/frontpage"),
    ],
    "science": [
        ("BBC Science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml"),
        ("NYT Science", "https://rss.nytimes.com/services/xml/rss/nyt/Science.xml"),
        ("ScienceDaily", "https://www.sciencedaily.com/rss/all.xml"),
        ("Phys.org", "https://phys.org/rss-feed/"),
        ("NASA", "https://www.nasa.gov/rss/dyn/breaking_news.rss"),
    ],
    "health": [
        ("BBC Health", "https://feeds.bbci.co.uk/news/health/rss.xml"),
        ("Guardian Health", "https://www.theguardian.com/society/health/rss"),
        ("NYT Health", "https://rss.nytimes.com/services/xml/rss/nyt/Health.xml"),
        ("WHO News", "https://www.who.int/rss-feeds/news-english.xml"),
        ("STAT", "https://www.statnews.com/feed/"),
    ],
    "entertainment": [
        ("BBC Entertainment", "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml"),
        ("Guardian Culture", "https://www.theguardian.com/culture/rss"),
        ("Variety", "https://variety.com/feed/"),
        ("Hollywood Reporter", "https://www.hollywoodreporter.com/feed/"),
    ],
    "climate": [
        ("Guardian Environment", "https://www.theguardian.com/environment/rss"),
        ("NYT Climate", "https://rss.nytimes.com/services/xml/rss/nyt/Climate.xml"),
    ],
    "india": [
        ("Hindustan Times", "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml"),
        ("NDTV", "https://feeds.feedburner.com/ndtvnews-top-stories"),
    ],
}

TOPIC_KEYWORDS = {
    "sports": "nhl nba nfl mlb mls fifa uefa olympic olympics football soccer basketball baseball hockey tennis golf cricket rugby formula f1 league cup championship playoff playoffs coach team player match game season transfer draft stadium".split(),
    "politics": "election elections president congress senate parliament government minister policy vote voters campaign democrat republican trump biden harris tariff tariffs white house supreme court legislation bill law sanctions".split(),
    "business": "stock stocks market markets economy economic inflation earnings company companies ceo merger acquisition ipo bank interest rates fed trade tariff profit revenue layoffs startup oil gdp recession".split(),
    "tech": "ai artificial intelligence openai google apple microsoft meta nvidia chip chips software app startup cyber hack hacking data privacy robot robotics crypto bitcoin gadget iphone android".split(),
    "science": "nasa space rocket mission planet mars moon telescope physics quantum research study scientists discovery climate species fossil energy battery".split(),
    "health": "health disease virus vaccine vaccines outbreak covid flu cancer drug fda who hospital doctors medical medicine mental diet obesity".split(),
    "entertainment": "movie film films actor actress celebrity music album concert oscar oscars grammy emmy netflix streaming series show box office festival".split(),
    "climate": "climate warming emissions carbon wildfire flood hurricane drought environment renewable solar".split(),
    "india": "india indian modi delhi mumbai bengaluru bangalore kolkata chennai hyderabad bjp congress lok sabha rupee".split(),
    "us": "america american us usa washington new york california texas florida".split(),
}
STOP = set("a an and are as at be by for from has have how in is it of on or that the this to was what when where which who why will with about into over after before new news latest say says said do does did can could would should".split())

_gdelt_lock = threading.Lock()
_gdelt_last = [0.0]
_cache = {}
_cache_lock = threading.Lock()
CACHE_TTL = 600


def _on(name):
    if os.getenv("NEWSNERD_FREE_SOURCES", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    return os.getenv(name, "1").strip().lower() not in ("0", "false", "no", "off")


def query_terms(queries):
    words = []
    for q in queries or []:
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*", str(q or "")):
            lw = w.lower().strip("'-")
            if len(lw) >= 3 and lw not in STOP:
                words.append(lw)
    return list(dict.fromkeys(words))


def detect_topics(queries):
    """Topics whose keywords appear in the query. Always includes world; unknown queries get world + us."""
    terms = set(query_terms(queries))
    text = " ".join(str(q or "").lower() for q in (queries or []))
    topics = []
    for topic, kws in TOPIC_KEYWORDS.items():
        if any((k in terms) or (" " in k and k in text) for k in kws):
            topics.append(topic)
    for t in ("world",):
        if t not in topics:
            topics.append(t)
    if topics == ["world"]:
        topics.append("us")
    return topics


def _cached(key, fn):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL:
            return hit[1]
    value = fn()
    with _cache_lock:
        _cache[key] = (now, value)
    return value


def _get(url, **kw):
    if requests is None:
        raise RuntimeError("requests is not installed")
    r = requests.get(url, headers=HEADERS, timeout=kw.pop("timeout", TIMEOUT), **kw)
    r.raise_for_status()
    return r


def _fetch_rss(url, source, extract_fn, factuality="high"):
    def run():
        try:
            return extract_fn(_get(url).text, source, "en", factuality) or []
        except Exception:
            return []
    return _cached(("rss", url), run)


def _bing_publisher_link(link):
    """Bing RSS links are apiclick.aspx redirects; the article is in the url= parameter."""
    try:
        parsed = urlparse(str(link or ""))
        if parsed.netloc.endswith("bing.com") and parsed.path.endswith("/apiclick.aspx"):
            target = (parse_qs(parsed.query).get("url") or [""])[0]
            if target.startswith(("https://", "http://")):
                return target
    except Exception:
        pass
    return link


def _bing_sources_by_title(feed_text):
    """Map item title -> <News:Source> publisher name from a Bing News RSS feed."""
    out = {}
    for item in re.findall(r"<item>(.*?)</item>", feed_text or "", re.S):
        title = re.search(r"<title>(.*?)</title>", item, re.S)
        source = re.search(r"<News:Source>(.*?)</News:Source>", item, re.S)
        if title and source:
            out[html.unescape(title.group(1)).strip()] = html.unescape(source.group(1)).strip()
    return out


def bing_news(query, extract_fn):
    url = "https://www.bing.com/news/search?q=%s&format=rss&setlang=en" % quote_plus(query)

    def run():
        try:
            text = _get(url).text
            items = extract_fn(text, "Bing News", "en", "unknown") or []
        except Exception:
            return []
        # Credit the real publisher and link to its article, not Bing's redirect.
        publishers = _bing_sources_by_title(text)
        for item in items:
            title = str(item.get("title_original") or item.get("title") or "").strip()
            if publishers.get(title):
                item["source"] = publishers[title]
            for key in ("url", "link", "resolved_source_url"):
                if item.get(key):
                    item[key] = _bing_publisher_link(item[key])
        return items
    return _cached(("rss", url), run)


def hacker_news(query):
    def run():
        try:
            data = _get("https://hn.algolia.com/api/v1/search?tags=story&hitsPerPage=15&query=" + quote_plus(query)).json()
        except Exception:
            return []
        out = []
        for h in data.get("hits", []):
            title = (h.get("title") or "").strip()
            link = (h.get("url") or "").strip()
            if not title or not link:
                continue
            out.append({"title_original": title, "description_original": "Hacker News discussion, %s points" % h.get("points", 0),
                        "url": link, "publishedAt": h.get("created_at", ""), "source": "Hacker News", "source_language": "en",
                        "source_factuality": "unknown", "thumbnail_url": "", "image_url": "", "resolved_source_url": link})
        return out
    return _cached(("hn", query), run)


def gdelt(query, days=7):
    """GDELT DOC 2.0. The service allows one request every 5 seconds, so calls are serialised and cached."""
    def run():
        with _gdelt_lock:
            wait = 5.2 - (time.time() - _gdelt_last[0])
            if wait > 0:
                time.sleep(wait)
            try:
                r = _get("https://api.gdeltproject.org/api/v2/doc/doc?mode=artlist&format=json&maxrecords=25&sort=datedesc&sourcelang=english&timespan=%dd&query=%s" % (max(1, int(days)), quote_plus(query)), timeout=15)
                _gdelt_last[0] = time.time()
                data = json.loads(r.text)
            except Exception:
                _gdelt_last[0] = time.time()
                return []
        out = []
        for a in data.get("articles", []):
            title, link = (a.get("title") or "").strip(), (a.get("url") or "").strip()
            if not title or not link:
                continue
            seen = a.get("seendate", "")
            iso = "%s-%s-%sT%s:%s:%sZ" % (seen[0:4], seen[4:6], seen[6:8], seen[9:11], seen[11:13], seen[13:15]) if len(seen) >= 15 else ""
            out.append({"title_original": title, "description_original": "", "url": link, "publishedAt": iso,
                        "source": a.get("domain") or "GDELT", "source_language": "en", "source_factuality": "unknown",
                        "thumbnail_url": a.get("socialimage", ""), "image_url": a.get("socialimage", ""), "resolved_source_url": link})
        return out
    return _cached(("gdelt", query, days), run)


def anchor_terms(queries):
    """Named entities in the query: capitalised words (not the first) and acronyms."""
    anchors = []
    for q in queries or []:
        words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*", str(q or ""))
        for i, w in enumerate(words):
            lw = w.lower().strip("'-")
            if len(lw) < 3 or lw in STOP:
                continue
            if (i > 0 and w[0].isupper()) or (len(w) >= 2 and w.isupper()):
                anchors.append(lw)
    return list(dict.fromkeys(anchors))


def _topic_matches(item, terms, anchors=()):
    """Feeds list everything, so keep an item only if it names the query's entities.
    With entities: at least one must appear (all, if any item has all). Without: two query words."""
    if not terms:
        return True
    text = ((item.get("title_original") or "") + " " + (item.get("description_original") or "")).lower()
    if anchors:
        # Word-boundary match: a short anchor like "us" (from "US") must not substring-match
        # "business"/"Russia"/"status", which used to let almost every feed item through the gate.
        # Boundaries apply only at word-char edges so anchors like "c++" still match literally.
        def _anchor_hit(a):
            pat = re.escape(a)
            if a[0].isalnum():
                pat = r"\b" + pat
            if a[-1].isalnum():
                pat = pat + r"\b"
            return re.search(pat, text) is not None
        return any(_anchor_hit(a) for a in anchors)
    return sum(1 for t in terms if t in text) >= min(2, len(terms))


def collect_free_items(queries, extract_fn, recency_days=7, max_queries=3):
    """Return raw RSS-style items from every free source, relevant to the queries."""
    queries = [str(q).strip() for q in (queries or []) if str(q or "").strip()][:max_queries]
    if not queries or not _on("NEWSNERD_FREE_SOURCES"):
        return [], {}
    terms = query_terms(queries)
    anchors = anchor_terms(queries)
    topics = detect_topics(queries)
    jobs = []
    stats = {"topics": topics, "queries": queries}
    with ThreadPoolExecutor(max_workers=8) as ex:
        if _on("NEWSNERD_FREE_BING"):
            for q in queries:
                jobs.append(("bing", ex.submit(bing_news, q, extract_fn)))
        if _on("NEWSNERD_FREE_HN") and "tech" in topics:
            jobs.append(("hn", ex.submit(hacker_news, queries[0])))
        if _on("NEWSNERD_FREE_TOPIC_FEEDS"):
            for t in topics:
                for name, url in TOPIC_FEEDS.get(t, []):
                    jobs.append(("topic:" + t, ex.submit(_fetch_rss, url, name, extract_fn, "high")))
        results = [(k, f.result()) for k, f in jobs]
    items = []
    counts = {}
    stats["anchors"] = anchors
    for kind, res in results:
        if kind.startswith("topic:") or kind == "bing":
            res = [i for i in res if _topic_matches(i, terms, anchors)]
        counts[kind.split(":")[0]] = counts.get(kind.split(":")[0], 0) + len(res)
        items.extend(res)
    if _on("NEWSNERD_FREE_GDELT"):
        g = gdelt(queries[0], recency_days or 7)
        counts["gdelt"] = len(g)
        items.extend(g)
    stats["counts"] = counts
    return items, stats
