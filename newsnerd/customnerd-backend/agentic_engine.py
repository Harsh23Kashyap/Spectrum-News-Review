"""Orchestrator for the agentic news engine. Off unless NEWSNERD_AGENTIC=1. Never raises: any failure returns the input unchanged.

Window 1 = current news (existing RSS/Google News articles + extra sources). Window 2 = reference documents (Wikipedia etc.), kept separate.
"""
import os
from collections import Counter

import news_intent, extra_sources, reference_sources


def enabled():
    return os.environ.get("NEWSNERD_AGENTIC", "").strip() == "1"


def outlet_cap(items, cap):
    """Keep at most `cap` items per outlet, preserving order."""
    seen, out = Counter(), []
    for a in items:
        k = str(a.get("source") or a.get("outlet") or a.get("domain") or "").lower()
        if seen[k] < cap:
            seen[k] += 1; out.append(a)
    return out


def augment(question, articles, llm=None, newsapi_key=None):
    """Return (articles, report). Adds on-topic extra-source articles (window 1) to the existing list, then caps per outlet."""
    report = dict(used=False)
    try:
        if not enabled():
            return articles, report
        r = news_intent.route(question, llm=llm)
        prof = r["profile"]
        extra, errs = extra_sources.fetch_all(question, prof["feeds"], days=prof["days"], newsapi_key=newsapi_key, heavy=(r["mode"] == "heavy"))
        extra = [x for x in extra if x.get("source") != "Wikipedia"]  # reference pages belong to window 2
        extra = extra_sources.focused_filter(extra, question, min_hits=2)
        import evidence_quality
        extra, rejected = evidence_quality.assess(extra, question, max_age_days=max(prof["days"] * 2, 14))
        base_rejected = []
        if prof.get("name_check", True):  # base articles must mention the named subject too, else irrelevant filler gets cited
            kept_base = [a for a in articles if not isinstance(a, dict) or evidence_quality.mentions_entity(a, question)]
            if kept_base:  # some base articles do cover the subject: leave the base set alone; only an all-miss set is dropped
                kept_base = list(articles)
            base_rejected = [dict(title=a.get("title", ""), url=a.get("url", ""), reason="does not mention the named subject") for a in articles if a not in kept_base and isinstance(a, dict)]
            articles = kept_base
        have = {str(a.get("url", "")).split("?")[0].lower() for a in articles if isinstance(a, dict)}
        new = [dict(a, agentic_source=True) for a in extra if a.get("url", "").split("?")[0].lower() not in have]
        if r["mode"] != "heavy":
            new = new[:3]  # light: a few extra articles, not a wide sweep
        # Live data legs: a weather or sports question gets current data (forecast, scoreboard).
        # Appended after the relevance gates and the light-mode cap - the live item IS the answer,
        # not filler to be filtered or cut.
        if r["category"] in ("weather", "sports", "f1"):
            try:
                import live_sources
                new += [dict(a, agentic_source=True) for a in live_sources.collect_live_items(question)
                        if a.get("url", "").split("?")[0].lower() not in have]
            except Exception:
                pass
        merged = outlet_cap(list(articles) + new, max(prof["diversity"] * 4, 6))
        report = dict(used=True, category=r["category"], mode=r["mode"], added=len(new), total=len(merged), errors=errs, rejected=(rejected + base_rejected)[:20], providers=errs)
        return merged, report
    except Exception as e:
        report["error"] = type(e).__name__
        return articles, report


_GENERIC = set("history latest recent news arrest arrested over about what happened why how who when after this that with from the and for".split())


def reference_query(question):
    """Short entity-style query for encyclopedias: capitalised words first, then other distinctive words."""
    import re
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*", question or "")
    caps = [w for w in words[1:] if w[0].isupper()] + ([words[0]] if words and words[0][0].isupper() and words[0].lower() not in _GENERIC and len(words) > 1 and words[0].lower() not in ("why", "what", "who", "how", "when") else [])
    rest = [w for w in words if w not in caps and w.lower() not in _GENERIC and len(w) > 3]
    q = " ".join(dict.fromkeys(caps + rest[:max(0, 3 - len(caps))]))
    return q or (question or "")


def reference_window(question):
    """Window 2: reference documents for historical context. Returns [] on any failure."""
    try:
        return reference_sources.fetch_reference(reference_query(question))[0] if enabled() else []
    except Exception:
        return []


