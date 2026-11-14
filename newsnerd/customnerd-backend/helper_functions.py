import shutil
from dotenv import load_dotenv
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from typing import Any, Dict, Optional, Tuple, Union
from env_loader import load_app_env
from pathlib import Path
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlsplit, urlunsplit
from datetime import datetime, timezone
import hashlib
import sqlite3
import threading

import ssl
ssl._create_default_https_context = ssl._create_unverified_context
import os
import xml.etree.ElementTree as ET

# Load environment variables from the selected app env file (dev/prod/legacy).
# Do not override already-exported env vars (important for deployment platforms).
load_app_env(override=False)

from generic_prompts import *

# Question to Query
import pandas as pd
import random
import time
import math
import numpy as np

import logging

# Database
import ast
import mysql.connector
from mysql.connector import Error
from scipy import spatial # for calculating vector similarities for search
import json
import itertools
import fitz
import re
import subprocess 
import html

# Information Retrieval
from Bio import Entrez
from Bio.Entrez import efetch, esearch
from metapub import PubMedFetcher
import re
import requests
from bs4 import BeautifulSoup
from openai_prompts import *

# Token Clean-Up
import tiktoken
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Summarizer
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import cycle
import string
from tenacity import retry # Exponential Backoff
# wait_random_exponential stop_after_attempt

# Output Synthesis
import textwrap
MAX_RETRIES = 3            # network / rate-limit retries
BACKOFF_SECS = 2           # exponential back-off base

# Import LLM execution modules
from openai_executions import (
    determine_question_validity_openai, query_generation_openai, get_article_type_openai,
    generate_content_from_pdf_openai, section_match_openai, generate_final_response_openai,
    generate_code_from_content_openai, generate_prompt_from_content_openai, _retryable_openai_call
)
from gemini_executions import (
    determine_question_validity_gemini, query_generation_gemini, get_article_type_gemini,
    generate_content_from_pdf_gemini, section_match_gemini, generate_final_response_gemini,
    generate_code_from_content_gemini, generate_prompt_from_content_gemini, _retryable_gemini_call
)

def get_llm_client():
    """
    Get the appropriate LLM client based on the LLM environment variable.
    Dynamically reads the LLM preference from environment variables.
    """
    # Reload environment variables to get the latest LLM setting
    load_app_env(override=False)
    
    # Get the current LLM preference from environment
    llm_preference = os.getenv('LLM', 'OpenAI').strip('"')
    
    if llm_preference.lower() == 'gemini':
        return 'gemini'
    else:
        return 'openai'

"""# Step1. Evaluate Question Validity
We do not answer questions related to meal-planning or recipe creation.
* This filter will return `FALSE` if it is not a valid question, in other words, it is a meal-planning/recipe creation question.
* This filter will return `TRUE` if it is a valid question that we will answer.
"""

def determine_question_validity(query):
    """
    Determines if the user's question is one that we can answer.

    Parameters:
    - query (str): The user's question.

    Returns:
    - question_validity (str): "True", "False - Recipe", or "False - Animal".
    """
    llm_client = get_llm_client()
    
    if llm_client == 'openai':
        return determine_question_validity_openai(query, DETERMINE_QUESTION_VALIDITY_PROMPT)
    else:
        return determine_question_validity_gemini(query, DETERMINE_QUESTION_VALIDITY_PROMPT)


"""# If Valid Question

## Step2. Query Generation
"""


def query_generation(query):
    """
    Generates a total of 5 PubMed queries that are aggregated together into a list:
    - 1 query built directly from the user's question that is meant to retrieve articles that provide general context
    - 4 queries to represent the top points of contention around the topic and retrieve articles that may provide more clarity

    Parameters:
    - query (str): The user's question.

    Returns:
    - general_query (str): The broad query that will retrieve articles related to a specific topic.
    - query_contention (str): A list of 4 queries to represent the top points of contention around the topic.
    - query_list (list): A list of all 5 queries generated.
    """
    llm_client = get_llm_client()
    
    # Check if query contention is enabled
    from openai_prompts import QUERY_CONTENTION_ENABLED
    
    if llm_client == 'openai':
        general_query, query_contention = query_generation_openai(query, GENERAL_QUERY_PROMPT, QUERY_CONTENTION_PROMPT, QUERY_CONTENTION_ENABLED)
    else:
        general_query, query_contention = query_generation_gemini(query, GENERAL_QUERY_PROMPT, QUERY_CONTENTION_PROMPT, QUERY_CONTENTION_ENABLED)

    if QUERY_CONTENTION_ENABLED:
        #### AGGREGATE ALL 5 QUERIES
        pattern = r"Query: (.*)"
        matches = re.findall(pattern, query_contention)
        query_list = matches + [general_query]
    else:
        # Skip contention queries when disabled
        query_contention = "Query contention disabled"
        query_list = [general_query]

    return general_query, query_contention, query_list


"""## Step3. Information Retrieval"""

def exponential_backoff(func, *args, **kwargs):
        retries = 5
        wait = 1 

        for i in range(retries):
            try:
                result = func(*args, **kwargs)
                if result:
                    return result
            except Exception as e:
                print(f"Attempt {i+1} failed: {str(e)}")
                time.sleep(wait)
                wait *= 2 ** i + (random.uniform(0, 1) * 0.1) 
        return None

# _retryable_openai_call moved to openai_executions.py

# --------------------------------------------------------------------------- #
# 1. helper
# --------------------------------------------------------------------------- #
def _flatten_authors(raw) -> str:
    """
    Accepts str · list[str] · list[dict] · dict  → returns a comma-separated
    author string or "".
    """
    if not raw:
        return ""

    # single string
    if isinstance(raw, str):
        return raw.strip()

    # single dict  ➜ wrap in list and recurse
    if isinstance(raw, dict):
        return _flatten_authors([raw])

    # list case
    if isinstance(raw, list):
        names = []
        for item in raw:
            if isinstance(item, str):
                names.append(item.strip())
            elif isinstance(item, dict):
                # grab the first plausible name-ish key
                for key in ("name", "full_name", "fullname", "author", "given", "family"):
                    if item.get(key):
                        names.append(str(item[key]).strip())
                        break
            else:
                # fallback – stringify whatever it is
                names.append(str(item).strip())
        return ", ".join([n for n in names if n])   # strip empties

    # anything else – stringify
    return str(raw).strip()


def _safe_json_loads(raw: str) -> Dict[str, Any]:
    """
    Attempts to parse a JSON string that may be wrapped in ``` fences,
    contain trailing commas, or be otherwise slightly malformed.
    Returns {} on failure.
    """
    if not raw:
        return {}

    # remove markdown fences and language hints
    cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", raw, flags=re.IGNORECASE).strip()

    # remove common trailing commas (very permissive)
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        logging.warning("[safe_json_loads] JSON decode failed; returning empty dict.")
        return {}


def _coerce_to_str(val: Any, default: str = "") -> str:
    """Return `val` as str if truthy, else default."""
    return str(val).strip() if val else default


def _ensure_fields(d: Dict[str, Any], reference: Dict[str, Any]) -> Dict[str, Any]:
    """Guarantees all keys from `reference` exist in d, filling missing with blank / None.

    Returns a NEW dict that preserves ALL of d (including extra fields not
    in `reference`, e.g. groundnews_v2's `_groundnews` trust badges, custom
    domain metadata) AND fills in any missing reference fields from
    `reference`'s defaults. Mutates and returns a shallow copy of d.
    """
    if d is None:
        d = {}
    out = dict(d)
    for k, v in reference.items():
        out.setdefault(k, v)
    return out


# ---------- 2. canonical defaults -------------------------------------------- #


DEFAULT_ARTICLE: Dict[str, Any] = {
    "title": "",
    "title_original": "",
    "publication_type": "",
    "url": "",
    "abstract": "",
    "citations": "",
    "author_name": "",
    "summary": "",
    "is_relevant": True,
    "id": "",
    "doi": "",
    "date": "",
    "journal": "",
    "source": "",
    "source_language": "",
    "source_factuality": "",
    "description_original": "",
    "publishedAt": "",
    "content_access": "",
    "citation_scope_note": "",
    "keywords": "",
    "entities": "",
    "thumbnail_url": "",
    "image_url": "",
    "resolved_thumbnail_url": "",
    "resolved_source_url": "",
}


ARTICLE_TAG_STOPWORDS = {
    "about", "after", "again", "against", "also", "and", "are", "because", "been",
    "between", "from", "have", "into", "latest", "more", "news", "over", "that",
    "the", "their", "there", "this", "through", "updates", "were", "with", "world",
}


def _extract_lightweight_article_tags(article_data: Dict[str, Any], raw_text: str) -> Tuple[str, str]:
    """
    Deterministic tags for cache reuse. This avoids adding another LLM call just
    to populate reusable article metadata.
    """
    tag_text = " ".join(
        [
            str(article_data.get("title") or ""),
            str(article_data.get("title_original") or ""),
            str(article_data.get("abstract") or ""),
            str(article_data.get("description_original") or ""),
            str(raw_text or "")[:3000],
        ]
    )
    tokens = [
        token.casefold()
        for token in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", tag_text)
        if token.casefold() not in ARTICLE_TAG_STOPWORDS
    ]
    keyword_counts = Counter(tokens)
    keywords = ", ".join(token for token, _count in keyword_counts.most_common(12))

    entity_candidates = re.findall(
        r"\b(?:[A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,4})\b",
        tag_text,
    )
    entity_counts = Counter(
        entity.strip()
        for entity in entity_candidates
        if len(entity.strip()) >= 3 and entity.strip().casefold() not in ARTICLE_TAG_STOPWORDS
    )
    entities = ", ".join(entity for entity, _count in entity_counts.most_common(12))
    return keywords, entities


PROCESSED_ARTICLE_CACHE_ENABLED = (
    str(os.getenv("NEWSNERD_PROCESSED_ARTICLE_CACHE_ENABLED", "1")).strip().lower()
    not in {"0", "false", "no", "off"}
)
QUERY_NEUTRAL_ARTICLE_CACHE_ENABLED = (
    str(os.getenv("NEWSNERD_QUERY_NEUTRAL_ARTICLE_CACHE_ENABLED", "1")).strip().lower()
    not in {"0", "false", "no", "off"}
)
PROCESSED_ARTICLE_PROMPT_VERSION = str(
    os.getenv("NEWSNERD_PROCESSED_ARTICLE_PROMPT_VERSION", "article-processing-v1")
).strip()
PROCESSED_ARTICLE_MODEL_VERSION = str(
    os.getenv("NEWSNERD_PROCESSED_ARTICLE_MODEL_VERSION", "default")
).strip()

PROCESSED_ARTICLES_DB_PATH = Path(__file__).with_name("processed_articles_cache.sqlite3")
_PROCESSED_ARTICLE_DB_INIT_LOCK = threading.Lock()
_PROCESSED_ARTICLE_DB_WRITE_LOCK = threading.Lock()
_PROCESSED_ARTICLE_DB_READY = False

_TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
    "mc_cid",
    "mc_eid",
    "igshid",
    "ref",
    "ref_src",
    "source",
    "src",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash_sha256(value: str) -> str:
    return hashlib.sha256(str(value or "").encode("utf-8", errors="ignore")).hexdigest()


