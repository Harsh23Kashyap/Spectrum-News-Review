# Load env vars before helper_functions / openai_executions are imported —
# those modules capture os.getenv('OPENAI_API_KEY') at import time, and
# override=True forces the on-disk value to win over any stale shell export.
import os
from env_loader import load_app_env
load_app_env(override=True)

from news_overview import build_source_overview
from helper_functions import *
from fastapi import FastAPI, BackgroundTasks, HTTPException, UploadFile, Query, Form, File, Depends, Header
import hmac
from fastapi.responses import StreamingResponse, Response
from starlette.responses import JSONResponse

import asyncio
from sse_starlette.sse import EventSourceResponse
from concurrent.futures import ThreadPoolExecutor, as_completed
import math
import uuid
import json
import csv
from urllib.parse import unquote
import time
import threading
import re
from collections import Counter
import unicodedata

# Incremental UI event shapes — see sse_events.py for the full contract.
# Imported here (not via `from sse_events import *`) so the call sites
# in this file read as `sse_events.make_source_discovered(art)` and
# it is obvious where the event shape is defined.
import sse_events
from qa_log import log_question_response

from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict, Any, Optional

from helper_functions import *
import heapq
import json
import json5

import logging
import shutil
from env_loader import get_active_env_file

#Sim search
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from collections import defaultdict
from openai_prompts import *

logging.basicConfig(level=logging.INFO)

# Global variable to track missing modules
missing_modules = {}
failed_imports = {}

# Global variable to track all warnings (modules, API keys, etc.)
all_warnings = {}

def safe_import_module(module_name, import_statement=None, description=None):
    """
    Safely import a module and track failures.
    
    Parameters:
    - module_name (str): Name of the module to import
    - import_statement (str): Optional custom import statement (e.g., "from X import *")
    - description (str): Optional description of what the module is used for
    
    Returns:
    - bool: True if import succeeded, False otherwise
    """
    try:
        if import_statement:
            # Execute custom import statement
            exec(import_statement, globals())
        else:
            # Standard import
            __import__(module_name)
        
        if module_name in missing_modules:
            del missing_modules[module_name]
        if module_name in failed_imports:
            del failed_imports[module_name]
        return True
    except ModuleNotFoundError as e:
        error_msg = str(e)
        missing_modules[module_name] = {
            "error": error_msg,
            "description": description or f"Module {module_name}",
            "module_name": error_msg.split("'")[1] if "'" in error_msg else module_name
        }
        failed_imports[module_name] = error_msg
        logging.error(f"⚠️ MODULE NOT FOUND: {module_name}")
        logging.error(f"   Error: {error_msg}")
        if description:
            logging.error(f"   Description: {description}")
        logging.error(f"   Application will continue, but functionality may be limited.")
        logging.error(f"   To install: pip install {missing_modules[module_name]['module_name']}")
        return False
    except Exception as e:
        error_msg = str(e)
        missing_modules[module_name] = {
            "error": error_msg,
            "description": description or f"Module {module_name}",
            "module_name": module_name
        }
        failed_imports[module_name] = error_msg
        logging.error(f"⚠️ IMPORT ERROR: {module_name}")
        logging.error(f"   Error: {error_msg}")
        if description:
            logging.error(f"   Description: {description}")
        logging.error(f"   Application will continue, but functionality may be limited.")
        return False

safe_import_module("user_list_search", "from user_list_search import *", "ID-specific search functionality")
safe_import_module("user_search_apis", "from user_search_apis import *", "Normal search API functionality")

def check_missing_api_keys():
    """Check for missing API keys and add them to the warnings system."""
    import os
    # override=True forces variables.env to win over stale shell exports.
    load_app_env(override=True)
    active_env_label = os.path.basename(get_active_env_file())
    
    # Get current LLM preference
    llm_preference = os.getenv('LLM', 'OpenAI').strip('"').strip()
    
    # Check required API keys based on LLM preference
    if llm_preference.lower() == 'gemini':
        gemini_key = os.getenv('GEMINI_API_KEY', '').strip('"').strip()
        if not gemini_key or gemini_key == '':
            all_warnings['GEMINI_API_KEY'] = {
                "type": "missing_api_key",
                "description": "Gemini API Key",
                "message": "GEMINI_API_KEY not found in environment variables",
                "solution": f"Add GEMINI_API_KEY to {active_env_label}"
            }
        elif 'GEMINI_API_KEY' in all_warnings:
            del all_warnings['GEMINI_API_KEY']
    else:
        openai_key = os.getenv('OPENAI_API_KEY', '').strip('"').strip()
        if not openai_key or openai_key == '':
            all_warnings['OPENAI_API_KEY'] = {
                "type": "missing_api_key",
                "description": "OpenAI API Key",
                "message": "OPENAI_API_KEY not found in environment variables",
                "solution": f"Add OPENAI_API_KEY to {active_env_label}"
            }
        elif 'OPENAI_API_KEY' in all_warnings:
            del all_warnings['OPENAI_API_KEY']
    
    # Check for other optional but commonly used API keys
    optional_keys = {}
    
    for key, description in optional_keys.items():
        key_value = os.getenv(key, '').strip('"').strip()
        if not key_value or key_value == '':
            all_warnings[key] = {
                "type": "missing_api_key",
                "description": description,
                "message": f"{key} not found in environment variables",
                "solution": f"Add {key} to {active_env_label}"
            }
        elif key in all_warnings:
            del all_warnings[key]

# Check for missing API keys on startup
check_missing_api_keys()

update_queues = defaultdict(asyncio.Queue)
session_status = {}
session_final_payloads = {}
session_last_update_ts = {}
JOB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "job_state")
os.makedirs(JOB_DIR, exist_ok=True)
_job_lock = threading.RLock()

class JobCancelled(Exception):
    pass

def _job_path(session_id):
    return os.path.join(JOB_DIR, f"{uuid.UUID(str(session_id))}.json")

def _read_job(session_id):
    try:
        with open(_job_path(session_id), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return None

def _write_job(session_id, status, stage, result=None):
    with _job_lock:
        path = _job_path(session_id)
        state = _read_job(session_id) or {"session_id": str(session_id), "created_at": time.time()}
        state.update(status=status, stage=stage, updated_at=time.time())
        if result is not None:
            state["result"] = result
        tmp = f"{path}.{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, path)
        return state

def _job_checkpoint(session_id, stage):
    with _job_lock:
        state = _read_job(session_id)
        if state and state.get("status") == "canceled":
            raise JobCancelled(f"Search stopped before {stage}")
        if state and state.get("status") == "running":
            _write_job(session_id, "running", stage)

def _complete_job(session_id, result):
    with _job_lock:
        if (_read_job(session_id) or {}).get("status") == "canceled":
            raise JobCancelled("Search stopped before completion")
        _write_job(session_id, "completed", "complete", result)

# Best-effort restart recovery: a killed worker cannot resume its Python stack.
# Keep completed and canceled jobs; expose interrupted ones honestly.
for _filename in os.listdir(JOB_DIR):
    if not re.fullmatch(r"[0-9a-f-]{36}\.json", _filename):
        continue
    try:
        _session = _filename[:-5]
        _state = _read_job(_session)
        if _state and _state.get("status") == "running":
            _write_job(_session, "interrupted", _state.get("stage", "unknown"), {
                "end_output": "Search interrupted by a server restart. Please search again.", "citations_obj": []})
    except (ValueError, OSError):
        pass

app = FastAPI()


def require_admin(x_admin_token: Optional[str] = Header(default=None)):
    """
    Guard for routes that read or rewrite server code, prompts, config or saved
    states. Several write .py files that are later imported, so an open route is
    remote code execution. With NEWSNERD_ADMIN_TOKEN unset these routes do not
    exist (404); with it set, the X-Admin-Token header must match.
    """
    expected = str(os.getenv("NEWSNERD_ADMIN_TOKEN", "")).strip()
    if not expected:
        raise HTTPException(status_code=404, detail="Not Found")
    if not x_admin_token or not hmac.compare_digest(x_admin_token.strip(), expected):
        raise HTTPException(status_code=401, detail="Admin token required")


_STATE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}")


def _saved_state_dir(state_name):
    """Resolve a saved-state folder, rejecting traversal such as '../' or '/etc'."""
    name = str(state_name or "").strip()
    if not _STATE_NAME_RE.fullmatch(name) or ".." in name:
        raise HTTPException(status_code=400, detail="Invalid state name")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "saved_states", name)

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(BACKEND_DIR)
DEFAULT_FRONTEND_ENV_PATH = os.path.join(BASE_DIR, "customnerd-website", "user_env.js")
FALLBACK_FRONTEND_ENV_PATH = os.path.join(
    BACKEND_DIR, "saved_states", "NewsNerd", "user_env.js"
)


def get_frontend_env_path():
    configured_path = str(os.getenv("FRONTEND_ENV_PATH", "")).strip()
    candidates = [configured_path, DEFAULT_FRONTEND_ENV_PATH, FALLBACK_FRONTEND_ENV_PATH]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return configured_path or DEFAULT_FRONTEND_ENV_PATH


def parse_frontend_env_content(raw_content):
    start_idx = raw_content.find("{")
    end_idx = raw_content.rfind("}") + 1
    if start_idx == -1 or end_idx == 0:
        raise ValueError("Could not find valid JSON object in config file")
    return json5.loads(raw_content[start_idx:end_idx])


def read_frontend_env_config():
    config_path = get_frontend_env_path()
    with open(config_path, "r", encoding="utf-8") as file:
        return parse_frontend_env_content(file.read())


@app.on_event("startup")
async def startup_event():
    """Log missing modules and API keys on application startup."""
    global app_loop
    app_loop = asyncio.get_running_loop()

    # Update all_warnings with missing modules
    for module_name, info in missing_modules.items():
        all_warnings[f"module_{module_name}"] = {
            "type": "missing_module",
            "description": info.get('description', module_name),
            "message": info.get('error', 'Module not found'),
            "solution": f"pip install {info.get('module_name', module_name)}"
        }
    
    # Check API keys again on startup
    check_missing_api_keys()
    
    if all_warnings:
        logging.warning("=" * 60)
        logging.warning("⚠️  WARNINGS DETECTED")
        logging.warning("=" * 60)
        for warning_key, warning_info in all_warnings.items():
            logging.warning(f"{warning_info.get('description', warning_key)}: {warning_info.get('message', 'N/A')}")
            logging.warning(f"  Solution: {warning_info.get('solution', 'N/A')}")
            logging.warning("-" * 60)
        logging.warning("Application will continue running, but some features may be unavailable.")
        logging.warning("Use /check_missing_modules endpoint to get detailed information.")
        logging.warning("Use /fetch_hard_backup_config endpoint to perform a hard reset if needed.")
        logging.warning("=" * 60)
    else:
        logging.info("✅ All required modules and API keys are available.")

