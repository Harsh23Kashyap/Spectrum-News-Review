"""Deterministic answer checks plus the loop controller. No LLM needed for the checks; the LLM only does the repairs."""
import re

_REFERENCE_SECTION_RE = re.compile(
    r"(?im)^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:references|sources|(?:works )?cited)(?:\*\*)?\s*:?\s*$"
)


def _answer_body(answer):
    """Answer text without the trailing reference list.

    Reference sections enumerate every source as "[n] outlet"; counting those
    as citations hid bodies with no inline [n] markers from the no_citations
    check and made every listed outlet look cited.
    """
    text = str(answer or "")
    match = _REFERENCE_SECTION_RE.search(text)
    return text[: match.start()] if match else text


def _normalize_numeric_token(token):
    """Canonical numeric form for support checks: '1,000' -> '1000',
    '3.50' -> '3.5'. Returns None when the token is not a plain number."""
    cleaned = str(token or "").strip().strip(",.")
    if not cleaned or not re.fullmatch(r"\d[\d,.]*", cleaned):
        return None
    cleaned = cleaned.replace(",", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return ("%f" % value).rstrip("0").rstrip(".") if "." in cleaned else cleaned


def _corpus_numbers(corpus):
    return {
        normalized
        for raw in re.findall(r"\b\d[\d,.]*\b", corpus)
        for normalized in [_normalize_numeric_token(raw)]
        if normalized
    }


def check(answer, articles, profile, min_outlets=2):
    """Return a list of issue dicts {code, detail, action}. Empty list means pass."""
    issues = []
    body = _answer_body(answer)
    cites = set(int(x) for x in re.findall(r"\[(\d+)\]", body))
    if not cites: issues.append(dict(code="no_citations", detail="no [n] markers", action="rewrite_with_citations"))
    bad = [c for c in cites if c < 1 or c > len(articles)]
    if bad: issues.append(dict(code="dangling_citation", detail=str(sorted(bad)), action="drop_bad_citations"))
    outlets = {str(articles[c - 1].get("source") or "").strip().lower() for c in cites if 1 <= c <= len(articles)} - {""}
    if cites and len(outlets) < min_outlets:
        issues.append(dict(code="thin_outlets", detail="cites %d outlets" % len(outlets), action="broaden_sources"))
    for sec in profile.get("need", []):
        if sec.lower() not in answer.lower(): issues.append(dict(code="missing_section", detail=sec, action="rewrite_section"))
    cited_articles = [articles[c - 1] for c in cites if 1 <= c <= len(articles)]
    corpus = " ".join((a.get("title", "") + " " + a.get("summary", "") + " " + a.get("text", "")) for a in cited_articles).lower()
    if "quotes" in profile.get("verify", []):
        for q in re.findall(r'"([^"]{20,200})"', body):
            if q.lower() not in corpus: issues.append(dict(code="unverified_quote", detail=q[:60], action="remove_quote"))
    if "numbers" in profile.get("verify", []):
        supported = _corpus_numbers(corpus)
        for n in set(re.findall(r"\b\d[\d,.]*\b", re.sub(r"\[\d+\]", "", body))):
            normalized = _normalize_numeric_token(n)
            if normalized is None or len(normalized) <= 2 or re.fullmatch(r"(19|20)\d\d", normalized):
                continue
            if normalized not in supported:
                issues.append(dict(code="unsupported_number", detail=n, action="remove_number"))
    if "allegation_flag" in profile.get("verify", []) and re.search(r"\b(is guilty|committed|killed him|did it)\b", answer.lower()) and not re.search(r"\b(alleged|allegedly|suspected|accused|charged|police say)\b", answer.lower()):
        issues.append(dict(code="allegation_as_fact", detail="crime wording without attribution", action="soften_attribution"))
    if len(answer.split()) < 60: issues.append(dict(code="too_short", detail="%d words" % len(answer.split()), action="broaden_sources"))
    return issues

def run_loop(question, route, collect, synthesize, repair, max_rounds=2):
    """collect(question, route, extra) -> articles; synthesize(question, articles, route) -> text; repair(text, issues, articles) -> text.
    Light mode runs once. Heavy mode checks, then loops back: broaden collection if coverage is the problem, repair text otherwise."""
    trace, extra = [], {}
    arts = collect(question, route, extra); ans = synthesize(question, arts, route)
    if route["mode"] == "light":
        return ans, arts, [dict(round=0, issues=[], note="light: single pass")]
    for r in range(1, max_rounds + 1):
        issues = check(ans, arts, route["profile"])
        trace.append(dict(round=r, issues=[i["code"] + ":" + i["detail"] for i in issues]))
        if not issues: break
        acts = {i["action"] for i in issues}
        if "broaden_sources" in acts:
            extra = dict(extra, broaden=r, days=route["profile"]["days"] * (r + 1)); arts = collect(question, route, extra); ans = synthesize(question, arts, route)
        else:
            ans = repair(ans, issues, arts)
    else:
        issues = check(ans, arts, route["profile"]); trace.append(dict(round=max_rounds + 1, issues=[i["code"] + ":" + i["detail"] for i in issues], note="final check"))
    return ans, arts, trace
