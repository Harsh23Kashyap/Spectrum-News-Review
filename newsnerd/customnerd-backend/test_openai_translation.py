"""Offline tests for the OpenAI translation fallback and the multilingual matching fixes.

No network and no paid calls: Google and OpenAI are replaced with fakes.
Run: python -m pytest -q test_openai_translation.py
"""
import json
import os
import types

import pytest

import openai_translation as ot
import user_search_apis as u
import helper_functions as h


class FakeCompletions:
    """Stands in for client.chat.completions; translates by prefixing 'EN:'."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def create(self, model, messages, response_format=None, **kw):
        self.calls.append({"model": model, "messages": messages, "json": bool(response_format), "kw": kw})
        if self.fail:
            raise RuntimeError("openai down")
        user = messages[-1]["content"]
        if response_format:
            items = json.loads(user)["items"]
            content = json.dumps({"translations": ["EN:" + t for t in items]})
        else:
            content = "EN:" + user
        usage = types.SimpleNamespace(prompt_tokens=10, completion_tokens=5)
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=content))], usage=usage)


@pytest.fixture
def fake_openai(monkeypatch):
    fake = FakeCompletions()
    client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=fake))
    monkeypatch.setattr(ot, "_client", lambda: client)
    ot._cache.clear()
    for k in ot._usage:
        ot._usage[k] = 0
    monkeypatch.setattr(u, "_google_blocked_until", 0.0)
    monkeypatch.delenv("NEWSNERD_TRANSLATOR", raising=False)
    return fake


def google_429(monkeypatch):
    """Make both Google paths answer 429 and count the attempts."""
    attempts = []

    class Resp:
        status_code = 429

    def http(chunk, target_language, source_language="auto"):
        attempts.append(chunk)
        err = RuntimeError("429 Client Error: Too Many Requests")
        err.response = Resp()
        raise err

    monkeypatch.setattr(u, "_translate_chunk_google_http", http)
    monkeypatch.setattr(u, "GoogleTranslator", None, raising=False)
    return attempts


def test_google_429_switches_to_openai_and_starts_cooldown(fake_openai, monkeypatch):
    attempts = google_429(monkeypatch)
    assert u.translate_text_google("Hola mundo", "en", "es") == "EN:Hola mundo"
    assert attempts, "Google is tried first"
    assert u._google_translate_blocked()
    n = len(attempts)
    assert u.translate_text_google("Adiós", "en", "es") == "EN:Adiós"
    assert len(attempts) == n, "Google is skipped during the 30-minute cooldown"


def test_cooldown_expires(fake_openai, monkeypatch):
    google_429(monkeypatch)
    u.translate_text_google("Hola", "en", "es")
    monkeypatch.setattr(u, "_google_blocked_until", 0.0)
    assert not u._google_translate_blocked()


def test_both_fail_keeps_original_text(fake_openai, monkeypatch):
    google_429(monkeypatch)
    fake_openai.fail = True
    assert u.translate_text_google("Texto original", "en", "es") == "Texto original"


def test_cache_means_no_second_paid_call(fake_openai, monkeypatch):
    google_429(monkeypatch)
    u.translate_text_google("Hola", "en", "es")
    calls = len(fake_openai.calls)
    assert u.translate_text_google("Hola", "en", "es") == "EN:Hola"
    assert len(fake_openai.calls) == calls


def test_headlines_are_batched(fake_openai, monkeypatch):
    google_429(monkeypatch)
    headlines = [f"Titular {i}" for i in range(30)]
    u.prime_translations(headlines, "en", "es")
    # One probe (first headline, single call) plus one JSON batch for the other 29.
    assert len(fake_openai.calls) == 2
    assert fake_openai.calls[-1]["json"]
    calls = len(fake_openai.calls)
    assert [u.translate_text_google(t, "en", "es") for t in headlines] == ["EN:" + t for t in headlines]
    assert len(fake_openai.calls) == calls, "per-headline calls are served from the cache"


def test_bad_batch_reply_falls_back_to_single_calls(fake_openai):
    original = fake_openai.create

    def short_batch(model, messages, response_format=None, **kw):
        if response_format:
            fake_openai.calls.append({"json": True})
            usage = types.SimpleNamespace(prompt_tokens=1, completion_tokens=1)
            msg = types.SimpleNamespace(content=json.dumps({"translations": ["only one"]}))
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)], usage=usage)
        return original(model, messages, response_format, **kw)

    fake_openai.create = short_batch
    assert ot.translate_batch(["uno", "dos"], "es", "en") == ["EN:uno", "EN:dos"]


def test_off_switch_never_calls_openai(fake_openai, monkeypatch):
    google_429(monkeypatch)
    monkeypatch.setenv("NEWSNERD_TRANSLATOR", "google")
    assert u.translate_text_google("Hola", "en", "es") == "Hola"
    u.prime_translations(["Hola", "Adiós"], "en", "es")
    assert fake_openai.calls == []


def test_no_temperature_and_configured_model(fake_openai, monkeypatch):
    monkeypatch.setenv("NEWSNERD_TRANSLATOR", "openai")
    monkeypatch.setenv("NEWSNERD_TRANSLATION_MODEL", "gpt-test")
    u.translate_text_google("Hola", "en", "es")
    call = fake_openai.calls[-1]
    assert call["model"] == "gpt-test"
    assert "temperature" not in call["kw"]


def test_answer_instructions_keep_citations_and_formatting(fake_openai, monkeypatch):
    monkeypatch.setenv("NEWSNERD_TRANSLATOR", "openai")
    u.translate_text_google("Key facts:\n- A [1]\n- B [2, 3]", "es", "en")
    system = fake_openai.calls[-1]["messages"][0]["content"]
    assert "[1]" in system and "markdown" in system.lower()


def test_usage_is_counted(fake_openai, monkeypatch):
    monkeypatch.setenv("NEWSNERD_TRANSLATOR", "openai")
    u.translate_text_google("Hola", "en", "es")
    snap = ot.usage_snapshot()
    assert snap["requests"] == 1 and snap["prompt_tokens"] == 10 and snap["completion_tokens"] == 5


def test_long_descriptions_are_trimmed_before_translation():
    long_text = "Primera frase del artículo. " * 100
    trimmed = u._trim_description_for_translation(long_text)
    assert len(trimmed) <= 700 and trimmed.endswith(".")
    assert u._trim_description_for_translation("Corta.") == "Corta."


def test_query_translation_uses_headline_wording_instructions(fake_openai):
    ot.translate_queries(["midterm elections result"], "auto", "de")
    system = fake_openai.calls[-1]["messages"][0]["content"]
    assert "headlines" in system and "borrowed" in system


# --- matching fixes ---------------------------------------------------------

def _score(headline, queries):
    return u._score_item_match(u._normalize_text(headline), u._build_query_terms(queries))[0]


def test_word_endings_match():
    assert _score("US-Republikaner nach den Midterms", ["midterm elections"]) >= 1
    assert _score("Les résultats des élections", ["election result"]) >= 1


def test_accents_are_folded_for_latin_only():
    assert u._fold_latin_accents("élections für") == "elections fur"
    assert u._fold_latin_accents("Сергей й") == "Сергей й"
    assert u._fold_latin_accents("चुनाव परिणाम") == "चुनाव परिणाम"


def test_function_words_are_not_search_terms():
    terms = u._build_query_terms(["résultats des élections", "resultado de las elecciones", "der Wahlen", "het nieuws"])
    assert not {"des", "las", "der", "het"} & terms


def test_two_letter_acronyms_match_whole_words_only():
    terms = u._build_query_terms(["AI regulation", "regulación de la IA"])
    assert {"ai", "ia"} <= terms
    assert "us" not in u._build_query_terms(["US election"])
    assert _score("La burbuja de la IA", ["AI regulation", "regulación de la IA"]) >= 1
    assert _score("He said the main issue was rain", ["AI regulation"]) == 0


def test_acronym_only_hits_do_not_count_as_recall():
    articles = [{"title": "KI-Aktien erholen sich"}, {"title": "Tanzen und KI"}]
    terms = u._build_query_terms(["AI regulation", "KI-Regulierung"])
    assert u._count_query_overlap(articles, terms) == 0


# --- citations of original-language titles ----------------------------------

def _extract(ref):
    import inspect, re
    src = inspect.getsource(h)
    start = src.index("    def extract_title_and_doi(ref: str):")
    end = src.index("    for ref_line in reference_lines:", start)
    ns = {"re": re}
    exec("\n".join(line[4:] for line in src[start:end].splitlines()), ns)
    return ns["extract_title_and_doi"](ref)[0]


def test_citation_titles_with_inner_quotes():
    assert _extract('[1] "Les marchés chutent mais “savent qu’il y a une bataille”", La Libre, 2026-11-06') \
        == "Les marchés chutent mais “savent qu’il y a une bataille”"
    assert _extract('[1] "Black hole": analysis of the votes, La Libre, 2026-11-05').startswith("Black hole")
    assert _extract('[2] "Plain title", Spiegel, 2026-11-06') == "Plain title"