cors_origins_raw = os.getenv("CORS_ALLOWED_ORIGINS", "")
cors_origin_regex = os.getenv("CORS_ALLOW_ORIGIN_REGEX", r"https://.*\.vercel\.app")
cors_origins = [origin.strip() for origin in cors_origins_raw.split(",") if origin.strip()]
default_local_cors_origins = [
    "http://localhost:8080",
    "http://127.0.0.1:8080",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

if not cors_origins:
    cors_origins = list(default_local_cors_origins)
else:
    for origin in default_local_cors_origins:
        if origin not in cors_origins:
            cors_origins.append(origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_origin_regex=(cors_origin_regex or None),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


executor = ThreadPoolExecutor()

# Create a global event loop
loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)
app_loop = None

def run_in_executor(func, *args):
    return loop.run_in_executor(executor, func, *args)


def dispatch_update(session_id, data):
    """
    Thread-safe update dispatch that works from FastAPI background threads.
    """
    try:
        if app_loop and app_loop.is_running():
            asyncio.run_coroutine_threadsafe(send_update(session_id, data), app_loop)
            return

        try:
            running_loop = asyncio.get_running_loop()
            running_loop.create_task(send_update(session_id, data))
        except RuntimeError:
            asyncio.run(send_update(session_id, data))
    except Exception as e:
        logging.error(f"Failed to dispatch update for session {session_id}: {e}")


def is_final_payload(data):
    return isinstance(data, dict) and ("end_output" in data or "final_output" in data)


def sanitize_news_disclaimer(text):
    """
    Remove inherited non-news disclaimers and enforce a NewsNerd-safe disclaimer.
    """
    cleaned = str(text or "")
    cleaned = re.sub(
        r"(?is)\n*[*\s]*(?:disclaimer|descargo de responsabilidad)\s*:?\s*[*\s].*$",
        "",
        cleaned,
    ).strip()
    cleaned = re.sub(
        r"(?is)\n*.*(?:professional medical advice|qualified healthcare provider|proveedor de atencion medica calificado).*$",
        "",
        cleaned,
    ).strip()
    return (
        f"{cleaned}\n\n"
        "**Disclaimer:** This response is for informational purposes. "
        "Verify key facts with reliable news sources."
    ).strip()


def normalize_language_choice(value):
    normalized = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii").strip().lower()
    if normalized in {"es", "spanish", "espanol", "castellano"}:
        return "spanish"
    if normalized in {"fr", "french", "francais"}:
        return "french"
    if normalized in {"de", "german", "deutsch"}:
        return "german"
    if normalized in {"nl", "dutch", "nederlands"}:
        return "dutch"
    if normalized in {"pt", "portuguese", "portugues", "brasil"}:
        return "portuguese"
    if normalized in {"uk", "ua", "ukrainian", "ukrainska", "ukrainsky"}:
        return "ukrainian"
    if normalized in {"ru", "russian", "russkiy"}:
        return "russian"
    if normalized in {"ro", "romanian", "romana"}:
        return "romanian"
    if normalized in {"it", "italian", "italiano"}:
        return "italian"
    if normalized in {"tr", "turkish", "turkce"}:
        return "turkish"
    if normalized in {"zh", "chinese", "mandarin", "zh_cn", "zh_hans", "zh_hant"}:
        return "chinese"
    if normalized in {"ko", "korean", "hangul"}:
        return "korean"
    if normalized in {"hi", "hindi"}:
        return "hindi"
    return "english"


def normalize_source_languages(value):
    """
    Accept a single language, JSON array string, delimited string, or list and
    return normalized unique language choices.
    """
    candidates = []
    if isinstance(value, (list, tuple, set)):
        candidates = list(value)
    else:
        raw = str(value or "").strip()
        if raw:
            parsed = None
            if raw.startswith("[") and raw.endswith("]"):
                try:
                    parsed = json.loads(raw)
                except Exception:
                    parsed = None
            if isinstance(parsed, list):
                candidates = parsed
            else:
                candidates = re.split(r"[;,|]", raw)

    normalized = []
    seen = set()
    for item in candidates:
        language = normalize_language_choice(item)
        if language in seen:
            continue
        seen.add(language)
        normalized.append(language)

    return normalized or ["english"]


def get_primary_source_language(source_languages):
    if isinstance(source_languages, (list, tuple, set)):
        normalized = normalize_source_languages(list(source_languages))
        return normalized[0] if normalized else "english"
    return normalize_language_choice(source_languages)


def resolve_presentation_language(source_language, presentation_language):
    source = get_primary_source_language(source_language)
    raw_presentation = unicodedata.normalize("NFKD", str(presentation_language or "")).encode("ascii", "ignore").decode("ascii").strip().lower()
    if raw_presentation in {"", "default"}:
        requested_presentation = "english"
    else:
        requested_presentation = normalize_language_choice(raw_presentation)
    all_languages = {
        "english",
        "spanish",
        "french",
        "german",
        "dutch",
        "portuguese",
        "ukrainian",
        "russian",
        "romanian",
        "italian",
        "turkish",
        "chinese",
        "korean",
        "hindi",
    }
    allowed = {
        "english": all_languages,
        "spanish": all_languages,
        "french": all_languages,
        "german": all_languages,
        "dutch": all_languages,
        "portuguese": all_languages,
        "ukrainian": all_languages,
        "russian": all_languages,
        "romanian": all_languages,
        "italian": all_languages,
        "turkish": all_languages,
        "chinese": all_languages,
        "korean": all_languages,
        "hindi": all_languages,
    }
    defaults = {
        "english": "english",
        "spanish": "english",
        "french": "english",
        "german": "english",
        "dutch": "english",
        "portuguese": "english",
        "ukrainian": "english",
        "russian": "english",
        "romanian": "english",
        "italian": "english",
        "turkish": "english",
        "chinese": "english",
        "korean": "english",
        "hindi": "english",
    }

    if requested_presentation in allowed[source]:
        return source, requested_presentation
    return source, defaults[source]


def get_language_section_title(language):
    if language == "spanish":
        return "### Sintesis en Espanol"
    if language == "french":
        return "### Synthese en Francais"
    if language == "german":
        return "### Zusammenfassung auf Deutsch"
    if language == "dutch":
        return "### Synthese in het Nederlands"
    if language == "portuguese":
        return "### Sintese em Portugues"
    if language == "ukrainian":
        return "### Synthesis in Ukrainian"
    if language == "russian":
        return "### Synthesis in Russian"
    if language == "romanian":
        return "### Sinteza in Romana"
    if language == "italian":
        return "### Sintesi in Italiano"
    if language == "turkish":
        return "### Ozet Turkce"
    if language == "chinese":
        return "### 中文摘要"
    if language == "korean":
        return "### 한국어 요약"
    if language == "hindi":
        return "### हिंदी सारांश"
    return "### Synthesis in English"


def get_language_fallback_text(language):
    if language == "spanish":
        return (
            "No fue posible generar automaticamente la version en espanol. "
            "Consulte la seccion en ingles."
        )
    if language == "french":
        return (
            "La version francaise n'a pas pu etre generee automatiquement. "
            "Veuillez consulter la section en anglais."
        )
    if language == "german":
        return (
            "Die deutsche Version konnte nicht automatisch erstellt werden. "
            "Bitte lesen Sie den englischen Abschnitt."
        )
    if language == "dutch":
        return (
            "De Nederlandse versie kon niet automatisch worden gegenereerd. "
            "Bekijk de Engelse sectie."
        )
    if language == "portuguese":
        return (
            "Nao foi possivel gerar automaticamente a versao em portugues. "
            "Consulte a secao em ingles."
        )
    if language == "ukrainian":
        return (
            "Could not automatically generate the Ukrainian version. "
            "Please review the English section."
        )
    if language == "russian":
        return (
            "Could not automatically generate the Russian version. "
            "Please review the English section."
        )
    if language == "romanian":
        return (
            "Could not automatically generate the Romanian version. "
            "Please review the English section."
        )
    if language == "italian":
        return (
            "Could not automatically generate the Italian version. "
            "Please review the English section."
        )
    if language == "turkish":
        return (
            "Could not automatically generate the Turkish version. "
            "Please review the English section."
        )
    if language == "chinese":
        return (
            "Could not automatically generate the Chinese version. "
            "Please review the English section."
        )
    if language == "korean":
        return (
            "Could not automatically generate the Korean version. "
            "Please review the English section."
        )
    if language == "hindi":
        return (
            "Could not automatically generate the Hindi version. "
            "Please review the English section."
        )
    return "Automatic translation could not be generated. Please review the English section."


def translate_from_english_for_output(english_text, target_language):
    if target_language == "english":
        return english_text

    target_code_map = {
        "spanish": "es",
        "french": "fr",
        "german": "de",
        "dutch": "nl",
        "portuguese": "pt",
        "ukrainian": "uk",
        "russian": "ru",
        "romanian": "ro",
        "italian": "it",
        "turkish": "tr",
        "chinese": "zh-CN",
        "korean": "ko",
        "hindi": "hi",
    }
    target_code = target_code_map.get(target_language, "en")
    translated_text = ""
    translate_func = globals().get("translate_text_google")
    if translate_func and callable(translate_func):
        try:
            translated_text = translate_func(
                english_text, target_language=target_code, source_language="en"
            )
        except Exception as translate_error:
            print(f"Error translating final response to {target_code}: {translate_error}")

    if not translated_text:
        translated_text = get_language_fallback_text(target_language)
    return translated_text


def build_multilingual_output(english_text, source_language, presentation_language="default"):
    """
    Return only the selected presentation-language synthesis.
    """
    english_text = str(english_text or "").strip()
    _, presentation = resolve_presentation_language(source_language, presentation_language)
    presentation_text = translate_from_english_for_output(english_text, presentation)

    return (
        f"{get_language_section_title(presentation)}\n"
        f"{presentation_text}"
    )


def _is_explicit_opinion_article(article):
    """Exclude clearly marked commentary from event synthesis, not inferred viewpoints."""
    if not isinstance(article, dict):
        return False
    from urllib.parse import urlsplit
    title = str(article.get("title_original") or article.get("title") or "")
    label = str(article.get("article_type") or article.get("category") or "").strip().lower()
    if label in {"opinion", "editorial", "commentary", "column"}:
        return True
    url = str(article.get("resolved_source_url") or article.get("url") or "")
    try:
        path = urlsplit(url).path.lower()
    except ValueError:
        path = ""
    if re.search(r"/(opinion|editorial|commentary|columns?)(/|$)", path):
        return True
    return bool(re.match(r"^\s*(opinion|editorial|commentary)\s*[:|—-]", title, re.I))


def _filter_explicit_opinion_for_event_query(articles, question):
    """Keep editorials only when the reader asks for viewpoints, not news events."""
    if re.search(r"\b(opinion|editorial|commentary|analysis|perspective|viewpoint|reaction|column)\b", str(question or ""), re.I):
        return list(articles or []), 0
    kept = [article for article in (articles or []) if not _is_explicit_opinion_article(article)]
    return kept, len(articles or []) - len(kept)


def format_evidence_coverage_block(source_language, factuality, collected_count, relevant_count, used_count, source_names):
    if isinstance(source_language, (list, tuple, set)):
        source_label = ", ".join(normalize_source_languages(source_language))
    else:
        source_label = str(source_language or "english").strip().lower()
    factuality_label = str(factuality or "high_or_very_high").strip().lower()
    sources_display = ", ".join(sorted({str(s) for s in source_names if s})) if source_names else "none"
    return (
        "Evidence Coverage:\n"
        f"- source language: {source_label}\n"
        f"- factuality filter: {factuality_label}\n"
        f"- collected articles: {int(collected_count or 0)}\n"
        f"- relevant articles: {int(relevant_count or 0)}\n"
        f"- articles used in synthesis: {int(used_count or 0)}\n"
        f"- sources used: {sources_display}"
    )


def append_coverage_before_disclaimer(text, coverage_block):
    if not coverage_block:
        return text
    marker = "\n\n**Disclaimer:**"
    if marker in text:
        return text.replace(marker, f"\n\n{coverage_block}{marker}", 1)
    return f"{text}\n\n{coverage_block}"


def strip_inline_references_block(text):
    """
    Remove inline reference sections from LLM answer text because references are
    rendered separately from `citations_obj` in the frontend.
    """
    value = str(text or "").strip()
    if not value:
        return value
    patterns = [
        r"(?is)\n{0,2}(?:\*\*)?references(?:\*\*)?\s*:\s*.*$",
        r"(?is)\n{0,2}reference\s*:\s*.*$",
    ]
    cleaned = value
    for pattern in patterns:
        cleaned = re.sub(pattern, "", cleaned).strip()
    return cleaned


def extract_top_headline_words(articles, max_words=5):
    """
    Compute most frequent non-stopword words from article headlines/titles.
    """
    stopwords = {
        "the", "and", "for", "with", "that", "this", "from", "into", "about", "after", "before",
        "between", "against", "under", "over", "through", "while", "where", "when", "what", "which",
        "your", "their", "they", "them", "his", "her", "its", "our", "you", "are", "was", "were",
        "been", "have", "has", "had", "will", "would", "could", "should", "can", "may", "might",
        "than", "then", "there", "here", "also", "just", "more", "most", "much", "many", "some",
        "news", "latest", "update", "updates", "says", "said",
        "los", "las", "del", "por", "para", "con", "sin", "sobre", "como", "cuando", "donde",
        "que", "una", "uno", "unos", "unas", "ese", "esa", "estos", "estas", "esta", "este",
        "hay", "fue", "son", "sus", "mas", "muy", "pero", "tras", "ante",
        "les", "des", "une", "dans", "avec", "sans", "pour", "sur", "par", "mais", "plus",
        "sont", "etre", "cette", "cet", "ces", "ainsi", "apres", "avant", "entre",
        "leurs", "leur", "nous", "vous", "ils", "elles", "france", "francais",
        "der", "die", "das", "und", "mit", "von", "den", "dem", "des", "ein", "eine",
        "einer", "eines", "einem", "im", "in", "am", "auf", "zu", "zur", "zum", "nach",
        "uber", "durch", "fur", "ist", "sind", "war", "waren", "auch", "mehr", "heute",
        "het", "een", "van", "voor", "met", "dat", "die", "deze", "dit", "zijn", "was",
        "waren", "ook", "maar", "naar", "bij", "uit", "nog",
        "elpais", "elmundo", "vanguardia", "clarin", "infobae", "nacion", "espanol", "eldiario",
        "reforma", "sdpnoticias", "universal", "latercera", "biobiochile", "cnnchile", "diariomx",
        "figaro", "parisien", "lemonde", "liberation", "france24", "franceinfo", "lalibre",
        "radiocanada", "lequipe",
        "abcnews", "apnews", "reuters", "rutlandherald", "ctvnews", "washingtonpost", "thespec",
        "independent", "wbal", "straitstimes", "thestar", "express", "mirror", "indiatoday",
        "timesofindia", "sportsnet", "kulr", "economictimes", "brisbanetimes", "enca",
        "globo", "folha", "cnnbrasil", "kyivpost", "babel", "liga", "rbc", "tsn", "meduza", "mediazona",
        "портал", "новини", "новость", "новости", "сегодня", "украина", "россия",
        "україна", "сьогодні",
        "tagesschau", "zeit", "spiegel", "welt", "handelsblatt", "focus", "bild", "sport",
        "nos", "nrc", "telegraaf", "infowars", "zerohedge", "compact",
    }

    def normalize_word(word):
        text = unicodedata.normalize("NFKD", str(word or "")).casefold()
        text = "".join(ch for ch in text if ch.isalpha() and not unicodedata.combining(ch))
        return text

    counter = Counter()
    for article in articles or []:
        # Prefer source-language headline when available.
        title = str((article or {}).get("title_original") or (article or {}).get("title") or "")
        if not title:
            continue
        words = re.findall(r"[^\W\d_]+", title, flags=re.UNICODE)
        for word in words:
            normalized = normalize_word(word)
            if not normalized or len(normalized) < 3:
                continue
            if normalized in stopwords:
                continue
            counter[normalized] += 1

    return [word for word, _count in counter.most_common(max_words)]


ADAPTIVE_QUERY_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "for", "in", "on", "at", "by", "with",
    "about", "from", "is", "are", "was", "were", "be", "been", "being", "what", "why",
    "how", "when", "where", "which", "who", "whom", "this", "that", "these", "those",
    "news", "update", "updates", "latest", "today", "recent",
}

SHORT_QUERY_GENERIC_TERMS = {
    "war", "conflict", "crisis", "attack", "election", "inflation", "stocks", "market",
    "ai", "climate", "energy", "oil", "policy", "sanctions", "protest", "outbreak",
}


def _adaptive_optimizations_enabled():
    value = str(os.getenv("NEWSNERD_ADAPTIVE_OPTIMIZATION", "1")).strip().lower()
    return value not in {"0", "false", "no", "off", "legacy"}


def _env_bool(name, default):
    value = str(os.getenv(name, str(default))).strip().lower()
    return value not in {"0", "false", "no", "off"}


def _env_int(name, default):
    raw = str(os.getenv(name, default)).strip()
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(default)


def _simple_query_tokens(text):
    # Unicode-aware: an ASCII-only pattern yields no tokens for Cyrillic, CJK,
    # Devanagari, etc., which made the prefilter drop every article.
    return re.findall(r"(?:[^\W_]|[ऀ-ॿ])+", str(text or "").lower())


def _dedupe_query_list(query_list, max_items=10):
    deduped = []
    seen = set()
    for query in query_list or []:
        cleaned = str(query or "").strip()
        if not cleaned:
            continue
        norm = cleaned.casefold()
        if norm in seen:
            continue
        seen.add(norm)
        deduped.append(cleaned)
        if len(deduped) >= max_items:
            break
    return deduped


def _is_short_or_ambiguous_query(query_text):
    tokens = _simple_query_tokens(query_text)
    token_count = len(tokens)
    if token_count <= 3:
        return True
    non_generic = [tok for tok in tokens if tok not in ADAPTIVE_QUERY_STOPWORDS]
    if len(non_generic) <= 2:
        return True
    return any(term in tokens for term in SHORT_QUERY_GENERIC_TERMS) and token_count <= 5


def _build_adaptive_retrieval_plan(query_text, language_count):
    pretranslation_gate_enabled = _env_bool("ENABLE_PRETRANSLATION_FILTER", True)
    configured_keep_m = _env_int("PRETRANSLATION_PREFILTER_KEEP_M", -1)
    configured_min_score = _env_int("PRETRANSLATION_PREFILTER_MIN_SCORE", -1)

    if not _adaptive_optimizations_enabled():
        return {
            "token_count": len(_simple_query_tokens(query_text)),
            "short_or_ambiguous": False,
            "detailed_query": False,
            "collect_per_language": 30,
            "prefilter_keep_per_language": 30,
            "organize_per_language": 30,
            "min_prefilter_score": 0,
            "google_collect_per_language": 30,
            "adaptive_enabled": False,
            "pretranslation_gate_enabled": pretranslation_gate_enabled,
            "prefilter_keep_m_override": configured_keep_m,
            "prefilter_min_score_override": configured_min_score,
        }

    tokens = _simple_query_tokens(query_text)
    token_count = len(tokens)
    short_or_ambiguous = _is_short_or_ambiguous_query(query_text)
    detailed = token_count >= 9

    if short_or_ambiguous:
        collect_per_language = 22
        prefilter_keep_per_language = 14
        organize_per_language = 12
        min_prefilter_score = 2
    elif detailed:
        collect_per_language = 12
        prefilter_keep_per_language = 8
        organize_per_language = 6
        min_prefilter_score = 2
    else:
        collect_per_language = 16
        prefilter_keep_per_language = 10
        organize_per_language = 8
        min_prefilter_score = 2

    if language_count >= 4:
        collect_per_language = max(10, collect_per_language - 2)
        prefilter_keep_per_language = max(7, prefilter_keep_per_language - 1)
        organize_per_language = max(5, organize_per_language - 1)

    if configured_keep_m > 0:
        prefilter_keep_per_language = configured_keep_m
    if configured_min_score >= 0:
        min_prefilter_score = configured_min_score

    strict_multilingual_caps = _env_bool("NEWSNERD_MULTILINGUAL_STRICT_CAPS", False)
    if strict_multilingual_caps and language_count >= 3:
        extra_language_pressure = max(0, language_count - 4)
        collect_cap = max(
            6,
            _env_int("NEWSNERD_MULTILINGUAL_MAX_COLLECT_PER_LANGUAGE", 12)
            - extra_language_pressure,
        )
        prefilter_cap = max(
            5,
            _env_int("NEWSNERD_MULTILINGUAL_MAX_PREFILTER_PER_LANGUAGE", 8)
            - extra_language_pressure,
        )
        organize_cap = max(
            4,
            _env_int("NEWSNERD_MULTILINGUAL_MAX_ORGANIZE_PER_LANGUAGE", 6)
            - extra_language_pressure,
        )
        collect_per_language = min(collect_per_language, collect_cap)
        prefilter_keep_per_language = min(prefilter_keep_per_language, prefilter_cap)
        organize_per_language = min(organize_per_language, organize_cap)

    return {
        "token_count": token_count,
        "short_or_ambiguous": short_or_ambiguous,
        "detailed_query": detailed,
        "collect_per_language": collect_per_language,
        "prefilter_keep_per_language": prefilter_keep_per_language,
        "organize_per_language": organize_per_language,
        "min_prefilter_score": min_prefilter_score,
        "google_collect_per_language": max(10, collect_per_language - 2),
        "adaptive_enabled": True,
        "pretranslation_gate_enabled": pretranslation_gate_enabled,
        "prefilter_keep_m_override": configured_keep_m,
        "prefilter_min_score_override": configured_min_score,
        "strict_multilingual_caps": strict_multilingual_caps,
    }


def _build_adaptive_query_variants(user_query, generated_queries):
    if not _adaptive_optimizations_enabled():
        return _dedupe_query_list(generated_queries or [user_query], max_items=6)

    base_query = str(user_query or "").strip()
    base_queries = _dedupe_query_list(generated_queries or [], max_items=8)
    if base_query:
        base_queries = _dedupe_query_list([base_query] + base_queries, max_items=8)
    if not base_queries:
        return []

    short_or_ambiguous = _is_short_or_ambiguous_query(base_query)
    token_count = len(_simple_query_tokens(base_query))
    detailed = token_count >= 9

    variants = list(base_queries)
    if base_query and len(_simple_query_tokens(base_query)) >= 2:
        variants.append(f"\"{base_query}\"")
        significant_terms = [
            token for token in _simple_query_tokens(base_query)
            if token not in ADAPTIVE_QUERY_STOPWORDS
        ]
        if len(significant_terms) >= 2:
            must_have_combo = f"\"{significant_terms[0]} {significant_terms[1]}\""
            variants.append(f"{base_query} {must_have_combo}")

    if short_or_ambiguous and base_query:
        variants.extend(
            [
                f"{base_query} latest developments",
                f"{base_query} background and context",
                f"{base_query} timeline and key events",
            ]
        )
    elif not detailed and base_query:
        variants.append(f"{base_query} latest updates analysis")

    has_sports_or_entertainment_intent = any(
        term in _simple_query_tokens(base_query)
        for term in {"sports", "soccer", "football", "movie", "celebrity", "music"}
    )
    if base_query and not has_sports_or_entertainment_intent:
        variants.append(f"{base_query} -sports -celebrity -movie")

    max_queries = 8 if short_or_ambiguous else 6 if not detailed else 5
    return _dedupe_query_list(variants, max_items=max_queries)


def _fold_latin_accents(text):
    """élections -> elections; other scripts unchanged (same as user_search_apis)."""
    out = []
    for ch in unicodedata.normalize("NFD", str(text or "")):
        if unicodedata.combining(ch) and out and "a" <= out[-1].lower() <= "z":
            continue
        out.append(ch)
    return unicodedata.normalize("NFC", "".join(out))


def _score_article_fast(article, query_terms, exact_phrase):
    # Match the original headline and its English translation: query terms come
    # from the (usually English) user query, so "elections" must be able to hit
    # the translated title of "Résultats des élections".
    article = article or {}
    title = " ".join(dict.fromkeys(
        str(article.get(key) or "") for key in ("title_original", "title")
    ))
    snippet = " ".join(dict.fromkeys(
        str(article.get(key) or "") for key in ("description_original", "description")
    ))
    title = _fold_latin_accents(title.lower())
    snippet = _fold_latin_accents(snippet.lower())
    query_terms = [_fold_latin_accents(term) for term in query_terms]
    exact_phrase = _fold_latin_accents(exact_phrase)
    score = 0
    def _contains(term, text):
        if len(term) < 3 and term.isascii():
            return re.search(rf"(?<![^\W_]){re.escape(term)}(?![^\W_])", text) is not None
        return term in text

    for term in query_terms:
        if _contains(term, title):
            score += 3
        elif _contains(term, snippet):
            score += 1
    if exact_phrase and exact_phrase in f"{title} {snippet}":
        score += 4
    return score


