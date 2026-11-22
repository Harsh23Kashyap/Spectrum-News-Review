import os
"""Intent routing for news questions. Rules first (free, instant); an optional LLM call can override when rules are unsure."""
import re

CATEGORIES = {
    "politics": r"\b(election|vote|senate|congress|parliament|minister|president|prime minister|policy|bill|law|campaign|party|governor|cabinet)\w*\b",
    "diplomacy": r"\b(summit|treaty|sanction|embassy|diplomat|foreign minister|talks|ceasefire|negotiat|united nations|nato|alliance|bilateral)\w*\b",
    "conflict": r"\b(war|strike|missile|troops|attack|invasion|military|killed|bomb|hostage)\w*\b",
    "sports": r"\b(match|league|cup|tournament|goal|score|coach|season|playoff|olympic|cricket|nba|nfl|fifa|tennis|wicket)\w*\b",
    "f1": r"\b(f1|formula 1|formula one|grand prix|verstappen|hamilton|ferrari|mclaren|pole position|qualifying)\w*\b",
    "weather": r"\b(weather|storm|hurricane|typhoon|cyclone|flood|heatwave|forecast|earthquake|wildfire|tornado|rain|raining|rainfall|snow|snowing|temperature|sunny|cloudy|humidity|monsoon)\w*\b",
    "business": r"\b(stock|market|earnings|inflation|gdp|merger|ipo|bank|interest rate|shares|economy)\w*\b",
    "tech": r"\b(ai|openai|google|apple|microsoft|chip|startup|software|cyber|launch|iphone|nvidia)\w*\b",
    "celebrity": r"\b(celebrity|actor|actress|singer|married|divorce|dating|red carpet|royal|influencer)\w*\b",
    "entertainment": r"\b(movie|film|box office|album|netflix|series|trailer|oscar|grammy|concert|festival)\w*\b",
    "health": r"\b(vaccine|outbreak|virus|hospital|cancer|fda|who says|pandemic|disease)\w*\b",
    "crime": r"\b(arrest|police|murder|court|trial|sentenced|charged|suspect|investigation|fraud)\w*\b",
}
# Per-category pipeline profile: how far back, which feeds, what the answer must contain, what to verify.
PROFILES = {
    "politics": dict(days=14, feeds=["world", "nation"], need=["Where reports differ", "Timeline"], verify=["quotes", "names"], diversity=3),
    "diplomacy": dict(days=14, feeds=["world"], need=["Where reports differ", "Timeline"], verify=["quotes", "names"], diversity=4),
    "conflict": dict(days=7, feeds=["world"], need=["Where reports differ", "Timeline"], verify=["numbers", "names"], diversity=4),
    "sports": dict(days=5, feeds=["sports"], need=["Key facts"], verify=["scores", "names"], diversity=2),
    "f1": dict(days=7, feeds=["sports"], need=["Key facts"], verify=["scores", "names"], diversity=2),
    "weather": dict(days=3, feeds=["science", "world"], need=["Key facts", "Timeline"], verify=["numbers", "places"], diversity=2),
    "business": dict(days=7, feeds=["business"], need=["Key facts", "Where reports differ"], verify=["numbers"], diversity=3),
    "tech": dict(days=10, feeds=["technology"], need=["Key facts"], verify=["names"], diversity=3),
    "celebrity": dict(days=7, feeds=["entertainment"], need=["Key facts", "Where reports differ"], verify=["names", "rumour_flag"], diversity=3),
    "entertainment": dict(days=14, feeds=["entertainment"], need=["Key facts"], verify=["names"], diversity=2),
    "health": dict(days=14, feeds=["health", "science"], need=["Key facts", "Where reports differ"], verify=["numbers"], diversity=3),
    "crime": dict(days=14, feeds=["nation", "world"], need=["Key facts", "Timeline"], verify=["quotes", "names", "allegation_flag"], diversity=3),
    "general": dict(days=14, feeds=["world"], need=["Key facts", "Timeline"], verify=["names"], diversity=3),
}

def classify(question):
    """Return (category, secondary list, confidence 0..1). Counts keyword hits; f1 beats sports."""
    q = (question or "").lower()
    hits = {c: len(re.findall(p, q)) for c, p in CATEGORIES.items()}
    ranked = sorted([c for c in hits if hits[c]], key=lambda c: -hits[c])
    if not ranked:
        return "general", [], 0.2
    top = ranked[0]
    if "f1" in ranked and "sports" in ranked:
        top = "f1"; ranked.remove("f1"); ranked.insert(0, "f1")
    conf = min(1.0, 0.45 + 0.2 * hits[top] - (0.15 if len(ranked) > 1 and hits[ranked[1]] == hits[top] else 0))
    return top, [c for c in ranked if c != top][:2], round(conf, 2)

def route(question, llm=None):
    cat, sec, conf = classify(question)
    if conf < 0.5 and llm:
        try:
            ans = (llm("Classify this news question into one of: %s. Reply with one word.\n%s" % (", ".join(PROFILES), question)) or "").strip().lower()
            if ans in PROFILES: cat, conf = ans, 0.6
        except Exception:
            pass
    prof = dict(PROFILES[cat])
    mode = os.environ.get("NEWSNERD_FORCE_MODE") if os.environ.get("NEWSNERD_FORCE_MODE") in ("light", "heavy") else choose_mode(question, cat)  # benchmark override
    return dict(category=cat, secondary=sec, confidence=conf, profile=prof, mode=mode)

def choose_mode(question, cat):
    """light for short single-fact asks, heavy for disputed or multi-part topics."""
    words = len((question or "").split())
    if cat in ("politics", "diplomacy", "conflict", "crime", "health") or words > 14 or re.search(r"\b(why|compare|versus|vs|timeline|what happened|differ)\b", (question or "").lower()):
        return "heavy"
    return "light"