def _drop_bad_citations(text, n):
    import re
    return re.sub(r"\s?\[(\d+)\]", lambda m: m.group(0) if 1 <= int(m.group(1)) <= n else "", text)


def _remove_quotes(text, quotes):
    for q in quotes:
        text = text.replace('"' + q + '"', q)
    return text


def finalize(answer, articles, question, max_rounds=2):
    """Critic loop on the finished answer. Only safe, deterministic repairs are applied (drop dangling [n], unquote
    unverified quotes). Other issues are reported, not rewritten (LLM repair is not built). Returns (answer, report). Never raises."""
    report = dict(used=False)
    try:
        if not enabled():
            return answer, report
        import answer_critic, re
        r = news_intent.route(question)
        r["profile"] = dict(r["profile"])
        trace = []
        for rd in range(1, max_rounds + 1):
            issues = answer_critic.check(answer, articles, r["profile"])
            trace.append(dict(round=rd, issues=[i["code"] + ":" + i["detail"][:40] for i in issues]))
            codes = {i["code"] for i in issues}
            if not (codes & {"dangling_citation", "unverified_quote"}):
                break
            if "dangling_citation" in codes:
                answer = _drop_bad_citations(answer, len(articles))
            if "unverified_quote" in codes:
                answer = _remove_quotes(answer, [i["detail"] for i in issues if i["code"] == "unverified_quote"])
        report = dict(used=True, category=r["category"], mode=r["mode"], trace=trace)
        return answer, report
    except Exception as e:
        report["error"] = type(e).__name__
        return answer, report


def reference_block(question, limit=4):
    """Window 2 as a short text block of reference documents for historical context. '' on any failure or when off."""
    try:
        items = [x for x in reference_window(question) if x.get("source") in ("Wikipedia", "Wikidata")][:limit]
        if not items:
            return ""
        lines = ["Background reading (reference documents, separate from the news sources above):"]
        for a in items:
            t = " ".join(str(a.get("text") or "").split())[:200]
            lines.append("- %s (%s)%s %s" % (a.get("title", "").strip(), a.get("source", ""), (": " + t) if t else "", a.get("url", "")))
        return "\n".join(lines)
    except Exception:
        return ""


REFERENCE_PROMPT = (
    "You give historical and background context for a current-events question, using ONLY the reference documents below "
    "(encyclopedia and archive entries). Cite them as [1], [2] by number. Do not report current news; say if the documents do "
    "not cover something. If the documents are thin or off-topic, say so plainly instead of guessing. Keep it under 180 words."
)


def reference_answer(question, llm, limit=5):
    """Window 2 as its own chat window: answer a question from reference documents only. Returns dict(answer, sources, used).
    llm is a callable (system, user) -> str. Never raises; on failure returns an honest note and the sources found."""
    out = dict(answer="", sources=[], used=False)
    try:
        if not enabled():
            out["answer"] = "Reference window is off."
            return out
        docs = [x for x in reference_window(question) if x.get("text")][:limit]
        out["sources"] = [dict(n=i + 1, title=d.get("title", ""), source=d.get("source", ""), url=d.get("url", "")) for i, d in enumerate(docs)]
        if not docs:
            out["answer"] = "No reference documents were found for this question."
            return out
        body = "\n\n".join("[%d] %s (%s)\n%s" % (i + 1, d.get("title", ""), d.get("source", ""), str(d.get("text"))[:900]) for i, d in enumerate(docs))
        try:
            ans = llm(REFERENCE_PROMPT, "Question: %s\n\nReference documents:\n%s" % (question, body))
            out["answer"] = _drop_bad_citations((ans or "").strip(), len(docs)) or "The reference documents could not be summarised."
        except Exception:
            out["answer"] = "Could not summarise; the reference documents are listed below."
        out["used"] = True
        return out
    except Exception as e:
        out["answer"] = "Reference window failed (%s)." % type(e).__name__
        return out


def trace_line(question, aug=None, crit=None):
    """One JSON line per answer: question -> sources added -> rejected docs and reasons -> critic findings. For logs and debugging."""
    import json
    aug, crit = aug or {}, crit or {}
    return "NNTRACE " + json.dumps(dict(
        q=(question or "")[:200], mode=aug.get("mode") or crit.get("mode"), category=aug.get("category"),
        providers=aug.get("providers"), added=aug.get("added"), rejected=aug.get("rejected"),
        critic=crit.get("trace"), error=aug.get("error") or crit.get("error")), default=str)