def _dedupe_article_variants(articles):
    """Keep one publisher/title variant even when feed links differ.

    Cross-publisher coverage remains separate evidence. This is only exact
    normalized headline matching, not semantic deduplication.
    """
    output = []
    seen_urls = set()
    seen_headlines = set()
    for article in articles or []:
        if not isinstance(article, dict):
            continue
        url = str(article.get("resolved_source_url") or article.get("url") or "").strip().lower()
        title = str(article.get("title_original") or article.get("title") or "").strip().lower()
        title = re.sub(r"[^\w]+", " ", title, flags=re.UNICODE).strip()
        source = article.get("source") or ""
        if isinstance(source, dict):
            source = source.get("name") or source.get("title") or ""
        publisher = str(source).strip().lower()
        if not publisher and url:
            from urllib.parse import urlsplit
            publisher = str(urlsplit(url).hostname or "").removeprefix("www.")
        headline_key = (publisher, title) if publisher and title else None
        if (url and url in seen_urls) or (headline_key and headline_key in seen_headlines):
            continue
        if not (url or title):
            continue
        output.append(article)
        if url:
            seen_urls.add(url)
        if headline_key:
            seen_headlines.add(headline_key)
    return output


def fix_mojibake(text):
    """Repair UTF-8 text that was decoded as cp1252/latin-1 (e.g. 'Â ' and 'â€™')."""
    value = str(text or "")
    if not any(mark in value for mark in ("Â", "Ã", "â€")):
        return value
    try:
        fixed = value.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        fixed = value.replace("Â", "")
    return re.sub(r"[\u00a0\u202f\u2002]+", " ", fixed)


def _query_anchor_terms(user_query):
    """Named entities in the query (capitalised words or acronyms, not the first word).
    Articles must mention them, so a verb like 'expand' cannot pull in unrelated stories."""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*", str(user_query or ""))
    anchors = []
    for index, word in enumerate(words):
        clean = word.lower().strip("'-")
        if len(clean) < 3 or clean in ADAPTIVE_QUERY_STOPWORDS:
            continue
        if (index > 0 and word[0].isupper()) or (len(word) >= 2 and word.isupper()):
            anchors.append(clean)
    return list(dict.fromkeys(anchors))


def _anchor_filter(articles, anchors):
    """Keep articles that mention every anchor, else any anchor, else nothing."""
    if not anchors:
        return list(articles)

    def text_of(article):
        return " ".join(
            str((article or {}).get(key) or "")
            for key in ("title_original", "title", "description_original", "description")
        ).lower()

    texts = [(article, text_of(article)) for article in articles]
    every = [a for a, t in texts if all(x in t for x in anchors)]
    if every:
        return every
    return [a for a, t in texts if any(x in t for x in anchors)]


def _fast_prefilter_articles(articles, user_query, adaptive_plan):
    pool = list(articles or [])
    if not pool:
        return [], {"input_count": 0, "kept_count": 0, "dropped_count": 0}
    if not bool((adaptive_plan or {}).get("pretranslation_gate_enabled", True)):
        return pool, {
            "input_count": len(pool),
            "kept_count": len(pool),
            "dropped_count": 0,
            "short_or_ambiguous_query": False,
            "min_score_threshold": 0,
            "query_terms": [],
            "gate_enabled": False,
            "skipped": True,
        }
    if not bool((adaptive_plan or {}).get("adaptive_enabled", True)):
        return pool, {
            "input_count": len(pool),
            "kept_count": len(pool),
            "dropped_count": 0,
            "short_or_ambiguous_query": False,
            "min_score_threshold": 0,
            "query_terms": [],
            "gate_enabled": True,
            "skipped": True,
        }

    query_terms = [
        token for token in _simple_query_tokens(user_query)
        if (len(token) >= 3 or (len(token) >= 2 and not token.isascii()))
        and token not in ADAPTIVE_QUERY_STOPWORDS
    ]
    # Keep two-letter acronyms (AI, EU, UN) that the length floor drops.
    try:
        from user_search_apis import _query_acronyms
        query_terms += sorted(_query_acronyms(user_query) - set(query_terms))
    except ImportError:
        pass
    # Cyrillic is heavily inflected; match on a stem (substring) rather than the full word.
    query_terms = [
        t[: max(4, len(t) - 3)] if len(t) >= 5 and all("Ѐ" <= ch <= "ӿ" for ch in t) else t
        for t in query_terms
    ]
    exact_phrase = str(user_query or "").strip().lower()
    if not query_terms and not exact_phrase:
        return pool, {
            "input_count": len(pool),
            "kept_count": len(pool),
            "dropped_count": 0,
            "query_terms": [],
            "gate_enabled": True,
            "skipped": True,
        }
    short_or_ambiguous = bool((adaptive_plan or {}).get("short_or_ambiguous"))
    min_score = int((adaptive_plan or {}).get("min_prefilter_score", 1))
    keep_per_language = int((adaptive_plan or {}).get("prefilter_keep_per_language", 10))
    language_count = max(1, int((adaptive_plan or {}).get("language_count", 1)))
    keep_cap = keep_per_language * language_count

    anchors = _query_anchor_terms(user_query)
    if anchors:
        pool = _anchor_filter(pool, anchors)
        if not pool:
            return [], {"input_count": len(articles or []), "kept_count": 0,
                        "dropped_count": len(articles or []), "anchors": anchors, "gate_enabled": True}

    scored = []
    for article in pool:
        score = _score_article_fast(article, query_terms, exact_phrase)
        scored.append((article, score))

    kept = [pair for pair in scored if pair[1] >= min_score]
    if re.search(r"\bxi\s+jinping\b", str(user_query or ""), re.I):
        kept = [(article, score) for article, score in kept
                if re.search(r"\b(?:xi|jinping)\b", " ".join(str((article or {}).get(k) or "")
                    for k in ("title_original", "title", "description_original", "description")), re.I)]
    # No padding with non-matching items: zero-overlap headlines must never
    # reach synthesis. If nothing matches, the pool contributes nothing and
    # the query-matched collections carry the answer.
    if not kept:
        print("PREFILTER: no query-matching articles in pool; contributing 0")

    kept.sort(
        key=lambda pair: (pair[1], str((pair[0] or {}).get("publishedAt") or "")),
        reverse=True,
    )
    output = []
    for article, _score in kept[: max(1, keep_cap)]:
        article = dict(article or {})
        for key in ("title", "title_original", "description", "description_original"):
            if article.get(key):
                article[key] = fix_mojibake(article[key])
        output.append(article)
    stats = {
        "input_count": len(pool),
        "kept_count": len(output),
        "dropped_count": max(0, len(pool) - len(output)),
        "short_or_ambiguous_query": short_or_ambiguous,
        "min_score_threshold": min_score,
        "query_terms": query_terms[:12],
        "gate_enabled": True,
    }
    return output, stats


def refine_prompts(query_list):
    """
    Refines and cleans a list of queries based on user needs.
    
    Parameters:
    - query_list (list): List of queries to refine
    
    Returns:
    - refined_prompt_list (list): List of refined queries
    """
    try:
        # Check if clean_query.py exists and has clean_query function
        import clean_query
        if hasattr(clean_query, 'clean_query'):
            refined_queries = []
            for query in query_list:
                try:
                    refined_query = clean_query.clean_query(query)
                    refined_queries.append(refined_query)
                except Exception as e:
                    print(f"Error refining query '{query}': {str(e)}")
                    refined_queries.append(query)  # Use original query if refinement fails
            return refined_queries
        else:
            print("clean_query function not found in clean_query.py")
            return query_list
    except ImportError:
        print("clean_query.py not found, returning original queries")
        return query_list
    except Exception as e:
        print(f"Error in refine_prompts: {str(e)}")
        return query_list

@app.get("/")
async def root():
    logging.info("Root route accessed")
    return "Hello! Go to /docs!'"

@app.get("/health")
def health_check():
    """Health check endpoint that reports application status, missing modules, and all warnings."""
    # Update warnings
    check_missing_api_keys()
    for module_name, info in missing_modules.items():
        all_warnings[f"module_{module_name}"] = {
            "type": "missing_module",
            "description": info.get('description', module_name),
            "message": info.get('error', 'Module not found'),
            "solution": f"pip install {info.get('module_name', module_name)}"
        }
    
    status = "healthy" if not all_warnings else "degraded"
    return {
        "status": status,
        "missing_modules": missing_modules,
        "warnings": all_warnings,
        "message": "Application is running" if not all_warnings else f"Application is running but {len(all_warnings)} warning(s) detected"
    }

@app.get("/check_missing_modules")
async def check_missing_modules():
    """Endpoint to check for missing modules, API keys, and all warnings."""
    # Update warnings with current state
    check_missing_api_keys()
    
    # Update all_warnings with missing modules
    for module_name, info in missing_modules.items():
        all_warnings[f"module_{module_name}"] = {
            "type": "missing_module",
            "description": info.get('description', module_name),
            "message": info.get('error', 'Module not found'),
            "solution": f"pip install {info.get('module_name', module_name)}"
        }
    
    if not all_warnings:
        return {
            "status": "success",
            "message": "All required modules and API keys are available",
            "missing_modules": {},
            "warnings": {}
        }
    
    result = {
        "status": "warning",
        "message": f"{len(all_warnings)} warning(s) detected",
        "missing_modules": missing_modules,
        "warnings": all_warnings,
        "installation_commands": []
    }
    
    # Generate installation commands for modules
    for module_name, info in missing_modules.items():
        install_cmd = f"pip install {info['module_name']}"
        result["installation_commands"].append({
            "module": module_name,
            "command": install_cmd,
            "description": info.get("description", ""),
            "error": info.get("error", ""),
            "type": "missing_module"
        })
    
    # Add API key warnings
    for warning_key, warning_info in all_warnings.items():
        if warning_info.get("type") == "missing_api_key":
            result["installation_commands"].append({
                "module": warning_key,
                "command": warning_info.get("solution", ""),
                "description": warning_info.get("description", ""),
                "error": warning_info.get("message", ""),
                "type": "missing_api_key"
            })
    
    return result

@app.get("/fetch_clean_query", dependencies=[Depends(require_admin)])
async def fetch_clean_query():
    """Fetch the content of clean_query.py file"""
    try:
        import os
        clean_query_path = os.path.join(os.path.dirname(__file__), "clean_query.py")
        
        if os.path.exists(clean_query_path):
            with open(clean_query_path, 'r', encoding='utf-8') as f:
                content = f.read()
            return Response(content=content, media_type="text/plain")
        else:
            return Response(status_code=404, content="File not found")
    except Exception as e:
        return Response(status_code=500, content=f"Error reading file: {str(e)}")

@app.post("/save_clean_query", dependencies=[Depends(require_admin)])
async def save_clean_query(content: str = Form(...)):
    """Save content to clean_query.py file"""
    try:
        import os
        clean_query_path = os.path.join(os.path.dirname(__file__), "clean_query.py")
        
        with open(clean_query_path, 'w', encoding='utf-8') as f:
            f.write(content)
        
        return {"status": "success", "message": "clean_query.py updated successfully"}
    except Exception as e:
        return {"status": "error", "message": f"Error saving file: {str(e)}"}




@app.get("/check_valid/{question:path}")
async def check_valid(question:str):
   question_validity = determine_question_validity(question)
   if question_validity == 'False - Meal Plan/Recipe':
    final_output = ("I'm sorry, I cannot help you with this question. For any questions or advice around meal planning or recipes, please speak to a registered dietitian or registered dietitian nutritionist.\n"
                    "To find a local expert near you, use this website: https://www.eatright.org/find-a-nutrition-expert.")
    print(final_output)
   elif question_validity == 'False - Animal':
    final_output = ("I'm sorry, I cannot help you with this question. For any questions regarding an animal, please speak to a veterinarian.\n"
                   "To find a local expert near you, use this website: https://vetlocator.com/.")
   else:
    final_output = "good"
   return {"response" : final_output}

@app.get("/sse")
async def sse(session_id: str = Query(default=None)):
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")
    return EventSourceResponse(event_generator(session_id), ping=10)

@app.get("/session_result")
async def session_result(session_id: str = Query(default=None)):
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")

    persisted_current = _read_job(session_id)
    if persisted_current and persisted_current.get("status") in {"canceled", "interrupted"}:
        return {"status": persisted_current["status"], "result": persisted_current.get("result"),
                "stage": persisted_current.get("stage"), "last_update_ts": persisted_current.get("updated_at")}
    if persisted_current and persisted_current.get("status") == "completed" and persisted_current.get("result"):
        return {"status": "completed", "result": persisted_current["result"],
                "stage": persisted_current.get("stage"), "last_update_ts": persisted_current.get("updated_at")}
    if session_id in session_final_payloads:
        return {
            "status": session_status.get(session_id, "completed"),
            "result": session_final_payloads[session_id],
            "last_update_ts": session_last_update_ts.get(session_id),
        }

    status = session_status.get(session_id)
    if status in {"running", "failed", "canceled"}:
        return {
            "status": status,
            "result": session_final_payloads.get(session_id),
            "last_update_ts": session_last_update_ts.get(session_id),
        }

    persisted = _read_job(session_id)
    if persisted:
        return {"status": persisted.get("status", "interrupted"),
                "result": persisted.get("result"), "stage": persisted.get("stage"),
                "last_update_ts": persisted.get("updated_at")}
    return {
        "status": "expired",
        "result": {
            "end_output": "Session expired after a server restart. Please submit your query again.",
            "citations_obj": [],
        },
        "last_update_ts": session_last_update_ts.get(session_id),
    }

async def event_generator(session_id: str):
    # Persisted terminal status wins over any queued async update.
    terminal = _read_job(session_id)
    if terminal and terminal.get("status") in {"canceled", "interrupted"} and terminal.get("result"):
        yield {"event": "message", "data": json.dumps({"update": terminal["result"]})}
        return
    # If result is already finalized, replay it immediately and close.
    cached_final = session_final_payloads.get(session_id)
    if cached_final is not None:
        yield {"event": "message", "data": json.dumps({"update": cached_final})}
        return

    # If no session is known, return a terminal payload instead of hanging.
    if session_id not in session_status and session_id not in update_queues:
        persisted = _read_job(session_id)
        if persisted and persisted.get("result"):
            yield {"event": "message", "data": json.dumps({"update": persisted["result"]})}
            return
        stale_payload = {
            "end_output": "Session expired or disconnected. Please submit your query again.",
            "citations_obj": [],
        }
        yield {"event": "message", "data": json.dumps({"update": stale_payload})}
        return

    old_queue = update_queues.get(session_id)
    queue = asyncio.Queue()
    if old_queue is not None:
        while not old_queue.empty():
            try:
                queue.put_nowait(old_queue.get_nowait())
            except asyncio.QueueEmpty:
                break
    update_queues[session_id] = queue
    try:
        while True:
            try:
                data = await asyncio.wait_for(queue.get(), timeout=30)
            except asyncio.TimeoutError:
                status = session_status.get(session_id)
                if status == "running":
                    yield {"event": "message", "data": json.dumps({"update": "Synthesizing a balanced answer..."})}
                    continue

                cached_final = session_final_payloads.get(session_id)
                if cached_final is not None:
                    yield {"event": "message", "data": json.dumps({"update": cached_final})}
                    break

                stale_payload = {
                    "end_output": "Session interrupted before completion. Please submit your query again.",
                    "citations_obj": [],
                }
                yield {"event": "message", "data": json.dumps({"update": stale_payload})}
                break

            session_last_update_ts[session_id] = time.time()
            state = _read_job(session_id)
            if state and state.get("status") == "canceled" and data != state.get("result"):
                continue
            if is_final_payload(data):
                yield {"event": "message", "data": json.dumps({"update": data})}
                break
            else:
                yield {"event": "message", "data": json.dumps({"update": data})}
    finally:
        if update_queues.get(session_id) is queue:
            del update_queues[session_id]

# Define the request model
class DetailedCombinedQueryRequest(BaseModel):
    user_query: str
    search_pubmed: bool
    search_pmid: bool
    pmids: Optional[str] = []
    search_pdf: bool
    source_language: Optional[str] = "english"
    source_languages: Optional[List[str]] = None
    factuality: Optional[str] = "high_or_very_high"
    presentation_language: Optional[str] = "default"
    recency_days: Optional[int] = 7
    recency_days_min: Optional[int] = 0
    recency_days_max: Optional[int] = 7
    readership_min_daily: Optional[int] = 50000
    readership_max_daily: Optional[int] = 20000000

class ArticleInput(BaseModel):
    article_content: str


def _normalize_recency_window_request(recency_days=None, recency_days_min=None, recency_days_max=None):
    try:
        fallback_max = int(str(recency_days).strip())
    except Exception:
        fallback_max = 7
    fallback_max = max(0, min(365, fallback_max))

    try:
        min_value = int(str(recency_days_min).strip()) if recency_days_min is not None else 0
    except Exception:
        min_value = 0
    try:
        max_value = int(str(recency_days_max).strip()) if recency_days_max is not None else fallback_max
    except Exception:
        max_value = fallback_max

    min_value = max(0, min(365, min_value))
    max_value = max(0, min(365, max_value))
    if max_value < min_value:
        min_value, max_value = max_value, min_value
    return min_value, max_value

