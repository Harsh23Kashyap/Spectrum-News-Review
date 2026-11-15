"""OpenAI translation fallback for NewsNerd.

Google's free translate endpoints now answer 429 even to single requests (Nov
2026), so non-English sources and answers went untranslated. This module
translates with an OpenAI model instead:

- `translate_one(text, source, target)` for single strings (questions, answers)
- `translate_batch(texts, source, target)` for many headlines in one request
- an in-process LRU cache so the same headline is never paid for twice
- token counters (`usage_snapshot()`) to measure the real cost

Settings (variables.env):
  NEWSNERD_TRANSLATOR         auto (Google, then OpenAI) | openai | google
  NEWSNERD_TRANSLATION_MODEL  default gpt-5.4-nano

Every function returns None on failure; callers keep the original text, so a
translation problem never breaks a search.
"""
import json
import logging
import os
import re
import threading
from collections import OrderedDict

DEFAULT_MODEL = "gpt-5.4-nano"
MAX_CACHE = 20000
MAX_BATCH_ITEMS = 40
MAX_BATCH_CHARS = 8000

LANGUAGE_NAMES = {
    "en": "English", "es": "Spanish", "fr": "French", "de": "German", "nl": "Dutch",
    "pt": "Portuguese", "uk": "Ukrainian", "ru": "Russian", "ro": "Romanian",
    "it": "Italian", "tr": "Turkish", "zh": "Chinese (Simplified)", "zh-cn": "Chinese (Simplified)",
    "zh-tw": "Chinese (Traditional)", "ko": "Korean", "hi": "Hindi",
}

_cache = OrderedDict()
_cache_lock = threading.Lock()
_usage = {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "strings": 0, "cache_hits": 0, "failures": 0}
_usage_lock = threading.Lock()


def mode():
    value = str(os.getenv("NEWSNERD_TRANSLATOR", "auto")).strip().lower()
    return value if value in {"auto", "openai", "google"} else "auto"


def model():
    return str(os.getenv("NEWSNERD_TRANSLATION_MODEL", DEFAULT_MODEL)).strip() or DEFAULT_MODEL


def language_name(code):
    code = str(code or "").strip().lower()
    if code in ("", "auto"):
        return None
    return LANGUAGE_NAMES.get(code, code)


def _key(text, source, target):
    return (str(source or "auto").lower(), str(target or "en").lower(), text)


def cache_get(text, source, target, count=True):
    k = _key(text, source, target)
    with _cache_lock:
        if k in _cache:
            _cache.move_to_end(k)
            if count:
                with _usage_lock:
                    _usage["cache_hits"] += 1
            return _cache[k]
    return None


def cache_put(text, source, target, translated):
    if not translated:
        return
    with _cache_lock:
        _cache[_key(text, source, target)] = translated
        _cache.move_to_end(_key(text, source, target))
        while len(_cache) > MAX_CACHE:
            _cache.popitem(last=False)


def usage_snapshot():
    with _usage_lock:
        return dict(_usage)


def _client():
    try:
        from openai_executions import client
        return client
    except Exception:
        return None


def _record(resp, strings):
    u = getattr(resp, "usage", None)
    with _usage_lock:
        _usage["requests"] += 1
        _usage["strings"] += strings
        _usage["prompt_tokens"] += int(getattr(u, "prompt_tokens", 0) or 0)
        _usage["completion_tokens"] += int(getattr(u, "completion_tokens", 0) or 0)
        snapshot = dict(_usage)
    print(f"[openai_translation] usage so far: {snapshot}")


def _fail():
    with _usage_lock:
        _usage["failures"] += 1


def _instructions(source, target):
    src = language_name(source)
    tgt = language_name(target) or "English"
    from_part = f"from {src} " if src else ""
    return (f"You translate news text {from_part}into {tgt}. Translate faithfully and completely. "
            "Keep names, numbers, quotes and dates exactly. Keep line breaks, markdown, links and citation "
            "markers such as [1] or [2, 3] unchanged. Do not add, summarize, explain or censor. "
            "If a string is already in the target language, return it unchanged.")


# This is a structural check, not proof of a faithful translation. Preserve the
# exact ordered citation markers and ordinary HTTP(S) link tokens. Markdown link
# labels may be translated; their destinations may not. Rejecting a translated
# batch item returns None for that item without retrying the same paid request.
_CITATIONS = re.compile(r"\[\d+(?:\s*[,;\-–]\s*\d+)*\]")
_URLS = re.compile(r"""https?://[^\s<>\[\]()"']+""")


def _preserves_references(original, translated):
    return (_CITATIONS.findall(original) == _CITATIONS.findall(translated)
            and _URLS.findall(original) == _URLS.findall(translated))