def _normalize_url_for_cache(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        split = urlsplit(raw)
    except Exception:
        return raw

    scheme = (split.scheme or "https").lower()
    host = (split.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    path = split.path or ""
    if path != "/" and path.endswith("/"):
        path = path[:-1]

    cleaned_pairs = []
    for key, val in parse_qsl(split.query, keep_blank_values=False):
        key_norm = str(key or "").strip().lower()
        if not key_norm or key_norm in _TRACKING_QUERY_PARAMS:
            continue
        cleaned_pairs.append((key, val))
    cleaned_query = urlencode(sorted(cleaned_pairs))

    return urlunsplit((scheme, host, path, cleaned_query, ""))


def _open_processed_articles_db():
    conn = sqlite3.connect(str(PROCESSED_ARTICLES_DB_PATH), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _ensure_processed_article_cache_db():
    global _PROCESSED_ARTICLE_DB_READY
    if _PROCESSED_ARTICLE_DB_READY:
        return
    with _PROCESSED_ARTICLE_DB_INIT_LOCK:
        if _PROCESSED_ARTICLE_DB_READY:
            return
        conn = _open_processed_articles_db()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS processed_articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    article_id TEXT NOT NULL,
                    source_url TEXT,
                    normalized_url TEXT,
                    article_title TEXT,
                    raw_content TEXT,
                    processed_content TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    query_hash TEXT NOT NULL,
                    source_language TEXT,
                    model_version TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ok',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_accessed_at TEXT NOT NULL,
                    UNIQUE(article_id, content_hash, query_hash, model_version, prompt_version)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_processed_articles_normalized_url "
                "ON processed_articles(normalized_url)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_processed_articles_last_accessed "
                "ON processed_articles(last_accessed_at)"
            )
            conn.commit()
            _PROCESSED_ARTICLE_DB_READY = True
        finally:
            conn.close()


def _build_article_cache_id(normalized_url: str, title_hint: str) -> str:
    if normalized_url:
        return f"url::{_hash_sha256(normalized_url)}"
    return f"title::{_hash_sha256(str(title_hint or '').strip().lower())}"


def _load_cached_processed_article(
    article_id: str,
    content_hash: str,
    query_hash: str,
    model_version: str,
    prompt_version: str,
):
    if not PROCESSED_ARTICLE_CACHE_ENABLED:
        return None
    _ensure_processed_article_cache_db()

    conn = _open_processed_articles_db()
    try:
        row = conn.execute(
            """
            SELECT id, processed_content
            FROM processed_articles
            WHERE article_id = ?
              AND content_hash = ?
              AND query_hash = ?
              AND model_version = ?
              AND prompt_version = ?
              AND status = 'ok'
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (article_id, content_hash, query_hash, model_version, prompt_version),
        ).fetchone()

        if not row and QUERY_NEUTRAL_ARTICLE_CACHE_ENABLED:
            row = conn.execute(
                """
                SELECT id, processed_content
                FROM processed_articles
                WHERE article_id = ?
                  AND content_hash = ?
                  AND model_version = ?
                  AND prompt_version = ?
                  AND status = 'ok'
                ORDER BY last_accessed_at DESC, updated_at DESC
                LIMIT 1
                """,
                (article_id, content_hash, model_version, prompt_version),
            ).fetchone()

        if not row:
            return None

        now_iso = _utc_now_iso()
        conn.execute(
            "UPDATE processed_articles SET last_accessed_at = ? WHERE id = ?",
            (now_iso, int(row["id"])),
        )
        conn.commit()

        try:
            payload = json.loads(str(row["processed_content"] or "{}"))
        except Exception:
            return None
        return payload if isinstance(payload, dict) else None
    finally:
        conn.close()


def _store_cached_processed_article(
    *,
    article_id: str,
    source_url: str,
    normalized_url: str,
    article_title: str,
    raw_content: str,
    processed_payload: Dict[str, Any],
    content_hash: str,
    query_hash: str,
    source_language: str,
    model_version: str,
    prompt_version: str,
):
    if not PROCESSED_ARTICLE_CACHE_ENABLED:
        return
    _ensure_processed_article_cache_db()

    now_iso = _utc_now_iso()
    processed_content = json.dumps(processed_payload or {}, ensure_ascii=False)

    with _PROCESSED_ARTICLE_DB_WRITE_LOCK:
        conn = _open_processed_articles_db()
        try:
            conn.execute(
                """
                INSERT INTO processed_articles (
                    article_id, source_url, normalized_url, article_title, raw_content,
                    processed_content, content_hash, query_hash, source_language,
                    model_version, prompt_version, status, created_at, updated_at, last_accessed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ok', ?, ?, ?)
                ON CONFLICT(article_id, content_hash, query_hash, model_version, prompt_version)
                DO UPDATE SET
                    source_url = excluded.source_url,
                    normalized_url = excluded.normalized_url,
                    article_title = excluded.article_title,
                    raw_content = excluded.raw_content,
                    processed_content = excluded.processed_content,
                    source_language = excluded.source_language,
                    status = 'ok',
                    updated_at = excluded.updated_at,
                    last_accessed_at = excluded.last_accessed_at
                """,
                (
                    article_id,
                    str(source_url or ""),
                    str(normalized_url or ""),
                    str(article_title or ""),
                    str(raw_content or ""),
                    processed_content,
                    str(content_hash or ""),
                    str(query_hash or ""),
                    str(source_language or ""),
                    str(model_version or ""),
                    str(prompt_version or ""),
                    now_iso,
                    now_iso,
                    now_iso,
                ),
            )
            conn.commit()
        finally:
            conn.close()

# --------------------------------------------------------------------------- #
# 3.  Low-level helpers                                                       #
# --------------------------------------------------------------------------- #
# _retryable_openai_call moved to openai_executions.py


def _safe_json_loads(raw: str) -> Dict[str, Any]:
    """Parse possibly-malformed JSON; return {} on failure."""
    if not raw:
        return {}
    cleaned = re.sub(r"```(?:json)?\s*|\s*```", "", raw, flags=re.I).strip()
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)  # rm trailing commas
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        logging.warning("[safe_json_loads] JSON decode failed.")
        return {}


def _coerce_to_str(val: Any, default: str = "") -> str:
    """Return a stripped string or default."""
    return str(val).strip() if val else default


def _ensure_fields(d: Dict[str, Any],
                   reference: Dict[str, Any]) -> Dict[str, Any]:
    """Guarantee all keys from reference exist in d (preserves d's extra fields)."""
    if d is None:
        d = {}
    out = dict(d)
    for k, v in reference.items():
        out.setdefault(k, v)
    return out


def _flatten_authors(raw: Any) -> str:
    """Robustly flatten author data into a comma-separated string."""
    if not raw:
        return ""
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, dict):
        return _flatten_authors([raw])
    if isinstance(raw, list):
        names = []
        for item in raw:
            if isinstance(item, str):
                names.append(item.strip())
            elif isinstance(item, dict):
                for key in ("name", "full_name", "fullname",
                            "author", "given", "family"):
                    if item.get(key):
                        names.append(str(item[key]).strip())
                        break
            else:
                names.append(str(item).strip())
        return ", ".join(filter(None, names))
    return str(raw).strip()

# --------------------------------------------------------------------------- #
# 4.  Main orchestrator                                                       #
# --------------------------------------------------------------------------- #
def organize_database_articles(
    article: Any,
    user_query: str,
    include_timing: bool = False,
) -> Union[Dict[str, Any], Tuple[Dict[str, Any], Dict[str, Any]]]:
    """
    Extract & normalise metadata from an arbitrary article payload while never
    crashing.  Returns the full DEFAULT_ARTICLE schema with all non-bool fields
    stringified.
    """
    step_start = time.perf_counter()
    stage_clock = step_start
    organize_timing = {
        "parse_seconds": 0.0,
        "clean_seconds": 0.0,
        "summarize_seconds": 0.0,
        "merge_dedup_seconds": 0.0,
        "cache_hit": False,
    }

    source_url = ""
    source_language_hint = ""
    title_hint = ""
    if isinstance(article, dict):
        source_url = _coerce_to_str(
            article.get("url") or article.get("source_url") or article.get("link")
        )
        source_language_hint = _coerce_to_str(article.get("source_language"))
        title_hint = _coerce_to_str(article.get("title_original") or article.get("title"))

    # 4.1  stringify the incoming payload ------------------------------------ #
    try:
        article_str = json.dumps(article, indent=2) if isinstance(article, dict) else str(article)
    except Exception:
        article_str = str(article) if article else ""
    if not article_str:
        logging.error("[organize] Empty article payload.")
        empty_result = DEFAULT_ARTICLE.copy()
        organize_timing["parse_seconds"] = round(max(0.0, time.perf_counter() - step_start), 4)
        if include_timing:
            return empty_result, organize_timing
        return empty_result

    normalized_url = _normalize_url_for_cache(source_url)
    article_cache_id = _build_article_cache_id(normalized_url, title_hint or article_str[:200])
    content_hash = _hash_sha256(article_str)
    query_hash = _hash_sha256(str(user_query or "").strip().lower())
    model_version = f"{get_llm_client()}::{PROCESSED_ARTICLE_MODEL_VERSION}"
    prompt_version = PROCESSED_ARTICLE_PROMPT_VERSION

    cached_payload = None
    try:
        cached_payload = _load_cached_processed_article(
            article_id=article_cache_id,
            content_hash=content_hash,
            query_hash=query_hash,
            model_version=model_version,
            prompt_version=prompt_version,
        )
    except Exception as cache_read_error:
        logging.warning(f"[article-cache] read failed: {cache_read_error}")
        cached_payload = None

    if isinstance(cached_payload, dict) and cached_payload:
        cached_article = _ensure_fields(cached_payload, DEFAULT_ARTICLE)
        organize_timing["parse_seconds"] = round(max(0.0, time.perf_counter() - stage_clock), 4)
        stage_clock = time.perf_counter()
        for key, value in cached_article.items():
            if key == "is_relevant":
                continue
            if isinstance(value, (dict, list)):
                # keep structured extras (e.g. _groundnews trust badges) as-is
                continue
            cached_article[key] = _coerce_to_str(value)
        if not cached_article.get("source_language") and source_language_hint:
            cached_article["source_language"] = source_language_hint
        if source_url and not cached_article.get("url"):
            cached_article["url"] = source_url
        # Re-attach any extra fields from the input article that aren't part
        # of DEFAULT_ARTICLE (e.g. groundnews_v2 `_groundnews` trust badges).
        # The cache only stores DEFAULT_ARTICLE fields, so input-side extras
        # must be re-attached here. We always overwrite (not just-if-missing)
        # so a fresh input value wins over a stale or wrong-type cached value.
        if isinstance(article, dict):
            for k, v in article.items():
                if k not in DEFAULT_ARTICLE:
                    cached_article[k] = v
        organize_timing["clean_seconds"] = round(max(0.0, time.perf_counter() - stage_clock), 4)
        organize_timing["cache_hit"] = True
        if include_timing:
            return cached_article, organize_timing
        return cached_article

    # 4.2  initial metadata extraction via LLM ------------------------------- #
    extraction_prompt = (
        "You are a strict JSON extractor for scientific records.\n"
        'Return ONLY a JSON object with keys: title, authors, abstract, journal, '
        'id, doi, url, date. Leave unknown fields null.'
    )
    llm_client = get_llm_client()
    if llm_client == 'openai':
        extraction_raw = _retryable_openai_call(
            messages=[
                {"role": "system", "content": extraction_prompt},
                {"role": "user",   "content": article_str},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
        )
    else:
        # For Gemini, we need to use a different approach since it doesn't support JSON response format
        extraction_raw = _retryable_gemini_call(
            prompt=f"{extraction_prompt}\n\nArticle: {article_str}",
            temperature=0.1
        )
    meta = _safe_json_loads(extraction_raw)
    organize_timing["parse_seconds"] = round(max(0.0, time.perf_counter() - stage_clock), 4)
    stage_clock = time.perf_counter()

    # 4.3  populate base record --------------------------------------------- #
    article_data = DEFAULT_ARTICLE.copy()
    article_data.update({
        "title":       _coerce_to_str(meta.get("title")),
        "author_name": _flatten_authors(meta.get("authors")),
        "abstract":    _coerce_to_str(meta.get("abstract")),
        "journal":     _coerce_to_str(meta.get("journal")),
        "id":          _coerce_to_str(meta.get("id")),
        "doi":         _coerce_to_str(meta.get("doi")),
        "url":         _coerce_to_str(meta.get("url")),
        "date":        _coerce_to_str(meta.get("date")),
    })

    # Preserve any extra fields from the input article that aren't part of
    # DEFAULT_ARTICLE — e.g. groundnews_v2 trust badges (`_groundnews`),
    # custom domain metadata, etc. Without this, downstream pipeline stages
    # that rebuild via DEFAULT_ARTICLE.copy() (cache path) would silently
    # drop them.
    if isinstance(article, dict):
        for k, v in article.items():
            if k not in article_data:
                article_data[k] = v

    if isinstance(article, dict):
        passthrough_fields = [
            "title_original",
            "description_original",
            "source",
            "source_language",
            "source_factuality",
            "publishedAt",
            "content_access",
            "citation_scope_note",
        ]
        for field_name in passthrough_fields:
            if field_name in article:
                article_data[field_name] = _coerce_to_str(article.get(field_name))

        if not article_data["title_original"] and article_data["title"]:
            article_data["title_original"] = article_data["title"]

        description_hint = _coerce_to_str(
            article.get("description_original") or article.get("description")
        )
        if len(article_data["abstract"]) < 40 and description_hint:
            article_data["abstract"] = description_hint[:2000]

    # 4.4  classify publication type ---------------------------------------- #
    pub_type_prompt = (
        "Classify the text as either 'review' or 'study'. "
        "Respond with exactly one lowercase word: review / study."
    )
    if llm_client == 'openai':
        pub_type_raw = _retryable_openai_call(
            messages=[
                {"role": "system", "content": pub_type_prompt},
                {"role": "user",   "content": article_str},
            ],
            temperature=0.0,
        ).strip().lower()
    else:
        pub_type_raw = _retryable_gemini_call(
            prompt=f"{pub_type_prompt}\n\nArticle: {article_str}",
            temperature=0.0
        ).strip().lower()
    if pub_type_raw in {"review", "study"}:
        article_data["publication_type"] = pub_type_raw
    organize_timing["clean_seconds"] = round(max(0.0, time.perf_counter() - stage_clock), 4)
    stage_clock = time.perf_counter()

    # 4.5  ensure abstract exists ------------------------------------------- #
    if len(article_data["abstract"]) < 40:
        abstract_prompt = (
            "Extract the abstract from the text. If absent, generate a concise "
            "abstract (≤150 words) covering objectives, methods, results, conclusion."
        )
        if llm_client == 'openai':
            article_data["abstract"] = _retryable_openai_call(
                messages=[
                    {"role": "system", "content": abstract_prompt},
                    {"role": "user",   "content": article_str},
                ],
                temperature=0.4,
            )[:4000]
        else:
            article_data["abstract"] = _retryable_gemini_call(
                prompt=f"{abstract_prompt}\n\nArticle: {article_str}",
                temperature=0.4
            )[:4000]

    # 4.6  user-tailored summary -------------------------------------------- #
    summary_prompt = (
        "Provide a 3-5 sentence summary tailored to the user query below. "
        "Emphasise study design & findings if this is a study, or themes if review.\n\n"
        f"User query: {user_query}"
    )
    if llm_client == 'openai':
        article_data["summary"] = _retryable_openai_call(
            messages=[
                {"role": "system", "content": summary_prompt},
                {"role": "user",   "content": article_data['abstract']},
            ],
            temperature=0.5,
        )
    else:
        article_data["summary"] = _retryable_gemini_call(
            prompt=f"{summary_prompt}\n\nAbstract: {article_data['abstract']}",
            temperature=0.5
        )

    # 4.7  fallback title / author extraction -------------------------------- #
    if not article_data["title"]:
        title_prompt = "Generate a concise, descriptive title for the article."
        if llm_client == 'openai':
            article_data["title"] = _retryable_openai_call(
                messages=[
                    {"role": "system", "content": title_prompt},
                    {"role": "user",   "content": article_str[:2000]},
                ],
                temperature=0.6,
            )[:300]
        else:
            article_data["title"] = _retryable_gemini_call(
                prompt=f"{title_prompt}\n\nArticle: {article_str[:2000]}",
                temperature=0.6
            )[:300]

    if not article_data["author_name"]:
        author_prompt = (
            "Extract author names from the text. If none discovered, return ''."
        )
        if llm_client == 'openai':
            article_data["author_name"] = _retryable_openai_call(
                messages=[
                    {"role": "system", "content": author_prompt},
                    {"role": "user",   "content": article_str},
                ],
                temperature=0.2,
            )[:500]
        else:
            article_data["author_name"] = _retryable_gemini_call(
                prompt=f"{author_prompt}\n\nArticle: {article_str}",
                temperature=0.2
            )[:500]
    organize_timing["summarize_seconds"] = round(max(0.0, time.perf_counter() - stage_clock), 4)
    stage_clock = time.perf_counter()

    if not article_data.get("keywords") or not article_data.get("entities"):
        keywords, entities = _extract_lightweight_article_tags(article_data, article_str)
        if not article_data.get("keywords"):
            article_data["keywords"] = keywords
        if not article_data.get("entities"):
            article_data["entities"] = entities

    # 4.8  final sanitation – **string-ify everything** ---------------------- #
    article_data = _ensure_fields(article_data, DEFAULT_ARTICLE)
    for k, v in article_data.items():
        if k == "is_relevant":                 # keep the bool as-is
            continue
        if isinstance(v, (dict, list)):       # keep structured extras (e.g. _groundnews) as-is
            continue
        article_data[k] = _coerce_to_str(v)

    try:
        _store_cached_processed_article(
            article_id=article_cache_id,
            source_url=source_url,
            normalized_url=normalized_url,
            article_title=article_data.get("title_original") or article_data.get("title", ""),
            raw_content=article_str,
            processed_payload=article_data,
            content_hash=content_hash,
            query_hash=query_hash,
            source_language=article_data.get("source_language", source_language_hint),
            model_version=model_version,
            prompt_version=prompt_version,
        )
    except Exception as cache_write_error:
        logging.warning(f"[article-cache] write failed: {cache_write_error}")
    organize_timing["merge_dedup_seconds"] = round(max(0.0, time.perf_counter() - stage_clock), 4)

    if include_timing:
        return article_data, organize_timing
    return article_data

#@title concurrent_organize_database_articles
def concurrent_organize_database_articles(articles, user_query, return_timing=False):
    """
    Concurrently processes and classifies articles using multiple threads for improved performance.
    Uses ThreadPoolExecutor to parallelize the classification of articles into relevant and irrelevant categories.

    Parameters:
    - articles (list): List of article dictionaries to be classified
    - user_query (str): The user's search query used for relevance classification

    Returns:
    - all_articles (list): List of organized article dictionaries
    """
    all_articles = []

    substep_totals = {
        "parse_seconds": 0.0,
        "clean_seconds": 0.0,
        "summarize_seconds": 0.0,
        "merge_dedup_seconds": 0.0,
    }
    cache_hits = 0
    processed_count = 0
    error_count = 0

    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [
            executor.submit(organize_database_articles, article, user_query, return_timing)
            for article in articles
        ]
        for future in as_completed(futures):
            try:
                result = future.result()
                if return_timing:
                    article, organize_timing = result
                    processed_count += 1
                    cache_hits += int(bool((organize_timing or {}).get("cache_hit")))
                    for step_name in substep_totals.keys():
                        substep_totals[step_name] += float((organize_timing or {}).get(step_name, 0.0) or 0.0)
                else:
                    article = result
                all_articles.append(article)
            except Exception as e:
                error_count += 1
                print(f"Error processing article: {str(e)}")

    if not return_timing:
        return all_articles

    diagnostics = {
        "article_count": len(all_articles),
        "processed_count": processed_count,
        "error_count": error_count,
        "cache_hits": cache_hits,
        "substeps_seconds": {
            key: round(max(0.0, value), 3) for key, value in substep_totals.items()
        },
    }
    return all_articles, diagnostics

# Step 3.5: Process Reference Articles
PAYWALL_HINT_PATTERN = re.compile(
    r"(subscribe|subscription|sign\s*in|log\s*in|create\s+an\s+account|continue\s+reading|"
    r"already\s+a\s+subscriber|premium\s+content|paywall|for\s+unlimited\s+access)",
    flags=re.IGNORECASE,
)


MAX_REFERENCE_TEXT_CHARS = 2400
REFERENCE_SUMMARY_SENTENCES = 3


def _build_fast_reference_summary(text: str) -> str:
    """
    Build a fast extractive summary from lead/full text without an LLM call.
    This keeps NewsNerd responsive when many references are processed.
    """
    cleaned = clean_text(text or "")
    if not cleaned:
        return ""

    compact = re.sub(r"\s+", " ", cleaned).strip()
    if not compact:
        return ""

    # Prefer sentence-level extraction when punctuation is available.
    sentence_candidates = re.split(r"(?<=[.!?])\s+", compact)
    selected = [s.strip() for s in sentence_candidates if s.strip()][:REFERENCE_SUMMARY_SENTENCES]
    if selected:
        summary = " ".join(selected)
    else:
        summary = compact

    return summary[:MAX_REFERENCE_TEXT_CHARS].strip()


def _infer_content_access(cleaned_text: str) -> str:
    text = str(cleaned_text or "").strip()
    if not text:
        return "headline_lead_only"

    word_count = len(re.findall(r"\w+", text))
    if PAYWALL_HINT_PATTERN.search(text) and word_count < 450:
        return "headline_lead_only"
    if word_count < 80:
        return "headline_lead_only"
    return "full_text"


def _build_reference_article(article: Dict[str, Any]) -> Dict[str, Any]:
    article = article or {}
    resolved_source_url = _resolve_canonical_article_url(str(article.get('resolved_source_url') or article.get('url') or '').strip())
    url = resolved_source_url or str(article.get('url') or '').strip()
    lead_text = str(
        article.get('description_original')
        or article.get('description')
        or article.get('abstract')
        or ''
    ).strip()

    fetched_text = ""
    content_access = "headline_lead_only"
    if url:
        fetched_text, content_access = url_to_summary(url)
        if content_access != "full_text" and _is_google_news_url(url):
            # Search only for the same publisher and headline. Do not treat a
            # Google wrapper or a lookalike from another outlet as article text.
            publisher_url = _resolve_article_page_from_search(
                article.get('title_original') or article.get('title') or '',
                source_url=url,
                source_name=article.get('source') or article.get('journal') or '',
            )
            if publisher_url and not _is_google_news_url(publisher_url):
                page_text, page_access = url_to_summary(publisher_url)
                if page_access == "full_text":
                    url = publisher_url
                    resolved_source_url = publisher_url
                    fetched_text, content_access = page_text, page_access

    text_for_summary = fetched_text if content_access == "full_text" else (lead_text or fetched_text)
    new_summary = _build_fast_reference_summary(text_for_summary)
    if not new_summary:
        new_summary = article.get('summary', '') or _build_fast_reference_summary(lead_text)

    citation_scope_note = "[headline + lead only]" if content_access != "full_text" else ""
    return {
        'title': article.get('title', ''),
        'title_original': article.get('title_original', article.get('title', '')),
        'publication_type': article.get('publication_type', ''),
        'url': url,
        'abstract': article.get('abstract', '') or lead_text,
        'citations': article.get('citations', ''),
        'author_name': article.get('author_name', ''),
        'summary': new_summary,
        'is_relevant': article.get('is_relevant', ''),
        'id': article.get('id', ''),
        'doi': article.get('doi', ''),
        'date': article.get('date', ''),
        'journal': article.get('journal', ''),
        'source': article.get('source', ''),
        'source_language': article.get('source_language', ''),
        'source_factuality': article.get('source_factuality', ''),
        'description_original': article.get('description_original', ''),
        'publishedAt': article.get('publishedAt', ''),
        'content_access': content_access,
        'citation_scope_note': citation_scope_note,
        'thumbnail_url': article.get('thumbnail_url') or article.get('image_url', ''),
        'image_url': article.get('image_url') or article.get('thumbnail_url', ''),
        'resolved_thumbnail_url': article.get('resolved_thumbnail_url') or article.get('thumbnail_url') or article.get('image_url') or '',
        'resolved_source_url': resolved_source_url or url,
        # Ground News outlet rating attached at collection time; dropping it here
        # meant no citation ever carried a rating to the page.
        '_groundnews': article.get('_groundnews'),
    }


def process_articles_by_url(articles):
    articles_list = list(articles or [])
    if not articles_list:
        return []

    max_workers = min(12, max(1, len(articles_list)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        return list(executor.map(_build_reference_article, articles_list))

def url_to_summary(url: str):
    """Fetch publisher text directly; a Google News HTML shell is not evidence."""
    if not url:
        return "", "headline_lead_only"
    if os.environ.get("NEWSNERD_AGENTIC") == "1" and os.environ.get("NEWSNERD_FULLTEXT", "1") == "1" and not shutil.which("lynx"):
        try:
            import fulltext
            _t = clean_text(fulltext.fetch_text(url))
        except Exception:
            _t = ""
        if _t:
            return _t, _infer_content_access(_t)
        return "", "headline_lead_only"
    resolved = _resolve_canonical_article_url(url)
    if _is_google_news_url(resolved):
        return "", "headline_lead_only"
    try:
        import trafilatura
        response = requests.get(
            resolved,
            timeout=10,
            headers={"User-Agent": "Mozilla/5.0 (compatible; NewsNerd/1.0)"},
        )
        response.raise_for_status()
        if "html" not in response.headers.get("Content-Type", "").lower():
            return "", "headline_lead_only"
        extracted = trafilatura.extract(
            response.text, include_comments=False, include_tables=False
        ) or ""
        cleaned = clean_text(extracted)
        if not cleaned or "access denied" in cleaned.lower()[:300] or "enable javascript and cookies" in cleaned.lower()[:300]:
            return "", "headline_lead_only"
        return cleaned[:10000], _infer_content_access(cleaned)
    except Exception as exc:
        logging.info("Article text unavailable for %s: %s", resolved[:150], exc)
        return "", "headline_lead_only"


def _extract_thumbnail_from_url(url: str) -> str:
    """
    Lightweight fallback for article thumbnails.

    Tries common social/meta image tags on the article page so we can surface a
    representative image even when the feed itself does not include one.
    """
    url = str(url or "").strip()
    if not url:
        return ""
    if url in _THUMBNAIL_EXTRACTION_CACHE:
        return _THUMBNAIL_EXTRACTION_CACHE[url]

    try:
        response = requests.get(
            url,
            timeout=8,
            headers={"User-Agent": "Mozilla/5.0 (compatible; NewsNerd/1.0)"},
        )
        response.raise_for_status()
    except Exception:
        _THUMBNAIL_EXTRACTION_CACHE[url] = ""
        _THUMBNAIL_EXTRACTION_REASON_CACHE[url] = "fetch_failed"
        return ""

    try:
        soup = BeautifulSoup(response.text or "", "html.parser")
    except Exception:
        _THUMBNAIL_EXTRACTION_CACHE[url] = ""
        _THUMBNAIL_EXTRACTION_REASON_CACHE[url] = "parse_failed"
        return ""

    def _clean_candidate(candidate: str) -> str:
        return _normalize_candidate_thumbnail_url(candidate, base_url=url)

    meta_candidates = [
        ("meta", {"property": "og:image"}),
        ("meta", {"name": "og:image"}),
        ("meta", {"property": "og:image:secure_url"}),
        ("meta", {"name": "og:image:secure_url"}),
        ("meta", {"property": "og:image:url"}),
        ("meta", {"name": "og:image:url"}),
        ("meta", {"property": "twitter:image"}),
        ("meta", {"name": "twitter:image"}),
        ("meta", {"property": "twitter:image:src"}),
        ("meta", {"name": "twitter:image:src"}),
        ("meta", {"itemprop": "image"}),
    ]
    for tag_name, attrs in meta_candidates:
        try:
            for tag in soup.find_all(tag_name, attrs=attrs):
                content = str(tag.get("content") or tag.get("value") or "").strip() if tag else ""
                resolved = _clean_candidate(content)
                if resolved:
                    _THUMBNAIL_EXTRACTION_CACHE[url] = resolved
                    _THUMBNAIL_EXTRACTION_REASON_CACHE[url] = "meta_tag"
                    return resolved
        except Exception:
            continue

    try:
        for link_tag in soup.find_all("link"):
            rel_value = " ".join(link_tag.get("rel") or [])
            if "image_src" not in rel_value.lower():
                continue
            href = str(link_tag.get("href") or "").strip()
            resolved = _clean_candidate(href)
            if resolved:
                _THUMBNAIL_EXTRACTION_CACHE[url] = resolved
                _THUMBNAIL_EXTRACTION_REASON_CACHE[url] = "link_image_src"
                return resolved
    except Exception:
        pass

    def _walk_jsonld(node, allow_strings: bool = False):
        if isinstance(node, dict):
            for key, value in node.items():
                key_lower = str(key or "").strip().lower()
                if key_lower in {"image", "thumbnail", "thumbnailurl", "thumbnail_url", "image_url", "thumbnailimage", "contenturl"}:
                    yield from _walk_jsonld(value, allow_strings=True)
                else:
                    yield from _walk_jsonld(value, allow_strings=False)
        elif isinstance(node, list):
            for item in node:
                yield from _walk_jsonld(item, allow_strings=allow_strings)
        elif isinstance(node, str) and allow_strings:
            candidate = _clean_candidate(node)
            if candidate:
                yield candidate

    try:
        for script_tag in soup.find_all("script", attrs={"type": lambda value: value and "ld+json" in str(value).lower()}):
            raw_json = str(script_tag.string or script_tag.get_text() or "").strip()
            if not raw_json:
                continue
            try:
                parsed_json = json.loads(raw_json)
            except Exception:
                continue
            for candidate in _walk_jsonld(parsed_json):
                if candidate:
                    _THUMBNAIL_EXTRACTION_CACHE[url] = candidate
                    _THUMBNAIL_EXTRACTION_REASON_CACHE[url] = "jsonld"
                    return candidate
    except Exception:
        pass

    try:
        for img_tag in soup.find_all("img"):
            candidate = ""
            for attr_name in ("data-src", "data-lazy-src", "data-original", "src"):
                raw_src = str(img_tag.get(attr_name) or "").strip()
                if raw_src:
                    if attr_name == "src" and "srcset" in img_tag.attrs and not raw_src.startswith("http"):
                        raw_src = ""
                    candidate = _clean_candidate(raw_src)
                    if candidate:
                        break
            if not candidate:
                srcset_value = str(img_tag.get("srcset") or "").strip()
                if srcset_value:
                    first_srcset = srcset_value.split(",")[0].strip().split(" ")[0].strip()
                    candidate = _clean_candidate(first_srcset)
            if not candidate:
                continue
            alt_text = " ".join([
                str(img_tag.get("alt") or ""),
                str(img_tag.get("title") or ""),
                str(img_tag.get("class") or ""),
                str(img_tag.get("id") or ""),
            ]).lower()
            if any(marker in alt_text for marker in ("logo", "icon", "sprite", "avatar", "badge")):
                continue
            width = 0
            height = 0
            try:
                width = int(str(img_tag.get("width") or "0").split()[0])
            except Exception:
                width = 0
            try:
                height = int(str(img_tag.get("height") or "0").split()[0])
            except Exception:
                height = 0
            if width and height and width < 120 and height < 120:
                continue
            _THUMBNAIL_EXTRACTION_CACHE[url] = candidate
            _THUMBNAIL_EXTRACTION_REASON_CACHE[url] = "img_tag"
            return candidate
    except Exception:
        pass

    _THUMBNAIL_EXTRACTION_CACHE[url] = ""
    _THUMBNAIL_EXTRACTION_REASON_CACHE[url] = "no_image_found"
    return ""


def _resolve_canonical_article_url(url: str) -> str:
    """Decode Google News wrappers; never pretend a wrapper is a publisher URL."""
    url = str(url or "").strip()
    if not url or "news.google.com" not in url:
        return url
    try:
        from googlenewsdecoder import gnewsdecoder
        result = gnewsdecoder(url, interval=0.1)
        candidate = str(result.get("decoded_url") or "").strip()
        if result.get("success") and candidate.startswith(("https://", "http://")) and not _is_google_news_url(candidate):
            if os.environ.get('NEWSNERD_AGENTIC') == '1':
                from citation_links import article_candidate
                if not article_candidate(candidate):
                    return url
            return candidate
    except Exception as exc:
        logging.warning("Google News article URL decode unavailable: %s", exc)
    return url


_ARTICLE_PAGE_RESOLUTION_CACHE: Dict[str, str] = {}
_THUMBNAIL_EXTRACTION_CACHE: Dict[str, str] = {}
_THUMBNAIL_EXTRACTION_REASON_CACHE: Dict[str, str] = {}


def _normalize_site_domain(value: str) -> str:
    value = str(value or "").strip().lower()
    if not value:
        return ""
    if "://" in value:
        parsed = urlsplit(value)
        value = parsed.hostname or parsed.netloc or ""
    value = value.strip().lower()
    if value.startswith("www."):
        value = value[4:]
    return value


def _domain_from_url(url: str) -> str:
    url = str(url or "").strip()
    if not url:
        return ""
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or parsed.netloc or ""
    except Exception:
        host = ""
    return _normalize_site_domain(host)


_SOURCE_NAME_DOMAIN_ALIASES = {
    "firstpost news": "firstpost.com",
    "firstpost": "firstpost.com",
    "the south african": "thesouthafrican.com",
    "al jazeera": "aljazeera.com",
    "the independent": "independent.co.uk",
    "usa today": "usatoday.com",
    "news.com.au": "news.com.au",
    "news com au": "news.com.au",
    "fox sports": "foxsports.com",
    "asianet newsable": "newsable.asianetnews.com",
    "gold derby": "goldderby.com",
}


def _guess_site_domains_from_source_name(source_name: str) -> list[str]:
    source_name = str(source_name or "").strip().lower()
    if not source_name:
        return []
    guessed = []
    alias_hit = _SOURCE_NAME_DOMAIN_ALIASES.get(source_name)
    if alias_hit:
        guessed.append(alias_hit)
    normalized = _normalize_site_domain(source_name)
    if "." in normalized and normalized not in guessed:
        guessed.append(normalized)
    tokens = [
        token
        for token in re.split(r"[^a-z0-9]+", source_name)
        if token and token not in {"the", "news", "daily"}
    ]
    if tokens:
        collapsed = "".join(tokens)
        dashed = "-".join(tokens)
        for candidate in (
            f"{collapsed}.com",
            f"{collapsed}.co.uk",
            f"{dashed}.com",
            f"{tokens[0]}.com" if len(tokens) == 1 else "",
        ):
            candidate = _normalize_site_domain(candidate)
            if candidate and candidate not in guessed:
                guessed.append(candidate)
    return guessed[:5]


def _build_title_search_variants(title: str, source_name: str = "") -> list[str]:
    base_title = normalize_title(title)
    variants = []

    def _add(candidate: str):
        cleaned = normalize_title(candidate)
        if cleaned and cleaned not in variants:
            variants.append(cleaned)

    _add(base_title)
    normalized_source = normalize_title(source_name)
    if normalized_source:
        pattern = re.compile(rf"\s*[-|:]\s*{re.escape(normalized_source)}\s*$", flags=re.I)
        stripped = pattern.sub("", base_title).strip()
        _add(stripped)
        source_core = re.sub(r"\bnews\b", "", normalized_source, flags=re.I).strip()
        if source_core and source_core != normalized_source:
            stripped_core = re.compile(rf"\s*[-|:]\s*{re.escape(source_core)}\s*$", flags=re.I).sub("", base_title).strip()
            _add(stripped_core)

    if " - " in base_title:
        _add(base_title.rsplit(" - ", 1)[0].strip())
    if " | " in base_title:
        _add(base_title.rsplit(" | ", 1)[0].strip())
    if " : " in base_title:
        _add(base_title.rsplit(" : ", 1)[0].strip())

    return variants


def _is_google_news_url(value: str) -> bool:
    value = str(value or "").strip().lower()
    if not value:
        return False
    return "news.google.com" in value or "news.googleusercontent.com" in value


def _resolve_article_page_from_search(title: str, source_url: str = "", source_name: str = "") -> str:
    """
    Resolve a publisher article page by searching Bing RSS with the article title
    and publisher site domain. This is a fallback when feeds only expose a
    homepage or redirect URL.
    """
    title_variants = _build_title_search_variants(title, source_name)
    title = title_variants[0] if title_variants else normalize_title(title)
    source_url = str(source_url or "").strip()
    source_name = str(source_name or "").strip()
    site_domain = _domain_from_url(source_url)
    if _is_google_news_url(source_url):
        site_domain = ""
    candidate_site_domains = [site_domain] if site_domain else []
    if not site_domain and source_name:
        candidate_site_domains.extend(_guess_site_domains_from_source_name(source_name))
    candidate_site_domains = [domain for domain in candidate_site_domains if domain]
    site_domain = candidate_site_domains[0] if candidate_site_domains else ""
    source_name_tokens = [
        token
        for token in re.split(r"\W+", source_name.lower())
        if len(token) >= 3 and token not in {"the", "and", "for", "news", "daily", "news"}
    ]
    cache_key = f"{title.lower()}||{site_domain}||{source_name.lower()}"
    if cache_key in _ARTICLE_PAGE_RESOLUTION_CACHE:
        return _ARTICLE_PAGE_RESOLUTION_CACHE[cache_key]
    if not title:
        _ARTICLE_PAGE_RESOLUTION_CACHE[cache_key] = ""
        return ""

    search_queries = []
    for title_variant in (title_variants or [title]):
        for domain in (candidate_site_domains or [""]):
            if domain:
                search_queries.append(f'site:{domain} "{title_variant}"')
                search_queries.append(f"site:{domain} {title_variant}")
        if source_name:
            search_queries.append(f'"{title_variant}" "{source_name}"')
        search_queries.append(f'"{title_variant}"')
        search_queries.append(title_variant)

    deduped_queries = []
    for query in search_queries:
        normalized_query = str(query or "").strip()
        if normalized_query and normalized_query not in deduped_queries:
            deduped_queries.append(normalized_query)

    headers = {"User-Agent": "Mozilla/5.0 (compatible; NewsNerd/1.0)"}
    for query in deduped_queries:
        try:
            response = requests.get(
                "https://www.bing.com/search?format=rss&q=" + quote_plus(query),
                headers=headers,
                timeout=12,
            )
            response.raise_for_status()
            root = ET.fromstring(response.text or "")
        except Exception:
            continue

        candidates = []
        for item in root.findall(".//item"):
            link = str(item.findtext("link") or "").strip()
            result_title = str(item.findtext("title") or "").strip()
            if not link:
                continue
            if not link.startswith(("http://", "https://")):
                continue
            if os.environ.get('NEWSNERD_AGENTIC') == '1':
                from citation_links import article_candidate
                if not article_candidate(link):
                    continue
            if any(skip in link.lower() for skip in ("bing.com", "microsoft.com", "search.yahoo.com")):
                continue
            candidate_host = _domain_from_url(link)
            if site_domain and site_domain not in candidate_host:
                continue
            if candidate_site_domains and not any(domain in candidate_host for domain in candidate_site_domains):
                candidate_blob = f"{candidate_host} {result_title}".lower()
                if source_name_tokens and not any(token in candidate_blob for token in source_name_tokens):
                    continue
            if not site_domain and source_name_tokens:
                candidate_blob = f"{candidate_host} {result_title}".lower()
                if not any(token in candidate_blob for token in source_name_tokens):
                    continue
            score = 0
            if site_domain and site_domain in candidate_host:
                score += 4
            if source_name and source_name.lower() in result_title.lower():
                score += 1
            if source_name_tokens:
                candidate_blob = f"{candidate_host} {result_title}".lower()
                score += min(3, sum(1 for token in source_name_tokens if token in candidate_blob))
            title_tokens = [token for token in re.split(r"\W+", title.lower()) if len(token) >= 4]
            if title_tokens:
                overlap = sum(1 for token in title_tokens if token in result_title.lower())
                score += min(3, overlap)
            candidates.append((score, link))

        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            resolved = candidates[0][1]
            _ARTICLE_PAGE_RESOLUTION_CACHE[cache_key] = resolved
            return resolved

    _ARTICLE_PAGE_RESOLUTION_CACHE[cache_key] = ""
    return ""


def _is_placeholder_thumbnail_url(url: str) -> bool:
    value = str(url or "").strip().lower()
    if not value:
        return True
    placeholder_markers = (
        "news.google.com",
        "news.googleusercontent.com",
        "googlelogo",
        "googleusercontent.com",
        "gstatic.com",
        "ggpht.com",
        "googleapis.com",
        "google.com/images",
        "encrypted-tbn0.gstatic.com",
        "lh3.googleusercontent.com",
        "lh4.googleusercontent.com",
        "lh5.googleusercontent.com",
        "lh6.googleusercontent.com",
        "images.google.com",
        "feedburner.com",
    )
    return any(marker in value for marker in placeholder_markers)


def _normalize_candidate_thumbnail_url(candidate: str, base_url: str = "") -> str:
    value = str(candidate or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        parsed = urlparse(base_url) if base_url else None
        scheme = (parsed.scheme if parsed and parsed.scheme else "https")
        value = f"{scheme}:{value}"
    elif base_url and not value.startswith(("http://", "https://")):
        value = urljoin(base_url, value)
    if not value.startswith(("http://", "https://")):
        return ""
    if _is_placeholder_thumbnail_url(value):
        return ""
    return value


def _existing_article_thumbnail(article: Dict[str, Any]) -> str:
    for key in ("resolved_thumbnail_url", "thumbnail_url", "image_url", "urlToImage", "image"):
        normalized = _normalize_candidate_thumbnail_url(str((article or {}).get(key) or "").strip())
        if normalized:
            return normalized
    return ""


def select_featured_article_image(articles, scan_limit: int | None = None) -> Dict[str, str]:
    """
    Pick the best available image-bearing article for a hero visual.

    Prefer an image extracted from the actual article page, then fall back to
    any feed-provided thumbnail if the page itself does not expose a usable
    image. Articles are scanned in the order they were referenced so the first
    image-bearing reference is used.
    """
    try:
        article_list = list(articles or [])
    except Exception:
        article_list = []

    if scan_limit is None:
        articles_to_scan = article_list
    else:
        max_scan = max(1, min(int(scan_limit or 8), 20))
        articles_to_scan = article_list[:max_scan]

    for article in articles_to_scan:
        if not isinstance(article, dict):
            continue

        title = str(article.get("title_original") or article.get("title") or "").strip()
        source = str(article.get("source") or "").strip()
        source_url = str(article.get("resolved_source_url") or article.get("url") or "").strip()
        if os.environ.get('NEWSNERD_AGENTIC') == '1':
            from citation_links import citation_url
            source_url = citation_url(article.get('url'), source_url)
        existing_thumbnail = _existing_article_thumbnail(article)
        canonical_url = _resolve_canonical_article_url(source_url)
        if canonical_url:
            page_image_url = _extract_thumbnail_from_url(canonical_url)
            if page_image_url:
                return {
                    "title": title,
                    "source": source,
                    "source_url": canonical_url,
                    "image_url": page_image_url,
                    "thumbnail_url": page_image_url,
                    "resolved_thumbnail_url": page_image_url,
                    "resolved_source_url": canonical_url,
                    "image_debug_reason": "page_extracted",
                }

        resolved_article_url = _resolve_article_page_from_search(
            title,
            source_url=canonical_url or source_url,
            source_name=source,
        )
        if resolved_article_url:
            fallback_url = _extract_thumbnail_from_url(resolved_article_url)
            if fallback_url:
                return {
                    "title": title,
                    "source": source,
                    "source_url": resolved_article_url,
                    "image_url": fallback_url,
                    "thumbnail_url": fallback_url,
                    "resolved_thumbnail_url": fallback_url,
                    "resolved_source_url": resolved_article_url,
                    "image_debug_reason": "resolved_page_extracted",
                }

        if existing_thumbnail:
            resolved_url = canonical_url or source_url
            return {
                "title": title,
                "source": source,
                "source_url": resolved_url,
                "image_url": existing_thumbnail,
                "thumbnail_url": existing_thumbnail,
                "resolved_thumbnail_url": existing_thumbnail,
                "resolved_source_url": resolved_url,
                "image_debug_reason": "feed_thumbnail_fallback",
            }

        if _is_google_news_url(source_url):
            continue

    return {
        "title": "",
        "source": "",
        "source_url": "",
        "image_url": "",
        "thumbnail_url": "",
        "resolved_thumbnail_url": "",
        "resolved_source_url": "",
        "image_debug_reason": "no_image_found",
    }

# Helper function to clean text
def clean_text(raw) -> str:
    """
    Cleans raw HTML/text with escape sequences into readable plain text.
    Handles:
      - HTML tags (convert <br>, <p>, <li>, headings, etc.)
      - Escape sequences (\n, \t, \\uXXXX, etc.)
      - Removes URLs, reference markers, image tags
      - Cuts off common trailing sections (References, External Links, etc.)
      - Normalizes whitespace
    """
    # Handle non-string inputs by converting to string
    if not isinstance(raw, str):
        if isinstance(raw, (list, dict)):
            # For lists and dicts, convert to JSON string
            try:
                raw = json.dumps(raw, ensure_ascii=False)
            except (TypeError, ValueError):
                raw = str(raw)
        else:
            raw = str(raw)
    
    # Handle empty or None input
    if not raw:
        return ""
    
    # --- 1. Decode escape sequences ---
    try:
        raw = raw.encode("utf-8").decode("unicode_escape", errors="ignore")
    except (UnicodeEncodeError, UnicodeDecodeError):
        # If encoding/decoding fails, use the original string
        pass

    # --- 2. Convert HTML entities (like &amp;) ---
    text = html.unescape(raw)

    # --- 3. Replace key HTML tags with formatting ---
    replacements = {
        r"<br\s*/?>": "\n",
        r"</p>": "\n\n",
        r"<p[^>]*>": "",
        r"<li[^>]*>": "- ",
        r"</li>": "\n",
        r"<h[1-6][^>]*>": "\n# ",   # headings
        r"</h[1-6]>": "\n",
        r"<div[^>]*>": "\n",
        r"</div>": "\n",
        r"<tr[^>]*>": "\n",
        r"</tr>": "\n",
        r"<td[^>]*>": " ",
        r"</td>": " ",
        r"<th[^>]*>": " ",
        r"</th>": " ",
        r"<ul[^>]*>|</ul>|<ol[^>]*>|</ol>": "\n",
        r"<blockquote[^>]*>": "\n> ",
        r"</blockquote>": "\n",
        r"<pre[^>]*>|</pre>": "\n",
        r"<code[^>]*>|</code>": "",
    }
    for pat, repl in replacements.items():
        text = re.sub(pat, repl, text, flags=re.I)

    # --- 4. Remove all remaining HTML tags ---
    text = re.sub(r"<[^>]+>", "", text)

    # --- 5. Cut at common end sections ---
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if re.match(r"^\s*(references?|external links?|see also|gallery|media|further reading|notes)\s*:?\s*$", line, re.I):
            lines = lines[:idx]
            break
    text = "\n".join(lines)

    # --- 6. Remove URLs, ref markers, images, edit links, etc. ---
    text = re.sub(r"https?://\S+|\bwww\.\S+", "", text, flags=re.I)
    text = re.sub(r"\[\s*\d+\s*\]", "", text)  # [1], [2]
    text = re.sub(r"\^\[[^\]]+\]|\^{1,}", "", text)  # ^[note]
    text = re.sub(r"\[(?:edit|[a-z]{2})\]", "", text, flags=re.I)
    text = re.sub(r"\[(?:citation needed|when\?|update)\]", "", text, flags=re.I)
    text = re.sub(r"\[[^\]]+\.(?:jpg|jpeg|png|svg|gif)\]", "", text, flags=re.I)

    # --- 7. Remove lines with iframe/button/nav junk ---
    filtered = []
    for line in text.splitlines():
        s = line.strip()
        if (re.search(r"\b(iframe|button)\b", s, re.I) or
            re.match(r"^\s*\[\s*\d+\s*\]\s+\S+", s) or
            s.lower() in {"[edit]", "edit", "top view", "side view"} or
            s.upper().startswith("CAPTION:") or
            re.match(r"^(main article|see also):", s, re.I) or
            re.match(r"^[*\-]\s+\S+", s)):
            continue
        filtered.append(line)
    text = "\n".join(filtered)

    # --- 8. Normalize whitespace ---
    text = text.replace("\uFFFD", "").replace("�", "")
    text = re.sub(r"[\t ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()

def generate_summary(text: str):
    summary_prompt = (
        "You are to write a comprehensive and highly descriptive review of the following text, "
        "which was fetched from a web page using curl and may contain some HTML tags or unnecessary words. "
        "Please ignore any HTML tags, formatting artifacts, or irrelevant words that may appear in the text. "
        "Focus on providing a thorough and insightful review: "
        "if the text is a study, discuss the study design, methodology, results, and implications in detail; "
        "if it is a review, elaborate on the main themes, arguments, and perspectives. "
        "Include relevant background, context, and your interpretation, ensuring the review is rich in detail and clarity.\n\n"
        # f"Text: {text}"
    )
    llm_client = get_llm_client()
    if llm_client == 'openai':
        summary = _retryable_openai_call(
            messages=[
                {"role": "system", "content": summary_prompt},
                {"role": "user",   "content": text},
            ],
            temperature=0.5,
        )
    else:
        summary = _retryable_gemini_call(
            prompt=f"{summary_prompt}\n\nText: {text}",
            temperature=0.5
        )

    return summary

def relevance_classifier(article: Dict[str, Any], user_query: str) -> tuple[str, bool, Dict[str, Any]]:
    """
    Classifies a processed article as relevant or irrelevant based on its abstract.
    
    An article is considered relevant if:
    - It contains information that is helpful in answering the question.
    - It contains a safety aspect that would be important to include in the answer.
    - It is NOT an animal-based study.

    Parameters:
    - article (dict): A dictionary containing the fetched PubMed article data.
    - user_query (str): The user's original query.

    Returns:
    - pmid (str): PubMed ID of the article.
    - article_is_relevant (bool): Whether the article is relevant or not (True/False).
    - article (dict): The input article dictionary.
    """
    # 1. Safely get the ID, falling back to a default
    article_id = _coerce_to_str(article.get("id") or article.get("ID"), "Unknown ID")

    # 2. Safely get the abstract, with fallbacks to summary and title
    content_for_relevance = _coerce_to_str(article.get("abstract"))
    if _coerce_to_str(article.get("content_access")) == "full_text" and article.get("summary"):
        content_for_relevance = _coerce_to_str(article.get("summary"))
    elif not content_for_relevance or len(content_for_relevance) < 20:
        content_for_relevance = _coerce_to_str(article.get("summary"))
    if not content_for_relevance or len(content_for_relevance) < 20:
        content_for_relevance = _coerce_to_str(article.get("title"))
    if not content_for_relevance:
        content_for_relevance = "No content available."
    # The title supplies the named event, place and actors. Many feeds put
    # only a generic lead in abstract; dropping the title made a real UNGA
    # story look like an unrelated funding item to the classifier.
    content_for_relevance = (
        f"Title: {_coerce_to_str(article.get('title_original') or article.get('title'))}\n"
        f"Publisher: {_coerce_to_str(article.get('source') or article.get('journal'))}\n"
        f"Article text: {content_for_relevance[:3000]}"
    )

    # 3. Classify relevance using the retryable OpenAI wrapper
    relevance_prompt = (
        "Based on the provided text, is this article relevant to the user's question? "
        "Consider that animal studies are NOT relevant. "
        "Answer with a single word: yes or no."
    )
    
    llm_client = get_llm_client()
    if llm_client == 'openai':
        relevance_raw = _retryable_openai_call(
            messages=[
                {"role": "system", "content": RELEVANCE_CLASSIFIER_PROMPT},
                {"role": "user",   "content": f"Question: {user_query}\n\nArticle Content: {content_for_relevance}"},
            ],
            temperature=0.1
        )
    else:
        relevance_raw = _retryable_gemini_call(
            prompt=f"{RELEVANCE_CLASSIFIER_PROMPT}\n\nQuestion: {user_query}\n\nArticle Content: {content_for_relevance}",
            temperature=0.1
        )

    # Fail closed on an empty/ambiguous classifier response; only an
    # explicit yes may put an article into the answer's evidence pool.
    first_word = relevance_raw.split()[0].strip(string.punctuation).lower() if relevance_raw else ""
    article_is_relevant = first_word in {"yes", "y"}

    return article_id, article_is_relevant, article

#@title concurrent_relevance_classification
def concurrent_relevance_classification(articles, user_query):
  """
  Concurrent classification of articles as relevant or irrelevant using the relevance_classifier function.

  Parameters:
  - articles (list): A list of article dictionaries to classify.

  Returns:
  - relevant_articles (list): A list of dictionaries of relevant articles.
  - irrelevant_articles (list): A list of dictionaries of irrelevant articles.
  """
  relevant_articles = []
  irrelevant_articles = []
  print("Arctile classification")
  with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(relevance_classifier, article_tmp, user_query) for article_tmp in articles]
        for future in as_completed(futures):
            try:
                result = future.result()
                # Bucket articles as relevant vs irrelevant
                if result[1]:
                    relevant_articles.append(result[2])
                else:
                    irrelevant_articles.append(result[2])
            except Exception as e:
                print("Error processing article:", e)

  return relevant_articles, irrelevant_articles

"""## Step4. Research Processing
* Summarization
* Relevance Ranking
* Reliability Assessment

### RAG - Reliability Analysis Match

#### MySQL Connection
"""



"""#### Article Matching
* If there is an article match, store it into a list.
* If there is no match, process article and store it into relevant_articles list. Write it to MySQL database.
"""

#@title clean_extracted_text
def clean_extracted_text(text):
    """
    Cleans the extracted text to improve readability by removing unicode, markdown, and ASCII characters.

    Parameters:
    - text (str): The extracted text from the PDF.

    Returns:
    - cleaned_text (str): Cleaned up version of the extracted text.
    """
    # Replace newline characters with spaces
    cleaned_text = text.replace('\n', ' ')

    # Remove any strange unicode characters (like \u202f, \u2002, \xa0)
    cleaned_text = re.sub(r'[\u202f\u2002\xa0]', ' ', cleaned_text)

    # Fix hyphenated words at the end of lines
    cleaned_text = re.sub(r'-\s+', '', cleaned_text)

    # Replace multiple spaces with a single space
    cleaned_text = re.sub(r'\s+', ' ', cleaned_text)

    # Strip leading/trailing whitespace
    cleaned_text = cleaned_text.strip()

    return cleaned_text

#@title get_article_type
def get_article_type(abstract):
    """
    Determines whether an article is a study or a review.

    - If it is a study (e.g., observational study, randomized controlled trial), return "study".
    - If it is a review (e.g., literature review, systematic review, meta-analysis), return "review".

    Parameters:
    - abstract (str): The abstract of the article.

    Returns:
    - article_type (str): Either "study" or "review".
    """
    llm_client = get_llm_client()
    
    if llm_client == 'openai':
        return get_article_type_openai(abstract, ARTICLE_TYPE_PROMPT)
    else:
        return get_article_type_gemini(abstract, ARTICLE_TYPE_PROMPT)



def generate_content_from_pdf(pdf_text, content_type="abstract", publication_type="study"):
    """
    Extracts structured summaries from a research paper PDF.

    - If `content_type` is "abstract", extracts structured abstract details.
    - If `content_type` is "summary":
        - Uses a different summarization prompt based on whether the article is a study or a review.

    Parameters:
    - pdf_text (str): The full text extracted from a research paper PDF.
    - content_type (str): Either "abstract" or "summary".
    - publication_type (str): Either "study" or "review".

    Returns:
    - summary (str): A structured summary of the research paper.
    """
    llm_client = get_llm_client()
    
    if llm_client == 'openai':
        return generate_content_from_pdf_openai(pdf_text, content_type, publication_type, 
                                              ABSTRACT_EXTRACTION_PROMPT, REVIEW_SUMMARY_PROMPT, STUDY_SUMMARY_PROMPT)
    else:
        return generate_content_from_pdf_gemini(pdf_text, content_type, publication_type, 
                                              ABSTRACT_EXTRACTION_PROMPT, REVIEW_SUMMARY_PROMPT, STUDY_SUMMARY_PROMPT)


def process_pdf_article(file_info, pdf_counter):
    """
    Process a single PDF article and extract relevant data.

    Args:
        file_info (dict): File metadata and content.
        pdf_counter (int): Counter for naming articles.

    Returns:
        dict: Formatted article extracted from the PDF.
    """
    file_data = file_info['content']
    file_name = file_info['filename']
    content_type = file_info['content_type']

    if content_type not in ['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document']:
        print(f"Skipping file {file_name}: unsupported content type {content_type}")
        return None

    pdf_text = ""
    metadata = {}

    if content_type == 'application/pdf':
        pdf_document = fitz.open(stream=file_data, filetype="pdf")
        for page in pdf_document:
            page_text = page.get_text()
            page_text = page_text.replace('\n', ' ')
            pdf_text += page_text + " "
        metadata = pdf_document.metadata
    elif content_type == 'application/vnd.openxmlformats-officedocument.wordprocessingml.document':
        # TODO: Implement DOCX processing
        metadata = {}

    title = metadata.get('title', f'Upload PDF {pdf_counter}')
    if not title or title.strip() == '':
        title = f'Upload PDF {pdf_counter}'

    publication_type = get_article_type(pdf_text)
    abstract = generate_content_from_pdf(pdf_text, content_type="abstract")
    summary = generate_content_from_pdf(pdf_text, content_type="summary", publication_type=publication_type)
    # citation = generate_pdf_ama_citation(metadata, pdf_counter)  # TODO: Implement this function
    citation = f"PDF {pdf_counter}"  # Placeholder

    return {
        'title': title,
        'publication_type': publication_type,
        'url': 'nil',
        'abstract': abstract,
        'is_relevant': True,
        'citation': citation,
        'ID': None,
        'full_text': True,
        'summary': summary
    }


def section_match(list_of_strings, required_titles):
    """
    Capture only the most relevant sections from an article's full text to be cognizant of token size and context windows.
    Does a case-sensitive check to see which of the section titles provided of a given article best match the required section titles.
    This function is only used if the article's full text is available directly in PubMed.

    Parameters:
    - list_of_strings (list): A list of all of an article's section titles to search through.
    - required_titles (list): A list of titles that are deemed to be the most relevant and helpful to include.

    Returns:
    - sections_to_pull (list): A list of matched section titles.
    """
    # Convert all strings in the list to lowercase and keep original strings in a dictionary for lookup
    lower_to_original = {title.lower(): title for title in list_of_strings}

    # Check if all required titles are present (case-insensitively) in the list
    all_titles_present = all(title.lower() in lower_to_original for title in required_titles)

    if all_titles_present:
        # If all required titles are present, collect the matched titles from the list
        sections_to_pull = [lower_to_original[title.lower()] for title in required_titles if title.lower() in lower_to_original]
        return sections_to_pull
    else:
        ### Identify the most important columns
        list_of_strings_str = ', '.join(list_of_strings)

        llm_client = get_llm_client()
        
        if llm_client == 'openai':
            relevant_sections = section_match_openai(list_of_strings, RELEVANT_SECTIONS_PROMPT)
        else:
            relevant_sections = section_match_gemini(list_of_strings, RELEVANT_SECTIONS_PROMPT)

        # Split the text into lines
        lines = relevant_sections.split('\n')

        # Create a list to hold distinct values
        sections_to_pull = []

        # Iterate over each line
        for line in lines:
            # Check if line contains ':'
            if ':' in line:
                # Split the line at ':' and strip whitespace from the result
                value = line.split(':', 1)[1].strip()
                # Process and add the values
                # Split the value by '|' and strip whitespace
                split_values = [val.strip() for val in value.split('|')]
                # Add each trimmed value to the set of distinct values
                for val in split_values:
                    if val not in sections_to_pull:
                        sections_to_pull.append(val)

        return sections_to_pull


# #@title process_article
# def process_article(article):
#   """
#   Create the article JSON that includes the following information:
#   - title
#   - publication_type
#   - url
#   - abstract
#   - is_relevant
#   - citation
#   - PMID
#   - PMCID
#   - full_text
#   - reliability analysis

#   Full-text article will be pulled in if it is available via PubMed, Elsevier, Springer, JAMA, and Wiley. Otherwise, the abstract is used.
#   The reliability analysis pulls various attributes from the paper that can be used to deduce the strength of the article's claim.
#   This is the helper function for ThreadPoolExecutor.

#   Parameters:
#   - article (dict): A dictionary containing the article data.

#   Returns:
#   - article_json (dict): A dictionary containing the article information.
#   """

#   try:
#     ### Retrieve the abstract ###
#     abstract = article["MedlineCitation"]["Article"]["Abstract"]["AbstractText"]


#     ### Clean-Up Abstract ###
#     reconstructed_abstract = ""
#     for element in abstract:
#         label = element.attributes.get("Label", "")
#         if reconstructed_abstract:
#           reconstructed_abstract += "\n\n"
#         if label:
#           reconstructed_abstract += f"{label}:\n"
#         reconstructed_abstract += str(element)

#     ### Citation ###
#     citation = generate_ama_citation(article)


#     ### Article JSON ###
#     title = article["MedlineCitation"]["Article"]["ArticleTitle"]
#     url = (f"https://pubmed.ncbi.nlm.nih.gov/"
#               f"{article['MedlineCitation']['PMID']}/")

#     types_html = article['MedlineCitation']['Article']['PublicationTypeList']
#     publication_types = []
#     for pub_type in types_html:
#       publication_types.append(str(pub_type))

#     pmc_id = next((element for element in article['PubmedData']['ArticleIdList'] if element.attributes.get('IdType') == 'pmc'), None)

#     article_json =  {
#                       "title": title,
#                       "publication_type": publication_types,
#                       "url": url,
#                       "abstract": reconstructed_abstract,
#                       "is_relevant": True,
#                       "citation": citation,
#                       "PMID": str(article['MedlineCitation']['PMID']),
#                       "PMCID": str(pmc_id)
#                     }

#     preferred_link = get_preferred_link(article_json['url'])

#     ### Bring in Full Text, if PMC text Available ###
#         ### Bring in Full Text, if PMC text Available ###
#     if (article_json['PMCID'] != None) & (article_json['PMCID'] != "None"):
#       article_content = get_full_text_pubmed(article_json)
#       article_json["full_text"] = True
#     elif preferred_link and "elsevier" in preferred_link:
#       pii = extract_pii(preferred_link)
#       article_data_json = get_full_text_elsevier(pii)
#       if 'full-text-retrieval-response' in article_data_json and 'coredata' in article_data_json['full-text-retrieval-response']:
#         if (article_data_json['full-text-retrieval-response']['coredata']['openaccess'] == 1) | (article_data_json['full-text-retrieval-response']['coredata']['openaccess'] == '1'):
#           article_content = clean_extracted_text(str(article_data_json['full-text-retrieval-response']['originalText']))
#           article_json["full_text"] = True
#         else:
#           article_content = article_json['abstract']
#           article_json["full_text"] = False
#       else:
#         article_content = article_json['abstract'] 
#         article_json["full_text"] = False
#     elif preferred_link and "springer" in preferred_link:
#       try:
#         article_content = clean_extracted_text(str(get_full_text_springer(preferred_link)))
#         article_json["full_text"] = True
#       except:
#         article_content = article_json['abstract']
#     elif preferred_link and "jamanetwork" in preferred_link:
#       try:
#         article_content = clean_extracted_text(str(get_full_text_jama(preferred_link)))
#         article_json["full_text"] = True
#       except:
#         article_content = article_json['abstract']
#     elif preferred_link and "wiley" in preferred_link:
#       try:
#         article_content = clean_extracted_text(str(get_full_text_wiley(preferred_link)))
#         article_json["full_text"] = True
#       except:
#         article_content = article_json['abstract']
#     else:
#       article_content = article_json['abstract']
#       article_json["full_text"] = False

#     if len(article_content) > 1048576:
#       article_content = article_content[:1044000]

#     ### Summarize only the relevant articles and assess strength of work ###
#     study_types = set(['Adaptive Clinical Trial',
#                     'Case Reports',
#                     'Clinical Study',
#                     'Clinical Trial',
#                     'Clinical Trial Protocol',
#                     'Clinical Trial, Phase I',
#                     'Clinical Trial, Phase II',
#                     'Clinical Trial, Phase III',
#                     'Clinical Trial, Phase IV',
#                     'Clinical Trial, Veterinary',
#                     'Comparative Study',
#                     'Controlled Clinical Trial',
#                     'Equivalence Trial',
#                     'Evaluation Study',
#                     # 'Journal Article',
#                     'Multicenter Study',
#                     'Observational Study',
#                     'Observational Study, Veterinary',
#                     'Pragmatic Clinical Trial',
#                     'Preprint',
#                     'Published Erratum',
#                     'Randomized Controlled Trial',
#                     'Randomized Controlled Trial, Veterinary',
#                     'Technical Report',
#                     'Twin Study',
#                     'Validation Study'])

#     article_type = set(article_json['publication_type'])

#     if article_type.isdisjoint(study_types):
#       # review type paper
#       system_prompt_summarize = REVIEW_SUMMARY_PROMPT
#     else:
#       # study type paper
#       system_prompt_summarize = STUDY_SUMMARY_PROMPT

#     reliability_analysis_response = client.chat.completions.create(
#         model="gpt-4-turbo",
#         messages = [
#             {
#                 "role": "system",
#                 "content": system_prompt_summarize
#             },
#             {
#                 "role": "user",
#                 "content": f"Paper: {article_content}"
#             }
#         ],
#         temperature=0.6,
#         top_p=1
#     )

#     # Extract the generated summary
#     answer_summary = reliability_analysis_response.choices[0].message.content
#     article_json["summary"] = answer_summary

#     return article_json
#   except KeyError:
#     print("No abstract provided")
    
# """### Reliability Analysis"""

# #@title process_article_with_retry
# def process_article_with_retry(article):
#   """
#   Include a retry decorator and buffer for the article processing function.

#   Parameters:
#   - article (dict): A dictionary containing the article data.

#   Returns:
#   - article_json (dict): A dictionary containing the article information.
#   """
#   try:
#       return process_article(article)
#   except Exception as e:
#       print("Error processing article:", e, "- waiting 10 secs")
#       time.sleep(10)
#       print("Trying again")
#       return process_article(article)


# def concurrent_article_processing(articles_to_process):
#   """
#   Concurrent article processing using ThreadPoolExecutor.

#   Parameters:
#   - articles_to_process (list): A list of articles to process.

#   Returns:
#   - relevant_article_summaries (list): A list of relevant article summaries.
#   """
#   relevant_article_summaries = []

#   with ThreadPoolExecutor(max_workers=8) as executor:
#       futures = [executor.submit(process_article_with_retry, article) for article in articles_to_process]
#       for future in as_completed(futures):
#           try:
#               result = future.result()
#               relevant_article_summaries.append(result)
#               print(result)
#               print('-----------------------------------------------------------')
#           except Exception as e:
#               print("Error processing article:", e)
#   return relevant_article_summaries


def calculate_token_count(text: str, model: str = "gpt-4-turbo") -> int:
    """Calculate the number of tokens in a text string."""
    encoder = tiktoken.encoding_for_model(model)
    return len(encoder.encode(text))

def calculate_relevance_score(text: str, query: str, vectorizer) -> float:
    """Calculate relevance score using TF-IDF and cosine similarity."""
    vectors = vectorizer.transform([text, query])
    similarity = cosine_similarity(vectors[0:1], vectors[1:2])
    return float(similarity[0][0])

#Interim function to trim the list of relevant articles to fit within the token limit based on relevance to the user query.
def trim_relevant_articles_by_token_limit(all_relevant_articles, user_query, max_tokens: int = 100000):
    """
    Trim the list of relevant articles to fit within the token limit based on relevance to the user query.
    """
    # Convert articles to string for token counting
    article_strings = [json.dumps(article) for article in all_relevant_articles]
    
    # Initial token count with just the user query
    current_tokens = calculate_token_count(user_query)

    # Check total token count if we include everything
    total_tokens = calculate_token_count(" ".join(article_strings) + user_query)
    if total_tokens <= max_tokens:
        return all_relevant_articles

    # Fit TF-IDF vectorizer
    vectorizer = TfidfVectorizer()
    vectorizer.fit(article_strings + [user_query])
    
    # Score articles by relevance to user query
    article_scores = [
        (article, calculate_relevance_score(json.dumps(article), user_query, vectorizer))
        for article in all_relevant_articles
    ]

    # Sort articles by score (most relevant first)
    article_scores.sort(key=lambda x: x[1], reverse=True)

    # Select articles while staying within token limit
    selected_articles = []
    for article, score in article_scores:
        article_token_count = calculate_token_count(json.dumps(article))
        if current_tokens + article_token_count <= max_tokens:
            selected_articles.append(article)
            current_tokens += article_token_count
        else:
            break

    return selected_articles

"""## Step5. Final Output"""

def generate_final_response(all_relevant_articles, query):
    """
    Generate the final response to the user's question based on the strongest level of evidence in the provided article summaries.

    Parameters:
    - all_relevant_articles (list): List of all relevant article summaries.
    - query (str): User's question.

    Returns:
    - final_output (str): Final response to the user question.
    """
    llm_client = get_llm_client()
    if os.environ.get('NEWSNERD_AGENTIC') == '1' and os.environ.get('NEWSNERD_SELECTIVE_HEAVY') == '1':
        if llm_client != 'openai':
            raise RuntimeError('Selective escalation currently requires OpenAI support validation')
        import escalation_live, openai_executions
        def synthesize(evidence, question):
            return generate_final_response_openai(evidence, question, FINAL_RESPONSE_PROMPT, DISCLAIMER_TEXT)
        return escalation_live.execute(query, all_relevant_articles, synthesize, openai_executions.client)
    
    if llm_client == 'openai':
        answer = generate_final_response_openai(all_relevant_articles, query, FINAL_RESPONSE_PROMPT, DISCLAIMER_TEXT)
    else:
        answer = generate_final_response_gemini(all_relevant_articles, query, FINAL_RESPONSE_PROMPT, DISCLAIMER_TEXT)
    if os.environ.get('NEWSNERD_AGENTIC') == '1':
        from abstention import clean_answer
        answer = clean_answer(answer)
    return renumber_references(answer)


def renumber_references(answer: str) -> str:
    """
    Make reference numbers 1..N in the order the References list gives them.

    Citations are delivered to the page as an ordered list, so inline [n] must
    match a reference's position. The model sometimes starts at [2] or skips a
    number; then [2] would open the wrong article and [3] would open nothing.
    """
    text = str(answer or "")
    header = re.search(r"(?im)^(#+\s*)?(\*\*)?references(\*\*)?\s*:?[\t ]*$", text)
    if not header:
        return text
    body, refs = text[:header.start()], text[header.start():]
    order = []
    for num in re.findall(r"(?m)^\s*\[(\d+)\]", refs):
        if num not in order:
            order.append(num)
    mapping = {old: str(i) for i, old in enumerate(order, 1)}
    if all(old == new for old, new in mapping.items()):
        return text
    swap = lambda m: f"[{mapping.get(m.group(1), m.group(1))}]"
    return re.sub(r"\[(\d+)\]", swap, body) + re.sub(r"\[(\d+)\]", swap, refs)


"""### Write Final Output to Database"""

def clean_citation(citation: str):
  """
  Removes the citation number from the citation.

  Parameters:
    - citation (str): The citation to be cleaned.

  Returns:
    - cleaned_citation (str): The cleaned citation.
  """
  # Remove the citation number (e.g., [1]) from the citation
  cleaned_citation = re.sub(r'^\[\d+\]\s*', '', str(citation)).strip()
  return cleaned_citation

def parse_str(input_string: str) -> str:
  """
  Clean string by removing double periods and unnecessary semicolons and parentheses.

  Parameters:
    - input_string (str): The input string to be cleaned.

  Returns:
    - cleaned_string (str): The cleaned string.
  """
  # Replace double periods with a single period
  cleaned_string = input_string.replace("..", ".")

  # Remove unnecessary semicolons and empty parentheses
  cleaned_string = re.sub(r';\s*', ' ', cleaned_string)
  cleaned_string = re.sub(r'\(\s*\)', '', cleaned_string)

  # Remove extra spaces that may result from the above replacements
  cleaned_string = re.sub(r'\s+', ' ', cleaned_string).strip()
  return cleaned_string


def normalize_title(title):
    """
    Normalize titles for comparison by handling all types of quotes and formatting issues
    
    Args:
        title (str): The title to normalize
        
    Returns:
        str: Normalized title
    """
    if not title:
        return ""
    
    # Remove HTML entities
    title = html.unescape(title)
    
    # Remove various types of quotes from beginning and end
    # Handle: "", '', "", '', ‚‛, „‟, etc.
    quote_chars = ['"', "'", '"', '"', ''', ''', '‚', '‛', '„', '‟', '«', '»', '‹', '›']
    
    # Strip whitespace first
    title = title.strip()
    
    # Remove quotes from beginning and end repeatedly until no more quotes
    changed = True
    while changed:
        changed = False
        original_title = title
        
        # Remove quotes from start and end
        for quote in quote_chars:
            if title.startswith(quote):
                title = title[len(quote):]
                changed = True
            if title.endswith(quote):
                title = title[:-len(quote)]
                changed = True
        
        # Remove escaped quotes
        title = title.replace('\\"', '').replace("\\'", '')
        
        # Strip whitespace after each iteration
        title = title.strip()
        
        # Check if anything changed
        if title == original_title:
            changed = False
    
    # Remove trailing punctuation that might cause mismatches
    title = title.rstrip('.,!?;:')
    
    # Remove extra whitespace
    title = ' '.join(title.split())
    
    return title

def print_referenced_articles(final_output, json_data):
    """
    Extracts references from final_output and returns corresponding JSON objects in order.
    Robust to heading style differences and supports DOI-first matching. Falls back to top articles when no matches.

    Args:
        final_output (str): The formatted output containing references
        json_data (list): List of article JSON objects

    Returns:
        list: List of matched articles with specified fields
    """

    if os.environ.get('NEWSNERD_AGENTIC') == '1' and os.environ.get('NEWSNERD_SELECTIVE_HEAVY') == '1':
        from escalation_live import selected_for
        json_data = selected_for(final_output, json_data)

    if os.environ.get('NEWSNERD_AGENTIC') == '1':
        from abstention import is_abstention
        if is_abstention(final_output):
            return []  # Never fall back to unrelated top articles on an abstention.

    # 1) Find references block (support 'References', 'References:', '### References') and stop at disclaimer
    try:
        header_match = re.search(r"(?im)^(#+\s*)?references\s*:?[\t ]*$", final_output)
        if header_match:
            tail = final_output[header_match.end():]
        else:
            tail = final_output.split("References:", 1)[1] if "References:" in final_output else final_output
        end_match = re.search(r"(?is)\n\s*\*\*Disclaimer:\*\*", tail)
        references_section = tail[: end_match.start()] if end_match else tail
    except Exception:
        references_section = final_output

    # 2) Collect numbered reference lines
    reference_lines = []
    for line in references_section.split('\n'):
        s = line.strip()
        if re.match(r"^\[\d+\]", s):
            reference_lines.append(s)

    if not reference_lines:
        for line in final_output.split('\n'):
            s = line.strip()
            if re.match(r"^\[\d+\]", s):
                reference_lines.append(s)

    matched_articles = []
    # Allow enough article-page fetches to scan deeper references for a usable
    # hero image. This is intentionally aligned with the featured-image scan
    # limit so we do not stop before a later reference with a valid image.
    thumbnail_fallback_budget = 20

    def to_citation_payload(article):
        raw_date = (
            article.get('date')
            or article.get('publishedAt')
            or article.get('published_at')
            or ''
        )
        normalized_date = str(raw_date).strip() if raw_date is not None else ''
        raw_source_url = str(article.get('resolved_source_url') or article.get('url') or '').strip()
        citation_url = _resolve_canonical_article_url(raw_source_url)
        # A Google wrapper can still be used as a fallback for navigation,
        # but it is not mislabeled as a verified publisher URL.
        resolved_source_url = citation_url if citation_url and not _is_google_news_url(citation_url) else ""
        if os.environ.get('NEWSNERD_AGENTIC') == '1':
            from citation_links import citation_url as safe_citation_url
            citation_url = safe_citation_url(article.get('url'), resolved_source_url)
            resolved_source_url = citation_url
        thumbnail_url = _existing_article_thumbnail(article or {})
        return {
            "title": article.get('title', ''),
            "title_original": article.get('title_original', article.get('title', '')),
            "url": citation_url,
            "abstract": article.get('abstract', ''),
            "author_name": article.get('author_name', ''),
            "summary": article.get('summary', ''),
            "id": article.get('id', ''),
            "doi": article.get('doi', ''),
            "date": normalized_date,
            "publishedAt": article.get('publishedAt', normalized_date),
            "journal": article.get('journal', ''),
            "source": article.get('source', ''),
            "source_language": article.get('source_language', ''),
            "source_factuality": article.get('source_factuality', ''),
            "content_access": article.get('content_access', ''),
            "citation_scope_note": article.get('citation_scope_note', ''),
            "url_resolution_status": "publisher" if resolved_source_url else "google_news_wrapper_unresolved",
            "thumbnail_url": thumbnail_url,
            "image_url": thumbnail_url,
            "resolved_thumbnail_url": thumbnail_url,
            "resolved_source_url": resolved_source_url,
            "image_debug_reason": "feed_thumbnail_preserved" if thumbnail_url else "no_image_yet",
            # groundnews_v2 trust badges (bias / factuality / ownership) — only
            # included when the article was annotated upstream.
            "_groundnews": article.get("_groundnews"),
        }

    def maybe_enrich_thumbnail(payload: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        current_thumbnail = _existing_article_thumbnail(payload)
        source_url = str(
            payload.get("resolved_source_url")
            or payload.get("source_url")
            or payload.get("url")
            or ""
        ).strip()
        url = _resolve_canonical_article_url(source_url)
        if not url:
            if current_thumbnail:
                payload["resolved_thumbnail_url"] = current_thumbnail
                payload["thumbnail_url"] = current_thumbnail
                payload["image_url"] = current_thumbnail
                payload["image_debug_reason"] = "feed_thumbnail_retained_no_url"
            else:
                payload["image_debug_reason"] = "no_canonical_url"
            return payload, False

        source_name = str(payload.get("source") or "").strip()
        title = str(payload.get("title_original") or payload.get("title") or "").strip()

        page_image_url = _extract_thumbnail_from_url(url)
        extraction_reason = _THUMBNAIL_EXTRACTION_REASON_CACHE.get(url, "")
        if not page_image_url:
            resolved_article_url = _resolve_article_page_from_search(
                title,
                source_url=url,
                source_name=source_name,
            )
            if resolved_article_url and resolved_article_url != url:
                page_image_url = _extract_thumbnail_from_url(resolved_article_url)
                extraction_reason = _THUMBNAIL_EXTRACTION_REASON_CACHE.get(resolved_article_url, extraction_reason)
                if page_image_url:
                    if os.environ.get('NEWSNERD_AGENTIC') != '1':
                        payload["resolved_source_url"] = resolved_article_url
                        payload["source_url"] = resolved_article_url

        if page_image_url:
            payload["resolved_thumbnail_url"] = page_image_url
            payload["resolved_source_url"] = payload.get("resolved_source_url") or url
            payload["thumbnail_url"] = page_image_url
            payload["image_url"] = page_image_url
            payload["image_debug_reason"] = extraction_reason or "page_extracted"
            return payload, True

        if current_thumbnail:
            payload["resolved_thumbnail_url"] = current_thumbnail
            payload["thumbnail_url"] = current_thumbnail
            payload["image_url"] = current_thumbnail
            payload["image_debug_reason"] = "feed_thumbnail_fallback"
            return payload, False

        payload["resolved_thumbnail_url"] = ""
        payload["thumbnail_url"] = ""
        payload["image_url"] = ""
        payload["image_debug_reason"] = extraction_reason or "no_image_found"
        return payload, False

    def citation_key(article_payload):
        return (
            str(article_payload.get("id", "")).strip(),
            str(article_payload.get("doi", "")).strip().lower(),
            str(article_payload.get("url", "")).strip().lower(),
            str(article_payload.get("title_original", "") or article_payload.get("title", "")).strip().lower(),
        )

    # Pre-normalize article fields
    # The synthesis may cite the English title or the original-language one
    # ("Les marchés chutent…"), so match against both.
    pool = [{
        "article": a,
        "title_norms": [
            t for t in dict.fromkeys(
                normalize_title(a.get(key) or "") for key in ("title", "title_original")
            ) if t
        ],
        "doi_norm": (a.get("doi", "") or "").lower().strip(),
    } for a in json_data]

    def extract_title_and_doi(ref: str):
        doi_match = re.search(r"\b10\.\d{4,9}/\S+\b", ref, flags=re.I)
        doi_found = (doi_match.group(0).rstrip('.,);').lower() if doi_match else "")
        # '[1] "Title", Outlet, date': take the whole quoted title, even when it
        # contains quotes itself ('"Black hole": analysis of…').
        q = re.match(r'\s*\[\d+\]\s*["“](.+)["”]\s*,[^"“”]*$', ref)
        if q:
            return q.group(1).strip(), doi_found
        # '[1] Title, Outlet, 2026-11-05' (title unquoted, maybe starting with a quote).
        q = re.match(r'\s*\[\d+\]\s*(.+?),\s*[^,]+,\s*\d{4}-\d{2}-\d{2}\s*$', ref)
        if q:
            return q.group(1).strip().strip('"“”').strip(), doi_found
        q = re.search(r'["“]([^"”]+)["”]', ref)
        if q:
            return q.group(1).strip(), doi_found
        tmp = re.sub(r"^\[\d+\]\s*", "", ref).strip()
        parts = [p.strip() for p in re.split(r"\.(?:\s+|$)", tmp) if p.strip()]
        title_guess = parts[1] if len(parts) >= 2 else (parts[0] if parts else "")
        title_guess = re.sub(r"\bdoi\s*:\s*\S+", "", title_guess, flags=re.I).strip()
        return title_guess, doi_found

    for ref_line in reference_lines:
        print(f"Processing reference: {ref_line}")
        ref_title, ref_doi = extract_title_and_doi(ref_line)
        norm_ref_title = normalize_title(ref_title)

        found = None
        best = 0.0

        # Prefer DOI match
        if ref_doi:
            for item in pool:
                if item["doi_norm"] and item["doi_norm"] == ref_doi:
                    found = item["article"]
                    best = 100.0
                    print("✅ DOI MATCH FOUND!")
                    break

        # Title-based matching
        if not found and norm_ref_title:
            for item, t in ((item, t) for item in pool for t in item["title_norms"]):
                if norm_ref_title.lower() == t.lower():
                    found = item["article"]
                    best = 100.0
                    print("✅ EXACT TITLE MATCH")
                    break
                if (norm_ref_title.lower() in t.lower() or t.lower() in norm_ref_title.lower()):
                    score = min(len(norm_ref_title), len(t)) / max(len(norm_ref_title), len(t)) * 90.0
                    if score > best:
                        best = score
                        found = item["article"]
                rw = set(norm_ref_title.lower().split())
                aw = set(t.lower().split())
                stop = {'a','an','the','and','or','but','in','on','at','to','for','of','with','by','is','are','was','were','be','been','being'}
                rw -= stop; aw -= stop
                if rw and aw:
                    inter = len(rw & aw)
                    union = len(rw | aw)
                    j = (inter / union) if union else 0.0
                    if inter >= 2 or j >= 0.3:
                        score = j * 80.0
                        if score > best:
                            best = score
                            found = item["article"]

        if found and best > 20.0:
            payload = to_citation_payload(found)
            if thumbnail_fallback_budget > 0:
                thumbnail_fallback_budget -= 1
                payload, enriched = maybe_enrich_thumbnail(payload)
            if os.environ.get('NEWSNERD_AGENTIC') == '1':
                from citation_links import apply
                payload = apply(payload, found.get('url'))
            matched_articles.append(payload)
        else:
            print(f"❌ NO RELIABLE MATCH for: {ref_line}")

    # A collected article is not a citation. Only references the synthesis
    # actually named belong in the citation payload; unmatched items remain
    # discovery data and cannot inflate the evidence count.
    final_citations = []
    seen = set()
    for payload in matched_articles:
        key = citation_key(payload)
        if key in seen:
            continue
        seen.add(key)
        final_citations.append(payload)

    # Selective escalation (PR #8, off by default): json_data was already narrowed
    # to the selected evidence by selected_for(), so every selected article is a
    # citation even when the answer names a duplicate copy only once.
    if os.environ.get('NEWSNERD_AGENTIC') == '1' and os.environ.get('NEWSNERD_SELECTIVE_HEAVY') == '1':
        for article in json_data or []:
            payload = to_citation_payload(article or {})
            if thumbnail_fallback_budget > 0:
                thumbnail_fallback_budget -= 1
                payload, enriched = maybe_enrich_thumbnail(payload)
            from citation_links import apply
            payload = apply(payload, article.get('url'))
            key = citation_key(payload)
            if key in seen:
                continue
            seen.add(key)
            final_citations.append(payload)
    return final_citations

# Function to recursively replace the invalid values with "Not Available"
def replace_invalid_values(obj):
    if isinstance(obj, dict):  # If the object is a dictionary
        return {key: replace_invalid_values(value) for key, value in obj.items()}
    elif isinstance(obj, list):  # If the object is a list
        return [replace_invalid_values(item) for item in obj]
    elif isinstance(obj, str):  # If it's a string
        if obj.lower() == "none" or obj == "null" or obj == "NaN" or obj == "nan":
            return "Not Detected"
    elif isinstance(obj, float) and (math.isnan(obj)):  # If it's NaN
        return "Not Detected"
    elif obj is None:  # If it's None
        return "Not Detected"
    return obj  # Otherwise, return the value unchanged



def generate_code_from_content(article_content: str, type: str):
    """
    Generates a summary of an article using the configured LLM model.
    
    Parameters:
    - article_content (str): The content of the article to summarize
    
    Returns:
    - str: The generated summary of the article
    """
    llm_client = get_llm_client()
    
    try:
        if llm_client == 'openai':
            return generate_code_from_content_openai(article_content, type, system_prompt_function_generator_list_search, system_prompt_function_generator_id_search)
        else:
            return generate_code_from_content_gemini(article_content, type, system_prompt_function_generator_list_search, system_prompt_function_generator_id_search)
    except Exception as e:
        print(f"Error generating summary: {e}")
        return None


def generate_prompt_from_content(article_content: str, prompt_type: str, include_rationale: bool = False):
    llm_client = get_llm_client()

    system_prompts = {
        "ABSTRACT_EXTRACTION_PROMPT_SAMPLE": ABSTRACT_EXTRACTION_PROMPT,     # <-- include your example + public rationale here
        "STUDY_SUMMARY_PROMPT_SAMPLE": STUDY_SUMMARY_PROMPT,
        "REVIEW_SUMMARY_PROMPT_SAMPLE": REVIEW_SUMMARY_PROMPT,
        "RELEVANCE_CLASSIFIER_PROMPT_SAMPLE": RELEVANCE_CLASSIFIER_PROMPT,
        "ARTICLE_TYPE_PROMPT_SAMPLE": ARTICLE_TYPE_PROMPT,
        "FINAL_RESPONSE_PROMPT_SAMPLE": FINAL_RESPONSE_PROMPT,
        "RELEVANT_SECTIONS_PROMPT_SAMPLE": RELEVANT_SECTIONS_PROMPT,
        "DETERMINE_QUESTION_VALIDITY_PROMPT_SAMPLE": DETERMINE_QUESTION_VALIDITY_PROMPT,
        "GENERAL_QUERY_PROMPT_SAMPLE": GENERAL_QUERY_PROMPT,
        "QUERY_CONTENTION_PROMPT_SAMPLE": QUERY_CONTENTION_PROMPT,
    }

    if llm_client == "openai":
        return generate_prompt_from_content_openai(
            article_content=article_content,
            prompt_type=prompt_type,
            system_prompts=system_prompts,
            include_rationale=include_rationale
        )
    else:
        # implement similar Gemini flow
        return generate_prompt_from_content_gemini(article_content, prompt_type, system_prompts, include_rationale)