@app.post("/reference_chat")
async def reference_chat(question: str = Form(...)):
    """Window 2: historical background from free reference documents only. Off unless NEWSNERD_AGENTIC=1."""
    def _llm(system, user):
        import openai_executions
        r = openai_executions.client.chat.completions.create(
            model="gpt-6-luna",
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return r.choices[0].message.content
    try:
        import agentic_engine
        from fastapi.concurrency import run_in_threadpool
        return await run_in_threadpool(agentic_engine.reference_answer, question.strip(), _llm)
    except Exception as e:
        return {"answer": "Reference window is unavailable.", "sources": [], "used": False, "error": type(e).__name__}


@app.post("/process_detailed_combined_query")
async def process_detailed_combined_query(
    background_tasks: BackgroundTasks,
     user_query: str = Form(...),  # Use Form for form fields
    search_pubmed: bool = Form(...),
    search_pmid: bool = Form(...),
    pmids: Optional[str] = Form(None),  # Optional, sent as a string (which we'll parse)
    search_pdf: bool = Form(...),
    source_language: Optional[str] = Form("english"),
    source_languages: Optional[str] = Form(None),
    factuality: Optional[str] = Form("high_or_very_high"),
    presentation_language: Optional[str] = Form("default"),
    recency_days: Optional[int] = Form(7),
    recency_days_min: Optional[int] = Form(0),
    recency_days_max: Optional[int] = Form(7),
    readership_min_daily: Optional[int] = Form(50000),
    readership_max_daily: Optional[int] = Form(20000000),
    files: List[UploadFile] = File(None)  # Handle files
):
    input_text = user_query
    search_db = search_pubmed
    search_id = search_pmid
    id_list = pmids
    search_doc = search_pdf
    source_langs = normalize_source_languages(source_languages or source_language)
    factuality_value = str(factuality or "high_or_very_high").strip().lower()
    presentation_language_value = str(presentation_language or "default").strip().lower()
    recency_days_min_value, recency_days_max_value = _normalize_recency_window_request(
        recency_days=recency_days,
        recency_days_min=recency_days_min,
        recency_days_max=recency_days_max,
    )
    try:
        readership_min_daily_value = int(str(readership_min_daily).strip())
    except Exception:
        readership_min_daily_value = 50000
    readership_min_daily_value = max(0, min(20000000, readership_min_daily_value))
    try:
        readership_max_daily_value = int(str(readership_max_daily).strip())
    except Exception:
        readership_max_daily_value = 20000000
    readership_max_daily_value = max(readership_min_daily_value, min(20000000, readership_max_daily_value))
    input_files = files

    unique_id = str(uuid.uuid4())
    print(f"Session ID: {unique_id}")
    # Manually create the queue for this session ID
    update_queues.setdefault(unique_id, asyncio.Queue())
    session_status[unique_id] = "running"
    session_last_update_ts[unique_id] = time.time()
    session_final_payloads.pop(unique_id, None)
    _write_job(unique_id, "running", "queued")

    # Parse the ID list string back into a list if provided
    parsed_ids = json.loads(id_list) if id_list else []

    # Process the uploaded files
    input_files = input_files if input_files else []
    file_metadata_list = []
    if search_doc and input_files:
        for file in input_files:
            file_content = await file.read()
            file_info = {
                "filename": file.filename,
                "content_type": file.content_type,
                "content": file_content
            }
            file_metadata_list.append(file_info)

    # Add the processing task to background tasks
    background_tasks.add_task(
        safe_process_detailed_combined_logic,
        input_text,
        search_db,
        search_id,
        parsed_ids,
        search_doc,
        source_langs,
        factuality_value,
        presentation_language_value,
        recency_days_min_value,
        recency_days_max_value,
        readership_min_daily_value,
        readership_max_daily_value,
        file_metadata_list,
        unique_id
    )

    return JSONResponse({"session_id": unique_id})

@app.post("/cancel_session")
async def cancel_session(session_id: str = Form(...)):
    try:
        uuid.UUID(str(session_id))
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Invalid session ID")
    with _job_lock:
        state = _read_job(session_id)
        if not state:
            raise HTTPException(status_code=404, detail="Unknown session")
        if state.get("status") == "running":
            result = {"end_output": "Search stopped. Start a new search to continue.", "citations_obj": []}
            _write_job(session_id, "canceled", state.get("stage", "queued"), result)
            session_status[session_id] = "canceled"
            session_final_payloads[session_id] = result
            dispatch_update(session_id, result)
        current = _read_job(session_id)
        return {"status": current["status"], "stage": current.get("stage")}

@app.get("/source_catalog")
async def source_catalog(
    source_language: Optional[str] = Query("english"),
    factuality: Optional[str] = Query("high_or_very_high"),
    readership_min_daily: Optional[int] = Query(0),
    readership_max_daily: Optional[int] = Query(20000000),
):
    """Curated candidates and snapshot context, not live feed availability."""
    profiles_fn = globals().get("get_source_profiles_for_filtering")
    if not callable(profiles_fn):
        raise HTTPException(status_code=503, detail="Source catalog unavailable")
    language = normalize_source_languages(source_language)[0]
    minimum = max(0, min(20000000, int(readership_min_daily or 0)))
    maximum = max(minimum, min(20000000, int(readership_max_daily or 20000000)))
    profiles = profiles_fn(source_language=language, factuality=factuality,
                           readership_min_daily=minimum, readership_max_daily=maximum) or []
    csv_path = os.path.join(BACKEND_DIR, "source_daily_visits_simple_all352_filled.csv")
    metadata = {}
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                key = re.sub(r"[^a-z0-9]+", "", str(row.get("source") or "").lower())
                if key:
                    metadata[key] = {field: row.get(field) for field in ("month", "provider", "coverage")}
    results = []
    for profile in profiles:
        name = str(profile.get("name") or "").strip()
        key = re.sub(r"[^a-z0-9]+", "", name.lower())
        data = metadata.get(key, {})
        try:
            visits = float(profile.get("daily_visits") or 0)
        except (TypeError, ValueError):
            visits = 0
        results.append({"name": name, "language": language,
                        "catalog_label": profile.get("factuality", "unknown"),
                        "daily_visits_snapshot": visits if data else None,
                        "snapshot_month": data.get("month"),
                        "snapshot_provider": data.get("provider"),
                        "coverage": data.get("coverage")})
    return {"publishers": results, "count": len(results),
            "methodology": {
                "selection": "Curated publisher feed candidates filtered by selected language, internal factuality label and readership snapshot. Eligibility does not prove the feed is reachable today or that a story will support an answer.",
                "quality": "Factuality tiers are maintained in the application's curated source list. This catalog does not supply an independently auditable publisher-by-publisher rating source or review date. Treat labels as editorial filters, not verified scores.",
                "audience": "Daily visits are static CSV estimates, not live readership. Snapshot dates and providers vary by publisher; old and modeled rows exist. Unknowns are not evidence of zero audience. The CSV is loaded at server startup.",
                "supplemental": "Google News supplemental collection can draw beyond this curated catalog and is not constrained by these publisher factuality or audience filters. Each article still needs the downstream relevance and full-text gates."
            }}

@app.get("/source_match_count")
async def source_match_count(
    source_language: Optional[str] = Query("english"),
    source_languages: Optional[str] = Query(None),
    factuality: Optional[str] = Query("high_or_very_high"),
    readership_min_daily: Optional[int] = Query(50000),
    readership_max_daily: Optional[int] = Query(20000000),
):
    try:
        readership_min_daily_value = int(str(readership_min_daily).strip())
    except Exception:
        readership_min_daily_value = 50000
    readership_min_daily_value = max(0, min(20000000, readership_min_daily_value))
    try:
        readership_max_daily_value = int(str(readership_max_daily).strip())
    except Exception:
        readership_max_daily_value = 20000000
    readership_max_daily_value = max(readership_min_daily_value, min(20000000, readership_max_daily_value))

    normalized_languages = normalize_source_languages(source_languages or source_language)
    factuality_value = str(factuality or "high_or_very_high").strip().lower()

    source_profiles_func = globals().get("get_source_profiles_for_filtering")
    if not source_profiles_func or not callable(source_profiles_func):
        return JSONResponse(
            {
                "count": 0,
                "breakdown": {},
                "error": "source profile function unavailable",
            }
        )

    total_count = 0
    breakdown = {}
    publishers_by_language = {}
    publishers_all = []
    seen_publisher_keys = set()
    for language in normalized_languages:
        try:
            profiles = source_profiles_func(
                source_language=language,
                factuality=factuality_value,
                readership_min_daily=readership_min_daily_value,
                readership_max_daily=readership_max_daily_value,
            ) or []
        except Exception:
            profiles = []
        breakdown[language] = len(profiles)
        total_count += len(profiles)
        lang_publishers = []
        for profile in profiles:
            name = str((profile or {}).get("name") or "").strip()
            if not name:
                continue
            factuality_tier = str((profile or {}).get("factuality") or "").strip().lower() or None
            lang_publishers.append({"name": name, "factuality": factuality_tier})
            dedupe_key = (language or "").strip().lower() + "|" + name.strip().lower()
            if dedupe_key not in seen_publisher_keys:
                seen_publisher_keys.add(dedupe_key)
                publishers_all.append({
                    "name": name,
                    "language": language,
                    "factuality": factuality_tier,
                })
        publishers_by_language[language] = lang_publishers

    return JSONResponse(
        {
            "count": total_count,
            "breakdown": breakdown,
            "source_languages": normalized_languages,
            "factuality": factuality_value,
            "readership_min_daily": readership_min_daily_value,
            "readership_max_daily": readership_max_daily_value,
            "publishers_by_language": publishers_by_language,
            "publishers": publishers_all,
        }
    )


# --------------------------------------------------------------------------- #
#  Knowledge-based fallback                                                   #
# --------------------------------------------------------------------------- #
# When the news pipeline returns "no relevant articles found" we want the user
# to still get a useful answer instead of a dead-end empty state. This route
# uses the same LLM the rest of the system is using to answer from its general
# knowledge, with a clear "not source-backed" caveat and a list of authoritative
# sources the user can verify against. Per Prof. Shasha's feedback (2026-08-31):
# the political-ad-money query returned "no relevant evidence found" while
# Perplexity was thorough. The right product behavior is: if our news search
# fails, fall back to a knowledge-mode answer rather than showing an empty pane.

KNOWLEDGE_FALLBACK_PROMPT = '''You are a careful research assistant. The user has asked a research question and our news search returned no recent articles relevant to the topic. Provide a concise, well-structured answer from your general knowledge.

Requirements:
1. Be specific and factual. Cite the source or era of any data you mention (e.g. "as of 2024", "according to FEC filings", "the most recent Wikipedia entry on this topic").
2. If the question is about a topic where CURRENT data matters (elections this year, latest stock prices, breaking news), say so explicitly. The user needs to know the answer is not real-time. Never invent recent events or precise figures from an unverified date.
3. If the subject is fictional, unfamiliar, or not verifiable from general knowledge, say that plainly. Do not invent a government, leader, election, festival, policy, quote, or event. Do not assert that a fictional name does not appear in any literature: without a search, say you cannot verify events from available knowledge. If the user explicitly asks for fiction, label the creative content as fictional.
4. Use a short headline (1 line) followed by up to 6 bullet points only when there are genuine known facts. Otherwise, a short uncertainty answer is enough.
5. End with a "## Suggested sources" section only when you know specific relevant real authoritative sources. Do not invent URLs or supply unrelated generic verification links.

Output ONLY the answer text. No preamble, no apology, no meta-commentary.'''


def _build_knowledge_messages(user_query):
    return [
        {"role": "system", "content": KNOWLEDGE_FALLBACK_PROMPT},
        {"role": "user", "content": user_query.strip()},
    ]


def generate_knowledge_answer(user_query):
    """
    Synchronous LLM call to answer from general knowledge. Returns a string.
    Uses the same LLM provider selection as the rest of the system (LLM env
    var: "openai" or "gemini"). Safe — never raises; returns an empty string
    on failure so the frontend can show its own error message.
    """
    if not (user_query or "").strip():
        return ""
    try:
        load_app_env(override=False)
        llm_preference = str(os.getenv("LLM", "OpenAI")).strip().strip('"').lower()
    except Exception:
        llm_preference = "openai"
    try:
        if llm_preference == "gemini":
            try:
                from gemini_executions import _retryable_gemini_call
                prompt = KNOWLEDGE_FALLBACK_PROMPT + "\n\nUser Question: " + user_query.strip()
                return _retryable_gemini_call(prompt=prompt, temperature=0.3) or ""
            except Exception:
                pass
        # Default to OpenAI (matches the rest of the system)
        try:
            from openai_executions import _retryable_openai_call
            return _retryable_openai_call(
                messages=_build_knowledge_messages(user_query),
                temperature=0.3,
                top_p=1.0,
            ) or ""
        except Exception:
            return ""
    except Exception:
        return ""


def suggest_authoritative_sources(user_query):
    """
    Cheap keyword-based source suggestions. Returns a list of {name, url, why}
    objects for the frontend to render as clickable links. The list is
    intentionally short (3-5 entries) and the URLs are well-known authoritative
    domains — we do NOT fetch them, we just suggest them.
    """
    q = str(user_query or "").lower()
    out = []
    if any(w in q for w in ("election", "advertising", "campaign", "pac", "super pac",
                            "money", "finance", "donor", "fec", "spending", "fundrais")):
        out.extend([
            {"name": "Federal Election Commission (FEC)", "url": "https://www.fec.gov/data/",
             "why": "Authoritative US federal campaign finance filings"},
            {"name": "OpenSecrets", "url": "https://www.opensecrets.org/",
             "why": "Nonpartisan tracker of money in US politics"},
            {"name": "FollowTheMoney.org", "url": "https://www.followthemoney.org/",
             "why": "State-level campaign finance database"},
        ])
    if any(w in q for w in ("climate", "global warming", "emissions", "carbon", "ipcc",
                            "temperature", "greenhouse")):
        out.extend([
            {"name": "IPCC", "url": "https://www.ipcc.ch/",
             "why": "Intergovernmental Panel on Climate Change assessments"},
            {"name": "NOAA Climate.gov", "url": "https://www.climate.gov/",
             "why": "US National Oceanic and Atmospheric Administration climate data"},
            {"name": "NASA Climate", "url": "https://climate.nasa.gov/",
             "why": "NASA Earth science and climate resources"},
        ])
    if any(w in q for w in ("health", "disease", "covid", "vaccine", "medication",
                            "drug", "treatment", "symptom", "patient", "doctor",
                            "clinical", "trial")):
        out.extend([
            {"name": "PubMed", "url": "https://pubmed.ncbi.nlm.nih.gov/",
             "why": "Biomedical literature search (NIH)"},
            {"name": "WHO", "url": "https://www.who.int/",
             "why": "World Health Organization"},
            {"name": "Cochrane Library", "url": "https://www.cochranelibrary.com/",
             "why": "Systematic reviews of health interventions"},
        ])
    if any(w in q for w in ("stock", "market", "share", "equity", "bond", "yield",
                            "treasury", "fed ", "federal reserve", "inflation",
                            "gdp", "unemployment")):
        out.extend([
            {"name": "Federal Reserve Economic Data (FRED)", "url": "https://fred.stlouisfed.org/",
             "why": "St. Louis Fed economic time-series database"},
            {"name": "SEC EDGAR", "url": "https://www.sec.gov/edgar",
             "why": "US Securities and Exchange Commission filings"},
            {"name": "Bureau of Labor Statistics", "url": "https://www.bls.gov/",
             "why": "US labor and inflation data"},
        ])
    if any(w in q for w in ("law", "court", "ruling", "verdict", "justice", "supreme court",
                            "statute", "regulation", "legal", "case ")):
        out.extend([
            {"name": "Oyez", "url": "https://www.oyez.org/",
             "why": "US Supreme Court cases with audio and transcripts"},
            {"name": "Cornell Legal Information Institute", "url": "https://www.law.cornell.edu/",
             "why": "US statutes and case law reference"},
        ])
    if any(w in q for w in ("congress", "bill", "legislat", "senate", "house of representatives",
                            "vote", "lawmaker", "amendment")):
        out.extend([
            {"name": "Congress.gov", "url": "https://www.congress.gov/",
             "why": "Official US legislative tracking"},
        ])
    if any(w in q for w in ("science", "study", "research", "paper", "journal",
                            "physics", "biology", "chemistry", "astronomy", "space",
                            "nasa", "particle")):
        out.extend([
            {"name": "arXiv", "url": "https://arxiv.org/",
             "why": "Open-access scientific preprints"},
            {"name": "PubMed", "url": "https://pubmed.ncbi.nlm.nih.gov/",
             "why": "Biomedical literature search"},
        ])
    # Always include these as general fallbacks
    if len(out) < 3:
        out.append({"name": "Wikipedia", "url": "https://en.wikipedia.org/",
                    "why": "General reference; follow the citations for primary sources"})
    if len(out) < 3:
        out.append({"name": "Google Scholar", "url": "https://scholar.google.com/",
                    "why": "Academic literature search across disciplines"})
    return out[:6]


class KnowledgeAnswerRequest(BaseModel):
    user_query: str


@app.post("/knowledge_answer")
async def knowledge_answer(request: KnowledgeAnswerRequest):
    """
    Fallback when the news pipeline finds no relevant articles. Uses the
    configured LLM to answer from general knowledge, with a clear caveat
    and a list of authoritative sources the user can check. Returns
    JSON, not SSE — this is a one-shot call from the empty-state UI.
    """
    query = str(request.user_query or "").strip()
    if not query:
        return JSONResponse({"error": "user_query is required"}, status_code=400)
    try:
        answer = generate_knowledge_answer(query)
        # An explicitly fictional subject in a factual-news question has no
        # verifiable report. Do not print invented events, a fabricated model
        # training cutoff, or a blanket claim about all possible fiction.
        factual_fiction_query = (
            "fictional" in query.lower()
            and any(term in query.lower() for term in ("what happened", "report", "news", "event"))
            and not any(term in query.lower() for term in ("write a story", "imagine", "create a story"))
        )
        if factual_fiction_query:
            answer = "I cannot verify events about this fictional subject from the current news search. If it belongs to a book, game, or story, provide that source so I can answer from it."
        sources = suggest_authoritative_sources(query)
        # Do not decorate a non-verifiable fictional answer with generic
        # verification links that cannot substantiate the subject.
        if "fictional" in query.lower() or any(term in answer.lower() for term in (
            "is fictional", "fictional and not based", "fictional nation",
            "no factual events", "does not exist in any known",
            "no verifiable information", "could not verify this subject",
        )):
            sources = []
        if not answer:
            return JSONResponse({
                "answer": "",
                "caveat": "We could not generate a knowledge-based answer. The configured LLM (OPENAI_API_KEY / GEMINI_API_KEY) may be missing or rate-limited. Please try again, or use a different question.",
                "suggested_sources": sources,
                "is_knowledge_based": True,
            })
        return JSONResponse({
            "answer": answer,
            "caveat": "This answer is not backed by current news sources found in this search. Verify important facts independently before relying on it.",
            "suggested_sources": sources,
            "is_knowledge_based": True,
        })
    except Exception as e:
        logging.exception(f"knowledge_answer failed: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


def safe_process_detailed_combined_logic(input_text, search_db, search_id, id_list, search_doc, source_languages, factuality, presentation_language, recency_days_min, recency_days_max, readership_min_daily, readership_max_daily, file_metadata_list: List[dict], unique_id):
    """
    Safety wrapper so client always receives a final SSE payload even on internal errors.
    """
    try:
        _job_checkpoint(unique_id, "starting")
        return process_detailed_combined_logic(
            input_text,
            search_db,
            search_id,
            id_list,
            search_doc,
            source_languages,
            factuality,
            presentation_language,
            recency_days_min,
            recency_days_max,
            readership_min_daily,
            readership_max_daily,
            file_metadata_list,
            unique_id,
        )
    except JobCancelled:
        state = _read_job(unique_id) or {}
        result = state.get("result") or {"end_output": "Search stopped.", "citations_obj": []}
        session_status[unique_id] = "canceled"
        session_final_payloads[unique_id] = result
        dispatch_update(unique_id, result)
        return result
    except Exception as e:
        if (_read_job(unique_id) or {}).get("status") == "canceled":
            state = _read_job(unique_id) or {}
            return state.get("result")
        logging.exception(f"Unhandled error in process_detailed_combined_logic for session {unique_id}: {e}")
        dispatch_update(unique_id, f"ERROR: Internal pipeline failure: {str(e)}")
        fallback_result = {
            "end_output": "We ran into an internal error while generating the answer. Please try again.",
            "citations_obj": ["Not Found"],
            "headline_top_words": [],
            "google_news_end_output": "",
            "google_news_citations_obj": [],
        }
        _write_job(unique_id, "failed", "error", fallback_result)
        session_status[unique_id] = "failed"
        session_final_payloads[unique_id] = fallback_result
        session_last_update_ts[unique_id] = time.time()
        dispatch_update(unique_id, fallback_result)
        return fallback_result

def process_detailed_combined_logic(input_text, search_db, search_id, id_list, search_doc, source_languages, factuality, presentation_language, recency_days_min, recency_days_max, readership_min_daily, readership_max_daily, file_metadata_list: List[dict], unique_id):
    dispatch_update(unique_id, "Generating search strategy...")
    id_set = set()
    start_time = time.perf_counter()
    normalized_source_languages = normalize_source_languages(source_languages)
    primary_source_language = get_primary_source_language(normalized_source_languages)
    recency_days_min = max(0, min(365, int(recency_days_min or 0)))
    recency_days_max = max(recency_days_min, min(365, int(recency_days_max or recency_days_min)))
    recency_days = recency_days_max
    recency_window_label = f"last {recency_days_min} to last {recency_days_max} day(s)"
    _, resolved_presentation_language = resolve_presentation_language(
        primary_source_language,
        presentation_language,
    )
    timing_metrics = {
        "total_seconds": None,
        "stages_seconds": {},
        "parallel_workers": {},
        "adaptive_retrieval": {},
        "pipeline_counts": {
            "retrieved_count": 0,
            "kept_after_prefilter_count": 0,
            "dropped_after_prefilter_count": 0,
            "translated_count": 0,
            "summarized_count": 0,
            "newsnerd_translated_count": 0,
            "google_translated_count": 0,
        },
        "translation_estimates": {
            "pretranslation_dropped_article_count": 0,
            "estimated_saved_translation_calls": 0,
            "estimated_saved_translation_seconds": 0.0,
            "newsnerd_phase_avg_seconds_per_call": 0.0,
            "google_phase_avg_seconds_per_call": 0.0,
        },
        "translation": {
            "presentation_language": resolved_presentation_language,
            "query_for_relevance": {
                "seconds": 0.0,
                "attempted": False,
                "translated": False,
                "source_language": "auto",
                "target_language": "english",
            },
            "newsnerd_output": {
                "seconds": 0.0,
                "target_language": resolved_presentation_language,
                "translated": resolved_presentation_language != "english",
            },
            "google_news_output": {
                "seconds": 0.0,
                "target_language": resolved_presentation_language,
                "translated": resolved_presentation_language != "english",
            },
            "no_articles_output": {
                "seconds": 0.0,
                "target_language": resolved_presentation_language,
                "translated": resolved_presentation_language != "english",
            },
        },
        "languages": {
            "newsnerd_collection": {},
            "google_news_collection": {},
        },
    }

    reset_translation_metrics_fn = globals().get("reset_translation_metrics_session")
    set_translation_context_fn = globals().get("set_translation_metrics_context")
    clear_translation_context_fn = globals().get("clear_translation_metrics_context")
    get_translation_snapshot_fn = globals().get("get_translation_metrics_snapshot")

    if reset_translation_metrics_fn and callable(reset_translation_metrics_fn):
        try:
            reset_translation_metrics_fn(unique_id)
        except Exception as translation_reset_error:
            logging.warning("Failed to reset translation metrics for session %s: %s", unique_id, translation_reset_error)

    def _record_stage(stage_name, stage_start):
        elapsed = max(0.0, time.perf_counter() - stage_start)
        timing_metrics["stages_seconds"][stage_name] = round(elapsed, 3)
        return elapsed

    adaptive_retrieval_plan = _build_adaptive_retrieval_plan(
        input_text,
        len(normalized_source_languages),
    )
    adaptive_retrieval_plan["language_count"] = len(normalized_source_languages)
    timing_metrics["adaptive_retrieval"] = dict(adaptive_retrieval_plan)

    query_candidates = []
    if input_text:
        query_candidates.append(str(input_text).strip())
    deduped_queries = []
    seen_queries = set()
    for query in query_candidates:
        qnorm = query.lower()
        if qnorm in seen_queries:
            continue
        seen_queries.add(qnorm)
        deduped_queries.append(query)
    # Step 1: Collect Database Articles
    start_api = time.perf_counter()
    db_articles = []
    id_articles = []
    no_source_match_errors = []
    if search_db:
        query_generation_start = time.perf_counter()
        print("Searching Article Database...")
        dispatch_update(unique_id, "Searching trusted publishers...")
        _, _, query_list = query_generation(input_text)
        print("Generated Article Database queries:", query_list)
        # Refine queries using the refine_prompts function (only if enabled)
        # Check if query cleaning is enabled in the frontend configuration
        try:
            frontend_config = read_frontend_env_config()
            query_cleaning_enabled = frontend_config.get('USER_FLOW', {}).get('query_cleaning', {}).get('visible', False)
            print("Query cleaning enabled:", query_cleaning_enabled)
            if query_cleaning_enabled:
                clean_query_path = os.path.join(os.path.dirname(__file__), 'clean_query.py')
                if os.path.exists(clean_query_path):
                    try:
                        import clean_query
                        query_list = clean_query.clean_query(query_list)
                        print("Refined queries:", query_list)
                    except Exception as import_error:
                        print(f"Error importing or using clean_query module: {import_error}, using original queries")
                else:
                    print("clean_query.py file not found, using original queries")
            else:
                print("Query refinement is disabled, using original queries")
        except Exception as e:
            print(f"Error reading frontend config: {e}, using original queries")
        
        if isinstance(query_list, list):
            query_candidates.extend([str(q).strip() for q in query_list if str(q).strip()])

        deduped_queries = []
        seen_queries = set()
        for query in query_candidates:
            qnorm = query.lower()
            if qnorm in seen_queries:
                continue
            seen_queries.add(qnorm)
            deduped_queries.append(query)
        deduped_queries = _build_adaptive_query_variants(input_text, deduped_queries)
        timing_metrics["adaptive_retrieval"]["query_count_after_adaptive_expansion"] = len(deduped_queries)
        _record_stage("query_generation_and_cleaning", query_generation_start)

        query_count = len(deduped_queries)
        collect_per_language = int(adaptive_retrieval_plan.get("collect_per_language", 16))
        selected_sources_label = ", ".join(normalized_source_languages)
        dispatch_update(
            unique_id,
            "Searching trusted publishers..."
        )
        try:
            collect_articles_func = globals().get('collect_articles')
            if collect_articles_func and callable(collect_articles_func):
                collect_articles_start = time.perf_counter()
                aggregated_articles = []
                language_pipeline_metrics = []
                def _collect_language_articles(selected_source_language):
                    worker_start = time.perf_counter()
                    if set_translation_context_fn and callable(set_translation_context_fn):
                        set_translation_context_fn(
                            session_id=unique_id,
                            phase="newsnerd_source_collection",
                            source_language=selected_source_language,
                            label="query_to_source_and_article_to_english",
                        )
                    try:
                        source_result = collect_articles_func(
                            deduped_queries,
                            article_counter=collect_per_language,
                            source_language=selected_source_language,
                            factuality=factuality,
                            recency_days=recency_days_max,
                            recency_days_min=recency_days_min,
                            recency_days_max=recency_days_max,
                            readership_min_daily=readership_min_daily,
                            readership_max_daily=readership_max_daily,
                            include_diagnostics=True,
                        )
                    finally:
                        if clear_translation_context_fn and callable(clear_translation_context_fn):
                            clear_translation_context_fn()
                    if isinstance(source_result, tuple) and len(source_result) == 2:
                        source_articles, source_diagnostics = source_result
                    else:
                        source_articles, source_diagnostics = source_result, {}
                    return (
                        selected_source_language,
                        source_articles or [],
                        source_diagnostics or {},
                        round(max(0.0, time.perf_counter() - worker_start), 3),
                    )

                metrics_by_language = {}
                newsnerd_language_workers = max(1, len(normalized_source_languages))
                timing_metrics["parallel_workers"]["newsnerd_language_workers"] = newsnerd_language_workers
                with ThreadPoolExecutor(max_workers=newsnerd_language_workers) as language_pool:
                    future_to_language = {
                        language_pool.submit(_collect_language_articles, selected_source_language): selected_source_language
                        for selected_source_language in normalized_source_languages
                    }
                    for future in as_completed(future_to_language):
                        selected_source_language = future_to_language[future]
                        try:
                            source_language_value, source_articles, source_diagnostics, elapsed_seconds = future.result()
                            aggregated_articles.extend(source_articles)
                            metrics_by_language[source_language_value] = {
                                "source_language": source_language_value,
                                "collector": source_diagnostics.get("collector", {}),
                                "recall": source_diagnostics.get("recall", {}),
                                "final_citations": int(source_diagnostics.get("final_citations", len(source_articles))),
                                "recency_days": int(source_diagnostics.get("recency_days", recency_days_max)),
                                "recency_days_min": int(source_diagnostics.get("recency_days_min", recency_days_min)),
                                "recency_days_max": int(source_diagnostics.get("recency_days_max", recency_days_max)),
                                "elapsed_seconds": elapsed_seconds,
                            }
                            collector_pretranslation_gate = (
                                (source_diagnostics.get("collector", {}) or {}).get("pretranslation_gate", {})
                            )
                            if collector_pretranslation_gate:
                                metrics_by_language[source_language_value]["pretranslation_gate"] = collector_pretranslation_gate
                            timing_metrics["languages"]["newsnerd_collection"][source_language_value] = {
                                "elapsed_seconds": elapsed_seconds,
                                "collected_articles": len(source_articles),
                                "pretranslation_gate": collector_pretranslation_gate if collector_pretranslation_gate else {},
                            }
                        except Exception as language_error:
                            if language_error.__class__.__name__ == "NoSourceMatchError":
                                no_source_match_errors.append(
                                    f"{selected_source_language}: {str(language_error)}"
                                )
                                dispatch_update(
                                    unique_id,
                                    f"No configured sources for {selected_source_language} under '{factuality}'."
                                )
                                timing_metrics["languages"]["newsnerd_collection"][selected_source_language] = {
                                    "elapsed_seconds": None,
                                    "error": str(language_error),
                                }
                                continue
                            raise
                language_pipeline_metrics = [
                    metrics_by_language[source_language]
                    for source_language in normalized_source_languages
                    if source_language in metrics_by_language
                ]

                try:
                    # Agentic engine (off unless NEWSNERD_AGENTIC=1): adds on-topic extra-source articles; never raises.
                    import agentic_engine
                    aggregated_articles, _agentic_report = agentic_engine.augment(input_text, aggregated_articles)
                    if _agentic_report.get("used"):
                        dispatch_update(unique_id, "Added %d articles from extra sources." % _agentic_report.get("added", 0))
                except Exception as _agentic_error:
                    print("Agentic engine skipped:", type(_agentic_error).__name__)

                canonicalize_google_news_url_func = globals().get("_canonicalize_google_news_url")
                if canonicalize_google_news_url_func and callable(canonicalize_google_news_url_func):
                    canonicalized_aggregated_articles = []
                    for article in aggregated_articles:
                        if not isinstance(article, dict):
                            canonicalized_aggregated_articles.append(article)
                            continue
                        article_copy = dict(article)
                        raw_url = str(article_copy.get("url") or "").strip()
                        resolved_source_url = str(article_copy.get("resolved_source_url") or "").strip()
                        if raw_url and "news.google.com" in raw_url:
                            canonical_url = str(canonicalize_google_news_url_func(raw_url) or "").strip()
                            if canonical_url and "news.google.com" not in canonical_url:
                                article_copy["resolved_source_url"] = canonical_url
                        elif resolved_source_url and "news.google.com" in resolved_source_url:
                            canonical_url = str(canonicalize_google_news_url_func(resolved_source_url) or "").strip()
                            if canonical_url and "news.google.com" not in canonical_url:
                                article_copy["resolved_source_url"] = canonical_url
                        canonicalized_aggregated_articles.append(article_copy)
                    aggregated_articles = canonicalized_aggregated_articles

                deduped_articles = _dedupe_article_variants(aggregated_articles)
                db_articles = deduped_articles

                timing_metrics["pipeline_counts"]["retrieved_count"] = len(deduped_articles)
                timing_metrics["pipeline_counts"]["dropped_duplicate_count"] = max(
                    0, len(aggregated_articles) - len(deduped_articles)
                )
                prefilter_start = time.perf_counter()
                db_articles, prefilter_stats = _fast_prefilter_articles(
                    db_articles,
                    input_text,
                    adaptive_retrieval_plan,
                )
                _record_stage("prefilter_articles", prefilter_start)
                timing_metrics["adaptive_retrieval"]["prefilter"] = prefilter_stats
                # Only show articles that survived the query-fit gate. Earlier
                # the UI listed unrelated raw feed items as "sources being read".
                for art in db_articles:
                    try:
                        dispatch_update(unique_id, sse_events.make_source_discovered(art))
                    except Exception as emit_error:
                        logging.warning("source_discovered emit failed: %s", emit_error)
                timing_metrics["pipeline_counts"]["kept_after_prefilter_count"] = int(
                    prefilter_stats.get("kept_count", len(db_articles))
                )
                timing_metrics["pipeline_counts"]["dropped_after_prefilter_count"] = int(
                    prefilter_stats.get("dropped_count", 0)
                )
                organize_cap = int(adaptive_retrieval_plan.get("organize_per_language", 8)) * max(
                    1, len(normalized_source_languages)
                )
                if len(db_articles) > organize_cap:
                    db_articles = db_articles[:organize_cap]
                timing_metrics["adaptive_retrieval"]["organize_input_cap"] = organize_cap
                timing_metrics["adaptive_retrieval"]["organize_input_count"] = len(db_articles)
                _record_stage("collect_articles_multilanguage", collect_articles_start)
            else:
                raise NameError("collect_articles function is not available")
        except (NameError, AttributeError) as e:
            error_msg = f"Error: collect_articles function is not available. Missing module: {missing_modules.get('user_search_apis', {}).get('module_name', 'unknown')}"
            logging.error(error_msg)
            dispatch_update(unique_id, f"ERROR: {error_msg}. Please check /check_missing_modules for details.")
            db_articles = []
        except Exception as e:
            error_msg = f"Error collecting articles: {str(e)}"
            logging.error(error_msg)
            dispatch_update(unique_id, f"ERROR: {error_msg}")
            db_articles = []
            language_pipeline_metrics = []
        
        if search_id and id_list and db_articles:
            try:
                db_articles = [item for item in db_articles if item.get('MedlineCitation', {}).get('PMID') not in id_list]
            except (KeyError, AttributeError):
                # If structure is different, skip filtering
                pass
        print(f"Collected {len(db_articles)} articles from Database.")
        dispatch_update(unique_id, "Evaluating source credibility...")

    end_api = time.perf_counter()
    timing_metrics["stages_seconds"]["database_retrieval_total"] = round(max(0.0, end_api - start_api), 3)

    _job_checkpoint(unique_id, "publisher collection complete")

    # Step 2: Fetch Additional Articles via IDs
    if search_id and id_list:
        id_fetch_start = time.perf_counter()
        dispatch_update(unique_id, "Fetching articles by user passed IDs...")
        try:
            fetch_articles_func = globals().get('fetch_articles_by_ids')
            if fetch_articles_func and callable(fetch_articles_func):
                id_articles = fetch_articles_func(list(id_list))
            else:
                raise NameError("fetch_articles_by_ids function is not available")
        except (NameError, AttributeError) as e:
            error_msg = f"Error: fetch_articles_by_ids function is not available. Missing module: {missing_modules.get('user_list_search', {}).get('module_name', 'unknown')}"
            logging.error(error_msg)
            dispatch_update(unique_id, f"ERROR: {error_msg}. Please check /check_missing_modules for details.")
            id_articles = []
        except Exception as e:
            error_msg = f"Error fetching articles by IDs: {str(e)}"
            logging.error(error_msg)
            dispatch_update(unique_id, f"ERROR: {error_msg}")
            id_articles = []
        else:
            id_set.update(id_list)
            dispatch_update(unique_id, f"Fetched {len(id_articles)} articles by user passed IDs...")
        _record_stage("fetch_articles_by_ids", id_fetch_start)



    #Step 2.5: Process Database Articles
    if db_articles:
        organize_articles_start = time.perf_counter()
        # Process in a worker thread and emit periodic progress updates.
        processing_task = executor.submit(
            concurrent_organize_database_articles,
            db_articles,
            input_text,
            True,
        )

        progress_messages = [
            "Evaluating source credibility...",
            "Comparing reporting across sources...",
            "Extracting key evidence..."
        ]

        progress_index = 0
        last_progress_update = 0.0
        # Poll frequently so progress updates remain responsive without forcing long waits.
        while not processing_task.done():
            now = time.time()
            if now - last_progress_update >= 4:
                dispatch_update(
                    unique_id,
                    progress_messages[progress_index % len(progress_messages)],
                )
                progress_index += 1
                last_progress_update = now
            time.sleep(0.5)

        try:
            process_result = processing_task.result(timeout=420)
            if isinstance(process_result, tuple) and len(process_result) == 2:
                db_articles, organize_diagnostics = process_result
            else:
                db_articles = process_result
                organize_diagnostics = {}
        except Exception as e:
            logging.error(f"Error processing database articles: {e}")
            dispatch_update(unique_id, "Error while processing articles in depth. Continuing with available results...")
            db_articles = []
            organize_diagnostics = {}
        _record_stage("organize_database_articles", organize_articles_start)

        # Incremental UI: emit one source_organized event per article so the
        # live panel can update each card with the LLM-generated summary.
        for art in (db_articles or []):
            try:
                dispatch_update(
                    unique_id,
                    sse_events.make_source_organized(art),
                )
            except Exception as _emit_err:
                logging.warning(
                    f"[sse_events] source_organized emit failed: {_emit_err}"
                )

        organize_substeps = (organize_diagnostics or {}).get("substeps_seconds", {})
        timing_metrics["stages_seconds"]["organize_parse"] = round(
            float(organize_substeps.get("parse_seconds", 0.0) or 0.0), 3
        )
        timing_metrics["stages_seconds"]["organize_clean"] = round(
            float(organize_substeps.get("clean_seconds", 0.0) or 0.0), 3
        )
        timing_metrics["stages_seconds"]["organize_summarize"] = round(
            float(organize_substeps.get("summarize_seconds", 0.0) or 0.0), 3
        )
        timing_metrics["stages_seconds"]["organize_merge_dedup"] = round(
            float(organize_substeps.get("merge_dedup_seconds", 0.0) or 0.0), 3
        )
        timing_metrics["adaptive_retrieval"]["organize_diagnostics"] = organize_diagnostics
        timing_metrics["pipeline_counts"]["summarized_count"] = int(
            (organize_diagnostics or {}).get("processed_count", len(db_articles or []))
        )
        dispatch_update(unique_id, "Extracting key evidence...")
        print("Database Articles Processed:", db_articles)


    # Step 3: Process Documents (if enabled)¸
    doc_articles = []
    if search_doc:
        doc_processing_start = time.perf_counter()
        doc_articles = process_pdf_articles_parallel(file_metadata_list, unique_id)
        _record_stage("process_pdf_articles", doc_processing_start)
        print("Document Articles Processed:", doc_articles)

    _job_checkpoint(unique_id, "article organization complete")

    # Step 3.5: Process Reference Articles
    reference_snippets_start = time.perf_counter()
    dispatch_update(unique_id, "Comparing reporting across sources...")
    db_articles = process_articles_by_url(db_articles)
    _record_stage("prepare_reference_snippets", reference_snippets_start)
    dispatch_update(unique_id, "Synthesizing a balanced answer...")
    

    has_non_english_source = any(
        source_language_value != "english"
        for source_language_value in normalized_source_languages
    )

    # Step 4: Relevance Classification
    start_relevance_time = time.perf_counter()
    print("Classifying relevance of articles...")
    relevance_query = input_text
    query_translation_start = time.perf_counter()
    query_translation_seconds = 0.0
    query_translation_attempted = False
    query_translation_applied = False
    if has_non_english_source:
        query_translation_attempted = True
        translate_func = globals().get("translate_text_google")
        if translate_func and callable(translate_func):
            try:
                if set_translation_context_fn and callable(set_translation_context_fn):
                    set_translation_context_fn(
                        session_id=unique_id,
                        phase="relevance_query_translation",
                        source_language=primary_source_language,
                        label="query_to_english_for_relevance",
                    )
                translated_query = translate_func(
                    input_text, target_language="en", source_language="auto"
                )
                if translated_query:
                    relevance_query = translated_query
                    query_translation_applied = True
            except Exception as translate_error:
                print(f"Error translating non-English query for relevance classification: {translate_error}")
            finally:
                if clear_translation_context_fn and callable(clear_translation_context_fn):
                    clear_translation_context_fn()
    query_translation_seconds = max(0.0, time.perf_counter() - query_translation_start)
    timing_metrics["stages_seconds"]["translate_query_for_relevance"] = round(query_translation_seconds, 3)
    timing_metrics["translation"]["query_for_relevance"] = {
        "seconds": round(query_translation_seconds, 3),
        "attempted": bool(query_translation_attempted),
        "translated": bool(query_translation_applied),
        "source_language": "auto",
        "target_language": "english",
    }
    _job_checkpoint(unique_id, "reference fetch complete")
    try:
        relevant_items, irrelevant_items = concurrent_relevance_classification(db_articles, relevance_query)
    except Exception as e:
        logging.error(f"Error classifying relevance: {e}")
        dispatch_update(unique_id, "Article relevance check unavailable; withholding unverified publisher articles.")
        relevant_items = []
        irrelevant_items = db_articles if isinstance(db_articles, list) else []
    end_relevance_time = time.perf_counter()
    timing_metrics["stages_seconds"]["relevance_classification"] = round(max(0.0, end_relevance_time - start_relevance_time), 3)
    print(f"Classified {len(relevant_items)} relevant, {len(irrelevant_items)} irrelevant articles.")
    # Counts describe publisher articles only; supplemental pools have their own
    # gate and cannot be silently folded into this relevance ledger.
    timing_metrics["pipeline_counts"]["relevance_screened_count"] = len(db_articles or [])
    timing_metrics["pipeline_counts"]["relevance_accepted_count"] = len(relevant_items or [])
    timing_metrics["pipeline_counts"]["relevance_rejected_count"] = len(irrelevant_items or [])

    # Incremental UI: emit one source_scored event per classified article,
    # then one sources_finalized summary. The frontend dims irrelevant
    # sources in the live panel and prepares the sticky Sources sidebar.
    relevant_ids = {id(art) for art in (relevant_items or [])}
    irrelevant_ids = {id(art) for art in (irrelevant_items or [])}
    for art in (db_articles or []):
        try:
            scored_art = dict(art)
            if id(art) in relevant_ids:
                scored_art["is_relevant"] = True
            elif id(art) in irrelevant_ids:
                scored_art["is_relevant"] = False
            dispatch_update(
                unique_id,
                sse_events.make_source_scored(scored_art),
            )
        except Exception as _emit_err:
            logging.warning(
                f"[sse_events] source_scored emit failed: {_emit_err}"
            )
    try:
        dispatch_update(
            unique_id,
            sse_events.make_sources_finalized(relevant_items),
        )
    except Exception as _emit_err:
        logging.warning(
            f"[sse_events] sources_finalized emit failed: {_emit_err}"
        )

    _job_checkpoint(unique_id, "relevance classification complete")

    # A relevance decision checks topical fit, not how much article text we
    # actually obtained. Headline/lead-only articles may be shown as limited
    # discovery, but cannot support synthesized factual claims or citations.
    evidence_ready = [item for item in relevant_items if isinstance(item, dict) and item.get("content_access") == "full_text"]
    limited_depth = [item for item in relevant_items if not isinstance(item, dict) or item.get("content_access") != "full_text"]
    timing_metrics["pipeline_counts"]["limited_depth_count"] = len(limited_depth)
    timing_metrics["pipeline_counts"]["evidence_ready_count"] = len(evidence_ready)
    relevant_items, opinion_withheld = _filter_explicit_opinion_for_event_query(evidence_ready, input_text)
    timing_metrics["pipeline_counts"]["explicit_opinion_withheld_count"] = opinion_withheld
    if opinion_withheld:
        dispatch_update(unique_id, f"{opinion_withheld} explicitly labeled opinion/editorial articles withheld from event synthesis; these articles are not independent event reporting.")
    if limited_depth:
        dispatch_update(unique_id, f"{len(limited_depth)} relevant headline/lead-only articles withheld from synthesis; full article text unavailable.")
    relevant_items.extend(id_articles)

    if len(relevant_items)>0:
        dispatch_update(unique_id, "Synthesizing a balanced answer...")
    else:
        dispatch_update(unique_id, "Synthesizing a balanced answer...")

    # A rejection by the relevance gate must not silently turn into a cited
    # answer via a TF-IDF ranking of those same rejected articles.
    if not relevant_items and db_articles:
        logging.info("All %d publisher articles failed relevance; using supplemental pool only if separately vetted.", len(db_articles))


    if search_doc and doc_articles:
        relevant_items.extend(doc_articles)

    all_retrieved_items_for_references = []
    if isinstance(db_articles, list):
        all_retrieved_items_for_references.extend(db_articles)
    if isinstance(id_articles, list):
        all_retrieved_items_for_references.extend(id_articles)
    if search_doc and isinstance(doc_articles, list):
        all_retrieved_items_for_references.extend(doc_articles)

    _job_checkpoint(unique_id, "before primary synthesis")

    # Step 6: Generate Final Response
    all_relevant_items = relevant_items
    if not all_relevant_items:
        # Keep the no-publisher-evidence answer provisional. Supplemental
        # query-matched Google News is collected below before the final SSE.
        english_no_articles_message = (
            "No relevant articles were available for the selected source languages and factuality filter. "
            "Please try another factuality option or broaden your query."
        )
        if no_source_match_errors and len(no_source_match_errors) == len(normalized_source_languages):
            english_no_articles_message = "No configured sources matched your selected factuality for the chosen source languages."
        final_result = build_multilingual_output(
            english_no_articles_message, primary_source_language, presentation_language
        )
        citation_generation = []
        headline_top_words = []
    else:
        # Write all relevant items to a file for debugging/inspection
        print(f"Synthesizing final response for {len(all_relevant_items)} articles...")
        dispatch_update(unique_id, "Preparing citations...")
        trim_start = time.perf_counter()
        all_relevant_items = trim_relevant_articles_by_token_limit(all_relevant_items, input_text)
        _record_stage("trim_relevant_articles", trim_start)
        headline_top_words = extract_top_headline_words(all_relevant_items, max_words=5)
        citation_source_items = all_relevant_items
        try:
            final_synthesis_start = time.perf_counter()
            english_final_result = generate_final_response(all_relevant_items, input_text)
            english_final_result = sanitize_news_disclaimer(english_final_result)
            try:
                # Critic loop (only when NEWSNERD_AGENTIC=1): safe deterministic repairs; never raises.
                import agentic_engine
                english_final_result, _critic_report = agentic_engine.finalize(english_final_result, all_relevant_items, input_text)
                if _critic_report.get("used"):
                    print("Critic:", _critic_report.get("mode"), _critic_report.get("trace"))
                if _critic_report.get("used") or locals().get("_agentic_report", {}).get("used"):
                    print(agentic_engine.trace_line(input_text, locals().get("_agentic_report"), _critic_report))
            except Exception as _critic_error:
                print("Critic skipped:", type(_critic_error).__name__)
            display_english_result = strip_inline_references_block(english_final_result)
            display_english_result = append_coverage_before_disclaimer(display_english_result, build_source_overview(all_relevant_items))
            final_translation_start = time.perf_counter()
            if set_translation_context_fn and callable(set_translation_context_fn):
                set_translation_context_fn(
                    session_id=unique_id,
                    phase="newsnerd_output_translation",
                    source_language=primary_source_language,
                    label=f"english_to_{resolved_presentation_language}",
                )
            try:
                final_result = build_multilingual_output(display_english_result, primary_source_language, presentation_language)
            finally:
                if clear_translation_context_fn and callable(clear_translation_context_fn):
                    clear_translation_context_fn()
            final_translation_seconds = max(0.0, time.perf_counter() - final_translation_start)
            timing_metrics["stages_seconds"]["translate_newsnerd_output"] = round(
                final_translation_seconds, 3
            )
            timing_metrics["translation"]["newsnerd_output"]["seconds"] = round(
                final_translation_seconds, 3
            )
            _record_stage("generate_final_response", final_synthesis_start)

            dispatch_update(unique_id, "Generated final response...")
            print("Passing all relevant items to collect_referenced_articles...")
            citation_generation_start = time.perf_counter()
            citation_generation = print_referenced_articles(english_final_result, citation_source_items)
            _record_stage("generate_citations", citation_generation_start)
            print("Citation Generation:", citation_generation)
            try:
                image_debug_summary = [
                    {
                        "title": str((item or {}).get("title") or "")[:120],
                        "reason": str((item or {}).get("image_debug_reason") or ""),
                        "resolved_source_url": str((item or {}).get("resolved_source_url") or "")[:180],
                        "resolved_thumbnail_url": str((item or {}).get("resolved_thumbnail_url") or "")[:180],
                    }
                    for item in (citation_generation or [])[:5]
                    if isinstance(item, dict)
                ]
                print("Main Citation Image Debug:", image_debug_summary)
            except Exception as image_debug_error:
                print(f"Main Citation Image Debug logging failed: {image_debug_error}")
        except Exception as e:
            logging.error(f"Error generating final synthesis/citations: {e}")
            final_result = "We ran into an issue while generating the full answer. Please retry your query."
            citation_generation = ["Not Found"]

    _job_checkpoint(unique_id, "primary synthesis complete")
    google_news_result = ""
    google_news_citation_generation = []
    google_news_pipeline_metrics = []
    try:
        collect_google_news_func = globals().get("collect_google_news_articles")
        if collect_google_news_func and callable(collect_google_news_func):
            google_collection_start = time.perf_counter()
            dispatch_update(unique_id, "Collecting supplemental Google News coverage (recency-only)...")
            google_source_languages = []
            seen_google_languages = set()
            for source_language_value in normalized_source_languages + ["english"]:
                normalized_lang = str(source_language_value or "").strip().lower()
                if not normalized_lang or normalized_lang in seen_google_languages:
                    continue
                seen_google_languages.add(normalized_lang)
                google_source_languages.append(normalized_lang)

            google_articles_aggregated = []
            def _collect_google_language_articles(source_language_value):
                worker_start = time.perf_counter()
                if set_translation_context_fn and callable(set_translation_context_fn):
                    set_translation_context_fn(
                        session_id=unique_id,
                        phase="google_news_source_collection",
                        source_language=source_language_value,
                        label="query_to_source_and_article_to_english",
                    )
                try:
                        google_source_result = collect_google_news_func(
                            deduped_queries,
                            article_counter=int(adaptive_retrieval_plan.get("google_collect_per_language", 14)),
                            source_language=source_language_value,
                            recency_days=recency_days_max,
                            recency_days_min=recency_days_min,
                            recency_days_max=recency_days_max,
                            include_diagnostics=True,
                        )
                finally:
                    if clear_translation_context_fn and callable(clear_translation_context_fn):
                        clear_translation_context_fn()
                if isinstance(google_source_result, tuple) and len(google_source_result) == 2:
                    google_source_articles, google_source_diagnostics = google_source_result
                else:
                    google_source_articles, google_source_diagnostics = google_source_result, {}
                return (
                    source_language_value,
                    google_source_articles or [],
                    google_source_diagnostics or {},
                    round(max(0.0, time.perf_counter() - worker_start), 3),
                )

            google_metrics_by_language = {}
            google_language_workers = max(1, len(google_source_languages))
            timing_metrics["parallel_workers"]["google_news_language_workers"] = google_language_workers
            with ThreadPoolExecutor(max_workers=google_language_workers) as google_pool:
                google_future_to_language = {
                    google_pool.submit(_collect_google_language_articles, source_language_value): source_language_value
                    for source_language_value in google_source_languages
                }
                for future in as_completed(google_future_to_language):
                    source_language_value = google_future_to_language[future]
                    try:
                        language_value, google_source_articles, google_source_diagnostics, elapsed_seconds = future.result()
                        google_articles_aggregated.extend(google_source_articles)
                        google_metrics_by_language[language_value] = {
                            "source_language": language_value,
                            "recency_days": int((google_source_diagnostics or {}).get("recency_days", recency_days_max)),
                            "recency_days_min": int((google_source_diagnostics or {}).get("recency_days_min", recency_days_min)),
                            "recency_days_max": int((google_source_diagnostics or {}).get("recency_days_max", recency_days_max)),
                            "query_count": int((google_source_diagnostics or {}).get("query_count", len(deduped_queries))),
                            "google_candidates_raw": int((google_source_diagnostics or {}).get("google_candidates_raw", len(google_source_articles))),
                            "google_final_count": int((google_source_diagnostics or {}).get("google_final_count", len(google_source_articles))),
                            "elapsed_seconds": elapsed_seconds,
                            "pretranslation_gate": (google_source_diagnostics or {}).get("pretranslation_gate", {}),
                        }
                        timing_metrics["languages"]["google_news_collection"][language_value] = {
                            "elapsed_seconds": elapsed_seconds,
                            "collected_articles": len(google_source_articles),
                            "pretranslation_gate": (google_source_diagnostics or {}).get("pretranslation_gate", {}),
                        }
                    except Exception as google_language_error:
                        logging.error(
                            f"Error collecting Google News supplemental articles for {source_language_value}: {google_language_error}"
                        )
                        timing_metrics["languages"]["google_news_collection"][source_language_value] = {
                            "elapsed_seconds": None,
                            "error": str(google_language_error),
                        }
            google_news_pipeline_metrics = [
                google_metrics_by_language[source_language]
                for source_language in google_source_languages
                if source_language in google_metrics_by_language
            ]
            _record_stage("collect_google_news_multilanguage", google_collection_start)

            deduped_google_articles = []
            seen_google_article_keys = set()
            for article in google_articles_aggregated:
                article_url = str(article.get("url", "") or "").strip().lower()
                article_title = str(article.get("title", "") or "").strip().lower()
                article_key = article_url or article_title
                if not article_key or article_key in seen_google_article_keys:
                    continue
                seen_google_article_keys.add(article_key)
                deduped_google_articles.append(article)

            if deduped_google_articles:
                # Supplemental discovery is not an evidence bypass. Its articles
                # must pass the same relevance check before answer synthesis.
                try:
                    google_relevant, google_rejected = concurrent_relevance_classification(
                        deduped_google_articles, relevance_query
                    )
                except Exception as google_relevance_error:
                    logging.error("Supplemental relevance check failed: %s", google_relevance_error)
                    google_relevant, google_rejected = [], deduped_google_articles
                logging.info("Supplemental relevance: %d accepted, %d rejected", len(google_relevant), len(google_rejected))
                # A publisher homepage is not an article citation. Google News
                # redirect decoding sometimes lands at the publisher root;
                # don't synthesize or cite that as though it were the story.
                from urllib.parse import urlsplit
                def _has_article_page_url(item):
                    value = str((item or {}).get("resolved_source_url") or (item or {}).get("url") or "").strip()
                    try:
                        parsed = urlsplit(value)
                        return parsed.scheme in {"http", "https"} and bool(parsed.netloc) and len(parsed.path.strip("/")) >= 8
                    except Exception:
                        return False
                google_relevant = [item for item in google_relevant if _has_article_page_url(item)]
                logging.info("Supplemental relevance with article-link check: %d accepted", len(google_relevant))
                # Supplemental results have to pass the same depth gate.
                # Fetch/resolve each candidate before it can enter synthesis.
                google_evidence = process_articles_by_url(google_relevant)
                google_limited = [item for item in google_evidence if item.get("content_access") != "full_text"]
                deduped_google_articles = [item for item in google_evidence if item.get("content_access") == "full_text"]
                timing_metrics["pipeline_counts"]["google_limited_depth_count"] = len(google_limited)
                if google_limited:
                    dispatch_update(unique_id, f"{len(google_limited)} supplemental headline/lead-only articles withheld from synthesis.")
            _job_checkpoint(unique_id, "supplemental evidence complete")
            deduped_google_articles, google_opinion_withheld = _filter_explicit_opinion_for_event_query(
                deduped_google_articles, input_text
            )
            timing_metrics["pipeline_counts"]["google_explicit_opinion_withheld_count"] = google_opinion_withheld
            if google_opinion_withheld:
                dispatch_update(unique_id, f"{google_opinion_withheld} supplemental opinion/editorial articles withheld from event synthesis.")
            if deduped_google_articles:
                dispatch_update(unique_id, f"Synthesizing supplemental Google News coverage from {len(deduped_google_articles)} articles...")
                google_synthesis_start = time.perf_counter()
                google_articles_for_synthesis = trim_relevant_articles_by_token_limit(
                    deduped_google_articles,
                    input_text,
                )
                english_google_result = generate_final_response(google_articles_for_synthesis, input_text)
                english_google_result = sanitize_news_disclaimer(english_google_result)
                display_google_result = strip_inline_references_block(english_google_result)
                display_google_result = append_coverage_before_disclaimer(display_google_result, build_source_overview(google_articles_for_synthesis))
                google_translation_start = time.perf_counter()
                if set_translation_context_fn and callable(set_translation_context_fn):
                    set_translation_context_fn(
                        session_id=unique_id,
                        phase="google_news_output_translation",
                        source_language=primary_source_language,
                        label=f"english_to_{resolved_presentation_language}",
                    )
                try:
                    google_news_result = build_multilingual_output(
                        display_google_result,
                        primary_source_language,
                        presentation_language,
                    )
                finally:
                    if clear_translation_context_fn and callable(clear_translation_context_fn):
                        clear_translation_context_fn()
                google_translation_seconds = max(0.0, time.perf_counter() - google_translation_start)
                timing_metrics["stages_seconds"]["translate_google_news_output"] = round(
                    google_translation_seconds, 3
                )
                timing_metrics["translation"]["google_news_output"]["seconds"] = round(
                    google_translation_seconds, 3
                )
                google_news_citation_generation = print_referenced_articles(
                    english_google_result,
                    deduped_google_articles,
                )
                if not all_relevant_items and google_news_result:
                    final_result = google_news_result
                    citation_generation = google_news_citation_generation
                    headline_top_words = extract_top_headline_words(deduped_google_articles, max_words=5)
                try:
                    google_image_debug_summary = [
                        {
                            "title": str((item or {}).get("title") or "")[:120],
                            "reason": str((item or {}).get("image_debug_reason") or ""),
                            "resolved_source_url": str((item or {}).get("resolved_source_url") or "")[:180],
                            "resolved_thumbnail_url": str((item or {}).get("resolved_thumbnail_url") or "")[:180],
                        }
                        for item in (google_news_citation_generation or [])[:5]
                        if isinstance(item, dict)
                    ]
                    print("Google Citation Image Debug:", google_image_debug_summary)
                except Exception as google_image_debug_error:
                    print(f"Google Citation Image Debug logging failed: {google_image_debug_error}")
                _record_stage("synthesize_google_news", google_synthesis_start)
                dispatch_update(unique_id, "Generated supplemental Google News section...")
            else:
                dispatch_update(unique_id, "No Google News supplemental articles matched the selected recency window.")
        else:
            logging.warning("collect_google_news_articles function is not available.")
    except Exception as google_error:
        logging.error(f"Error generating supplemental Google News section: {google_error}")
        dispatch_update(unique_id, "Google News supplemental section unavailable for this run. Continuing with NewsNerd output.")
    # If the publisher pool was empty, the supplemental answer is the primary
    # answer, not a duplicated secondary panel. Retain citations and image.
    if not all_relevant_items and google_news_result:
        google_news_result = ""
        google_news_citation_generation = []
    _job_checkpoint(unique_id, "supplemental synthesis complete")
    # Step 9: Validate Citations Output
    final_payload_start = time.perf_counter()
    timing_metrics["total_seconds"] = round(max(0.0, time.perf_counter() - start_time), 3)
    if get_translation_snapshot_fn and callable(get_translation_snapshot_fn):
        timing_metrics["translation"]["aggregate"] = get_translation_snapshot_fn(unique_id)
        aggregate_seconds = float((timing_metrics["translation"]["aggregate"] or {}).get("total_seconds", 0.0) or 0.0)
        timing_metrics["stages_seconds"]["translation_total"] = round(aggregate_seconds, 3)
    translation_aggregate = timing_metrics.get("translation", {}).get("aggregate", {}) or {}
    translation_by_phase = (translation_aggregate or {}).get("by_phase", {}) or {}
    newsnerd_phase = translation_by_phase.get("newsnerd_source_collection", {}) or {}
    google_phase = translation_by_phase.get("google_news_source_collection", {}) or {}
    newsnerd_avg_seconds_per_call = (
        float(newsnerd_phase.get("seconds", 0.0) or 0.0) / max(1, int(newsnerd_phase.get("calls", 0) or 0))
        if int(newsnerd_phase.get("calls", 0) or 0) > 0
        else 0.0
    )
    google_avg_seconds_per_call = (
        float(google_phase.get("seconds", 0.0) or 0.0) / max(1, int(google_phase.get("calls", 0) or 0))
        if int(google_phase.get("calls", 0) or 0) > 0
        else 0.0
    )

    newsnerd_translated_articles = 0
    newsnerd_pretranslation_dropped_articles = 0
    for details in (timing_metrics.get("languages", {}).get("newsnerd_collection", {}) or {}).values():
        gate_stats = (details or {}).get("pretranslation_gate", {}) or {}
        newsnerd_translated_articles += int(gate_stats.get("selected_for_translation", 0) or 0)
        newsnerd_pretranslation_dropped_articles += int(gate_stats.get("dropped_before_translation", 0) or 0)

    google_translated_articles = 0
    google_pretranslation_dropped_articles = 0
    for details in (timing_metrics.get("languages", {}).get("google_news_collection", {}) or {}).values():
        gate_stats = (details or {}).get("pretranslation_gate", {}) or {}
        google_translated_articles += int(gate_stats.get("selected_for_translation", 0) or 0)
        google_pretranslation_dropped_articles += int(gate_stats.get("dropped_before_translation", 0) or 0)

    total_translated_articles = newsnerd_translated_articles + google_translated_articles
    pretranslation_dropped_article_count = newsnerd_pretranslation_dropped_articles + google_pretranslation_dropped_articles
    estimated_saved_translation_calls = (newsnerd_pretranslation_dropped_articles * 2) + (google_pretranslation_dropped_articles * 2)
    estimated_saved_translation_seconds = (
        (newsnerd_pretranslation_dropped_articles * 2 * newsnerd_avg_seconds_per_call)
        + (google_pretranslation_dropped_articles * 2 * google_avg_seconds_per_call)
    )
    timing_metrics["pipeline_counts"]["translated_count"] = int(total_translated_articles)
    timing_metrics["pipeline_counts"]["newsnerd_translated_count"] = int(newsnerd_translated_articles)
    timing_metrics["pipeline_counts"]["google_translated_count"] = int(google_translated_articles)
    timing_metrics["translation_estimates"] = {
        "pretranslation_dropped_article_count": int(pretranslation_dropped_article_count),
        "estimated_saved_translation_calls": int(estimated_saved_translation_calls),
        "estimated_saved_translation_seconds": round(max(0.0, estimated_saved_translation_seconds), 3),
        "newsnerd_phase_avg_seconds_per_call": round(max(0.0, newsnerd_avg_seconds_per_call), 4),
        "google_phase_avg_seconds_per_call": round(max(0.0, google_avg_seconds_per_call), 4),
    }
    featured_article_source_pool = citation_generation if isinstance(citation_generation, list) and citation_generation and citation_generation != ["Not Found"] else all_relevant_items
    featured_article_image = select_featured_article_image(
        featured_article_source_pool,
    )
    google_featured_article_source_pool = (
        google_news_citation_generation
        if isinstance(google_news_citation_generation, list) and google_news_citation_generation and google_news_citation_generation != ["Not Found"]
        else (deduped_google_articles if 'deduped_google_articles' in locals() else [])
    )
    google_news_featured_article_image = select_featured_article_image(
        google_featured_article_source_pool,
    )
    try:
        result_object = {
            "end_output": final_result,
            "citations_obj": replace_invalid_values(citation_generation),
            "featured_article_image": replace_invalid_values(featured_article_image),
            "headline_top_words": headline_top_words,
            "pipeline_metrics": language_pipeline_metrics if 'language_pipeline_metrics' in locals() else [],
            "google_news_end_output": google_news_result,
            "google_news_citations_obj": replace_invalid_values(google_news_citation_generation),
            "google_news_featured_article_image": replace_invalid_values(google_news_featured_article_image),
            "google_news_pipeline_metrics": google_news_pipeline_metrics,
            "timing_metrics": timing_metrics,
        }
    except Exception as e:
        print(f"Error in result_object creation: {str(e)}")
        result_object = {
            "end_output": final_result,
            "citations_obj": ["Not Found"],
            "featured_article_image": {},
            "headline_top_words": headline_top_words,
            "pipeline_metrics": language_pipeline_metrics if 'language_pipeline_metrics' in locals() else [],
            "google_news_end_output": google_news_result,
            "google_news_citations_obj": [],
            "google_news_featured_article_image": {},
            "google_news_pipeline_metrics": google_news_pipeline_metrics,
            "timing_metrics": timing_metrics,
        }
    _record_stage("build_result_payload", final_payload_start)
    try:
        from qa_log import log_question_response
        log_question_response(input_text, final_result)
    except Exception as qa_log_error:
        print(f"Warning: Could not write question/response log: {qa_log_error}")
    timing_metrics["total_seconds"] = round(max(0.0, time.perf_counter() - start_time), 3)
    result_object["timing_metrics"] = timing_metrics

    _complete_job(unique_id, result_object)
    dispatch_update(unique_id, result_object)
    session_status[unique_id] = "completed"
    session_final_payloads[unique_id] = result_object
    session_last_update_ts[unique_id] = time.time()

    # No global history is written. Browser-local saved answers are opt-in
    # to the specific browser profile and can be deleted in the UI.
    logging.info("NewsNerd timing metrics for session %s: %s", unique_id, json.dumps(timing_metrics))

    return result_object


def process_pdf_articles_parallel(files_info, session_id, max_threads=5):
    """
    Process multiple PDF articles in parallel with dynamic thread allocation.

    Args:
        files_info (List[dict]): List of files with metadata and content.
        session_id (str): Session ID for updates.
        max_threads (int): Maximum number of threads to use (default is 5).

    Returns:
        List[dict]: List of all formatted articles extracted from PDFs.
    """
    # Update the session to indicate the start of parallel processing
    dispatch_update(session_id, "Processing PDF articles...")

    pdf_articles = []

    # Determine the number of threads to use
    num_threads = min(len(files_info), max_threads)

    with ThreadPoolExecutor(max_workers=max(num_threads,1)) as executor:
        # Submit all PDF processing tasks to the executor
        futures = {
            executor.submit(process_pdf_article, file_info, idx + 1): file_info['filename']
            for idx, file_info in enumerate(files_info)
        }

        # As each task completes, collect the result
        for future in as_completed(futures):
            filename = futures[future]
            try:
                result = future.result()
                if result:
                    pdf_articles.append(result)
                    print(f"Successfully processed {filename}.")
                else:
                    print(f"No data returned for {filename}.")
            except Exception as e:
                print(f"Error processing file {filename}: {str(e)}")

    # Update the session to indicate completion of parallel processing
    dispatch_update(session_id, f"Processed {len(pdf_articles)+1} PDF article(s)...")
    print("PDF Articles:", pdf_articles)
    return pdf_articles

@app.get("/fetch_frontend_config")
async def fetch_frontend_config():
    try:
        config = read_frontend_env_config()
        return config

    except Exception as e:
        logging.error(f"Error fetching frontend config: {str(e)}")
        raise HTTPException(status_code=500, detail="Could not fetch frontend configuration")

@app.post("/update_frontend_config", dependencies=[Depends(require_admin)])
async def update_frontend_config(
    config: str = Form(...),
    logo_file: UploadFile = File(None)
):
    try:
        # Parse the config JSON string
        config_dict = json.loads(config)
        frontend_env_path = get_frontend_env_path()
        frontend_dir = os.path.dirname(frontend_env_path)
        frontend_assets_dir = os.path.join(frontend_dir, "assets")
        
        # Handle logo file if provided
        if logo_file:
            # Create assets directory if it doesn't exist
            os.makedirs(frontend_assets_dir, exist_ok=True)
            
            # Save the uploaded file
            file_location = os.path.join(
                frontend_assets_dir,
                f"customnerd_logo{os.path.splitext(logo_file.filename)[1]}",
            )
            with open(file_location, "wb+") as file_object:
                file_object.write(await logo_file.read())
            
            # Update the logo path in the config
            config_dict['FRONTEND_FLOW']['SITE_LOGO'] = f"assets/customnerd_logo{os.path.splitext(logo_file.filename)[1]}"
        elif 'FRONTEND_FLOW' in config_dict and 'SITE_LOGO' not in config_dict['FRONTEND_FLOW']:
            # If no logo is provided and no existing logo path, set default
            # Check if customnerd_logo.png exists, otherwise use fallback
            if os.path.exists(os.path.join(frontend_assets_dir, "customnerd_logo.png")):
                config_dict['FRONTEND_FLOW']['SITE_LOGO'] = "assets/customnerd_logo.png"
            else:
                config_dict['FRONTEND_FLOW']['SITE_LOGO'] = "assets/custom_nerd_default_logo.png"

        # Format the new config as a JavaScript object
        config_str = json.dumps(config_dict, indent=4, ensure_ascii=False)
        new_content = f"window.env = {config_str};"

        # Write the updated content back to the file
        with open(frontend_env_path, 'w', encoding='utf-8') as file:
            file.write(new_content)

        print(f"Configuration updated successfully: {config_dict}")
        return {"status": "success", "message": "Configuration updated successfully"}

    except Exception as e:
        logging.error(f"Error updating config: {str(e)}")
        print(f"Error updating config: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Could not update configuration: {str(e)}")

@app.post("/generate_code_endpoint", dependencies=[Depends(require_admin)])
async def generate_code_endpoint(input: ArticleInput, type: str = Query(...)):
    """
    API endpoint that takes article content and returns a summary using OpenAI's GPT-4 model.
    
    Parameters:
    - article_content (str): The content of the article to summarize
    - type (str): The type of code generation (list_search or id_search)
    
    Returns:
    - dict: Contains the generated summary or error message
    """
    try:
        article_content = input.article_content
        print(f"Generating code with content length: {len(article_content)} and type: {type}")
        # Generate the summary using the OpenAI client
        summary = generate_code_from_content(article_content, type)
        # Check if summary contains Python code blocks
        if "```python" in summary:
            # Find the first Python code block
            start_idx = summary.find("```python")
            # Find the last closing code block
            end_idx = summary.rfind("```")
            if start_idx != -1 and end_idx != -1:
                # Extract only the code between the markers
                summary = summary[start_idx + 9:end_idx].strip()
        if summary:
            return {"status": "success", "summary": summary}
        else:
            raise HTTPException(status_code=500, detail="Failed to generate summary")
            
    except Exception as e:
        logging.error(f"Error generating article summary: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Could not generate summary: {str(e)}")

class PromptInput(BaseModel):
    article_content: str
    prompt_type: str

@app.post("/generate_prompt_endpoint", dependencies=[Depends(require_admin)])
async def generate_prompt_endpoint(input: PromptInput):
    """
    API endpoint that takes article content and prompt type to generate a specialized prompt.
    
    Parameters:
    - article_content (str): The content of the article to generate a prompt from
    - prompt_type (str): The type of prompt to generate. Can be one of:
        - "final_response": For generating final response to user query
        - "relevant_sections": For identifying relevant sections in articles
        - "study_summary": For summarizing study-type articles
        - "review_summary": For summarizing review-type articles
        - "question_validity": For determining if a question is valid
        - "general_query": For generating general PubMed queries
        - "query_contention": For generating queries around points of contention
        - "relevance": For determining article relevance
        - "article_type": For determining if article is study or review
        - "abstract": For extracting structured abstract details
    
    Returns:
    - dict: Contains the generated prompt or error message
    """
    try:

        article_content = input.article_content
        prompt_type = input.prompt_type
        print(f"Generating prompt for {prompt_type} with content length: {len(article_content)}")
        # Map prompt types to their corresponding constants
        prompt_type_mapping = {
            "final_response": FINAL_RESPONSE_PROMPT,
            "relevant_sections": RELEVANT_SECTIONS_PROMPT,
            "study_summary": STUDY_SUMMARY_PROMPT,
            "review_summary": REVIEW_SUMMARY_PROMPT,
            "question_validity": DETERMINE_QUESTION_VALIDITY_PROMPT,
            "general_query": GENERAL_QUERY_PROMPT,
            "query_contention": QUERY_CONTENTION_PROMPT,
            "relevance": RELEVANCE_CLASSIFIER_PROMPT,
            "article_type": ARTICLE_TYPE_PROMPT,
            "abstract": ABSTRACT_EXTRACTION_PROMPT
        }
        
        # Validate prompt type
        if prompt_type not in prompt_type_mapping:
            valid_types = list(prompt_type_mapping.keys())
            raise HTTPException(
                status_code=400, 
                detail=f"Invalid prompt type. Must be one of: {', '.join(valid_types)}"
            )
        
        # Generate the prompt using the OpenAI client
        generated_prompt = generate_prompt_from_content(article_content, prompt_type)
        
        if generated_prompt:
            return {
                "status": "success", 
                "prompt": generated_prompt,
                "prompt_type": prompt_type,
                "base_prompt": prompt_type_mapping[prompt_type]
            }
        else:
            raise HTTPException(status_code=500, detail="Failed to generate prompt")
            
    except Exception as e:
        logging.error(f"Error generating prompt: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Could not generate prompt: {str(e)}")

@app.get("/fetch_prompts_config", dependencies=[Depends(require_admin)])
async def fetch_prompts_config():
    try:
        # Import prompts from openai_prompts.py
        from openai_prompts import (
            DETERMINE_QUESTION_VALIDITY_PROMPT,
            GENERAL_QUERY_PROMPT,
            QUERY_CONTENTION_PROMPT,
            RELEVANCE_CLASSIFIER_PROMPT,
            ARTICLE_TYPE_PROMPT,
            ABSTRACT_EXTRACTION_PROMPT,
            REVIEW_SUMMARY_PROMPT,
            STUDY_SUMMARY_PROMPT,
            RELEVANT_SECTIONS_PROMPT,
            FINAL_RESPONSE_PROMPT,
            DISCLAIMER_TEXT,
            disclaimer,
            QUERY_CONTENTION_ENABLED
        )
        
        # Create a JSON object with all the prompts
        config = {
            "DETERMINE_QUESTION_VALIDITY_PROMPT": DETERMINE_QUESTION_VALIDITY_PROMPT,
            "GENERAL_QUERY_PROMPT": GENERAL_QUERY_PROMPT,
            "QUERY_CONTENTION_PROMPT": QUERY_CONTENTION_PROMPT,
            "RELEVANCE_CLASSIFIER_PROMPT": RELEVANCE_CLASSIFIER_PROMPT,
            "ARTICLE_TYPE_PROMPT": ARTICLE_TYPE_PROMPT,
            "ABSTRACT_EXTRACTION_PROMPT": ABSTRACT_EXTRACTION_PROMPT,
            "REVIEW_SUMMARY_PROMPT": REVIEW_SUMMARY_PROMPT,
            "STUDY_SUMMARY_PROMPT": STUDY_SUMMARY_PROMPT,
            "RELEVANT_SECTIONS_PROMPT": RELEVANT_SECTIONS_PROMPT,
            "FINAL_RESPONSE_PROMPT": FINAL_RESPONSE_PROMPT,
            "DISCLAIMER_TEXT": DISCLAIMER_TEXT,
            "disclaimer": disclaimer,
            "QUERY_CONTENTION_ENABLED": QUERY_CONTENTION_ENABLED
        }
        
        return config

    except Exception as e:
        logging.error(f"Error fetching prompts config: {str(e)}")
        raise HTTPException(status_code=500, detail="Could not fetch prompts configuration")

@app.get("/fetch_backend_config", dependencies=[Depends(require_admin)])
async def fetch_backend_config():
    try:
        # Read the content of user_list_search.py and user_search_apis.py
        with open("user_list_search.py", "r", encoding="utf-8") as file:
            id_specific_search_content = file.read()
            
        with open("user_search_apis.py", "r", encoding="utf-8") as file:
            normal_search_content = file.read()
        
        # Read the content of clean_query.py
        try:
            with open("clean_query.py", "r", encoding="utf-8") as file:
                query_cleaning_content = file.read()
        except FileNotFoundError:
            query_cleaning_content = ""
        
        # Create a JSON object with the backend configuration
        config = {
            "normal_search": normal_search_content,
            "id_specific_search": id_specific_search_content,
            "query_cleaning": query_cleaning_content
        }
        
        return config

    except Exception as e:
        logging.error(f"Error fetching backend config: {str(e)}")
        raise HTTPException(status_code=500, detail="Could not fetch backend configuration")

@app.post("/update_backend_config", dependencies=[Depends(require_admin)])
async def update_backend_config(config_data: dict):
    try:
        # Update user_search_apis.py (Normal Search)
        if "normal_search" in config_data:
            with open("user_search_apis.py", "w", encoding="utf-8") as file:
                file.write(config_data["normal_search"])
        
        # Update user_list_search.py (ID Specific Search)
        if "id_specific_search" in config_data:
            with open("user_list_search.py", "w", encoding="utf-8") as file:
                file.write(config_data["id_specific_search"])
        
        # Update clean_query.py (Query Cleaning)
        if "query_cleaning" in config_data:
            with open("clean_query.py", "w", encoding="utf-8") as file:
                file.write(config_data["query_cleaning"])
                
        print(f"Backend configuration updated successfully")
        return {"status": "success", "message": "Backend configuration updated successfully"}

    except Exception as e:
        logging.error(f"Error updating backend config: {str(e)}")
        print(f"Error updating backend config: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Could not update backend configuration: {str(e)}")

@app.post("/update_prompts_config", dependencies=[Depends(require_admin)])
async def update_prompts_config(config_data: dict):
    try:
        # Import the module to modify
        import openai_prompts
        
        # Update each prompt in the module
        for key, value in config_data.items():
            if hasattr(openai_prompts, key):
                setattr(openai_prompts, key, value)
        
        # Write the updated prompts back to the file
        with open("openai_prompts.py", "w") as f:
            for key, value in config_data.items():
                if isinstance(value, str):
                    # Format string values with proper escaping and triple quotes
                    f.write(f"{key} = '''{value}'''\n\n")
                elif isinstance(value, bool):
                    # Format boolean values
                    f.write(f"{key} = {value}\n\n")
        
        print(f"Prompts configuration updated successfully")
        return {"status": "success", "message": "Prompts configuration updated successfully"}

    except Exception as e:
        logging.error(f"Error updating prompts config: {str(e)}")
        print(f"Error updating prompts config: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Could not update prompts configuration: {str(e)}")
    

@app.get("/fetch_hard_backup_config", dependencies=[Depends(require_admin)])
async def fetch_hard_backup_config():
    try:
        # Get base directory (parent of customnerd-backend) for cross-platform path handling
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        base_dir = os.path.dirname(backend_dir)
        hard_backup_dir = os.path.join(backend_dir, "hard_backup")
        
        # Create assets directory if it doesn't exist
        website_assets_dir = os.path.join(base_dir, "customnerd-website", "assets")
        os.makedirs(website_assets_dir, exist_ok=True)
            
        # Read the content from hard_backup files
        with open(os.path.join(hard_backup_dir, "user_list_search_backup.py"), "r", encoding="utf-8") as file:
            backup_id_specific_search_content = file.read()
        with open(os.path.join(hard_backup_dir, "user_search_apis_backup.py"), "r", encoding="utf-8") as file:
            backup_normal_search_content = file.read()
        with open(os.path.join(hard_backup_dir, "openai_prompts_backup.py"), "r", encoding="utf-8") as file:
            backup_prompts_content = file.read()
        with open(os.path.join(hard_backup_dir, "variables.env"), "r", encoding="utf-8") as file:
            backup_env_content = file.read()
        with open(os.path.join(hard_backup_dir, "user_env_backup.js"), "r", encoding="utf-8") as file:
            backup_user_env_content = file.read()
            
        # Write the backup content to the main files
        with open(os.path.join(backend_dir, "user_list_search.py"), "w", encoding="utf-8") as file:
            file.write(backup_id_specific_search_content)
        with open(os.path.join(backend_dir, "user_search_apis.py"), "w", encoding="utf-8") as file:
            file.write(backup_normal_search_content)
        with open(os.path.join(backend_dir, "openai_prompts.py"), "w", encoding="utf-8") as file:
            file.write(backup_prompts_content)
        with open(os.path.join(backend_dir, "variables.env"), "w", encoding="utf-8") as file:
            file.write(backup_env_content)
        with open(os.path.join(base_dir, "customnerd-website", "user_env.js"), "w", encoding="utf-8") as file:
            file.write(backup_user_env_content)
            
        # Copy the logo file from hard_backup to assets directory
        try:
            logo_src = os.path.join(hard_backup_dir, "customnerd_logo.png")
            logo_dst = os.path.join(website_assets_dir, "customnerd_logo.png")
            if os.path.exists(logo_src):
                shutil.copy2(logo_src, logo_dst)
        except Exception as e:
            logging.warning(f"Could not copy logo file: {str(e)}")
        
        # Do not restore global answer history from backups.

        return {
            "status": "success",
            "message": "Configuration restored from hard backup successfully"
        }
    except Exception as e:
        logging.error(f"Error restoring from hard backup: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Could not restore from hard backup: {str(e)}")
            
async def send_update(session_id, data):
    state = _read_job(session_id)
    if state and state.get("status") == "canceled" and data != state.get("result"):
        return
    if is_final_payload(data) and state and state.get("status") == "completed":
        session_status[session_id] = "completed"
        session_final_payloads[session_id] = data
        session_last_update_ts[session_id] = time.time()

    if session_id in update_queues:
        print("Sending update ",data," to session_id:", session_id)
        await update_queues[session_id].put(data)
    else:
        logging.warning(f"Dropping update for session {session_id}: no active SSE queue")

def calculate_similarity(sentences, source_sentence):
    # Combine source sentence with the list of sentences
    all_sentences = sentences + [source_sentence]
    
    # Create the TF-IDF vectorizer and transform the sentences
    vectorizer = TfidfVectorizer()
    tfidf_matrix = vectorizer.fit_transform(all_sentences)
    
    # Calculate the cosine similarity between the source sentence and all other sentences
    cosine_similarities = cosine_similarity(tfidf_matrix[-1:], tfidf_matrix[:-1]).flatten()
    
    # Combine the similarity scores with the sentences
    similarity_scores = [(score, sentence) for score, sentence in zip(cosine_similarities, sentences)]
    
    return similarity_scores

@app.post("/save_state", dependencies=[Depends(require_admin)])
async def save_state(state_name: str = Form(...)):
    try:
        # Get base directory (parent of customnerd-backend)
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        base_dir = os.path.dirname(backend_dir)
        
        # Use os.path.join for cross-platform path handling
        state_dir = _saved_state_dir(state_name)
        os.makedirs(state_dir, exist_ok=True)
        
        # List of files to copy
        files_to_copy = [
            "customnerd_logo.png",
            "openai_prompts.py",
            "user_env.js",
            "user_list_search.py",
            "user_search_apis.py",
            "clean_query.py",
            "variables.env"
        ]
        
        # Copy each file if it exists
        for file in files_to_copy:
            source_path = None
            if file == "customnerd_logo.png":
                # Check if customnerd_logo.png exists, otherwise use fallback
                logo_path1 = os.path.join(base_dir, "customnerd-website", "assets", "customnerd_logo.png")
                logo_path2 = os.path.join(base_dir, "customnerd-website", "assets", "custom_nerd_default_logo.png")
                if os.path.exists(logo_path1):
                    source_path = logo_path1
                elif os.path.exists(logo_path2):
                    source_path = logo_path2
                else:
                    continue  # Skip if neither logo exists
            elif file == "user_env.js":
                source_path = os.path.join(base_dir, "customnerd-website", "user_env.js")
            else:
                # Files in backend directory
                source_path = os.path.join(backend_dir, file)
            
            if source_path and os.path.exists(source_path):
                try:
                    dest_path = os.path.join(state_dir, file)
                    shutil.copy2(source_path, dest_path)
                except Exception as file_error:
                    # Log individual file errors but continue with other files
                    logging.warning(f"Failed to copy {file}: {str(file_error)}")
                    continue

        # Saved states intentionally exclude visitors' answer history.
        return {"status": "success", "message": f"State '{state_name}' saved successfully"}
    except Exception as e:
        # Log the full error for debugging
        logging.error(f"Error saving state '{state_name}': {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to save state: {str(e)}")

@app.get("/list_saved_states", dependencies=[Depends(require_admin)])
async def list_saved_states():
    try:
        state_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "saved_states")
        if not os.path.isdir(state_root):
            return {"states": []}
        states = [d for d in os.listdir(state_root)
                 if os.path.isdir(os.path.join(state_root, d))]
        return {"states": states}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/load_state", dependencies=[Depends(require_admin)])
async def load_state(state_name: str = Form(...)):
    try:
        # Get base directory (parent of customnerd-backend)
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        base_dir = os.path.dirname(backend_dir)
        
        # Use os.path.join for cross-platform path handling
        state_dir = _saved_state_dir(state_name)
        if not os.path.exists(state_dir):
            raise HTTPException(status_code=404, detail=f"State '{state_name}' not found")
        
        # List of files to copy
        files_to_copy = [
            "customnerd_logo.png",
            "openai_prompts.py",
            "user_env.js",
            "user_list_search.py",
            "user_search_apis.py",
            "clean_query.py",
            "variables.env"
        ]
        
        # Copy each file if it exists
        for file in files_to_copy:
            source_path = os.path.join(state_dir, file)
            if os.path.exists(source_path):
                try:
                    if file == "customnerd_logo.png":
                        # Ensure assets directory exists
                        website_assets_dir = os.path.join(base_dir, "customnerd-website", "assets")
                        os.makedirs(website_assets_dir, exist_ok=True)
                        # Copy the logo from saved state
                        dest_path = os.path.join(website_assets_dir, "customnerd_logo.png")
                        shutil.copy2(source_path, dest_path)
                    elif file == "user_env.js":
                        website_dir = os.path.join(base_dir, "customnerd-website")
                        dest_path = os.path.join(website_dir, "user_env.js")
                        shutil.copy2(source_path, dest_path)
                    else:
                        # Copy to backend directory
                        dest_path = os.path.join(backend_dir, file)
                        shutil.copy2(source_path, dest_path)
                except Exception as file_error:
                    # Log individual file errors but continue with other files
                    logging.warning(f"Failed to copy {file}: {str(file_error)}")
                    continue
            elif file == "customnerd_logo.png":
                # If customnerd_logo.png not found in saved state, use fallback
                try:
                    website_assets_dir = os.path.join(base_dir, "customnerd-website", "assets")
                    os.makedirs(website_assets_dir, exist_ok=True)
                    fallback_logo = os.path.join(website_assets_dir, "custom_nerd_default_logo.png")
                    if os.path.exists(fallback_logo):
                        dest_path = os.path.join(website_assets_dir, "customnerd_logo.png")
                        shutil.copy2(fallback_logo, dest_path)
                        logging.info("Using fallback logo: custom_nerd_default_logo.png")
                except Exception as fallback_error:
                    logging.warning(f"Failed to use fallback logo: {str(fallback_error)}")

        # Never restore a global answer history from a saved state.
        return {"status": "success", "message": f"State '{state_name}' loaded successfully"}
    except HTTPException:
        # Re-raise HTTP exceptions (like 404)
        raise
    except Exception as e:
        # Log the full error for debugging
        logging.error(f"Error loading state '{state_name}': {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to load state: {str(e)}")

@app.post("/delete_state", dependencies=[Depends(require_admin)])
async def delete_state(state_name: str = Form(...)):
    try:
        # Get backend directory for cross-platform path handling
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        state_dir = _saved_state_dir(state_name)
        
        if not os.path.exists(state_dir):
            raise HTTPException(status_code=404, detail=f"State '{state_name}' not found")
        
        # Remove the entire state directory and all its contents
        shutil.rmtree(state_dir)
        
        return {"status": "success", "message": f"State '{state_name}' deleted successfully"}
    except HTTPException:
        # Re-raise HTTP exceptions (like 404)
        raise
    except Exception as e:
        # Log the full error for debugging
        logging.error(f"Error deleting state '{state_name}': {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to delete state: {str(e)}")

# This unauthenticated temporary deployment must never expose a global
# collection of visitors' questions or generated answers. Browser-local saved
# answers are implemented in the frontend; these old global routes are retired.
@app.post("/clear_chat_history")
async def clear_chat_history():
    raise HTTPException(status_code=410, detail="Global answer history disabled")

@app.get("/history_recent")
async def history_recent(limit: int = 3, first: bool = False):
    raise HTTPException(status_code=410, detail="Saved answers stay in this browser only")

@app.get("/similar_questions")
async def similar_questions(query: str, threshold: float = 0.2, limit: int = 3):
    raise HTTPException(status_code=410, detail="Saved answers stay in this browser only")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
   
   