def translate_one(text, source="auto", target="en"):
    """Translate one string; None on failure."""
    text = str(text or "")
    if not text.strip():
        return text
    cached = cache_get(text, source, target)
    if cached is not None:
        return cached
    client = _client()
    if client is None:
        _fail()
        return None
    try:
        resp = client.chat.completions.create(
            model=model(),
            messages=[{"role": "system", "content": _instructions(source, target) + " Reply with the translation only."},
                      {"role": "user", "content": text}],
        )
        _record(resp, 1)
        out = (resp.choices[0].message.content or "").strip()
    except Exception as exc:
        logging.warning("[openai_translation] single translation failed: %s", str(exc)[:200])
        _fail()
        return None
    if not out or not _preserves_references(text, out):
        _fail()
        return None
    cache_put(text, source, target, out)
    return out


def _query_instructions(source, target):
    tgt = language_name(target) or "English"
    return (f"You turn news search queries into {tgt} search queries. Write each one the way {tgt}-language "
            "news headlines would phrase it, so it matches their wording: where local media use a borrowed "
            "English word or name (for example 'Midterms', 'Brexit', 'Starlink'), use that word, not a literal "
            "translation. Keep names and search operators such as OR, quotes and minus signs. Keep each query "
            "short; do not explain.")


def _translate_chunk(texts, source, target, instructions=None):
    client = _client()
    if client is None:
        return None
    payload = json.dumps({"items": texts}, ensure_ascii=False)
    try:
        resp = client.chat.completions.create(
            model=model(),
            response_format={"type": "json_object"},
            messages=[{"role": "system", "content": (instructions or _instructions(source, target)) +
                       ' You receive JSON {"items": [...]}. Reply with JSON {"translations": [...]} containing '
                       "exactly one translation per item, in the same order."},
                      {"role": "user", "content": payload}],
        )
        _record(resp, len(texts))
        raw = resp.choices[0].message.content or ""
        out = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip()))["translations"]
    except Exception as exc:
        logging.warning("[openai_translation] batch translation failed: %s", str(exc)[:200])
        return None
    if not isinstance(out, list) or len(out) != len(texts) or not all(isinstance(x, str) for x in out):
        logging.warning("[openai_translation] batch reply had %s items for %d inputs", len(out) if isinstance(out, list) else "?", len(texts))
        return None
    stripped = [x.strip() for x in out]
    if instructions is None:
        # A malformed JSON batch still uses the existing single-item fallback.
        # A structurally valid batch with changed references must not buy retries.
        return [value if _preserves_references(original, value) else None
                for original, value in zip(texts, stripped)]
    return stripped


def translate_batch(texts, source="auto", target="en"):
    """Translate many strings with few requests; returns a list (None where it failed)."""
    texts = [str(t or "") for t in texts]
    results = [None] * len(texts)
    todo = []
    for i, t in enumerate(texts):
        if not t.strip():
            results[i] = t
            continue
        cached = cache_get(t, source, target)
        if cached is not None:
            results[i] = cached
        else:
            todo.append(i)
    unique = list(dict.fromkeys(texts[i] for i in todo))
    chunk, size = [], 0
    chunks = []
    for t in unique:
        if chunk and (len(chunk) >= MAX_BATCH_ITEMS or size + len(t) > MAX_BATCH_CHARS):
            chunks.append(chunk); chunk, size = [], 0
        chunk.append(t); size += len(t)
    if chunk:
        chunks.append(chunk)
    for c in chunks:
        out = _translate_chunk(c, source, target)
        if out is None:  # one bad batch must not lose every string: retry singly
            out = [translate_one(t, source, target) for t in c]
        for original, translated in zip(c, out):
            if translated:
                cache_put(original, source, target, translated)
    for i in todo:
        results[i] = cache_get(texts[i], source, target, count=False) if texts[i].strip() else texts[i]
        if results[i] is None:
            _fail()
    return results


def translate_queries(queries, source="auto", target="en"):
    """Search queries phrased the way target-language headlines would; list (None where it failed)."""
    queries = [str(q or "").strip() for q in queries]
    tag = f"query:{target}"
    out = [cache_get(q, source, tag) if q else q for q in queries]
    todo = list(dict.fromkeys(q for q, o in zip(queries, out) if q and o is None))
    if todo:
        translated = _translate_chunk(todo, source, target, _query_instructions(source, target))
        if translated is None:
            _fail()
        else:
            for q, t in zip(todo, translated):
                if t:
                    cache_put(q, source, tag, t)
            out = [cache_get(q, source, tag, count=False) if q else q for q in queries]
    return out
