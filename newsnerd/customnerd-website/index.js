const resolveApiBaseUrl = () => {
    const isLocalHost = ["localhost", "127.0.0.1"].includes(window.location.hostname);
    const localDefaultApi = "http://127.0.0.1:8000";
    const storedOverride = window.localStorage.getItem("NEWSNERD_API_URL");
    const localStoredOverride = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(
        String(storedOverride || "").trim()
    )
        ? storedOverride
        : "";
    const candidates = [
        window.NEWSNERD_API_URL,
        isLocalHost ? localStoredOverride : "",
        window.env?.RUNTIME?.API_URL,
        window.env?.FRONTEND_FLOW?.API_URL,
        window.env?.API_URL,
    ];

    for (const candidate of candidates) {
        const value = String(candidate || "").trim();
        if (value) {
            return value.replace(/\/+$/, "");
        }
    }

    return isLocalHost ? localDefaultApi : "http://44.200.140.10:8000";
};

const baseURL = resolveApiBaseUrl();
window.NEWSNERD_RESOLVED_API_URL = baseURL;
const disclaimer = `
NewsNerd is an exploratory news-research tool. Verify important claims against the linked sources and other reliable reporting before relying on an answer.
`

const ANSWER_STORAGE_KEYS = [
    'referenceResultId',
    'generatedAnswer',
    'rawOutput',
    'referencesContent',
    'referenceObject',
    'citations',
    'allArticles',
    'headlineTopWords',
    'answerQuestion',
    'googleNewsOutput',
    'googleNewsReferencesContent',
    'googleReferenceObject',
    'googleNewsCitations',
    'timingMetrics'
];

// Capture identity once per page; another tab must not change this answer's links.
let referenceResultId = localStorage.getItem('referenceResultId');
let activeGenerationToken = 0;
let activeSearchCancel = null;
function ensureSearchCancelButton() {
    const head = document.querySelector('#nn-pipeline-live-sources .nn-pipeline-live-sources-head');
    if (!head) return null;
    let button = head.querySelector('.nn-search-cancel');
    if (!button) {
        button = document.createElement('button');
        button.type = 'button'; button.className = 'nn-search-cancel';
        button.textContent = 'Stop and go home';
        button.addEventListener('click', () => {
            if (typeof activeSearchCancel === 'function') activeSearchCancel();
            resetToHomeState({focusInput:true});
        });
        head.appendChild(button);
    }
    button.textContent = 'Stop and go home';
    button.hidden = false;
    return button;
}
function hideSearchCancelButton() {
    const button = document.querySelector('.nn-search-cancel');
    if (button) button.hidden = true;
}

let isProcessingQuery = false;

function clearAnswerStorage() {
    referenceResultId = null;
    ANSWER_STORAGE_KEYS.forEach((key) => localStorage.removeItem(key));
}

function setAnswerQuestionContext(question) {
    localStorage.setItem('answerQuestion', String(question || '').trim());
}

// Reset the page back to the home state without a full reload.
// Used by the brand logo and "Home" nav link.
function enterSearchMode() {
    document.body.classList.add('is-search-mode');
    const main = document.getElementById('question');
    const compact = document.getElementById('compact-question');
    if (main && compact) compact.value = main.value;
    const brand = document.getElementById('nn-compact-brand');
    if (brand) brand.classList.add('is-live');
    try {
        if (typeof primeLiveSourcesWithEligiblePublishers === 'function') {
            primeLiveSourcesWithEligiblePublishers();
        }
    } catch (_) { /* non-fatal */ }
}

function exitSearchMode() {
    document.body.classList.remove('is-search-mode');
    document.body.classList.remove('is-search-mode-pipeline');
    const brand = document.getElementById('nn-compact-brand');
    if (brand) brand.classList.remove('is-live');
    const compact = document.getElementById('compact-question');
    if (compact) {
        compact.value = '';
        compact.dispatchEvent(new Event('input', { bubbles: true }));
    }
}

function resetToHomeState(options) {
    const opts = options || {};
    const focusInput = opts.focusInput !== false;

    if (typeof activeSearchCancel === 'function') activeSearchCancel();
    hideSearchCancelButton();
    exitSearchMode();

    const results = document.getElementById('results');
    if (results) {
        results.classList.add('hidden');
        results.classList.remove('is-visible');
        results.style.display = 'none';
    }
    ['output', 'references', 'google-output', 'google-references', 'google-news-results',
     'similar-questions', 'similarQuestions', 'timing-metrics', 'generate-pdf-button']
        .forEach((id) => {
            const el = document.getElementById(id);
            if (!el) return;
            el.classList.add('hidden');
            el.style.display = 'none';
        });

    const summary = document.getElementById('nn-doc-summary-body');
    if (summary) { summary.innerHTML = ''; summary.hidden = true; }
    const findings = document.getElementById('nn-doc-findings-body');
    if (findings) { findings.innerHTML = ''; }
    const timeline = document.getElementById('nn-doc-timeline-body');
    if (timeline) { timeline.innerHTML = ''; }
    const evidence = document.getElementById('nn-doc-evidence-body');
    if (evidence) { evidence.innerHTML = ''; }
    const googleBody = document.getElementById('nn-doc-google-body');
    if (googleBody) { googleBody.innerHTML = ''; }
    const sourcesList = document.getElementById('nn-doc-sources-list');
    if (sourcesList) { sourcesList.innerHTML = ''; sourcesList.hidden = true; }
    const sourcesCount = document.getElementById('nn-doc-sources-count');
    if (sourcesCount) { sourcesCount.textContent = ''; }
    const stats = document.getElementById('nn-doc-stats');
    if (stats) { stats.innerHTML = ''; }
    const questionH1 = document.getElementById('nn-doc-question');
    if (questionH1) { questionH1.textContent = ''; }

    try {
        if (typeof window.nnPipeline === 'object' && typeof window.nnPipeline.reset === 'function') {
            // Use `reset` (not `start`) so we don't re-engage the live
            // pipeline treatment — `start()` adds `is-search-mode-pipeline`
            // back to body after `exitSearchMode()` has removed it, which
            // keeps the live panel visible on the home page. `reset()`
            // clears the pipeline state without re-adding the body class.
            window.nnPipeline.reset();
        }
    } catch (_) { /* non-fatal */ }

    const questionInput = document.getElementById('question');
    if (questionInput) {
        questionInput.value = '';
        questionInput.dispatchEvent(new Event('input', { bubbles: true }));
    }

    if (typeof activeGenerationToken === 'number') activeGenerationToken += 1;
    isProcessingQuery = false;
    clearAnswerStorage();

    const exportMenu = document.getElementById('nn-doc-export-menu');
    if (exportMenu) { exportMenu.classList.add('hidden'); }

    try {
        window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (_) {
        window.scrollTo(0, 0);
    }
    if (focusInput) {
        setTimeout(() => {
            const input = document.getElementById('question');
            if (input) input.focus({ preventScroll: true });
        }, 320);
    }
}

async function check_valid(userQuery) {
    try {
        // Encode so punctuation (/ ? # % & + etc.) stays part of the question.
        // Line breaks/tabs become spaces: the backend path route can't match them.
        const validationQuery = String(userQuery ?? '').replace(/\s+/g, ' ').trim();
        const response = await fetch(`${baseURL}/check_valid/${encodeURIComponent(validationQuery)}`, {
            method: 'GET',
            headers: {
                'Accept': 'application/json',
            },
            mode: 'cors'
        });
        if (!response.ok) {
            throw new Error('Network response was not ok');
        }
        const result = await response.json();
        return result;
    } catch (error) {
        console.error('Error in query_generation:', error);
    }
}


const generate = async (question) => {
    try {
        const queryUrl = `${baseURL}/generate/${encodeURIComponent(question)}`;
        const response = await fetch(queryUrl, {
            method: 'GET',
            headers: {
                'Accept': 'application/json',
            },
            mode: 'cors'
        });
        
        if (!response.ok) {
            throw new Error('Network response was not ok');
        }

        const result = await response.json();
        return result;
    } catch (err) {
        console.error('Fetch error:', err);
        throw err;
    }
};

const get_sim = async (question) => {
    try {
        const queryUrl = `${baseURL}/db_sim_search/${encodeURIComponent(question)}`;
        const response = await fetch(queryUrl, {
            method: 'GET',
            headers: {
                'Accept': 'application/json',
            },
            mode: 'cors'
        });
        
        if (!response.ok) {
            throw new Error('Network response was not ok');
        }

        const result = await response.json();
        return result;
    } catch (err) {
        console.error('Fetch error:', err);
        throw err;
    }
};

function parseCitation(citation) {
    citation = citation.slice(1);
    const firstDotIndex = citation.indexOf('.');
    const secondDotIndex = citation.indexOf('.', firstDotIndex + 1);
    const authors = citation.substring(3, firstDotIndex).trim();
    const title = citation.substring(firstDotIndex + 1, secondDotIndex).trim();
    const journal = citation.substring(secondDotIndex + 1).trim();
    return [authors, title, journal];
}

function getCitationScopeNote(citation) {
    if (!citation || typeof citation !== 'object') return '';
    const note = String(citation.citation_scope_note || '').trim();
    return note;
}

function withCitationScopeNote(title, citation) {
    return String(title || '').trim();
}

const formatRawReferences = (rawText) => {
    if (!rawText || !rawText.trim()) {
        return '';
    }

    let formattedText = escapeHtml(rawText.trim());

    // Italicise quoted titles on the escaped text, before links add attribute quotes.
    formattedText = formattedText.replace(
        /&quot;(.+?)&quot;/g,
        '<em>&quot;$1&quot;</em>'
    );

    formattedText = formattedText.replace(
        /(https?:\/\/[^\s<>"]+?)(?=&quot;|&#39;|&lt;|&gt;|[\s<>"]|$)/gi,
        '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>'
    );

    formattedText = formattedText.replace(
        /(\[\d+\])/g,
        '<strong>$1</strong>'
    );

    formattedText = formattedText.replace(
        /^(\d+\.)\s/gm,
        '<strong>$1</strong> '
    );

    const lines = formattedText.split(/\r?\n/);
    const processedLines = lines.map(line => {
        line = line.trim();
        if (!line) return '';
        return line;
    }).filter(line => line !== '');

    formattedText = processedLines.join('<br><br>');

    formattedText = formattedText.replace(/\s+/g, ' ');

    return formattedText;
};

function safeParseStoredArray(value, fallbackLabel = 'reference data') {
    try {
        const parsed = value ? JSON.parse(value) : [];
        return Array.isArray(parsed) ? parsed : [];
    } catch (error) {
        console.error(`Error parsing ${fallbackLabel}:`, error);
        return [];
    }
}

function formatReferencesFromData(citationObj, referencesContent, sectionTitle, referenceGroup = 'main') {
    // A second tab may overwrite the latest arrays, but not this answer's sources.
    if (referenceResultId) {
        const snapshot = NewsReferenceSnapshots.load(localStorage, referenceResultId, referenceGroup);
        if (!snapshot) return 'This reference snapshot is unavailable or expired.';
        citationObj = snapshot;
    }
    if (Array.isArray(citationObj) && citationObj.length > 0) {
        const referenceOrder = Array.from({ length: citationObj.length }, (_, i) => i + 1);
        const referenceList = referenceOrder.map((refNum) => {
            const refIndex = refNum - 1;
            const citation = citationObj[refIndex];
            if (!citation) return null;

            if (typeof citation === 'string') {
                return `<strong>[${refNum}] ${escapeHtml(citation)}</strong>`;
            }

            const title = citation.title_original || citation.title || citation.url || `Reference ${refNum}`;
            const titleWithScope = escapeHtml(withCitationScopeNote(title, citation));
            const authorOrSource = escapeHtml(citation.author_name || citation.source || '');
            const journalOrSource = escapeHtml(citation.journal || citation.source || '');
            const citationToDisplay = `<strong>[${refNum}] ${titleWithScope}</br>${authorOrSource}<br>${journalOrSource}</strong>`;
            if (!referenceResultId) return `${citationToDisplay}<br><small>Reference snapshot unavailable.</small>`;
            return `<a href="reference.html?ref=${refIndex}&group=${encodeURIComponent(referenceGroup)}&result=${encodeURIComponent(referenceResultId)}" target="_blank">${citationToDisplay}</a>`;
        }).filter(Boolean).join('<br><br>');

        if (referenceList && referenceList.trim()) {
            return `<b>${sectionTitle}</b><br><br>${referenceList}`;
        }
    }

    if (referencesContent && referencesContent !== 'No references to be shown.') {
        const contentWithoutHeaders = referencesContent
            .replace(/^(References?:?|### References?:?|#### References?:?|\*\*References?\*\*:?)\s*/i, '')
            .trim();
        if (contentWithoutHeaders) {
            return `<b>${sectionTitle}</b><br><br>${formatRawReferences(contentWithoutHeaders)}`;
        }
    }

    return 'No references available.';
}

const formatReferences = () => {
    const referencesContent = localStorage.getItem('referencesContent') || '';
    const referenceData = localStorage.getItem('referenceObject') || localStorage.getItem('citations') || localStorage.getItem('allArticles');
    const citationObj = safeParseStoredArray(referenceData, 'reference data');
    return formatReferencesFromData(citationObj, referencesContent, 'References:', 'main');
};

const HEADLINE_STOPWORDS = new Set([
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'into', 'about', 'after', 'before',
    'between', 'against', 'under', 'over', 'through', 'while', 'where', 'when', 'what', 'which',
    'your', 'their', 'they', 'them', 'his', 'her', 'its', 'our', 'you', 'are', 'was', 'were',
    'been', 'have', 'has', 'had', 'will', 'would', 'could', 'should', 'can', 'may', 'might',
    'than', 'then', 'there', 'here', 'also', 'just', 'more', 'most', 'much', 'many', 'some',
    'news', 'latest', 'update', 'updates', 'says', 'said',
    'http', 'https', 'www', 'com', 'elpais', 'elmundo', 'vanguardia', 'clarin', 'infobae', 'nacion',
    'espanol', 'eldiario', 'reforma', 'sdpnoticias', 'universal', 'latercera', 'biobiochile', 'cnnchile',
    'diariomx', 'libertad', 'digital', 'figaro', 'parisien', 'lemonde', 'liberation', 'france24',
    'franceinfo', 'lalibre', 'radiocanada', 'lequipe',
    'abcnews', 'apnews', 'reuters', 'rutlandherald', 'ctvnews', 'washingtonpost', 'thespec',
    'independent', 'wbal', 'straitstimes', 'thestar', 'express', 'mirror', 'indiatoday',
    'timesofindia', 'sportsnet', 'kulr', 'economictimes', 'brisbanetimes', 'enca',
    'globo', 'folha', 'cnnbrasil', 'kyivpost', 'babel', 'liga', 'rbc', 'tsn', 'meduza', 'mediazona',
    'новини', 'новости', 'сегодня', 'украина', 'україна', 'сьогодні', 'россия',
    'tagesschau', 'zeit', 'spiegel', 'welt', 'handelsblatt', 'focus', 'bild', 'sport', 'nos', 'nrc', 'telegraaf',
    'infowars', 'zerohedge', 'compact',
    'los', 'las', 'del', 'por', 'para', 'con', 'sin', 'sobre', 'como', 'cuando', 'donde',
    'que', 'una', 'uno', 'unos', 'unas', 'ese', 'esa', 'estos', 'estas', 'esta', 'este',
    'hay', 'fue', 'son', 'sus', 'mas', 'muy', 'pero', 'tras', 'ante',
    'les', 'des', 'une', 'dans', 'avec', 'sans', 'pour', 'sur', 'par', 'mais', 'plus',
    'sont', 'etre', 'cette', 'cet', 'ces', 'ainsi', 'apres', 'avant', 'entre', 'leurs', 'leur',
    'der', 'die', 'das', 'und', 'mit', 'von', 'den', 'dem', 'des', 'ein', 'eine', 'einer', 'eines', 'einem',
    'im', 'in', 'am', 'auf', 'zu', 'zur', 'zum', 'nach', 'uber', 'durch', 'fur', 'ist', 'sind', 'war', 'waren',
    'auch', 'mehr', 'heute',
    'het', 'een', 'van', 'voor', 'met', 'dat', 'deze', 'dit', 'zijn', 'was', 'ook', 'maar', 'naar', 'bij', 'uit', 'nog'
]);

function normalizeWord(rawWord) {
    return String(rawWord || '')
        .toLocaleLowerCase()
        .normalize('NFD')
        .replace(/\p{M}/gu, '')
        .replace(/[^\p{L}]/gu, '');
}

// Trigram-based near-duplicate sentence removal. Two sentences with
// Jaccard similarity >= threshold (over their character trigrams) are
// considered duplicates; the LATER one is dropped. We keep the earlier
// because it usually sets up context for what follows. Used on the
// SUMMARY prose to remove the LLM's tendency to restate the same fact
// in slightly different words. Runs in <1ms on typical answer text.
function dedupSummarySentences(text, threshold) {
    if (typeof text !== 'string' || !text) return text || '';
    const t = Number.isFinite(threshold) ? threshold : 0.55;
    // Split on paragraph / sentence boundaries; keep the delimiters so
    // we can re-join cleanly. We treat double newlines as hard
    // boundaries (different paragraphs) and only dedup WITHIN a paragraph.
    const paragraphs = text.split(/\n{2,}/);
    function trigrams(s) {
        const padded = '  ' + s.toLowerCase().replace(/\s+/g, ' ').trim() + '  ';
        const out = new Set();
        for (let i = 0; i < padded.length - 2; i++) {
            out.add(padded.slice(i, i + 3));
        }
        return out;
    }
    function jaccard(a, b) {
        if (!a.size || !b.size) return 0;
        let inter = 0;
        const smaller = a.size < b.size ? a : b;
        const larger = a.size < b.size ? b : a;
        smaller.forEach((g) => { if (larger.has(g)) inter++; });
        const union = a.size + b.size - inter;
        return union ? inter / union : 0;
    }
    const seen = [];
    const out = [];
    paragraphs.forEach((para) => {
        // Dedup line by line so single line breaks survive: bullet lists
        // ("- a\n- b") must not be flattened into one line.
        const keptLines = [];
        para.split('\n').forEach((line) => {
            // Split the line into sentence-like chunks. We keep very short
            // sentences (1-3 words) verbatim — they're typically labels,
            // headers, or citation tokens that aren't really "prose".
            const sentences = line.split(/(?<=[.!?])[ \t]+/);
            const kept = [];
            sentences.forEach((s) => {
                const trimmed = s.trim();
                if (!trimmed) return;
                // Keep bullet labels, short headers, citation lines verbatim
                const wordCount = (trimmed.match(/\S+/g) || []).length;
                if (wordCount <= 4) { kept.push(trimmed); return; }
                const grams = trigrams(trimmed);
                let isDup = false;
                for (const prev of seen) {
                    if (jaccard(grams, prev.grams) >= t) { isDup = true; break; }
                }
                if (!isDup) {
                    kept.push(trimmed);
                    seen.push({ text: trimmed, grams });
                }
            });
            // A bullet whose only sentence was a duplicate is dropped whole.
            const joined = kept.join(' ');
            if (joined && !/^[-*]$/.test(joined)) keptLines.push(joined);
        });
        out.push(keptLines.join('\n'));
    });
    return out.join('\n\n');
}

function computeTopWordsFromTitles(titles, maxWords = 5) {
    const counts = new Map();
    (titles || []).forEach((title) => {
        const text = String(title || '');
        if (!text) return;
        const words = text.match(/\p{L}+/gu) || [];
        words.forEach((word) => {
            const normalized = normalizeWord(word);
            if (!normalized || normalized.length < 3) return;
            if (HEADLINE_STOPWORDS.has(normalized)) return;
            counts.set(normalized, (counts.get(normalized) || 0) + 1);
        });
    });

    return Array.from(counts.entries())
        .sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0]))
        .slice(0, maxWords)
        .map(([word]) => word);
}

function getTopHeadlineWords(maxWords = 5) {
    const referenceData = localStorage.getItem('referenceObject') || localStorage.getItem('citations') || localStorage.getItem('allArticles');
    const referencesContent = localStorage.getItem('referencesContent') || '';

    let citationObj;
    try {
        citationObj = referenceData ? JSON.parse(referenceData) : [];
    } catch (e) {
        console.error('Error parsing referenceObject for word cloud:', e);
        citationObj = [];
    }

    const headlineCandidates = [];
    if (Array.isArray(citationObj)) {
        citationObj.forEach((citation) => {
            if (!citation) return;
            if (typeof citation === 'string') {
                headlineCandidates.push(citation);
                return;
            }
            const sourceTitle = citation.title_original || citation.title || '';
            if (sourceTitle) headlineCandidates.push(String(sourceTitle));
        });
    }

    if (referencesContent) {
        const lines = referencesContent.split(/\r?\n/);
        lines.forEach((line) => {
            const cleanedLine = String(line || '').trim();
            if (!cleanedLine) return;
            if (!/^\[\d+\]/.test(cleanedLine)) return;

            const quoted = cleanedLine.match(/"([^"]+)"/);
            if (quoted && quoted[1]) {
                headlineCandidates.push(quoted[1]);
                return;
            }

            const compact = cleanedLine.replace(/^\[\d+\]\s*/, '');
            if (compact) headlineCandidates.push(compact);
        });
    }

    if (!headlineCandidates.length) {
        const topWordsData = localStorage.getItem('headlineTopWords');
        if (topWordsData) {
            try {
                const directWords = JSON.parse(topWordsData);
                if (Array.isArray(directWords) && directWords.length) {
                    return directWords.slice(0, maxWords).map((word, idx) => ({
                        word: normalizeWord(word),
                        count: maxWords - idx
                    })).filter((item) => item.word);
                }
            } catch (e) {
                console.error('Error parsing headlineTopWords:', e);
            }
        }
        return [];
    }

    const counts = new Map();
    headlineCandidates.forEach((title) => {
        if (!title) return;
        const words = title.match(/[A-Za-zÀ-ÖØ-öø-ÿ]+/g) || [];
        words.forEach((word) => {
            const normalized = normalizeWord(word);
            if (!normalized || normalized.length < 3) return;
            if (HEADLINE_STOPWORDS.has(normalized)) return;
            counts.set(normalized, (counts.get(normalized) || 0) + 1);
        });
    });

    return Array.from(counts.entries())
        .sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0]))
        .slice(0, maxWords)
        .map(([word, count]) => ({ word, count }));
}

function renderHeadlineWordCloud(referencesElement) {
    if (!referencesElement) return;

    const existingCloud = document.getElementById('headline-wordcloud-container');
    if (existingCloud) {
        existingCloud.remove();
    }

    const words = getTopHeadlineWords(5);
    if (!words.length) {
        return;
    }

    const container = document.createElement('div');
    container.id = 'headline-wordcloud-container';
    container.className = 'headline-wordcloud-container';

    const title = document.createElement('div');
    title.className = 'headline-wordcloud-title';
    title.textContent = 'Most common headline words';
    container.appendChild(title);

    const line = document.createElement('div');
    line.className = 'headline-wordcloud-line';
    line.textContent = words.map(({ word }) => word).join(', ');
    container.appendChild(line);
    referencesElement.appendChild(container);
}
  
  // Function to normalize reference numbers
  const normalizeReference = (ref) => {
    return parseInt(ref.replace(/\D/g, ''), 10);
  };

/**
 * Extracts references from the given output.
 *
 * @param {string} output - The output containing references.
 * @return {Array} An array of references.
 */
const extractReferences = (output) => {
    const referenceMarkers = [
        "References:", 
        "References", 
        "Reference:", 
        "### References", 
        "### References:", 
        "#### References", 
        "#### References:", 
        "**References:**", 
        "**References**:", 
        "**References**", 
        "Reference"
      ];
      
      let referencePart = undefined;

      for (const marker of referenceMarkers) {
        if (output.includes(marker)) {
          referencePart = output.split(marker)[1];
          break;
        }
      }
    
    if (!referencePart) return [];

    const referenceRegex = /(\[\d+\]|\d+\.)/g;
    const matches = referencePart.match(referenceRegex) || [];
    const uniqueReferences = [...new Set(matches.map(normalizeReference))];

    // Prefer [n] over n. when both forms appear.
    return uniqueReferences.map(num => matches.find(ref => normalizeReference(ref) === num) || `[${num}]`);
  };

/**
 * Finds the citation corresponding to the given reference.
 *
 * @param {string} ref - The reference.
 * @param {Array} citations - The array of citations.
 * @return {string|undefined} The citation corresponding to the reference, or undefined if not found.
 */
const findCitation = (ref, citations) => {
  const refNumber = ref.match(/\d+/)[0];
  return citations.find((citation) => citation.startsWith(`[${refNumber}]`) || citation.startsWith(`${refNumber}.`));
};


/**
 * Returns the analysis text based on whether the citation has full text or not.
 *
 * @param {boolean} fullText - Indicates whether the citation has full text.
 * @return {string} The analysis text.
 */
const getAnalysisText = (fullText) => {
  const iconStyle = 'width: 16px; height: 16px; vertical-align: middle; margin-right: 4px;';
  const analysisText = fullText ? 'Full Text Analysis' : 'Abstract Only Analysis';
  const imageUrl = fullText ? 'assets/full_text.png' : 'assets/abstract.png';
  return `<span style="color: black; font-weight: bold; border: 1px solid ${fullText ? 'green' : 'yellow'}; padding: 2px 4px; background-color: rgba(${fullText ? '0, 128, 0' : '255, 255, 0'}, 0.1); display: inline-flex; align-items: center;"><img src="${imageUrl}" alt="${analysisText}" style="${iconStyle}"><img src="${imageUrl}" alt="${analysisText}" style="${iconStyle}">${analysisText}</span>`;
};


/**
 * Formats the input text by replacing newline characters with `<br>`,
 * double asterisks with `<strong>`, triple hashes with `<strong>`,
 * and hyphens or asterisks with `<li>`.
 *
 * @param {string} input - The input text to be formatted.
 * @param {string} disclaimer - The disclaimer to be appended to the formatted text.
 * @return {string} The formatted text.
 */
const formatText = (input, disclaimer) => {
    // Escape untrusted model/provider text first; only the markdown below becomes HTML.
    let formattedText = escapeHtml(String(input || ''));
    // Heading: `### text` → <h3 class="nn-doc-h3">text</h3>
    formattedText = formattedText.replace(/^###\s+(.+)$/gm, '<h3 class="nn-doc-h3">$1</h3>');
    // Heading: `## text` → <h2 class="nn-doc-h2">text</h2>
    formattedText = formattedText.replace(/^##\s+(.+)$/gm, '<h2 class="nn-doc-h2">$1</h2>');
    // Bold: **text** → <strong>text</strong>
    formattedText = formattedText.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    // Italic: *text* → <em>text</em>
    formattedText = formattedText.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    // Newlines → <br> (paragraph splits are handled by the doc extractor)
    formattedText = formattedText.replace(/\n/g, '<br>');
    return formattedText;
}

function addInlineCitationHyperlinks(text, citationsObj, refGroup = 'main') {
    const content = String(text || '');
    if (!content) return content;

    const citations = Array.isArray(citationsObj) ? citationsObj : [];
    if (!citations.length) return content;

    const groupPrefix = refGroup === 'google' ? 'g' : 'n';

    return content.replace(/\[(\d+)\]/g, (fullMatch, refNumberRaw) => {
        const refNumber = Number.parseInt(String(refNumberRaw || ''), 10);
        if (!Number.isInteger(refNumber) || refNumber < 1) {
            return fullMatch;
        }

        const citation = citations[refNumber - 1];
        if (!citation || typeof citation !== 'object') {
            return fullMatch;
        }

        const source = String(citation.source || citation.journal || '').trim();
        const title = String(citation.title_original || citation.title || '').trim();
        const date = citation.date ? formatRelativeDate(citation.date) : '';
        const tooltipParts = [`[${refNumber}]`];
        if (source) tooltipParts.push(source);
        if (title) tooltipParts.push(title);
        if (date) tooltipParts.push(date);
        const tooltip = escapeHtml(tooltipParts.join(' · '));
        const refId = `${groupPrefix}${refNumber}`;
        return `<a class="nn-doc-cite" href="#nn-doc-sources" aria-label="Find reference ${refNumber} in Sources" data-ref="${refNumber}" data-ref-id="${refId}" data-tooltip="${tooltip}">${fullMatch}</a>`;
    });
}

function buildPdfReferencesText(referenceGroup = 'main') {
    const normalizedGroup = String(referenceGroup || 'main').trim().toLowerCase();
    const isGoogleGroup = normalizedGroup === 'google';
    const referenceData = isGoogleGroup
        ? (localStorage.getItem('googleReferenceObject') || localStorage.getItem('googleNewsCitations'))
        : (localStorage.getItem('referenceObject') || localStorage.getItem('citations') || localStorage.getItem('allArticles'));
    const referencesContent = String(
        isGoogleGroup
            ? (localStorage.getItem('googleNewsReferencesContent') || '')
            : (localStorage.getItem('referencesContent') || '')
    ).trim();

    let citationObj = [];
    try {
        citationObj = referenceData ? JSON.parse(referenceData) : [];
    } catch (e) {
        console.error('Error parsing reference data for PDF:', e);
        citationObj = [];
    }

    if (Array.isArray(citationObj) && citationObj.length) {
        const lines = [];
        citationObj.forEach((citation, idx) => {
            const refNum = idx + 1;
            if (!citation) return;

            if (typeof citation === 'string') {
                lines.push(`[${refNum}] ${citation}`);
                return;
            }

            const title = citation.title_original || citation.title || `Reference ${refNum}`;
            const titleWithScope = withCitationScopeNote(title, citation);
            const authorSource = citation.author_name || citation.source || '';
            const journalDate = [citation.journal, citation.date].filter(Boolean).join(' | ');
            const url = citation.url || '';

            lines.push(`[${refNum}] ${titleWithScope}`);
            if (authorSource) lines.push(`    ${authorSource}`);
            if (journalDate) lines.push(`    ${journalDate}`);
            if (url) lines.push(`    ${url}`);
            lines.push('');
        });

        const joined = lines.join('\n').trim();
        if (joined) return joined;
    }

    if (referencesContent && referencesContent !== "No references to be shown.") {
        return referencesContent
            .replace(/^(References?:?|### References?:?|#### References?:?|\*\*References?\*\*:?)\s*/i, '')
            .trim();
    }

    return '';
}

function normalizePdfSectionText(value) {
    return String(value || '')
        .replace(/<br\s*\/?>/gi, '\n')
        .replace(/<\/p>/gi, '\n\n')
        .replace(/<[^>]+>/g, '')
        .replace(/&nbsp;/gi, ' ')
        .replace(/&amp;/gi, '&')
        .replace(/&lt;/gi, '<')
        .replace(/&gt;/gi, '>')
        .replace(/&#39;/gi, "'")
        .replace(/&quot;/gi, '"')
        // jsPDF's built-in Helvetica cannot measure curly punctuation well
        // (odd gaps around "Trump’s"); use the plain equivalents.
        .replace(/[\u2018\u2019\u201A\u2032]/g, "'")
        .replace(/[\u201C\u201D\u201E\u2033]/g, '"')
        .replace(/[\u2013\u2014]/g, '-')
        .replace(/\u2026/g, '...')
        // The PDF has its own section titles: drop "### Synthesis in English"
        // and keep other markdown headings as plain text.
        .replace(/^#{1,6}\s*Synthesis in [^\n]*\n?/im, '')
        .replace(/^#{1,6}\s+/gm, '')
        .trim();
}

const generatePDF = () => {
    try {
        if (typeof window.jspdf === 'undefined') {
            console.error('jsPDF library not loaded');
            alert('PDF generation library not loaded. Please refresh the page and try again.');
            return false;
        }

        const { jsPDF } = window.jspdf;
        const doc = new jsPDF({ unit: 'pt', format: 'a4' });

        // ---------- Page metrics (A4) ----------
        const PAGE_W = doc.internal.pageSize.getWidth();   // 595.28
        const PAGE_H = doc.internal.pageSize.getHeight();  // 841.89
        const M = 48;                  // outer margin
        const CONTENT_W = PAGE_W - M * 2; // ~499
        const TOP = M;                 // top margin
        const BOTTOM = PAGE_H - M;     // bottom margin
        const HEADER_Y = 28;           // header baseline
        const FOOTER_Y = PAGE_H - 24;  // footer baseline

        // Brand colors (RGB tuples)
        const C_INK      = [15, 23, 42];     // #0F172A — body text
        const C_INK_2    = [71, 85, 105];    // #475569 — secondary
        const C_MUTED    = [148, 163, 184];  // #94A3B8 — meta / lines
        const C_ACCENT   = [37, 99, 235];    // #2563EB — brand
        const C_ACCENT_S = [219, 234, 254];  // #DBEAFE — accent tint
        const C_GREEN    = [22, 163, 74];    // #16A34A
        const C_GREEN_S  = [220, 252, 231];  // #DCFCE7
        const C_AMBER    = [217, 119, 6];    // #D97706
        const C_AMBER_S  = [254, 243, 199];  // #FEF3C7
        const C_RED      = [185, 28, 28];    // #B91C1C
        const C_RED_S    = [254, 226, 226];  // #FEE2E2
        const C_GRAY     = [100, 116, 139];  // #64748B
        const C_GRAY_S   = [241, 245, 249];  // #F1F5F9
        const C_BAND_BG  = [248, 250, 252];  // #F8FAFC

        // ---------- Data ----------
        const currentInputQuestion = document.getElementById('question').value.trim();
        const question = (localStorage.getItem('answerQuestion') || currentInputQuestion || 'Untitled question').trim();
        const mainOutput = normalizePdfSectionText(localStorage.getItem('rawOutput') || '');
        const googleOutput = normalizePdfSectionText(localStorage.getItem('googleNewsOutput') || '');
        const stats = (() => {
            try { return JSON.parse(localStorage.getItem('answerStats') || 'null') || {}; }
            catch (_) { return {}; }
        })();

        if ((!mainOutput && !googleOutput) || /^connecting\.{0,3}$/i.test(mainOutput || googleOutput)) {
            alert('No answer available to download. Please generate an answer first.');
            return;
        }

        // Citations (parsed objects if available; else fall back to text list).
        const parseCitations = (group) => {
            const isGoogle = group === 'google';
            const raw = isGoogle
                ? (localStorage.getItem('googleReferenceObject') || localStorage.getItem('googleNewsCitations'))
                : (localStorage.getItem('referenceObject') || localStorage.getItem('citations') || localStorage.getItem('allArticles'));
            try { const v = raw ? JSON.parse(raw) : []; return Array.isArray(v) ? v : []; }
            catch (_) { return []; }
        };
        const mainCitations = parseCitations('main');
        const googleCitations = parseCitations('google');

        const siteName = (window.env && window.env.FRONTEND_FLOW && window.env.FRONTEND_FLOW.SITE_NAME) || 'NewsNerd';

        const now = new Date();
        const dateStr = now.toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' });
        const timeStr = now.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });

        // ---------- Layout state ----------
        // Y cursor. We add pages on the fly.
        let y = TOP;
        let coverPage = 1; // we treat page 1 as the cover; running header/footer kicks in from page 2
        let lastDrawnPage = 1;

        function ensureSpace(needed) {
            if (y + needed > BOTTOM - 30) { // leave room for footer
                doc.addPage();
                y = TOP;
            }
        }

        // ---------- Cover page ----------
        // Big colored band across the top.
        doc.setFillColor(...C_ACCENT);
        doc.rect(0, 0, PAGE_W, 110, 'F');

        // Wordmark (white on accent)
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(22);
        doc.setTextColor(255, 255, 255);
        doc.text(String(siteName), M, 56);

        // Tagline
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(10);
        doc.setTextColor(219, 234, 254);
        doc.text('Balanced news synthesis across trusted publishers', M, 78);

        // Eyebrow above the question
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(9);
        doc.setTextColor(...C_ACCENT);
        doc.text('THE QUESTION', M, 160);

        // Question (huge, bold, 2 lines max)
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(26);
        doc.setTextColor(...C_INK);
        const questionLines = doc.splitTextToSize(question, CONTENT_W);
        const limitedQuestion = questionLines.slice(0, 4); // cap at 4 lines
        let qy = 184;
        limitedQuestion.forEach((line) => { doc.text(line, M, qy); qy += 32; });

        // Stat chips row
        const articles = Number(stats.articles || stats.totalArticles) || null;
        const publishers = Number(stats.publishers || stats.totalPublishers) || null;
        const readMin = Number(stats.readMinutes) || null;
        const factuality = stats.factuality || stats.overallFactuality || '';

        const chipY = qy + 22;
        const chipH = 26;
        const chipPadX = 12;
        const chips = [];
        if (articles) chips.push({ label: articles + ' articles' });
        if (publishers) chips.push({ label: publishers + ' publishers' });
        if (readMin) chips.push({ label: readMin + ' min read' });
        if (factuality) chips.push({ label: 'Factuality: ' + factuality, tone: factualityTone(factuality) });

        // Draw chips
        let cx = M;
        const chipRects = [];
        chips.forEach((c) => {
            doc.setFont('helvetica', 'bold');
            doc.setFontSize(9);
            const w = doc.getTextWidth(c.label) + chipPadX * 2;
            const tone = c.tone || [C_BAND_BG, C_INK_2];
            doc.setFillColor(...tone[0]);
            doc.roundedRect(cx, chipY, w, chipH, 8, 8, 'F');
            doc.setTextColor(...tone[1]);
            doc.text(c.label, cx + chipPadX, chipY + 17);
            chipRects.push({ x: cx, w });
            cx += w + 8;
        });

        // Big separator
        const sepY = chipY + 60;
        doc.setDrawColor(...C_MUTED);
        doc.setLineWidth(0.5);
        doc.line(M, sepY, PAGE_W - M, sepY);

        // "Generated by …" + date
        doc.setFont('helvetica', 'normal');
        doc.setFontSize(10);
        doc.setTextColor(...C_INK_2);
        doc.text('Generated by ' + String(siteName) + ' on ' + dateStr + ' at ' + timeStr, M, sepY + 20);

        // Bias / factuality legend on cover
        let lx = M;
        const ly = sepY + 50;
        const legendItems = [
            ['Bias: Left', C_ACCENT_S, C_ACCENT],
            ['Bias: Center', C_GRAY_S, C_GRAY],
            ['Bias: Right', C_RED_S, C_RED],
            ['Factuality: High', C_GREEN_S, C_GREEN],
            ['Factuality: Mixed', C_AMBER_S, C_AMBER],
        ];
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(8);
        doc.setTextColor(...C_INK_2);
        doc.text('LEGEND', M, ly);
        lx = M;
        let lcy = ly + 14;
        legendItems.forEach(([text, bg, fg]) => {
            doc.setFont('helvetica', 'bold');
            doc.setFontSize(8);
            const tw = doc.getTextWidth(text) + 16;
            doc.setFillColor(...bg);
            doc.roundedRect(lx, lcy, tw, 18, 6, 6, 'F');
            doc.setTextColor(...fg);
            doc.text(text, lx + 8, lcy + 12);
            lx += tw + 6;
            if (lx + 100 > PAGE_W - M) { lx = M; lcy += 22; }
        });

        // ---------- Running header + footer (all pages) ----------
        function paintChrome() {
            const total = doc.getNumberOfPages();
            for (let p = 1; p <= total; p++) {
                doc.setPage(p);
                // Skip header/footer on the cover (page 1)
                if (p === 1) continue;
                // Top rule
                doc.setDrawColor(...C_MUTED);
                doc.setLineWidth(0.4);
                doc.line(M, HEADER_Y + 8, PAGE_W - M, HEADER_Y + 8);
                // Header: site name | truncated question | page
                doc.setFont('helvetica', 'bold');
                doc.setFontSize(8);
                doc.setTextColor(...C_ACCENT);
                doc.text(String(siteName), M, HEADER_Y);
                doc.setFont('helvetica', 'normal');
                doc.setTextColor(...C_INK_2);
                const qShort = (question || '').length > 60 ? question.slice(0, 57) + '…' : question;
                doc.text(qShort || '', PAGE_W / 2, HEADER_Y, { align: 'center' });
                doc.text('Page ' + p + ' of ' + total, PAGE_W - M, HEADER_Y, { align: 'right' });

                // Footer
                doc.setDrawColor(...C_MUTED);
                doc.line(M, FOOTER_Y - 14, PAGE_W - M, FOOTER_Y - 14);
                doc.setFont('helvetica', 'normal');
                doc.setFontSize(8);
                doc.setTextColor(...C_MUTED);
                doc.text('Generated ' + dateStr + ' · ' + timeStr, M, FOOTER_Y);
                doc.text(String(siteName) + ' synthesis report', PAGE_W - M, FOOTER_Y, { align: 'right' });
            }
        }

        // ---------- Body helpers ----------
        function addInlineRuns(runs, fontSize, lineGap, indent = 0) {
            // runs: array of { text, bold?: boolean, italic?: boolean, color?: [r,g,b] }
            // Wraps across lines using a simple greedy word-wrap. Returns new y.
            const maxW = CONTENT_W - indent;
            let lineRuns = []; // [{ text, ... }]
            let lineWidth = 0;
            function flush() {
                if (!lineRuns.length) return;
                ensureSpace(lineGap);
                let rx = M + indent;
                lineRuns.forEach((r) => {
                    doc.setFont('helvetica', r.bold ? 'bold' : (r.italic ? 'italic' : 'normal'));
                    doc.setFontSize(fontSize);
                    doc.setTextColor(...(r.color || C_INK));
                    doc.text(r.text, rx, y);
                    rx += doc.getTextWidth(r.text);
                });
                y += lineGap;
                lineRuns = [];
                lineWidth = 0;
            }
            const allText = runs.map((r) => r.text).join('');
            // Split by word boundaries to keep wrapping simple.
            const tokens = [];
            runs.forEach((r) => {
                const parts = r.text.split(/(\s+)/); // keep whitespace tokens
                parts.forEach((p) => {
                    if (!p) return;
                    tokens.push({ text: p, bold: !!r.bold, italic: !!r.italic, color: r.color });
                });
            });
            tokens.forEach((tok) => {
                const w = doc.getFont('helvetica', tok.bold ? 'bold' : (tok.italic ? 'italic' : 'normal')).textSize; // unused, use getTextWidth after set
                // Use getTextWidth under the right font state:
                doc.setFont('helvetica', tok.bold ? 'bold' : (tok.italic ? 'italic' : 'normal'));
                doc.setFontSize(fontSize);
                const tw = doc.getTextWidth(tok.text);
                if (lineWidth + tw > maxW && lineRuns.length) {
                    flush();
                }
                lineRuns.push(tok);
                lineWidth += tw;
            });
            flush();
        }

        function parseInlineMarkdown(line) {
            // Returns array of runs from a single line of markdown-ish text.
            const runs = [];
            const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g;
            let last = 0;
            let m;
            while ((m = re.exec(line)) !== null) {
                if (m.index > last) runs.push({ text: line.slice(last, m.index) });
                const t = m[0];
                if (t.startsWith('**')) runs.push({ text: t.slice(2, -2), bold: true });
                else if (t.startsWith('*')) runs.push({ text: t.slice(1, -1), italic: true });
                else if (t.startsWith('`')) runs.push({ text: t.slice(1, -1) });
                last = m.index + t.length;
            }
            if (last < line.length) runs.push({ text: line.slice(last) });
            return runs;
        }

        function addParagraph(text, opts) {
            opts = opts || {};
            const fontSize = opts.fontSize || 11;
            const lineGap = opts.lineGap || 16;
            const indent = opts.indent || 0;
            const color = opts.color || C_INK;
            const lines = text.split(/\n+/);
            lines.forEach((ln) => {
                const runs = parseInlineMarkdown(ln).map((r) => Object.assign({}, r, { color: r.color || color }));
                addInlineRuns(runs, fontSize, lineGap, indent);
            });
            y += 4; // paragraph gap
        }

        function addSectionHeader(title, accent) {
            accent = accent || C_ACCENT;
            ensureSpace(44);
            // Section eyebrow
            doc.setFont('helvetica', 'bold');
            doc.setFontSize(8);
            doc.setTextColor(...accent);
            doc.text(title.toUpperCase(), M, y);
            y += 14;
            // Title rule
            doc.setDrawColor(...C_MUTED);
            doc.setLineWidth(0.6);
            doc.line(M, y, M + 40, y);
            doc.setLineWidth(0.4);
            y += 18;
        }

        function addBullet(text, opts) {
            opts = opts || {};
            const fontSize = opts.fontSize || 11;
            const lineGap = opts.lineGap || 15;
            const indent = 14;
            const bulletX = M + 2;
            const textX = M + indent;
            const maxW = CONTENT_W - indent;
            // Render bullet on its own line at the first line position, then wrap subsequent lines under textX
            const allTokens = [];
            const runs = parseInlineMarkdown(text);
            runs.forEach((r) => {
                const parts = r.text.split(/(\s+)/);
                parts.forEach((p) => { if (p) allTokens.push({ text: p, bold: !!r.bold, italic: !!r.italic, color: r.color || C_INK }); });
            });
            let lineRuns = []; let lineWidth = 0; let firstLine = true;
            const flush = () => {
                ensureSpace(lineGap);
                if (firstLine) {
                    doc.setFont('helvetica', 'bold');
                    doc.setFontSize(fontSize);
                    doc.setTextColor(...C_ACCENT);
                    // A drawn dot: '▸' is not in the built-in font and printed as '%'.
                    doc.setFillColor(...C_ACCENT);
                    doc.circle(bulletX + 2, y - fontSize * 0.32, 1.6, 'F');
                }
                let rx = textX;
                lineRuns.forEach((r) => {
                    doc.setFont('helvetica', r.bold ? 'bold' : (r.italic ? 'italic' : 'normal'));
                    doc.setFontSize(fontSize);
                    doc.setTextColor(...(r.color || C_INK));
                    doc.text(r.text, rx, y);
                    rx += doc.getTextWidth(r.text);
                });
                y += lineGap;
                lineRuns = []; lineWidth = 0; firstLine = false;
            };
            allTokens.forEach((tok) => {
                doc.setFont('helvetica', tok.bold ? 'bold' : (tok.italic ? 'italic' : 'normal'));
                doc.setFontSize(fontSize);
                const tw = doc.getTextWidth(tok.text);
                if (lineWidth + tw > maxW && lineRuns.length) flush();
                lineRuns.push(tok);
                lineWidth += tw;
            });
            flush();
        }

        function factualityTone(s) {
            const t = String(s || '').toLowerCase();
            if (t.includes('very high') || t === 'high') return [C_GREEN_S, C_GREEN];
            if (t.includes('mixed')) return [C_AMBER_S, C_AMBER];
            if (t.includes('low')) return [C_RED_S, C_RED];
            return [C_BAND_BG, C_INK_2];
        }

        function biasTone(b) {
            const t = String(b || '').toLowerCase();
            if (t.includes('right')) return [C_RED_S, C_RED];
            if (t.includes('left')) return [C_ACCENT_S, C_ACCENT];
            if (t.includes('center') || t === '') return [C_GRAY_S, C_GRAY];
            return [C_GRAY_S, C_GRAY];
        }

        function factualityToneFromValue(v) {
            const t = String(v || '').toLowerCase();
            if (t.includes('very high')) return [C_GREEN_S, C_GREEN];
            if (t === 'high' || t.includes('high')) return [C_GREEN_S, C_GREEN];
            if (t.includes('mixed')) return [C_AMBER_S, C_AMBER];
            if (t.includes('low')) return [C_RED_S, C_RED];
            return [C_GRAY_S, C_GRAY];
        }

        function pill(text, x, py, w, h, tone) {
            doc.setFillColor(...tone[0]);
            doc.roundedRect(x, py - h + 4, w, h, 6, 6, 'F');
            doc.setFont('helvetica', 'bold');
            doc.setFontSize(7);
            doc.setTextColor(...tone[1]);
            doc.text(text, x + 6, py - 3);
        }

        // Render the body of a synthesis. Splits into paragraphs and bullets.
        function renderSynthesisBody(text) {
            // Normalize whitespace.
            const t = String(text || '').replace(/\r\n/g, '\n').trim();
            if (!t) {
                addParagraph('No synthesis available for this run.', { color: C_INK_2, fontSize: 11 });
                return;
            }
            // Split on blank lines → blocks; each block can be a bullet list.
            const blocks = t.split(/\n\s*\n/);
            blocks.forEach((block) => {
                const trimmed = block.trim();
                if (!trimmed) return;
                const lines = trimmed.split('\n').map((l) => l.trim()).filter(Boolean);
                const isBullet = lines.length > 0 && lines.every((l) => /^[-*•]\s+/.test(l));
                if (isBullet) {
                    lines.forEach((l) => {
                        const item = l.replace(/^[-*•]\s+/, '');
                        addBullet(item, { fontSize: 11, lineGap: 15 });
                    });
                    y += 4;
                } else {
                    addParagraph(trimmed, { fontSize: 11, lineGap: 16 });
                }
            });
        }

        // Render a citations table.
        function renderCitationsTable(citations, title) {
            if (!Array.isArray(citations) || !citations.length) return false;
            // Section header
            doc.addPage();
            y = TOP;
            addSectionHeader('References · ' + citations.length + ' sources', C_ACCENT);
            doc.setFont('helvetica', 'bold');
            doc.setFontSize(16);
            doc.setTextColor(...C_INK);
            doc.text(title, M, y);
            y += 22;

            // Column geometry
            const colNumW = 22;
            const colBiasW = 60;
            const colFactW = 70;
            const colDateW = 64;
            const colSrcW = 78;
            const colTitleW = CONTENT_W - colNumW - colBiasW - colFactW - colDateW - colSrcW;

            const cols = [
                { key: 'num',     w: colNumW,   x: M },
                { key: 'title',   w: colTitleW, x: M + colNumW },
                { key: 'source',  w: colSrcW,   x: M + colNumW + colTitleW },
                { key: 'bias',    w: colBiasW,  x: M + colNumW + colTitleW + colSrcW },
                { key: 'fact',    w: colFactW,  x: M + colNumW + colTitleW + colSrcW + colBiasW },
                { key: 'date',    w: colDateW,  x: M + colNumW + colTitleW + colSrcW + colBiasW + colFactW },
            ];

            // Header row
            function paintHeader() {
                doc.setFillColor(...C_BAND_BG);
                doc.rect(M, y - 12, CONTENT_W, 22, 'F');
                doc.setFont('helvetica', 'bold');
                doc.setFontSize(8);
                doc.setTextColor(...C_INK_2);
                cols.forEach((c) => {
                    const label = ({num:'#', title:'TITLE', source:'SOURCE', bias:'BIAS', fact:'FACTUALITY', date:'DATE'})[c.key];
                    const tx = c.key === 'num' ? c.x + 8 : c.x + 4;
                    doc.text(label, tx, y + 2);
                });
                y += 16;
                doc.setDrawColor(...C_MUTED);
                doc.setLineWidth(0.4);
                doc.line(M, y, M + CONTENT_W, y);
            }
            paintHeader();

            const rowH = 38;
            citations.forEach((c, idx) => {
                if (y + rowH > BOTTOM - 30) {
                    doc.addPage();
                    y = TOP;
                    paintHeader();
                }
                // Alternating row tint
                if (idx % 2 === 0) {
                    doc.setFillColor(252, 252, 253);
                    doc.rect(M, y - 4, CONTENT_W, rowH - 4, 'F');
                }
                const titleText = (c.title_original || c.title || c.url || ('Source ' + (idx + 1))).toString();
                const sourceText = (c.journal || c.source || c.author_name || '').toString();
                // Ratings live on the Ground News record (and source_factuality),
                // not on c.bias / c.factuality, which left these cells blank.
                const gn = (c._groundnews && typeof c._groundnews === 'object') ? c._groundnews : {};
                const biasText = String(c.bias || gn.bias || '').replace(/^Not Detected$/i, '');
                const factRaw = String(c.factuality || gn.factuality || c.source_factuality || '');
                const factText = /^(unknown|not detected)$/i.test(factRaw) ? ''
                    : factRaw.replace(/_/g, ' ').replace(/\b\w/g, (ch) => ch.toUpperCase());
                const dateText = c.date ? new Date(c.date).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : '';

                // # column
                doc.setFont('helvetica', 'bold');
                doc.setFontSize(9);
                doc.setTextColor(...C_ACCENT);
                doc.text(String(idx + 1), cols[0].x + 8, y + 10);

                // Title (wrapped)
                doc.setFont('helvetica', 'bold');
                doc.setFontSize(9);
                doc.setTextColor(...C_INK);
                // Wrap to the title column only (the old width was about twice
                // the column and ran into SOURCE); mark cut titles with '...'.
                const titleLines = doc.splitTextToSize(titleText, colTitleW - 8);
                const shownTitle = titleLines.slice(0, 2);
                if (titleLines.length > 2) {
                    let last = shownTitle[1];
                    while (last && doc.getTextWidth(last + '...') > colTitleW - 8) last = last.slice(0, -1);
                    shownTitle[1] = last + '...';
                }
                shownTitle.forEach((ln, li) => doc.text(ln, cols[1].x + 4, y + 10 + li * 11));

                // Source (truncated, 1 line)
                doc.setFont('helvetica', 'normal');
                doc.setFontSize(8);
                doc.setTextColor(...C_INK_2);
                doc.splitTextToSize(sourceText, colSrcW - 6).slice(0, 2)
                    .forEach((ln, li) => doc.text(ln, cols[2].x + 4, y + 10 + li * 10));

                // URL (truncated, second line of title cell)
                const linkUrl = String(c.resolved_source_url || c.url || '');
                if (linkUrl) {
                    doc.setFont('helvetica', 'normal');
                    doc.setFontSize(7);
                    doc.setTextColor(...C_ACCENT);
                    let urlLine = linkUrl.replace(/^https?:\/\//, '');
                    while (urlLine.length > 4 && doc.getTextWidth(urlLine) > colTitleW - 8) urlLine = urlLine.slice(0, -4) + '...';
                    // Clickable; the full address is listed after the table.
                    doc.textWithLink(urlLine, cols[1].x + 4, y + 30, { url: linkUrl });
                }

                // Bias pill
                if (biasText) {
                    const tone = biasTone(biasText);
                    const w = Math.min(colBiasW - 8, doc.getTextWidth(biasText) + 14);
                    doc.setFillColor(...tone[0]);
                    doc.roundedRect(cols[3].x + 4, y + 2, w, 14, 5, 5, 'F');
                    doc.setFont('helvetica', 'bold');
                    doc.setFontSize(7);
                    doc.setTextColor(...tone[1]);
                    doc.text(biasText, cols[3].x + 11, y + 12);
                }

                // Factuality pill
                if (factText) {
                    const tone = factualityToneFromValue(factText);
                    const w = Math.min(colFactW - 8, doc.getTextWidth(factText) + 14);
                    doc.setFillColor(...tone[0]);
                    doc.roundedRect(cols[4].x + 4, y + 2, w, 14, 5, 5, 'F');
                    doc.setFont('helvetica', 'bold');
                    doc.setFontSize(7);
                    doc.setTextColor(...tone[1]);
                    doc.text(factText, cols[4].x + 11, y + 12);
                }

                // Date
                if (dateText) {
                    doc.setFont('helvetica', 'normal');
                    doc.setFontSize(8);
                    doc.setTextColor(...C_INK_2);
                    doc.text(dateText, cols[5].x + 4, y + 12);
                }

                y += rowH;
                doc.setDrawColor(230, 232, 240);
                doc.setLineWidth(0.3);
                doc.line(M, y, M + CONTENT_W, y);
            });

            // Full, clickable source addresses (the table cell is truncated).
            y += 18;
            ensureSpace(30);
            doc.setFont('helvetica', 'bold');
            doc.setFontSize(9);
            doc.setTextColor(...C_INK);
            doc.text('Source links', M, y);
            y += 14;
            citations.forEach((c, idx) => {
                const linkUrl = String(c.resolved_source_url || c.url || '');
                if (!linkUrl) return;
                doc.setFont('helvetica', 'normal');
                doc.setFontSize(7.5);
                const lines = doc.splitTextToSize(linkUrl, CONTENT_W - 22);
                ensureSpace(lines.length * 10 + 4);
                doc.setTextColor(...C_ACCENT);
                doc.text('[' + (idx + 1) + ']', M, y);
                lines.forEach((ln, li) => doc.textWithLink(ln, M + 22, y + li * 10, { url: linkUrl }));
                y += lines.length * 10 + 4;
            });
            return true;
        }

        // ---------- Body: NewsNerd synthesis ----------
        doc.addPage();
        y = TOP;
        addSectionHeader('Summary · NewsNerd synthesis', C_ACCENT);
        doc.setFont('helvetica', 'bold');
        doc.setFontSize(20);
        doc.setTextColor(...C_INK);
        const qHeadLines = doc.splitTextToSize(question, CONTENT_W);
        qHeadLines.slice(0, 2).forEach((ln) => { doc.text(ln, M, y); y += 26; });
        y += 6;

        renderSynthesisBody(mainOutput);

        // ---------- Body: Google synthesis (if present) ----------
        if (googleOutput && googleOutput.trim()) {
            ensureSpace(60);
            y += 8;
            addSectionHeader('Supplementary · Google News', C_AMBER);
            renderSynthesisBody(googleOutput);
        }

        // ---------- References table ----------
        if (mainCitations.length) {
            renderCitationsTable(mainCitations, 'NewsNerd sources');
        } else {
            // Fall back to the text reference list
            const text = normalizePdfSectionText(buildPdfReferencesText('main'));
            if (text) {
                doc.addPage();
                y = TOP;
                addSectionHeader('References', C_ACCENT);
                addParagraph(text, { fontSize: 10, lineGap: 14 });
            }
        }

        if (googleCitations.length && googleCitations !== mainCitations) {
            renderCitationsTable(googleCitations, 'Google News sources');
        }

        // ---------- Page chrome ----------
        paintChrome();

        // ---------- Metadata + save ----------
        // Filename: "<question_with_underscores>.pdf" — per Prof. Shasha's
        // request (2026-08-31): the filename should mirror the question
        // exactly, e.g. "flooding_in_nepal.pdf", not the legacy
        // "NewsNerd-flooding-in-nepal-2026-08-30.pdf". Steps:
        //   1. lowercase
        //   2. NFKD-decompose so accented chars (é→e, ü→u) become base chars
        //   3. strip the diacritic combining marks
        //   4. collapse any run of non-[a-z0-9] to a single underscore
        //   5. trim leading/trailing underscores
        //   6. cap at 80 chars (filesystem-safe across OSes)
        //   7. fall back to "newsnerd" if the result is empty
        const safeQ = (question || 'newsnerd')
            .toLowerCase()
            .normalize('NFKD')
            .replace(/[\u0300-\u036f]/g, '')
            .replace(/[^a-z0-9]+/g, '_')
            .replace(/^_+|_+$/g, '')
            .slice(0, 80) || 'newsnerd';
        const filename = `${safeQ}.pdf`;
        doc.setProperties({
            title: question.slice(0, 200),
            subject: 'NewsNerd synthesis report',
            author: String(siteName),
            creator: String(siteName),
        });
        doc.save(filename);
        return true;

    } catch (error) {
        console.error('Error generating PDF:', error);
        alert('Error generating PDF. Please try again.');
        return false;
    }
};

async function runGeneration(
    userQuery,
    uploadArticles,
    insertPMIDs,
    searchPubmed,
    pmids,
    pdfFiles,
    sourceLanguages = ['english'],
    factuality = 'high_or_very_high',
    presentationLanguage = 'default',
    recencyDays = 7,
    recencyDaysMin = null,
    recencyDaysMax = null,
    readershipMinDaily = 50000,
    readershipMaxDaily = 20000000
) {
    const answerElement = document.getElementById('output');
    answerElement.innerText = '✓ Connected to NewsNerd\n';
    const generationToken = ++activeGenerationToken;
    const controller = new AbortController();
    let canceled = false;
    let rejectGeneration = null;
    let serverSessionId = null;
    const stopServerJob = (id) => {
        if (!id) return;
        const body = new FormData(); body.append('session_id', id);
        // Deliberately independent of the UI AbortController. Stop must reach the backend.
        fetch(`${baseURL}/cancel_session`, {method:'POST', body, mode:'cors', keepalive:true})
            .catch((error) => console.warn('Server stop request failed:', error));
    };
    activeSearchCancel = () => {
        if (canceled) return;
        canceled = true;
        stopServerJob(serverSessionId);
        // Do not abort a pending POST: its returned session ID is needed to stop the job.
        if (serverSessionId) controller.abort();
        if (rejectGeneration) rejectGeneration(new Error('Search stopped'));
    };
    clearAnswerStorage();
    setAnswerQuestionContext(userQuery);

    const cleanedPmids = pmids.map(pmid => pmid.trim()).filter(pmid => pmid !== '');
    const formData = new FormData();
    formData.append('user_query', userQuery);
    formData.append('search_pubmed', searchPubmed);
    formData.append('search_pmid', insertPMIDs);
    formData.append('search_pdf', uploadArticles);
    const sourceLanguageList = (
        Array.isArray(sourceLanguages) && sourceLanguages.length > 0
            ? sourceLanguages
            : ['english']
    ).map((language) => String(language || '').trim().toLowerCase())
     .filter((language) => language)
     .filter((language, idx, arr) => arr.indexOf(language) === idx);
    formData.append('source_languages', JSON.stringify(sourceLanguageList));
    formData.append('source_language', sourceLanguageList[0]);
    formData.append('factuality', factuality);
    formData.append('presentation_language', presentationLanguage);
    const normalizedRecencyMinDays = Number.isFinite(Number(recencyDaysMin))
        ? Math.max(0, Number.parseInt(String(recencyDaysMin), 10) || 0)
        : 0;
    const normalizedRecencyMaxDays = Number.isFinite(Number(recencyDaysMax))
        ? Math.max(normalizedRecencyMinDays, Number.parseInt(String(recencyDaysMax), 10) || normalizedRecencyMinDays)
        : Math.max(normalizedRecencyMinDays, Number.parseInt(String(recencyDays), 10) || 7);
    formData.append('recency_days', String(normalizedRecencyMaxDays));
    formData.append('recency_days_min', String(normalizedRecencyMinDays));
    formData.append('recency_days_max', String(normalizedRecencyMaxDays));
    const normalizedReadershipMinDaily = Math.max(0, Number.parseInt(String(readershipMinDaily), 10) || 0);
    const normalizedReadershipMaxDaily = Math.max(
        normalizedReadershipMinDaily,
        Math.min(20000000, Number.parseInt(String(readershipMaxDaily), 10) || 20000000)
    );
    formData.append('readership_min_daily', String(normalizedReadershipMinDaily));
    formData.append('readership_max_daily', String(normalizedReadershipMaxDaily));
    formData.append('pmids', JSON.stringify(cleanedPmids));
    pdfFiles.forEach((file) => formData.append('files', file));
    return new Promise(async (resolve, reject) => {
        rejectGeneration = reject;
        let postDeadline;
        const pollForFinalResult = async (sessionId, timeoutMs = 12 * 60 * 1000) => {
            const pollStart = Date.now();
            while (!canceled && generationToken === activeGenerationToken && Date.now() - pollStart < Math.min(timeoutMs, 240000)) {
                try {
                    const pollResponse = await fetch(`${baseURL}/session_result?session_id=${encodeURIComponent(sessionId)}`, {
                        method: 'GET',
                        mode: 'cors', signal:controller.signal
                    });
                    if (pollResponse.ok) {
                        const pollData = await pollResponse.json();
                        const resultPayload = pollData?.result;
                        if (resultPayload && typeof resultPayload === 'object' && resultPayload.end_output) {
                            return resultPayload;
                        }
                        if (pollData?.status === 'failed' && resultPayload) {
                            return resultPayload;
                        }
                    }
                } catch (pollError) {
                    console.error('Polling /session_result failed:', pollError);
                }
                if (canceled || generationToken !== activeGenerationToken) return null;
                await new Promise((r) => setTimeout(r, 2000));
            }
            return null;
        };

        try {
            postDeadline = setTimeout(() => controller.abort(), 30000);
            const response = await fetch(`${baseURL}/process_detailed_combined_query`, {
                method: 'POST', body: formData, mode: 'cors', signal: controller.signal
            });
            clearTimeout(postDeadline);
            if (!response.ok) throw new Error(`HTTP error! status: ${response.status}`);

            const data = await response.json();
            const sessionId = data.session_id;
            serverSessionId = sessionId;
            if (canceled || generationToken !== activeGenerationToken) {
                stopServerJob(sessionId);
                return;
            }
            let finalResponseReceived = false;
            let sseErrorCount = 0;
            const sessionStartMs = Date.now();
            const maxStreamWaitMs = 4 * 60 * 1000;
            let lastStreamMessageMs = Date.now();
            const maxSilentMs = 20 * 1000;
            const maxRetryCount = 4;

            answerElement.innerText += `Analyzing your question...\n`;
            const eventSource = new EventSource(`${baseURL}/sse?session_id=${sessionId}`);
            activeSearchCancel = () => {
                if (canceled) return;
                canceled = true;
                stopServerJob(sessionId);
                eventSource.close(); controller.abort(); clearInterval(resultWatch);
                reject(new Error('Search stopped'));
            };
            let settled = false;
            const settleFromPoll = async () => {
                if (settled || canceled || generationToken !== activeGenerationToken) return;
                const elapsed = Date.now() - sessionStartMs;
                if (elapsed > 120000 && !document.querySelector('#nn-pipeline-live-sources.is-has-sources')) {
                    settled = true; eventSource.close(); clearInterval(resultWatch); controller.abort();
                    reject(new Error('No sources returned within two minutes')); return;
                }
                if (elapsed > 240000) {
                    settled = true; eventSource.close(); clearInterval(resultWatch); controller.abort();
                    reject(new Error('Search timed out')); return;
                }
                try {
                    const response = await fetch(`${baseURL}/session_result?session_id=${encodeURIComponent(sessionId)}`, {signal:controller.signal});
                    if (!response.ok) return;
                    const data = await response.json();
                    if (data.status === 'running') return;
                    settled = true; eventSource.close(); clearInterval(resultWatch);
                    if (generationToken !== activeGenerationToken) return;
                    if (['failed', 'expired', 'interrupted', 'canceled'].includes(data.status)) { reject(new Error('Search ended before an answer was ready')); return; }
                    const payload = data.result;
                    if (!payload?.end_output) { reject(new Error('No answer was returned')); return; }
                    localStorage.setItem('generatedAnswer', JSON.stringify(payload));
                    saveLocalAnswer(payload, userQuery);
                    resolve();
                } catch (e) { if (e.name !== 'AbortError') console.warn('Result check failed', e); }
            };
            const resultWatch = setInterval(settleFromPoll, 5000);

            eventSource.onmessage = (event) => {
                let data;
                try {
                    data = JSON.parse(event.data);
                } catch (parseError) {
                    console.error('Failed to parse SSE payload:', parseError);
                    return;
                }
                if (settled || canceled || generationToken !== activeGenerationToken) return;
                lastStreamMessageMs = Date.now();
                const payload = Object.prototype.hasOwnProperty.call(data, 'update') ? data.update : data;

                if (typeof payload === 'string') {
                    // Drive the live pipeline checklist in the document shell.
                    try {
                        if (typeof window.nnPipeline === 'object') {
                            const previousStage = window.__nnCurrentStage || 'understand';
                            window.nnPipeline.advance(payload);
                            // Also feed the new 7-stage stepper so the visible
                            // hero progress bar animates in lockstep with
                            // the legacy stage skeleton.
                            if (typeof window.nnPipeline.updateStage === 'function') {
                                window.nnPipeline.updateStage(payload);
                            }
                            const activeStage = window.__nnCurrentStage;
                            if (activeStage && activeStage !== window.__lastLiveStage) {
                                window.__lastLiveStage = activeStage;
                                updatePipelineLiveView(activeStage);
                            }
                        }
                    } catch (_) { /* non-fatal */ }

                    // Dedupe consecutive identical status messages (the SSE heartbeat repeats them).
                    const lines = answerElement.innerText.split('\n');
                    const lastMeaningful = lines.reverse().find((l) => l.trim().length > 0);
                    if (lastMeaningful && lastMeaningful === payload) {
                        return;
                    }
                    answerElement.innerText += `${payload}\n`;
                    return;
                }

                // Resolve the live-pipeline API once per message so the
                // typed-event branches AND the end_output branch below can
                // both reach it.
                const np = (typeof window !== 'undefined') ? window.nnPipeline : null;

                // Incremental UI: route the new typed event shapes to the
                // live-source panel via the existing nnPipeline API. Each
                // branch returns early so the rest of the handler (which
                // assumes legacy string-or-end_output payloads) is never
                // reached for these types. Any unknown / future type is
                // ignored and the SSE connection stays open.
                if (payload && typeof payload === 'object' && payload.type) {
                    try {
                        if (!np) return;
                        if (payload.type === 'source_discovered' && payload.source) {
                            if (typeof np.pushLiveSource === 'function') {
                                np.pushLiveSource(payload.source);
                            }
                            return;
                        }
                        if (payload.type === 'source_organized' && payload.source) {
                            if (typeof np.updateLiveSource === 'function') {
                                np.updateLiveSource(payload.source);
                            }
                            return;
                        }
                        if (payload.type === 'source_scored' && payload.source) {
                            if (typeof np.updateLiveSource === 'function') {
                                // updateLiveSource honors is_relevant; the same
                                // helper handles both organize + score updates.
                                np.updateLiveSource(payload.source, true);
                            }
                            return;
                        }
                        if (payload.type === 'sources_finalized') {
                            if (typeof np.markSourcesFinalized === 'function') {
                                np.markSourcesFinalized(payload.count || 0);
                            }
                            return;
                        }
                        if (payload.type === 'stage_status' && typeof payload.text === 'string') {
                            // Backwards-compat: re-enter the string pipeline so
                            // the live skeleton + answerElement still update.
                            // Also flip the 7-stage animated stepper forward
                            // (this is the visible "what is happening right now"
                            // indicator — see nn-stage-tracker in index.html).
                            try {
                                np.advance && np.advance(payload.text);
                                np.updateStage && np.updateStage(payload.text);
                                const lines = answerElement.innerText.split('\n');
                                const lastMeaningful = lines.reverse().find((l) => l.trim().length > 0);
                                if (!lastMeaningful || lastMeaningful !== payload.text) {
                                    answerElement.innerText += `${payload.text}\n`;
                                }
                            } catch (_) { /* non-fatal */ }
                            return;
                        }
                    } catch (_routeErr) {
                        console.error('[incremental-ui] route failed:', _routeErr, payload);
                    }
                    // Unknown typed event — fall through to the legacy check.
                }

                if (payload && typeof payload === 'object' && payload.end_output) {
                    // The synthesis stage is now complete — flip every step
                    // on the 7-stage stepper to "done" and re-title the
                    // current-stage chip to "Answer ready". This runs BEFORE
                    // the token check so the visual always reflects the
                    // latest server-side state, even if a stale listener
                    // returns early below.
                    try {
                        if (np && typeof np.markAllStagesDone === 'function') {
                            np.markAllStagesDone();
                        }
                    } catch (_) { /* non-fatal */ }
                    if (generationToken !== activeGenerationToken) {
                        return;
                    }
                    finalResponseReceived = true;
                    localStorage.setItem('generatedAnswer', JSON.stringify(payload));
                    saveLocalAnswer(payload, userQuery); // Store answer
                    settled = true; eventSource.close(); clearInterval(resultWatch); activeSearchCancel = null;
                    resolve();
                }
            };

            eventSource.onerror = (error) => {
                console.error('EventSource failed:', error);
                if (finalResponseReceived || settled || canceled || generationToken !== activeGenerationToken) {
                    return;
                }

                const elapsedMs = Date.now() - sessionStartMs;
                if (elapsedMs > maxStreamWaitMs) {
                    answerElement.innerText += 'Error: stream timed out\n';
                    eventSource.close();
                    reject(new Error('SSE stream timed out before final response'));
                    return;
                }

                if (eventSource.readyState === EventSource.CONNECTING) {
                    sseErrorCount += 1;
                    if (sseErrorCount <= 3 || sseErrorCount % 5 === 0) {
                        answerElement.innerText += 'Connection hiccup. Retrying stream...\n';
                    }
                    const silentForMs = Date.now() - lastStreamMessageMs;
                    if (sseErrorCount >= maxRetryCount || silentForMs > maxSilentMs) {
                        answerElement.innerText += 'Stream disconnected. Fetching final result...\n';
                        eventSource.close();
                        pollForFinalResult(sessionId).then((fallbackPayload) => {
                            if (fallbackPayload && fallbackPayload.end_output) {
                                if (generationToken !== activeGenerationToken) {
                                    reject(new Error('Stale generation response ignored'));
                                    return;
                                }
                                localStorage.setItem('generatedAnswer', JSON.stringify(fallbackPayload));
                                saveLocalAnswer(fallbackPayload, userQuery);
                                finalResponseReceived = true;
                                resolve();
                            } else {
                                answerElement.innerText += 'Could not recover this session. Please submit again.\n';
                                reject(new Error('SSE stream disconnected'));
                            }
                        }).catch((fallbackError) => {
                            console.error('Fallback polling failed:', fallbackError);
                            reject(new Error('SSE stream disconnected'));
                        });
                    }
                    return;
                }

                answerElement.innerText += 'Event stream closed. Fetching final result...\n';
                pollForFinalResult(sessionId).then((fallbackPayload) => {
                    if (fallbackPayload && fallbackPayload.end_output) {
                        if (generationToken !== activeGenerationToken) {
                            reject(new Error('Stale generation response ignored'));
                            return;
                        }
                        localStorage.setItem('generatedAnswer', JSON.stringify(fallbackPayload));
                                saveLocalAnswer(fallbackPayload, userQuery);
                        finalResponseReceived = true;
                        resolve();
                    } else {
                        reject(error || new Error('SSE stream closed unexpectedly'));
                    }
                }).catch((fallbackError) => {
                    console.error('Fallback polling failed:', fallbackError);
                    reject(error || new Error('SSE stream closed unexpectedly'));
                });
            };

        } catch (error) {
            console.error('Error:', error);
            clearTimeout(postDeadline);
            if (!canceled) answerElement.innerText += `Error: ${error.message}\n`;
            reject(error);
        }
    });
}

/**
 * Retrieves an answer, either from stored generation results or from the database.
 *
 * @param {string} question - The question to retrieve an answer for.
 * @return {Promise<string>} The answer.
 */
function splitOutputAndReferences(output, citationsObj) {
    let mainContent = String(output || '');
    let referencesContent = '';
    let hasActualReferences = false;

    const referenceSectionRegex = /(?:^|\n)\s{0,3}(?:\*\*)?(?:(?:google\s+news\s+)?references?|referencias?|références?)(?:\*\*)?\s*:?[\t ]*(?:\n|$)/gim;
    let splitIndex = -1;
    let match;
    while ((match = referenceSectionRegex.exec(mainContent)) !== null) {
        const candidateIndex = match.index;
        if (candidateIndex < Math.floor(mainContent.length * 0.55)) {
            continue;
        }
        const tail = mainContent.slice(candidateIndex);
        if (/\[\d+\]|\n\s*\d+\.\s|https?:\/\//i.test(tail)) {
            splitIndex = candidateIndex;
            break;
        }
    }

    if (splitIndex >= 0) {
        referencesContent = mainContent.substring(splitIndex).trim();
        mainContent = mainContent.substring(0, splitIndex).trim();
    }

    if (referencesContent) {
        const extractedRefs = extractReferences(referencesContent);
        hasActualReferences = extractedRefs && extractedRefs.length > 0;
        if (!hasActualReferences) {
            const contentWithoutHeaders = referencesContent
                .replace(/^(Google News References?:?|References?:?|### References?:?|#### References?:?|\*\*References?\*\*:?)\s*/i, '')
                .trim();
            if (contentWithoutHeaders && contentWithoutHeaders.length > 10) {
                hasActualReferences = true;
            }
        }
    }

    if (!hasActualReferences && Array.isArray(citationsObj) && citationsObj.length > 0) {
        referencesContent = citationsObj.map((_, index) => `[${index + 1}]`).join('\n');
        hasActualReferences = true;
    }

    if (!hasActualReferences) {
        referencesContent = 'No references to be shown.';
    }

    return { mainContent, referencesContent };
}

function extractLegacyGoogleSection(output) {
    const fullOutput = String(output || '');
    if (!fullOutput) {
        return { mainOutput: '', googleOutput: '' };
    }

    const googleSectionRegex = /(?:^|\n)\s{0,3}(?:\*\*)?google\s+news\s+synthesis(?:\s*\(recency\s+only\))?(?:\*\*)?\s*:?/im;
    const match = googleSectionRegex.exec(fullOutput);
    if (!match || typeof match.index !== 'number') {
        return { mainOutput: fullOutput, googleOutput: '' };
    }

    return {
        mainOutput: fullOutput.slice(0, match.index).trim(),
        googleOutput: fullOutput.slice(match.index).trim(),
    };
}

function cleanGoogleNewsMainContent(value) {
    let output = String(value || '').trim();
    if (!output) return output;
    output = output.replace(/^\s*(?:\*\*)?(?:google news synthesis\s*\(recency only\)|google news synthesis)(?:\*\*)?\s*:?/gim, '').trim();
    return output;
}

function decodeHTML(html) {
    const txt = document.createElement('textarea');
    txt.innerHTML = html;
    return txt.value;
}

function isPlaceholderThumbnailUrl(value) {
    const normalized = String(value || '').trim().toLowerCase();
    if (!normalized) return true;
    return [
        'news.google.com',
        'news.googleusercontent.com',
        'googlelogo',
        'googleusercontent.com',
        'gstatic.com',
        'ggpht.com',
        'googleapis.com',
        'google.com/images',
        'encrypted-tbn0.gstatic.com',
        'lh3.googleusercontent.com',
        'lh4.googleusercontent.com',
        'lh5.googleusercontent.com',
        'lh6.googleusercontent.com',
        'images.google.com',
        'feedburner.com',
    ].some((marker) => normalized.includes(marker));
}

function getArticleThumbnailUrl(article) {
    const raw = article?.resolved_thumbnail_url || article?.thumbnail_url || article?.image_url || article?.urlToImage || article?.image || '';
    const value = String(raw || '').trim();
    if (!value) return '';
    if (!/^https?:\/\//i.test(value)) return '';
    if (isPlaceholderThumbnailUrl(value)) return '';
    return value;
}

function normalizeFeaturedArticle(featuredArticle, fallbackSourceUrl = '') {
    if (!featuredArticle || typeof featuredArticle !== 'object') return null;
    const imageUrl = getArticleThumbnailUrl(featuredArticle) || String(featuredArticle.image_url || featuredArticle.thumbnail_url || featuredArticle.resolved_thumbnail_url || '').trim();
    if (!imageUrl) return null;
    const title = String(featuredArticle.title_original || featuredArticle.title || 'Featured article').trim();
    const source = String(featuredArticle.source || '').trim();
    const sourceUrl = String(
        featuredArticle.resolved_source_url
        || featuredArticle.source_url
        || featuredArticle.url
        || fallbackSourceUrl
        || '#'
    ).trim() || '#';
    return {
        title,
        source,
        source_url: sourceUrl,
        image_url: imageUrl,
        thumbnail_url: imageUrl,
        resolved_thumbnail_url: imageUrl,
        resolved_source_url: sourceUrl,
    };
}

function getFeaturedArticleWithImage(citations, options = {}) {
    const items = Array.isArray(citations) ? citations : [];
    return items.find((article) => Boolean(getArticleThumbnailUrl(article))) || null;
}

function buildArticleVisualStrip(citations, options = {}) {
    // Featured art must belong to an article actually cited in this answer.
    // A topically unrelated retrieved headline must never front the story.
    const featuredArticle = getFeaturedArticleWithImage(citations, options);
    if (featuredArticle) {
        const imageUrl = getArticleThumbnailUrl(featuredArticle) || String(featuredArticle.image_url || featuredArticle.thumbnail_url || featuredArticle.resolved_thumbnail_url || '').trim();
        const title = String(featuredArticle?.title || featuredArticle?.title_original || 'Featured article').trim();
        const source = String(featuredArticle?.source || '').trim();
        const sourceUrl = String(featuredArticle?.resolved_source_url || featuredArticle?.source_url || featuredArticle?.url || '#').trim() || '#';
        return `
            <div class="article-visual-hero">
                <a class="article-visual-hero-link" href="${escapeHtml(sourceUrl)}" target="_blank" rel="noreferrer noopener" title="${escapeHtml(title)}">
                    <div class="article-visual-hero-media">
                        <img class="article-visual-hero-image" src="${escapeHtml(imageUrl)}" alt="${escapeHtml(title)}" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.closest('.article-visual-hero').remove()">
                        <div class="article-visual-hero-overlay">
                            <div class="article-visual-hero-kicker">Featured article image</div>
                            <div class="article-visual-hero-title">${escapeHtml(title)}</div>
                            ${source ? `<div class="article-visual-hero-source">${escapeHtml(source)}</div>` : ''}
                        </div>
                    </div>
                </a>
            </div>
        `;
    }

    // No image available. Don't render a big "No extracted image found" box —
    // it reads like an error. Just suppress the visual entirely. (If callers
    // want a single line of copy instead, pass `{ showEmptyLine: true }`.)
    if (options.showEmptyLine) {
        return `<p class="article-visual-empty-line">No representative image available.</p>`;
    }
    return '';
}

function renderContentWithVisuals(content, citations, options = {}) {
    const stripped = buildArticleVisualStrip(citations, options);
    const body = String(content || '').trim();
    if (!stripped && !body) return '';
    return `${stripped}${body ? `<div class="article-visual-body">${body}</div>` : ''}`;
}

function escapeHtml(value) {
    return String(value || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function formatTimingSeconds(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return '--';
    if (n >= 100) return `${n.toFixed(0)}s`;
    if (n >= 10) return `${n.toFixed(1)}s`;
    return `${n.toFixed(2)}s`;
}

function renderTimingMetrics(answerPayload) {
    const timingEl = document.getElementById('timing-metrics');
    if (!timingEl) return;
    // Hidden under document shell; only renders when Dev Mode is on (see applyDevModeVisibility).
    const docActive = document.getElementById('results')?.classList.contains('nn-doc');
    if (docActive && !document.getElementById('nn-doc-dev-toggle')?.checked) {
        return;
    }

    if (!answerPayload || typeof answerPayload !== 'object') {
        timingEl.classList.add('hidden');
        timingEl.style.display = 'none';
        timingEl.innerHTML = '';
        return;
    }

    const timingMetrics = answerPayload?.timingMetrics && typeof answerPayload.timingMetrics === 'object'
        ? answerPayload.timingMetrics
        : null;
    const stageEntries = Object.entries(timingMetrics?.stages_seconds || {})
        .filter(([, seconds]) => Number.isFinite(Number(seconds)))
        .sort((a, b) => Number(b[1]) - Number(a[1]));

    if (!timingMetrics || !stageEntries.length) {
        timingEl.innerHTML = `
            <div class="timing-title">Performance Timing</div>
            <div class="timing-inline">Timing data was not included in this response.</div>
            <div class="timing-inline">Run a fresh query (not a cached/similar-history result) to see stage timings.</div>
        `;
        timingEl.classList.remove('hidden');
        timingEl.style.display = 'block';
        return;
    }

    const isGoogleStage = (stageName) => String(stageName || '').includes('google');
    const splitStages = (entries) => {
        const newsnerd = [];
        const google = [];
        entries.forEach((entry) => {
            if (isGoogleStage(entry[0])) {
                google.push(entry);
            } else {
                newsnerd.push(entry);
            }
        });
        return { newsnerd, google };
    };

    const buildRowsHtml = (rows) => {
        if (!rows.length) {
            return `<div class="timing-empty">No timing rows.</div>`;
        }
        return rows
            .map(([stage, seconds]) => {
                return `<div class="timing-stage">${escapeHtml(stage)}</div><div class="timing-value">${escapeHtml(formatTimingSeconds(seconds))}</div>`;
            })
            .join('');
    };

    const buildLanguageRows = (items) => {
        if (!items.length) return `<div class="timing-empty">No per-language timing rows.</div>`;
        return items.map(([lang, details]) => {
            const secs = formatTimingSeconds(details?.elapsed_seconds);
            const count = Number.isFinite(Number(details?.collected_articles))
                ? `${Number(details.collected_articles)} articles`
                : 'articles --';
            return `<div class="timing-stage">${escapeHtml(lang)}</div><div class="timing-value">${escapeHtml(secs)} (${escapeHtml(count)})</div>`;
        }).join('');
    };

    const buildMiniRow = (label, value) => {
        return `<div class="timing-mini"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`;
    };

    const buildTranslationRows = (rows) => {
        const normalizedRows = (rows || []).filter(([, details]) => details && typeof details === 'object');
        if (!normalizedRows.length) {
            return `<div class="timing-empty">No translation timing rows.</div>`;
        }
        return normalizedRows.map(([label, details]) => {
            const secs = formatTimingSeconds(details?.seconds);
            const target = String(details?.target_language || '').trim();
            const attempted = details?.attempted === true;
            const translated = details?.translated === true;
            let status = '';
            if (Object.prototype.hasOwnProperty.call(details || {}, 'attempted')) {
                status = attempted
                    ? (translated ? 'translated' : 'not translated')
                    : 'not needed';
            } else if (Object.prototype.hasOwnProperty.call(details || {}, 'translated')) {
                status = translated ? 'translated' : 'not translated';
            }
            const suffixParts = [];
            if (target) suffixParts.push(`target: ${target}`);
            if (status) suffixParts.push(status);
            const suffix = suffixParts.length ? ` (${suffixParts.join(', ')})` : '';
            return `<div class="timing-stage">${escapeHtml(label)}</div><div class="timing-value">${escapeHtml(secs)}${escapeHtml(suffix)}</div>`;
        }).join('');
    };

    const buildAggregateRows = (entries, valueFormatter) => {
        const normalized = (entries || []).filter(([, details]) => details && typeof details === 'object');
        if (!normalized.length) {
            return `<div class="timing-empty">No rows.</div>`;
        }
        return normalized.map(([label, details]) => {
            const displayValue = valueFormatter ? valueFormatter(details) : formatTimingSeconds(details?.seconds);
            return `<div class="timing-stage">${escapeHtml(label)}</div><div class="timing-value">${escapeHtml(displayValue)}</div>`;
        }).join('');
    };

    const totalSeconds = formatTimingSeconds(timingMetrics.total_seconds);
    const newsnerdLanguages = Object.entries(timingMetrics.languages?.newsnerd_collection || {});
    const googleLanguages = Object.entries(timingMetrics.languages?.google_news_collection || {});
    const newsnerdWorkerCount = Number(timingMetrics.parallel_workers?.newsnerd_language_workers || 0);
    const googleWorkerCount = Number(timingMetrics.parallel_workers?.google_news_language_workers || 0);
    const translationMetrics = timingMetrics.translation && typeof timingMetrics.translation === 'object'
        ? timingMetrics.translation
        : {};
    const pipelineCounts = timingMetrics.pipeline_counts && typeof timingMetrics.pipeline_counts === 'object'
        ? timingMetrics.pipeline_counts
        : {};
    const translationEstimates = timingMetrics.translation_estimates && typeof timingMetrics.translation_estimates === 'object'
        ? timingMetrics.translation_estimates
        : {};
    const translationAggregate = translationMetrics.aggregate && typeof translationMetrics.aggregate === 'object'
        ? translationMetrics.aggregate
        : {};
    const translationPairEntries = Object.entries(translationAggregate.by_pair || {})
        .sort((a, b) => Number((b[1] || {}).seconds || 0) - Number((a[1] || {}).seconds || 0));
    const translationSourceEntries = Object.entries(translationAggregate.by_source_language || {})
        .sort((a, b) => Number((b[1] || {}).seconds || 0) - Number((a[1] || {}).seconds || 0));
    const translationPhaseEntries = Object.entries(translationAggregate.by_phase || {})
        .sort((a, b) => Number((b[1] || {}).seconds || 0) - Number((a[1] || {}).seconds || 0));
    const translationPairRows = buildAggregateRows(
        translationPairEntries,
        (details) => `${formatTimingSeconds(details?.seconds)} (${Number(details?.calls || 0)} calls)`
    );
    const translationSourceRows = buildAggregateRows(
        translationSourceEntries,
        (details) => `${formatTimingSeconds(details?.seconds)} (${Number(details?.calls || 0)} calls)`
    );
    const translationPhaseRows = buildAggregateRows(
        translationPhaseEntries,
        (details) => `${formatTimingSeconds(details?.seconds)} (${Number(details?.calls || 0)} calls)`
    );

    const { newsnerd: newsnerdStages, google: googleStages } = splitStages(stageEntries);
    const newsnerdStageTotal = newsnerdStages.reduce((sum, [, secs]) => sum + Number(secs || 0), 0);
    const googleStageTotal = googleStages.reduce((sum, [, secs]) => sum + Number(secs || 0), 0);
    const commonStageRows = buildRowsHtml(stageEntries);
    const commonTranslationRows = buildTranslationRows([
        ['Query -> English (relevance)', translationMetrics.query_for_relevance],
    ]);
    const newsnerdTranslationRows = buildTranslationRows([
        ['Synthesis -> Presentation language', translationMetrics.newsnerd_output],
        ['No-articles message -> Presentation language', translationMetrics.no_articles_output],
    ]);
    const googleTranslationRows = buildTranslationRows([
        ['Google synthesis -> Presentation language', translationMetrics.google_news_output],
    ]);

    timingEl.innerHTML = `
        <div class="timing-shell">
            <div class="timing-title">Performance Timing</div>
            <div class="timing-total-line">Total runtime: <strong>${escapeHtml(totalSeconds)}</strong></div>
            <div class="timing-common">
                <div class="timing-subtitle">Common Stats</div>
                <div class="timing-mini-grid timing-mini-grid-common">
                    ${buildMiniRow('NewsNerd workers', newsnerdWorkerCount || '--')}
                    ${buildMiniRow('Google workers', googleWorkerCount || '--')}
                    ${buildMiniRow('NewsNerd subtotal', formatTimingSeconds(newsnerdStageTotal))}
                    ${buildMiniRow('Google subtotal', formatTimingSeconds(googleStageTotal))}
                </div>
                <div class="timing-subtitle">Translation</div>
                <div class="timing-grid">${commonTranslationRows}</div>
                <div class="timing-subtitle">Translation by Language Pair</div>
                <div class="timing-grid">${translationPairRows}</div>
                <div class="timing-subtitle">Translation by Source Language</div>
                <div class="timing-grid">${translationSourceRows}</div>
                <div class="timing-subtitle">Translation by Pipeline Phase</div>
                <div class="timing-grid">${translationPhaseRows}</div>
                <div class="timing-subtitle">Pipeline Counts</div>
                <div class="timing-mini-grid timing-mini-grid-common">
                    ${buildMiniRow('Retrieved', Number(pipelineCounts.retrieved_count || 0))}
                    ${buildMiniRow('Kept after prefilter', Number(pipelineCounts.kept_after_prefilter_count || 0))}
                    ${buildMiniRow('Dropped after prefilter', Number(pipelineCounts.dropped_after_prefilter_count || 0))}
                    ${buildMiniRow('Translated', Number(pipelineCounts.translated_count || 0))}
                    ${buildMiniRow('Summarized', Number(pipelineCounts.summarized_count || 0))}
                </div>
                <div class="timing-subtitle">Translation Saved (Estimate)</div>
                <div class="timing-mini-grid timing-mini-grid-common">
                    ${buildMiniRow('Dropped pre-translation', Number(translationEstimates.pretranslation_dropped_article_count || 0))}
                    ${buildMiniRow('Saved translation calls', Number(translationEstimates.estimated_saved_translation_calls || 0))}
                    ${buildMiniRow('Saved translation time', formatTimingSeconds(translationEstimates.estimated_saved_translation_seconds || 0))}
                </div>
                <div class="timing-subtitle">Combined Stage Breakdown</div>
                <div class="timing-grid">${commonStageRows}</div>
            </div>
            <div class="timing-results-content">
                <div class="timing-panel">
                    <div class="timing-panel-heading">NewsNerd Synthesis Stats</div>
                    <div class="timing-mini-grid">
                        ${buildMiniRow('Workers', newsnerdWorkerCount || '--')}
                        ${buildMiniRow('Stage subtotal', formatTimingSeconds(newsnerdStageTotal))}
                    </div>
                    <div class="timing-subtitle">Stages</div>
                    <div class="timing-grid">${buildRowsHtml(newsnerdStages)}</div>
                    <div class="timing-subtitle">Translation</div>
                    <div class="timing-grid">${newsnerdTranslationRows}</div>
                    <div class="timing-subtitle">Per-language collection</div>
                    <div class="timing-grid">${buildLanguageRows(newsnerdLanguages)}</div>
                </div>
                <div class="timing-panel">
                    <div class="timing-panel-heading">Google News Synthesis Stats</div>
                    <div class="timing-mini-grid">
                        ${buildMiniRow('Workers', googleWorkerCount || '--')}
                        ${buildMiniRow('Stage subtotal', formatTimingSeconds(googleStageTotal))}
                    </div>
                    <div class="timing-subtitle">Stages</div>
                    <div class="timing-grid">${buildRowsHtml(googleStages)}</div>
                    <div class="timing-subtitle">Translation</div>
                    <div class="timing-grid">${googleTranslationRows}</div>
                    <div class="timing-subtitle">Per-language collection</div>
                    <div class="timing-grid">${buildLanguageRows(googleLanguages)}</div>
                </div>
            </div>
        </div>
    `;
    timingEl.classList.remove('hidden');
    timingEl.style.display = 'block';
}

const getAnswer = async (question) => {
    const storedAnswer = localStorage.getItem('generatedAnswer');
    if (!storedAnswer) {
        return null;
    }

    let parsedAnswer;
    try {
        parsedAnswer = JSON.parse(storedAnswer);
    } catch (error) {
        console.error('Error parsing generatedAnswer payload:', error);
        return null;
    }

    const output = String(parsedAnswer.end_output || '');
    const knowledgeOnly = parsedAnswer.is_knowledge_based === true && parsedAnswer.knowledge_query === question;
    const citations_obj = knowledgeOnly ? [] : (Array.isArray(parsedAnswer.citations_obj) ? parsedAnswer.citations_obj : []);
    const headline_top_words = Array.isArray(parsedAnswer.headline_top_words) ? parsedAnswer.headline_top_words : [];
    const timing_metrics = parsedAnswer.timing_metrics && typeof parsedAnswer.timing_metrics === 'object'
        ? parsedAnswer.timing_metrics
        : null;
    const google_news_output_raw = knowledgeOnly ? '' : String(parsedAnswer.google_news_end_output || '').trim();
    const google_news_citations_obj = knowledgeOnly ? [] : (Array.isArray(parsedAnswer.google_news_citations_obj)
        ? parsedAnswer.google_news_citations_obj
        : []);
    const featured_article_image = !knowledgeOnly && parsedAnswer.featured_article_image && typeof parsedAnswer.featured_article_image === 'object'
        ? parsedAnswer.featured_article_image
        : null;
    const google_news_featured_article_image = parsedAnswer.google_news_featured_article_image && typeof parsedAnswer.google_news_featured_article_image === 'object'
        ? parsedAnswer.google_news_featured_article_image
        : null;

    const legacySplit = extractLegacyGoogleSection(output);
    const outputForMainSection = google_news_output_raw ? output : legacySplit.mainOutput;
    const googleOutputEffective = google_news_output_raw || legacySplit.googleOutput;
    // An absent supplemental answer has no supplemental citations. Reusing
    // primary citations here doubles article counts and invents coverage.
    const googleCitationSource = google_news_output_raw && google_news_citations_obj.length
        ? google_news_citations_obj
        : [];

    const splitMain = splitOutputAndReferences(outputForMainSection, citations_obj);
    let mainContent = String(splitMain.mainContent || '');
    let referencesContent = String(splitMain.referencesContent || '');

    let disclaimer = '';
    if (referencesContent) {
        const disclaimerPatterns = [
            /\*\*Disclaimer:\*\*.*$/m,
            /Disclaimer:.*$/m,
            /\*\*Disclaimer\*\*.*$/m,
            /Note:.*$/m
        ];
        for (const pattern of disclaimerPatterns) {
            const disclaimerMatch = referencesContent.match(pattern);
            if (disclaimerMatch) {
                disclaimer = disclaimerMatch[0];
                referencesContent = referencesContent.replace(pattern, '').trim();
                break;
            }
        }
    }

    mainContent = mainContent.replace(/(^|\n)(\d+)\.\s/g, '\n\n$2. ');
    if (disclaimer) {
        mainContent += `\n\n${disclaimer}`;
    }

    referenceResultId = NewsReferenceSnapshots.save(localStorage, citations_obj, googleCitationSource);
    if (referenceResultId) localStorage.setItem('referenceResultId', referenceResultId);
    else localStorage.removeItem('referenceResultId');

    localStorage.setItem('rawOutput', outputForMainSection);
    setAnswerQuestionContext(question || document.getElementById('question')?.value || '');
    localStorage.setItem('referencesContent', referencesContent);
    localStorage.setItem('referenceObject', JSON.stringify(citations_obj));
    localStorage.setItem('citations', JSON.stringify(citations_obj));
    localStorage.setItem('allArticles', JSON.stringify(citations_obj));
    localStorage.setItem('headlineTopWords', JSON.stringify(headline_top_words));

    const inferredTopWords = Array.isArray(citations_obj)
        ? computeTopWordsFromTitles(
            citations_obj.map((citation) => {
                if (!citation) return '';
                if (typeof citation === 'string') return citation;
                return citation.title_original || citation.title || '';
            }),
            5
        )
        : [];
    const directTopWords = headline_top_words.filter(Boolean).slice(0, 5);
    const fallbackTopWords = getTopHeadlineWords(5).map((item) => item.word).filter(Boolean);
    const resolvedTopWords = inferredTopWords.length ? inferredTopWords : (directTopWords.length ? directTopWords : fallbackTopWords);

    // REMOVED 2026-08-31 per Prof. Shasha's "quite a lot of redundancy"
    // feedback: the "Most common headline words" line was duplicating
    // information already shown in the live source panel (right sidebar)
    // and in the LLM's own prose (which routinely names the same
    // entities in its summary). Skipped for now. The top-words array is
    // still computed and exposed for the right-rail word cloud and the
    // PDF export. If the user later wants the SUMMARY to mention
    // top-words, do it in a way that doesn't repeat prose: e.g. as a
    // small one-line "Topics covered: X, Y, Z" eyebrow ABOVE the summary,
    // not as a body paragraph.
    if (false && resolvedTopWords.length) {
        const wordsLine = `Most common headline words: ${resolvedTopWords.join(', ')}`;
        const disclaimerMatch = mainContent.match(/\n\n(?:\*\*?Disclaimer|Disclaimer|Descargo de responsabilidad)/i);
        if (disclaimerMatch) {
            const insertAt = disclaimerMatch.index;
            mainContent = `${mainContent.slice(0, insertAt)}\n\n${wordsLine}${mainContent.slice(insertAt)}`;
        } else {
            mainContent += `\n\n${wordsLine}`;
        }
    }

    // De-duplicate near-identical sentences in the SUMMARY prose. The LLM
    // sometimes restates the same fact in slightly different words
    // (e.g. "the floods killed 50 people" and "50 people died in the
    // floods"). We use trigram-Jaccard similarity with a 0.55 threshold
    // — tight enough to keep genuine restatements ("X is the most cited
    // source. X has 12 articles in the corpus."), loose enough to drop
    // the duplicates a user actually notices. This is a lightweight
    // heuristic; the longer-term fix is a sentence-embedding cosine
    // dedup with a 0.88 threshold, but that needs an embedder and adds
    // latency. Trigram dedup runs in <1ms on a typical answer.
    mainContent = dedupSummarySentences(mainContent, 0.55);

    // Keep the model text raw here. Renderers escape it, then add citation chips.

    let googleMainContent = '';
    let googleReferencesContent = 'No references to be shown.';
    if (googleOutputEffective) {
        const splitGoogle = splitOutputAndReferences(googleOutputEffective, googleCitationSource);
        googleMainContent = cleanGoogleNewsMainContent(splitGoogle.mainContent || '');
        googleReferencesContent = splitGoogle.referencesContent || 'No references to be shown.';
    } else {
        googleMainContent = 'No Google News supplemental articles matched the selected recency window.';
        googleReferencesContent = 'No Google News references to show for this run.';
    }

    localStorage.setItem('googleNewsOutput', googleMainContent);
    localStorage.setItem('googleNewsReferencesContent', googleReferencesContent);
    localStorage.setItem('googleReferenceObject', JSON.stringify(googleCitationSource));
    localStorage.setItem('googleNewsCitations', JSON.stringify(googleCitationSource));
    localStorage.setItem('timingMetrics', JSON.stringify(timing_metrics || {}));

    return {
        mainContent,
        referencesContent,
        citationsObj: citations_obj,
        featuredArticleImage: featured_article_image,
        timingMetrics: timing_metrics,
        googleMainContent,
        googleReferencesContent,
        googleCitationsObj: googleCitationSource,
        googleFeaturedArticleImage: google_news_featured_article_image,
        isKnowledgeBased: knowledgeOnly,
    };
};

function updateGlassElementColors() {
    const bodyBgColor = window.getComputedStyle(document.body).backgroundColor;
    const root = document.documentElement;

    const rgbMatch = bodyBgColor.match(/rgb\((\d+),\s*(\d+),\s*(\d+)\)/);
    if (rgbMatch) {
        const r = parseInt(rgbMatch[1]);
        const g = parseInt(rgbMatch[2]);
        const b = parseInt(rgbMatch[3]);

        // Relative luminance — pick light or dark text for glass overlays.
        const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;

        const submitButtonColor = window.env?.FRONTEND_FLOW?.STYLES?.SUBMIT_BUTTON_BG || '#007bff';

        if (luminance < 0.5) {
            root.style.setProperty('--text-color', '#ffffff');
            root.style.setProperty('--border-color', 'rgba(255, 255, 255, 0.3)');
            root.style.setProperty('--accent-text-color', submitButtonColor);
            root.style.setProperty('--accent-border-color', submitButtonColor + '66');
        } else {
            root.style.setProperty('--text-color', '#1a202c');
            root.style.setProperty('--border-color', 'rgba(255, 255, 255, 0.2)');
            root.style.setProperty('--accent-text-color', submitButtonColor);
            root.style.setProperty('--accent-border-color', submitButtonColor + '4D');
        }
    }
}

function triggerSubmitAnimation() {
    const submitButton = document.getElementById('submit');
    
    submitButton.classList.add('submitting');

    setTimeout(() => {
        submitButton.classList.remove('submitting');
        submitButton.style.backgroundColor = "#ccc";  // Grey out button
        submitButton.style.cursor = "not-allowed";
    }, 600);
}

document.getElementById('submit').addEventListener('click', async (e) => {
    // Stop the click from bubbling to the document. Without this, the
    // backdrop click handler (initRefineBackdropClose) sees the
    // `nn-refine-open` class that onOpen just added + a click on a
    // target outside the modal, and immediately closes the modal
    // in the same tick. We use a simple stopPropagation here instead
    // of a time-based gate because the closure-scope of the gate
    // was unreliable (see HANDOFF §4.2 and §17 for the debug).
    e.stopPropagation();
    triggerSubmitAnimation();

    const question = document.getElementById('question').value.trim();
    if (!question) return;

    const answerElement = document.getElementById('output');
    const referencesElement = document.getElementById('references');
    const googleResultsElement = document.getElementById('google-news-results');
    const googleOutputElement = document.getElementById('google-output');
    const googleReferencesElement = document.getElementById('google-references');
    const resultsElement = document.getElementById('results');
    const generatePdfButton = document.getElementById('generate-pdf-button');

    resultsElement.style.display = 'none';
    if (googleResultsElement) {
        googleResultsElement.classList.add('hidden');
        googleResultsElement.style.display = 'none';
    }
    generatePdfButton.classList.add('hidden');
    activeGenerationToken += 1;
    clearAnswerStorage();

    answerElement.innerHTML = '';
    referencesElement.innerHTML = '';
    if (googleOutputElement) googleOutputElement.innerHTML = '';
    if (googleReferencesElement) googleReferencesElement.innerHTML = '';

    const similarCard = document.getElementById('similar-suggestions');
    if (similarCard) {
        similarCard.classList.add('hidden');
        similarCard.innerHTML = '';
        try { similarCard.style.display = 'none'; } catch (_) { /* non-fatal */ }
    }

    const recent = document.getElementById('recent-questions');
    if (recent) recent.classList.add('hidden');

    // Step 1: collapse the homepage chrome so the user sees the compact bar
    // and a clean canvas for the refine modal.
    enterSearchMode();

    // Step 2: populate the refine modal with the current question + filters.
    try { displaySearchStrategy(question); } catch (_) { /* non-fatal */ }

    // Step 3: open the refine modal as a centered overlay so the user can
    // review/adjust filters BEFORE the pipeline runs.
    if (typeof window.setRefineExpanded === 'function') {
        window.setRefineExpanded(true);
    } else {
        const section = document.getElementById('nn-refine');
        const toggle = document.getElementById('nn-refine-toggle');
        if (section) {
            section.classList.remove('hidden');
            section.removeAttribute('hidden');
            section.setAttribute('aria-expanded', 'true');
        }
        if (toggle) toggle.setAttribute('aria-expanded', 'true');
    }

    // The user now reviews filters and clicks "Run Search" inside the
    // modal — that's the actual handleProcessQuery path. We deliberately
    // do NOT start the pipeline here.
});

// Device-local saved answers only. This browser profile has no NewsNerd user
// accounts: a shared browser profile shares these records, and clearing site
// data or switching devices removes them. Never fetch another visitor's history.
const NN_LOCAL_HISTORY_KEY = 'newsnerd.localHistory.v1';
function readLocalHistory() {
    try {
        const value = JSON.parse(localStorage.getItem(NN_LOCAL_HISTORY_KEY) || '[]');
        return Array.isArray(value) ? value.filter(x => x && typeof x.question === 'string' && x.result && typeof x.result === 'object').slice(0, 20) : [];
    } catch (_) { return []; }
}
function citedArticleKeys(result) {
    const cited = [...(Array.isArray(result?.citations_obj) ? result.citations_obj : []),
                   ...(Array.isArray(result?.google_news_citations_obj) ? result.google_news_citations_obj : [])];
    return [...new Set(cited.map(c => String(c?.resolved_source_url || c?.url || '').trim()).filter(Boolean))].sort();
}
function saveLocalAnswer(result, question) {
    const q = String(question || document.getElementById('question')?.value || '').trim();
    if (!q || !result || !result.end_output) return;
    try {
        const list = readLocalHistory();
        const previous = list.find(x => x.question === q);
        const oldKeys = previous ? citedArticleKeys(previous.result) : [];
        const newKeys = citedArticleKeys(result);
        const changed = !!previous && JSON.stringify(oldKeys) !== JSON.stringify(newKeys);
        const kept = list.filter(x => x.question !== q);
        kept.unshift({ question:q, savedAt:new Date().toISOString(), result,
            previousSavedAt: previous?.savedAt || null,
            citedLinksChanged: changed });
        localStorage.setItem(NN_LOCAL_HISTORY_KEY, JSON.stringify(kept.slice(0, 20)));
        renderRecentQuestions();
    } catch (error) { console.warn('Browser storage unavailable; answer not saved', error); }
}
function removeLocalAnswer(index) {
    try {
        const list = readLocalHistory();
        const removed = list.splice(index, 1)[0];
        localStorage.setItem(NN_LOCAL_HISTORY_KEY, JSON.stringify(list));
        if (removed?.question === localStorage.getItem('answerQuestion')) clearAnswerStorage();
    } catch (_) { /* private browsing/storage disabled */ }
    renderRecentQuestions();
}
function renderRecentQuestions() {
    const container = document.getElementById('recent-questions');
    if (!container) return;
    const items = readLocalHistory();
    container.hidden = !items.length;
    container.classList.toggle('hidden', !items.length);
    container.replaceChildren();
    if (!items.length) return;
    const disclosure = document.createElement('details');
    disclosure.className = 'nn-history-disclosure';
    const summary = document.createElement('summary');
    summary.setAttribute('aria-label', `Open saved answers, ${items.length} saved`);
    summary.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4.5h14v15l-7-4-7 4v-15z"/><path d="M9 8h6M9 11h5"/></svg><span>Saved</span><span class="nn-library-count">' + items.length + '</span>';
    disclosure.appendChild(summary);
    const content = document.createElement('div');
    content.className = 'nn-history-content';
    disclosure.appendChild(content);
    container.appendChild(disclosure);
    const librarySlot = document.getElementById('nn-library-slot');
    if (librarySlot && container.parentElement !== librarySlot) librarySlot.appendChild(container);
    const heading = document.createElement('p');
    heading.className = 'nn-history-note';
    heading.textContent = 'Stored on this browser. Anyone using this browser profile can open them.';
    content.appendChild(heading);
    items.forEach((item, idx) => {
        const row = document.createElement('div'); row.className = 'nn-history-row';
        const open = document.createElement('button'); open.type='button'; open.className='recent-question-chip';
        open.textContent = item.question; open.title = 'Open saved answer';
        open.addEventListener('click', () => {
            localStorage.setItem('generatedAnswer', JSON.stringify(item.result));
            displayStoredAnswer(item.question);
        });
        const del = document.createElement('button'); del.type='button'; del.className='nn-history-delete';
        del.textContent='Delete'; del.setAttribute('aria-label', `Delete saved answer: ${item.question}`);
        del.addEventListener('click', () => { removeLocalAnswer(idx); container.querySelector('.nn-history-disclosure')?.setAttribute('open', ''); });
        row.append(open, del); content.appendChild(row);
        if (item.citedLinksChanged) {
            const note=document.createElement('p'); note.className='nn-history-change';
            note.textContent='Cited article links changed since the last run of this question. This does not prove the story changed.';
            content.appendChild(note);
        }
    });
    const clear = document.createElement('button'); clear.type='button'; clear.className='nn-history-clear';
    clear.textContent='Delete all saved answers';
    clear.addEventListener('click', () => {
        let confirmRow = content.querySelector('.nn-history-confirm');
        if (confirmRow) { confirmRow.remove(); return; }
        confirmRow = document.createElement('div'); confirmRow.className='nn-history-confirm';
        const text = document.createElement('span'); text.textContent='Delete every saved answer on this browser?';
        const yes = document.createElement('button'); yes.type='button'; yes.textContent='Delete all';
        yes.addEventListener('click', () => {
            try { localStorage.removeItem(NN_LOCAL_HISTORY_KEY); } catch (_) {}
            clearAnswerStorage(); renderRecentQuestions();
        });
        const no = document.createElement('button'); no.type='button'; no.textContent='Cancel';
        no.addEventListener('click', () => confirmRow.remove());
        confirmRow.append(text, yes, no); content.appendChild(confirmRow);
    });
    content.appendChild(clear);
    // Opening a saved answer should leave the library out of the reading path.
    document.querySelector('#results')?.addEventListener('click', () => { disclosure.open = false; }, { once:true });
}

function renderGoogleNewsSection(answerPayload) {
    // Legacy renderer — no-op when the new document shell is present.
    const legacyContainer = document.getElementById('google-news-results');
    if (legacyContainer && legacyContainer.hasAttribute('hidden')) return;
    const googleSection = legacyContainer;
    const googleOutputElement = document.getElementById('google-output');
    const googleReferencesElement = document.getElementById('google-references');
    if (!googleSection || !googleOutputElement || !googleReferencesElement) return;

    const googleMainContent = String(
        answerPayload?.googleMainContent || 'No Google News supplemental articles matched the selected recency window.'
    ).trim();

    googleSection.classList.remove('hidden');
    googleSection.style.display = 'block';
    const googleCitations = Array.isArray(answerPayload?.googleCitationsObj) ? answerPayload.googleCitationsObj : [];
    const googleNeedsPlaceholder = /no relevant articles|not enough information|no articles were available|no configured sources matched|no google news supplemental articles matched/i.test(googleMainContent);
    googleOutputElement.innerHTML = renderContentWithVisuals(
        addInlineCitationHyperlinks(formatText(googleMainContent), googleCitations, 'google'),
        googleCitations,
        {
            emptyState: googleNeedsPlaceholder,
            featuredArticle: answerPayload?.googleFeaturedArticleImage || null,
        }
    );

    const googleReferencesContent = String(
        answerPayload?.googleReferencesContent || localStorage.getItem('googleNewsReferencesContent') || 'No Google News references to show for this run.'
    ).trim();
    const googleReferenceObject = safeParseStoredArray(localStorage.getItem('googleReferenceObject'), 'google reference data');
    const formattedGoogleReferences = formatReferencesFromData(
        googleReferenceObject,
        googleReferencesContent,
        'Google News References:',
        'google'
    );

    if (window.referenceSection && window.referenceSection.visible) {
        googleReferencesElement.classList.remove('hidden');
        googleReferencesElement.style.display = 'block';
        googleReferencesElement.innerHTML = formattedGoogleReferences;
    } else {
        googleReferencesElement.classList.add('hidden');
        googleReferencesElement.style.display = 'none';
        googleReferencesElement.innerHTML = '';
    }
}

async function displayStoredAnswer(questionText) {
    try {
        const resultsElement = document.getElementById('results');
        resultsElement.classList.remove('hidden');
        resultsElement.classList.add('is-visible');
        resultsElement.style.display = 'block';

        if (questionText) {
            const questionInput = document.getElementById('question');
            if (questionInput) {
                questionInput.value = questionText;
            }
            setAnswerQuestionContext(questionText);
        }

        const answerPayload = await getAnswer(questionText || '');

        if (!answerPayload || !answerPayload.mainContent) {
            renderEmptyDocument('No stored answer found.');
            renderTimingMetrics(null);
            return;
        }

        renderAnswerDocument(answerPayload);
        // A knowledge-only fallback must stay visibly unsourced after reload
        // or after returning from Article Analysis. Do not present it as news.
        try {
            const stored = JSON.parse(localStorage.getItem('generatedAnswer') || '{}');
            if (stored.is_knowledge_based && stored.knowledge_query === questionText) {
                const evidenceSection = document.getElementById('nn-doc-evidence');
                if (evidenceSection) evidenceSection.hidden = true;
                const evidenceNav = document.querySelector('#nn-doc-toc a[href="#nn-doc-evidence"]');
                if (evidenceNav) { evidenceNav.hidden = true; evidenceNav.style.display = 'none'; }
                    const summaryNav = document.querySelector('#nn-doc-toc a[href="#nn-doc-summary"]');
                    if (summaryNav) summaryNav.classList.add('is-active');
                const sourcesRail = document.getElementById('nn-doc-sources');
                if (sourcesRail) sourcesRail.hidden = true;
                const summary = document.getElementById('nn-doc-summary-body');
                if (summary) {
                    summary.innerHTML = renderKnowledgeAnswer({
                        answer: stored.end_output,
                        caveat: stored.knowledge_caveat,
                        suggested_sources: stored.knowledge_sources,
                    }, questionText);
                    summary.hidden = false;
                }
            }
        } catch (_) { /* The normal answer remains available if storage is malformed. */ }
        // Timing metrics: hidden unless Dev Mode is on.
        applyDevModeVisibility();
        // Fetch related questions in the background.
        renderRelatedQuestions(questionText || document.getElementById('question')?.value || '');
    } catch (e) {
        console.error('Error displaying stored answer', e);
        renderEmptyDocument('Something went wrong displaying this answer.');
        renderTimingMetrics(null);
    }
}

function renderEmptyDocument(message) {
    const doc = document.getElementById('results');
    if (!doc) return;
    const summary = document.getElementById('nn-doc-summary-body');
    if (summary) summary.innerHTML = `<p class="nn-doc-empty">${escapeHtml(message)}</p>`;
}

function buildDocumentStats(answerPayload, citations) {
    const sourceSet = new Set();
    citations.forEach((c) => {
        if (!c || typeof c !== 'object') return;
        const s = (c.source || c.journal || '').trim();
        if (s) sourceSet.add(s);
    });
    const articleCount = citations.length;
    const publisherCount = sourceSet.size;
    const knowledgeOnly = answerPayload?.isKnowledgeBased === true;
    const readingTime = estimateReadingTime(answerPayload.mainContent);
    const trust = knowledgeOnly ? null : dominantTrustLabel(citations);
    return {
        heroLine: knowledgeOnly ? 'Unsourced knowledge answer' : [
            `${articleCount} article${articleCount === 1 ? '' : 's'}`,
            `${publisherCount || '—'} publisher${publisherCount === 1 ? '' : 's'}`,
            `${readingTime} read`,
        ].join(' · '),
        trust,
        publisherCount,
        advanced: buildAdvancedDetails(answerPayload, citations, sourceSet),
    };
}

function dominantTrustLabel(citations) {
    const tiers = (Array.isArray(citations) ? citations : []).filter(c => c && typeof c === 'object').map(c => trustBadgeFor(c).tier);
    if (!tiers.length) return null;
    const unique = [...new Set(tiers)];
    if (unique.length !== 1) return { tier: 'Mixed catalog labels', modifier: 'mixed' };
    const tier = unique[0];
    const modifier = tier === 'Very High' ? 'very-high' : tier === 'High' ? 'high' : tier === 'Unknown' ? 'unknown' : 'mixed';
    return { tier: `${tier} catalog label`, modifier };
}

function buildAdvancedDetails(answerPayload, citations, sourceSet) {
    const countrySet = new Set();
    citations.forEach((c) => {
        const s = (c.source || c.journal || '').trim();
        const country = detectCountryFromSource(s);
        if (country) countrySet.add(country);
    });
    const rows = [];
    if (answerPayload?.isKnowledgeBased) return rows;
    if (answerPayload?.timingMetrics?.total_seconds) {
        rows.push({ label: 'Synthesized in', value: `${answerPayload.timingMetrics.total_seconds.toFixed(1)} s` });
    }
    rows.push({ label: 'Articles', value: `${citations.length}` });
    rows.push({ label: 'Publishers', value: `${sourceSet.size || 0}` });
    // Publisher name patterns are not reliable geography; do not report inferred countries.
    const counts = answerPayload?.timingMetrics?.pipeline_counts || {};
    const count = (key) => Number.isInteger(counts[key]) && counts[key] >= 0 ? counts[key] : null;
    const retrieved = count('retrieved_count');
    const duplicateDropped = count('dropped_duplicate_count');
    const prefilterDropped = count('dropped_after_prefilter_count');
    const rejected = count('relevance_rejected_count');
    const depthLimited = count('limited_depth_count');
    const opinionWithheld = count('explicit_opinion_withheld_count');
    const googleOpinionWithheld = count('google_explicit_opinion_withheld_count');
    const screened = count('relevance_screened_count');
    if (retrieved !== null) rows.push({ label: 'Retrieved after URL/title dedupe', value: `${retrieved} publisher articles` });
    if (duplicateDropped !== null) rows.push({ label: 'Collapsed variants', value: `${duplicateDropped} same-story candidates` });
    if (screened !== null) rows.push({ label: 'Relevance screened after query-fit and cap', value: `${screened} publisher articles` });
    if (prefilterDropped !== null) rows.push({ label: 'Excluded before reading (query-fit)', value: `${prefilterDropped}` });
    if (rejected !== null) rows.push({ label: 'Not approved by classifier (off-topic or uncertain)', value: `${rejected}` });
    if (depthLimited !== null) rows.push({ label: 'Withheld: no full article text', value: `${depthLimited}` });
    if (opinionWithheld !== null && opinionWithheld > 0) rows.push({ label: 'Opinion withheld', value: `${opinionWithheld} explicitly marked opinion/editorial article${opinionWithheld === 1 ? '' : 's'} withheld from event synthesis` });
    if (googleOpinionWithheld !== null && googleOpinionWithheld > 0) rows.push({ label: 'Supplemental opinion withheld', value: `${googleOpinionWithheld} explicitly marked opinion/editorial article${googleOpinionWithheld === 1 ? '' : 's'}` });
    return rows;
}

const COUNTRY_HINTS = {
    'reuters': 'UK', 'bbc': 'UK', 'theguardian': 'UK', 'telegraph': 'UK', 'independent': 'UK',
    'apnews': 'US', 'ap': 'US', 'cnn': 'US', 'nytimes': 'US', 'washingtonpost': 'US', 'wsj': 'US',
    'foxnews': 'US', 'npr': 'US', 'bloomberg': 'US', 'cnbc': 'US', 'politico': 'US', 'axios': 'US',
    'elpais': 'ES', 'elmundo': 'ES', 'lavanguardia': 'ES', 'abc': 'ES',
    'lemonde': 'FR', 'lefigaro': 'FR', 'liberation': 'FR', 'france24': 'FR',
    'spiegel': 'DE', 'zeit': 'DE', 'bild': 'DE', 'welt': 'DE', 'handelsblatt': 'DE',
    'corriere': 'IT', 'repubblica': 'IT', 'lastampa': 'IT',
    'folha': 'BR', 'globo': 'BR', 'estadao': 'BR',
    'clarin': 'AR', 'lanacion': 'AR', 'infobae': 'AR',
    'toi': 'IN', 'timesofindia': 'IN', 'hindustantimes': 'IN', 'ndtv': 'IN', 'indiatoday': 'IN',
    'scmp': 'HK', 'chinadaily': 'CN', 'globaltimes': 'CN',
    'japantimes': 'JP', 'asahi': 'JP', 'mainichi': 'JP', 'nikkei': 'JP', 'kyodo': 'JP',
    'straitstimes': 'SG', 'channelnewsasia': 'SG',
    'kyivpost': 'UA', 'ukrinform': 'UA',
};

function detectCountryFromSource(name) {
    const key = String(name || '').toLowerCase().replace(/[^a-z]/g, '');
    if (!key) return null;
    for (const hint of Object.keys(COUNTRY_HINTS)) {
        if (key.includes(hint)) return COUNTRY_HINTS[hint];
    }
    return null;
}

function estimateReadingTime(text) {
    const words = String(text || '').trim().split(/\s+/).filter(Boolean).length;
    const minutes = Math.max(1, Math.round(words / 220));
    return `${minutes} min`;
}

function renderAnswerDocument(answerPayload) {
    const evidenceSection = document.getElementById('nn-doc-evidence');
    if (evidenceSection) evidenceSection.hidden = false;
    const evidenceNav = document.querySelector('#nn-doc-toc a[href="#nn-doc-evidence"]');
    if (evidenceNav) { evidenceNav.hidden = false; evidenceNav.style.display = ''; }
    const sourcesRail = document.getElementById('nn-doc-sources');
    if (sourcesRail) sourcesRail.hidden = false;
            const citations = Array.isArray(answerPayload.citationsObj) ? answerPayload.citationsObj : [];

    const questionEl = document.getElementById('nn-doc-question');
    const questionText = document.getElementById('question')?.value || document.getElementById('nn-question-context')?.textContent || '';
    if (questionEl) questionEl.textContent = questionText || 'Your question';

    // Stop the live "Discovering…" pulse — the answer is in.
    finalizeLiveSourcesPanel();

    const statsEl = document.getElementById('nn-doc-stats');
    if (statsEl) {
        const allCitations = [
            ...citations,
            ...(Array.isArray(answerPayload.googleCitationsObj) ? answerPayload.googleCitationsObj : []),
        ];
        const stats = buildDocumentStats(answerPayload, allCitations);
        const trustPill = stats.trust
            ? `<span class="nn-doc-trust-pill nn-doc-trust-pill--${escapeHtml(stats.trust.modifier)}">${escapeHtml(stats.trust.tier)}</span>`
            : '';
        const singlePublisherCaveat = !answerPayload?.isKnowledgeBased && allCitations.length && stats.publisherCount === 1
            ? '<p class="nn-doc-single-publisher">Only one publisher is cited. This answer does not show independent cross-publisher confirmation; verify important claims against the original article.</p>'
            : '';
        statsEl.innerHTML = `
            <div class="nn-doc-stats-hero">
                <span class="nn-doc-stats-line">${escapeHtml(stats.heroLine)}</span>
                ${trustPill}
            </div>
            ${singlePublisherCaveat}
            ${!answerPayload?.isKnowledgeBased && allCitations.length > 1 ? '<p class="nn-doc-cross-publisher-caveat">Several publishers are cited, but this does not show that each claim is independently confirmed. Open the cited articles and check the specific passage.</p>' : ''}
            <details class="nn-doc-stats-advanced">
                <summary>How this answer was assembled</summary>
                <dl class="nn-doc-stats-grid">
                    ${stats.advanced.map((r) => `<dt>${escapeHtml(r.label)}</dt><dd>${escapeHtml(r.value)}</dd>`).join('')}
                </dl>
            </details>
        `;
    }

    const heroEl = document.getElementById('nn-doc-hero');
    if (heroEl) {
        const heroHtml = buildArticleVisualStrip(citations, {
                    featuredArticle: answerPayload?.featuredArticleImage || null,
        });
        heroEl.innerHTML = heroHtml
            ? `<div class="nn-doc-hero-inner">${heroHtml}</div>`
            : '';
        heroEl.hidden = !heroHtml;
    }

    // Order matters: formatText runs before addInlineCitationHyperlinks so the
    // citation regex doesn't see asterisks inside `**[N]**` as markdown.
    const mainRaw = stripSynthesisLabel(answerPayload.mainContent || '');
    const mainFormatted = formatText(mainRaw);
    const mainWithCitations = addInlineCitationHyperlinks(mainFormatted, citations, 'main');
    const sections = extractDocumentSections(mainWithCitations, citations);

    const mainText = String(answerPayload?.mainContent || '').trim();
    const emptyResult = /no relevant articles|not enough information|no articles were available|no configured sources matched/i.test(mainText);
    // Also catch the "backend returned nothing" case (e.g. OPENAI key 401
    // makes the synthesis step return an empty string) and surface it
    // as a visible diagnostic rather than a blank SUMMARY pane.
    const synthesisFailed = !mainText;

    // Finalize the live pipeline checklist, then swap it for the real summary.
    try {
        if (typeof window.nnPipeline === 'object') {
            window.nnPipeline.finalize();
        }
    } catch (_) { /* non-fatal */ }

    // Summary — replace the skeleton with either the real answer, the
    // "no articles matched" empty state, or a synthesis-error diagnostic.
    let summaryHtml;
    if (synthesisFailed) {
        summaryHtml = '<div class="nn-doc-empty nn-doc-empty--error">' +
            '<strong>Synthesis failed.</strong> ' +
            'The search backend returned no answer for this run. ' +
            'Most often this is an invalid or missing ' +
            '<code>OPENAI_API_KEY</code> in the uvicorn shell — ' +
            'the live panel and source collection work, but the final ' +
            'synthesis needs a working key. Restart the backend with a ' +
            'fresh <code>sk-…</code> key and re-run the search.' +
            '</div>';
    } else if (emptyResult) {
        summaryHtml = buildNoArticlesEmptyState(answerPayload);
    } else {
        summaryHtml = sections.summaryHtml || '<p class="nn-doc-empty">No summary available.</p>';
    }
    if (typeof window.nnPipeline === 'object') {
        window.nnPipeline.revealSummary(summaryHtml);
    } else {
        const summaryBody = document.getElementById('nn-doc-summary-body');
        if (summaryBody) {
            summaryBody.innerHTML = summaryHtml;
            summaryBody.hidden = false;
        }
        const skel = document.getElementById('nn-doc-pipeline');
        if (skel) skel.hidden = true;
    }

    const findingsSection = document.getElementById('nn-doc-findings');
    const findingsBody = document.getElementById('nn-doc-findings-body');
    if (!emptyResult && sections.findingsHtml) {
        findingsBody.innerHTML = sections.findingsHtml;
        findingsSection.hidden = false;
    } else {
        findingsSection.hidden = true;
    }

    const timelineSection = document.getElementById('nn-doc-timeline');
    const timelineBody = document.getElementById('nn-doc-timeline-body');
    // A synthesized answer's date-looking bullet is not independently verified
    // as a story event. Show publication chronology only from cited metadata.
    const citedForChronology = [
        ...(Array.isArray(citations) ? citations.map(c => ({...c, _pool: 'NewsNerd'})) : []),
        ...(Array.isArray(answerPayload.googleCitationsObj) ? answerPayload.googleCitationsObj.map(c => ({...c, _pool: 'Google News supplemental'})) : []),
    ];
    const dated = citedForChronology.map(c => {
        const raw = String(c.date || c.publishedAt || '').trim();
        const iso = raw.match(/^\d{4}-\d{2}-\d{2}/);
        const date = iso ? iso[0] : '';
        const publisher = String(c.source || c.journal || '').trim();
        const title = String(c.title_original || c.title || '').trim();
        const language = String(c.source_language || '').trim().toLowerCase();
        return {date, publisher, title, language, pool:c._pool};
    }).filter(c => c.date && c.publisher && c.title).sort((a,b) => a.date.localeCompare(b.date) || a.publisher.localeCompare(b.publisher));
    // Events and publications are different clocks. Without article-grounded
    // event timestamps, do not render a synthetic "story timeline".
    if (!emptyResult && dated.length >= 2) {
        const languages = new Map();
        dated.forEach(c => {
            const key = c.language || 'not recorded';
            languages.set(key, (languages.get(key) || 0) + 1);
        });
        const languageText = [...languages].map(([lang,n]) => `${escapeHtml(lang)}: ${n}`).join(' · ');
        timelineBody.innerHTML = '<p class="nn-chronology-caveat">Publication dates of cited articles, not a verified timeline of events. Different publication dates or languages do not prove independent corroboration of a claim.</p>' +
          `<p class="nn-chronology-languages">Cited article languages: ${languageText}</p>` +
          '<ol class="nn-chronology-list">' + dated.map(c => `<li><time>${escapeHtml(c.date)}</time><div><strong>${escapeHtml(c.publisher)}</strong> · ${escapeHtml(c.language || 'language not recorded')} · ${escapeHtml(c.pool)}<br>${escapeHtml(c.title)}</div></li>`).join('') + '</ol>';
        timelineSection.querySelector('.nn-doc-section-title').textContent = 'Publication chronology';
        timelineSection.hidden = false;
    } else {
        timelineBody.innerHTML = '';
        timelineSection.hidden = true;
    }

    const evidenceBody = document.getElementById('nn-doc-evidence-body');
    if (evidenceBody) {
        evidenceBody.innerHTML = emptyResult ? '' : buildEvidenceCards(citations);
    }
    // Hide the EVIDENCE loading skeleton now that the real body content
    // is in (or we're showing the empty state). Mirrors revealSummary()
    // for the summary skeleton in pipeline.js.
    const evidenceSkel = document.getElementById('nn-doc-evidence-skel');
    if (evidenceSkel) evidenceSkel.hidden = true;

    const googleSection = document.getElementById('nn-doc-google');
    const googleBody = document.getElementById('nn-doc-google-body');
    if (answerPayload.googleMainContent && answerPayload.googleMainContent.trim() && !/^no google news supplemental/i.test(answerPayload.googleMainContent.trim())) {
        const googleClean = stripSynthesisLabel(answerPayload.googleMainContent);
        const googleHtml = renderContentWithVisuals(
            addInlineCitationHyperlinks(formatText(googleClean), Array.isArray(answerPayload.googleCitationsObj) ? answerPayload.googleCitationsObj : [], 'google'),
            Array.isArray(answerPayload.googleCitationsObj) ? answerPayload.googleCitationsObj : [],
            { featuredArticle: answerPayload?.googleFeaturedArticleImage || null }
        );
        googleBody.innerHTML = googleHtml;
        googleSection.hidden = false;
    } else {
        googleSection.hidden = true;
    }

    // Stable ref ids (n3, g7) so inline [N] pills can scroll to the right card.
    const newsnerdSidebarCitations = Array.isArray(citations) ? citations : [];
    const googleSidebarCitations = Array.isArray(answerPayload.googleCitationsObj)
        ? answerPayload.googleCitationsObj
        : [];
    const sidebarCitations = [
        ...newsnerdSidebarCitations.map((c, i) => ({ ...c, _refId: `n${i + 1}`, _refNum: i + 1, _refGroup: 'main' })),
        ...googleSidebarCitations.map((c, i) => ({ ...c, _refId: `g${i + 1}`, _refNum: i + 1, _refGroup: 'google' })),
    ];
    // Collected and screened counts come only from live source events. The
    // result payload provides a separate, deduplicated count of cited sources.
    const liveCount = document.getElementById('nn-pipeline-live-sources-count');
    const liveList = document.getElementById('nn-pipeline-live-sources-list');
    if (liveCount && liveList) {
        const seen = [...liveList.querySelectorAll('.nn-pipeline-live-source')];
        const screened = Number(window.nnPipeline?.screenedCount?.() || 0);
        const cited = new Set(sidebarCitations.map(item => String(item.resolved_source_url || item.url || item.source_url || ((item.source || '') + '|' + (item.title_original || item.title || ''))).trim().toLowerCase()).filter(Boolean)).size;
        liveCount.textContent = `${seen.length} collected · ${screened} screened · ${cited} cited`;
    }
    renderSourcesSidebar(sidebarCitations);
    const inlineRefCount = document.querySelectorAll('#nn-doc-summary-body .nn-doc-cite').length;
    if (inlineRefCount > 0) {
        const groups = document.querySelectorAll('#nn-doc-sources-list .nn-doc-source-group');
        groups.forEach((group) => {
            const refs = group.querySelectorAll('.nn-doc-ref-chip:not(.nn-doc-ref-chip--overflow)');
            const seen = new Set();
            refs.forEach((chip) => {
                const key = chip.getAttribute('data-ref');
                if (seen.has(key)) chip.remove(); else seen.add(key);
            });
        });
    }
    try {
        if (typeof clearLiveSourcesPanel === 'function') clearLiveSourcesPanel();
    } catch (_) { /* non-fatal */ }
    try {
        if (typeof window.nnPipeline === 'object') {
            window.nnPipeline.revealSources(sidebarCitations);
        }
    } catch (_) { /* non-fatal */ }

    buildDocumentToc();
    setupReadingProgress();
    setupDocumentScrollSpy();

    try {
        document.getElementById('results').scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (_) { /* non-fatal */ }
}

// Strip the LLM's legacy "Synthesis in <language>" label.
function stripSynthesisLabel(text) {
    return String(text || '')
        .replace(/<strong>\s*Synthesis in [A-Za-zÀ-ž]+\s*<\/strong>\s*:?\s*(<br\s*\/?>\s*)*/gi, '')
        .replace(/^\s*#{1,4}\s*Synthesis in [A-Za-zÀ-ž]+\s*:?\s*$/gim, '')
        .replace(/^\s*Synthesis in [A-Za-zÀ-ž]+\s*:?\s*$/gim, '');
}

function extractDocumentSections(rawText, citations) {
    // rawText arrives with HTML already added by addInlineCitationHyperlinks.
    // We split it into:
    //   - summary: first 1-2 paragraphs
    //   - findings: any bullet/list items
    //   - timeline: bullets whose text mentions a date pattern
    //   - evidence: the rest
    let text = String(rawText || '').trim();
    if (!text) return { summaryHtml: '', findingsHtml: '', timelineHtml: '', evidenceHtml: '' };

    text = stripSynthesisLabel(text);

    const paragraphs = text
        .replace(/<br\s*\/?>\s*<br\s*\/?>/gi, '\n\n')
        .split(/\n{2,}/)
        .map((p) => p.trim())
        .filter(Boolean);

    const headingSplit = splitByHeadings(paragraphs);
    if (headingSplit) return headingSplit;

    const summaryParas = [];
    const remainingParas = [];
    let summaryParasUsed = 0;
    for (const p of paragraphs) {
        const isBullet = /^\s*<li>|^[-*]\s+|^\d+\.\s+/i.test(p);
        const isColonFollowed = findingsFollow(p);
        // Citation chips carry metadata attributes that inflate HTML length.
        // Pick the summary by visible prose length, not serialized markup.
        const visibleLength = stripHtml(p).trim().length;
        if (!isBullet && !isColonFollowed && summaryParasUsed < 1 && visibleLength >= 80 && visibleLength <= 1200) {
            summaryParas.push(p);
            summaryParasUsed += 1;
            } else {
            remainingParas.push(p);
        }
    }

    const summaryHtml = summaryParas.length ? summaryParas.map(wrapParagraph).join('') : '';

    const findingItems = [];
    const evidenceParas = [];
    for (const p of remainingParas) {
        const lis = extractListItems(p);
        if (lis.length) {
            findingItems.push(...lis);
        } else if (findingsFollow(p)) {
            const tail = extractInlineBullets(p);
            if (tail.length) {
                findingItems.push(...tail.items);
                evidenceParas.push(tail.head);
        } else {
                evidenceParas.push(p);
            }
        } else {
            evidenceParas.push(p);
        }
    }

    let findingsHtml = '';
    if (findingItems.length) {
        findingsHtml = `<ul class="nn-doc-findings-list">${findingItems.map((it) => `<li class="nn-doc-finding">${it}</li>`).join('')}</ul>`;
    }

    let timelineHtml = '';
    const timelineItems = findingItems.filter((it) => DATE_REGEX.test(stripHtml(it)));
    if (timelineItems.length >= 2) {
        const grouped = groupTimelineItems(timelineItems);
        timelineHtml = `<ol class="nn-doc-timeline-list">${grouped.map((g) => `
            <li class="nn-doc-timeline-item">
                <div class="nn-doc-timeline-dot" aria-hidden="true"></div>
                <div class="nn-doc-timeline-content">${g.html}</div>
            </li>`).join('')}</ol>`;
    }

    const evidenceHtml = evidenceParas.length
        ? evidenceParas.map(wrapParagraph).join('')
        : '';

    return { summaryHtml, findingsHtml, timelineHtml, evidenceHtml };
}

// Section headings written by the news answer prompt (PR #8), e.g. "Key facts:".
// They render as labeled lists under Key findings. The model's own "Timeline" and
// the "Sources and timeline" block are not shown: the page already has a
// citation-date chronology and a sources panel, and model-written dates are unverified.
const NEWS_ANSWER_SECTIONS = {
    'key facts': 'Key facts',
    'what the sources agree on': 'What the sources agree on',
    'where reports differ': 'Where reports differ',
    'open questions': 'Open questions',
    'timeline': null,
    'sources and timeline': null,
};

function splitNewsAnswerSections(paragraphs) {
    const headingRe = /^(?:<strong>)?\s*(key facts|what the sources agree on|where reports differ|open questions|timeline|sources and timeline)\s*:?\s*(?:<\/strong>)?\s*:?\s*(?:<br\s*\/?>|\n)?([\s\S]*)$/i;
    if (!paragraphs.some((p) => headingRe.test(p))) return null;
    const summary = [];
    const groups = [];
    let current = null;
    for (const p of paragraphs) {
        const m = p.match(headingRe);
        if (m) {
            const label = NEWS_ANSWER_SECTIONS[m[1].toLowerCase()];
            current = label ? { label, items: [] } : { label: null, items: [] };
            if (label) groups.push(current);
            if (m[2] && m[2].trim()) current.items.push(...(extractListItems(m[2]).length ? extractListItems(m[2]) : [m[2].trim()]));
            continue;
        }
        if (!current) { summary.push(p); continue; }
        const items = extractListItems(p);
        current.items.push(...(items.length ? items : [p]));
    }
    const findingsHtml = groups.filter((g) => g.items.length).map((g) =>
        `<p class="nn-doc-paragraph"><strong>${escapeHtml(g.label)}</strong></p>` +
        `<ul class="nn-doc-findings-list">${g.items.map((it) => `<li class="nn-doc-finding">${it}</li>`).join('')}</ul>`
    ).join('');
    return { summaryHtml: summary.map(wrapParagraph).join(''), findingsHtml, timelineHtml: '', evidenceHtml: '' };
}

function splitByHeadings(paragraphs) {
    const newsSections = splitNewsAnswerSections(paragraphs);
    if (newsSections) return newsSections;
    const out = { summaryHtml: '', findingsHtml: '', timelineHtml: '', evidenceHtml: '' };
    let bucket = 'summary';
    const buckets = { summary: [], findings: [], timeline: [], evidence: [] };
    let foundHeading = false;
    for (const p of paragraphs) {
        const m = p.match(/^<strong>(summary|key findings|timeline|evidence|analysis|what we found)<\/strong>\s*:?\s*(.*)$/i)
              || p.match(/^#{1,4}\s*(summary|key findings|timeline|evidence|analysis|what we found)\s*:?\s*(.*)$/i);
        if (m) {
            const label = m[1].toLowerCase();
            bucket = ({ summary: 'summary', 'key findings': 'findings', timeline: 'timeline', evidence: 'evidence', analysis: 'evidence', 'what we found': 'findings' })[label] || 'evidence';
            if (m[2] && m[2].trim()) buckets[bucket].push(m[2].trim());
            foundHeading = true;
            continue;
        }
        buckets[bucket].push(p);
    }
    if (!foundHeading) return null;
    out.summaryHtml = buckets.summary.map(wrapParagraph).join('');
    if (buckets.findings.length) {
        const items = buckets.findings.flatMap(extractListItems);
        const all = items.length ? items : buckets.findings;
        out.findingsHtml = `<ul class="nn-doc-findings-list">${all.map((it) => `<li class="nn-doc-finding">${it}</li>`).join('')}</ul>`;
    }
    if (buckets.timeline.length) {
        const items = buckets.timeline.flatMap(extractListItems);
        const all = items.length ? items : buckets.timeline;
        out.timelineHtml = `<ol class="nn-doc-timeline-list">${all.map((it) => `
            <li class="nn-doc-timeline-item">
                <div class="nn-doc-timeline-dot" aria-hidden="true"></div>
                <div class="nn-doc-timeline-content">${it}</div>
            </li>`).join('')}</ol>`;
    }
    out.evidenceHtml = buckets.evidence.map(wrapParagraph).join('');
    return out;
}

const DATE_REGEX = /\b(today|yesterday|this (?:week|month|weekend)|last (?:week|month|night)|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:,\s*\d{4})?|\d{1,2}\/\d{1,2}(?:\/\d{2,4})?|\d{4}-\d{2}-\d{2}|\d+\s+(?:hours?|days?|weeks?|months?)\s+ago)\b/i;

function stripHtml(html) {
    return String(html || '').replace(/<[^>]+>/g, '');
}

function wrapParagraph(p) {
    const stripped = stripHtml(p).trim();
    if (!stripped) return '';
    if (/^<(strong|h[1-6]|ul|ol|li|blockquote|p|div)\b/i.test(p)) return p;
    return `<p class="nn-doc-paragraph">${p}</p>`;
}

function extractListItems(p) {
    const liMatches = [...String(p).matchAll(/<li[^>]*>([\s\S]*?)<\/li>/gi)].map((m) => m[1].trim()).filter(Boolean);
    if (liMatches.length) return liMatches;
    const lines = String(p).split(/\n|<br\s*\/?>/i);
    const items = [];
    for (const line of lines) {
        const m = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)$/);
        if (m && m[1].trim()) items.push(m[1].trim());
    }
    return items;
}

function findingsFollow(p) {
    return /(?:^|<br\s*\/?>)\s*[^<>\n]{3,60}:\s*(?:<br\s*\/?>|$)/i.test(p)
        && /^\s*[-*]\s+/m.test(stripHtml(p).split('\n').slice(1).join('\n'));
}

function extractInlineBullets(p) {
    const lines = String(p).split(/\n|<br\s*\/?>/i);
    let headLines = [];
    const items = [];
    let seenColon = false;
    for (const line of lines) {
        if (!seenColon && /:\s*$/.test(line)) {
            seenColon = true;
            headLines.push(line);
            continue;
        }
        if (!seenColon) {
            headLines.push(line);
            continue;
        }
        const m = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)$/);
        if (m && m[1].trim()) items.push(m[1].trim());
    }
    return { head: headLines.join('<br>'), items };
}

function groupTimelineItems(items) {
    // Try to extract a leading date label from each item; fall back to the first sentence.
    return items.map((it) => {
        const date = extractDateLabel(it) || '';
        const cleaned = date ? it.replace(date, '').trim().replace(/^[—–\-:,]\s*/, '') : it;
        return { html: date ? `<span class="nn-doc-timeline-date">${escapeHtml(date)}</span><span class="nn-doc-timeline-text">${cleaned}</span>` : `<span class="nn-doc-timeline-text">${it}</span>` };
    });
}

function extractDateLabel(html) {
    const text = stripHtml(html);
    const m = text.match(DATE_REGEX);
    return m ? m[0] : '';
}

function renderSourcesSidebar(citations) {
    const listEl = document.getElementById('nn-doc-sources-list');
    const countEl = document.getElementById('nn-doc-sources-count');
    const subEl = document.getElementById('nn-doc-sources-sub');
    if (!listEl) return;
    const items = (Array.isArray(citations) ? citations : []).filter((c) => c && typeof c === 'object');
    if (!items.length) {
        listEl.innerHTML = '<p class="nn-doc-empty">No sources available.</p>';
        if (countEl) countEl.textContent = '';
        if (subEl) subEl.textContent = '';
        return;
    }
    const unique = new Map();
    items.forEach((item) => {
        const rawUrl = String(item.resolved_source_url || item.url || item.source_url || '').trim();
        let canonical = rawUrl.toLowerCase();
        try {
            const u = new URL(rawUrl);
            u.hash = '';
            ['utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content', 'fbclid', 'gclid'].forEach((param) => u.searchParams.delete(param));
            canonical = `${u.origin.toLowerCase()}${u.pathname.replace(/\/$/, '').toLowerCase()}${u.search}`;
        } catch (_) { /* Use the literal URL when parsing fails. */ }
        const key = canonical || `${String(item.source || '').toLowerCase()}|${String(item.title_original || item.title || '').toLowerCase()}`;
        // If the same story is present in both pools, keep the NewsNerd
        // reference. This avoids two cards pointing at the same publisher URL.
        if (!unique.has(key) || (unique.get(key)._refGroup === 'google' && item._refGroup === 'main')) unique.set(key, item);
    });
    const distinctItems = Array.from(unique.values());
    if (countEl) countEl.textContent = `${distinctItems.length}`;
    const groups = new Map();
    distinctItems.forEach((c, idx) => {
        const key = (c.source || c.journal || 'Source').trim();
        if (!groups.has(key)) groups.set(key, []);
        if (typeof c._refNum !== 'number') {
            c._refNum = idx + 1;
            c._refId = c._refId || `s${idx + 1}`;
            c._refGroup = c._refGroup || 'main';
        }
        groups.get(key).push({ citation: c, refNumber: c._refNum });
    });
    if (subEl) {
        const publisherCount = groups.size;
        const articleCount = distinctItems.length;
        const pluralP = publisherCount === 1 ? 'publisher' : 'publishers';
        const pluralA = articleCount === 1 ? 'article' : 'articles';
        subEl.innerHTML =
            `<span class="nn-doc-sources-sub-pill"><span class="nn-doc-sources-sub-dot"></span>${publisherCount} ${pluralP}</span>` +
            `<span class="nn-doc-sources-sub-sep">·</span>` +
            `<span>${articleCount} ${pluralA}</span>`;
    }
    listEl.innerHTML = Array.from(groups.entries()).map(([source, group]) => renderSourceGroup(source, group)).join('');
    listEl.hidden = false;
    listEl.scrollTop = 0;

    listEl.querySelectorAll('.nn-doc-source-group').forEach((el) => {
        const head = el.querySelector('.nn-doc-source-group-head');
        if (!head) return;
        head.addEventListener('click', (ev) => {
            // Skip clicks bubbling up from the refs overflow button.
            if (ev.target && ev.target.closest('[data-action="toggle-refs"]')) return;
            el.classList.toggle('is-expanded');
        });
    });

    // "+N" overflow chip toggles chip visibility inside the group head.
    listEl.querySelectorAll('[data-action="toggle-refs"]').forEach((btn) => {
        btn.addEventListener('click', (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            const refs = btn.closest('.nn-doc-source-group-refs');
            if (!refs) return;
            const isOpen = refs.classList.toggle('is-expanded');
            const total = Number(refs.getAttribute('data-refs-total') || 0);
            const shown = Number(btn.dataset.shown || 10);
            const overflow = Math.max(total - shown, 0);
            btn.textContent = isOpen ? '−' : `+${overflow}`;
            btn.setAttribute('title', isOpen ? 'Collapse references' : `Show all ${total} references`);
        });
    });
    listEl.querySelectorAll('.nn-doc-source[data-href]').forEach((el) => {
        el.addEventListener('click', (e) => {
            e.stopPropagation();
            const url = el.getAttribute('data-analysis');
            if (url) { sessionStorage.setItem('nn-return-from-analysis', '1'); window.location.assign(url); }
        });
    });

    // Inline [N] pills: click scrolls + pulses the matching card.
    document.querySelectorAll('.nn-doc-cite').forEach((pill) => {
        pill.addEventListener('click', (e) => {
            e.preventDefault();
            const refId = pill.getAttribute('data-ref-id') || '';
            if (!refId) return;
            const card = listEl.querySelector(`.nn-doc-source[data-ref-id="${cssEscape(refId)}"]`);
            if (!card) return;
            // If the card lives inside a collapsed group, expand it first.
            const group = card.closest('.nn-doc-source-group');
            if (group && !group.classList.contains('is-expanded')) {
                group.classList.add('is-expanded');
            }
            try { card.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }
            catch (_) { /* non-fatal */ }
            card.classList.remove('is-pulse');
            void card.offsetWidth;
            card.classList.add('is-pulse');
            setTimeout(() => card.classList.remove('is-pulse'), 2400);
        });
        pill.addEventListener('mouseenter', () => {
            const refId = pill.getAttribute('data-ref-id') || '';
            if (!refId) return;
            const card = listEl.querySelector(`.nn-doc-source[data-ref-id="${cssEscape(refId)}"]`);
            if (card) {
                card.classList.add('is-hover');
                const group = card.closest('.nn-doc-source-group');
                if (group && !group.classList.contains('is-expanded')) {
                    group.classList.add('is-hover-expand');
                }
            }
        });
        pill.addEventListener('mouseleave', () => {
            clearCitationHover(listEl);
        });
    });

    listEl.querySelectorAll('.nn-doc-source[data-ref-id]').forEach((card) => {
        card.addEventListener('mouseenter', () => {
            const refId = card.getAttribute('data-ref-id') || '';
            if (!refId) return;
            document.querySelectorAll(`.nn-doc-cite[data-ref-id="${cssEscape(refId)}"]`).forEach((pill) => {
                pill.classList.add('is-hover');
            });
        });
        card.addEventListener('mouseleave', () => {
            document.querySelectorAll('.nn-doc-cite.is-hover').forEach((pill) => pill.classList.remove('is-hover'));
        });
    });
}

function clearCitationHover(listEl) {
    if (listEl) {
        listEl.querySelectorAll('.nn-doc-source.is-hover').forEach((el) => el.classList.remove('is-hover'));
        listEl.querySelectorAll('.nn-doc-source-group.is-hover-expand').forEach((el) => el.classList.remove('is-hover-expand'));
    }
    document.querySelectorAll('.nn-doc-cite.is-hover').forEach((el) => el.classList.remove('is-hover'));
}

// CSS.escape polyfill (older Safari) for refIds like "n3" / "g7".
function cssEscape(value) {
    if (typeof window !== 'undefined' && typeof window.CSS && typeof window.CSS.escape === 'function') {
        return window.CSS.escape(value);
    }
    return String(value).replace(/[^a-zA-Z0-9_-]/g, (c) => `\\${c}`);
}

function renderSourceGroup(source, group) {
    const first = group[0]?.citation;
    const trust = trustBadgeFor(first);
    const gn = groundNewsRating(first);
    const articles = group.map((g) => {
        const c = g.citation;
        const date = c.date ? formatRelativeDate(c.date) : '';
        const title = c.title_original || c.title || c.url || '';
        const url = c.url || c.resolved_source_url || c.source_url || '#';
        const relevance = (typeof c.relevance_score === 'number') ? `${Math.round(c.relevance_score * 100)}%` : '';
        const refId = c._refId || '';
        const refNum = c._refNum || g.refNumber || '';
        const groupTag = c._refGroup || 'main';
        const poolLabel = groupTag === 'google' ? 'Google News supplemental' : 'NewsNerd';
        // Include this answer's snapshot id (PR #9): without &result= the
        // reference page fails closed with "snapshot unavailable".
        const analysisUrl = `reference.html?ref=${encodeURIComponent(String(Number(refNum) - 1))}&group=${encodeURIComponent(groupTag)}${referenceResultId ? `&result=${encodeURIComponent(referenceResultId)}` : ''}`;
        const access = String(c.content_access || '').toLowerCase();
        const depth = access === 'full_text' ? 'Article text fetched' : access === 'headline_lead_only' ? 'Headline + lead only' : 'Reading depth unknown';
        return `
            <button type="button" class="nn-doc-source" aria-label="Analyze reference ${escapeHtml(String(refNum))}: ${escapeHtml(title)}" data-href="${escapeHtml(url)}" data-analysis="${escapeHtml(analysisUrl)}" data-ref-id="${escapeHtml(refId)}" data-ref-num="${escapeHtml(String(refNum))}" data-ref-group="${escapeHtml(groupTag)}">
                <span class="nn-doc-source-ref" aria-label="Reference ${escapeHtml(String(refNum))}">${escapeHtml(String(refNum))}</span>
                <span class="nn-doc-source-body">
                    <span class="nn-doc-source-title">${escapeHtml(title)}</span>
                    <span class="nn-doc-source-foot">
                        ${date ? `<span class="nn-doc-source-date">
                            <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>
                            ${escapeHtml(date)}
                        </span>` : ''}
                        ${relevance ? `<span class="nn-doc-source-relevance">${escapeHtml(relevance)} relevance</span>` : ''}
                        <span class="nn-doc-source-pool">${poolLabel}</span>
                        <span class="nn-doc-source-depth" title="Reading depth, not claim verification">${escapeHtml(depth)}</span>
                        <span class="nn-doc-source-analysis">Analyze</span><span class="nn-doc-source-open">
                            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8"/></svg>
                        </span>
                    </span>
                </span>
            </button>`;
    }).join('');
    const count = group.length;
    const refSummary = group.map((g) => g.citation._refNum || g.refNumber).join(', ');
    const initials = publisherInitials(source);
    const avatarTone = publisherAvatarTone(source);
    const tierLabel = trust.tier;
    return `
        <div class="nn-doc-source-group" data-tier="${trust.modifier}">
            <button type="button" class="nn-doc-source-group-head" aria-expanded="false">
                <span class="nn-doc-source-group-text">
                    <span class="nn-doc-source-group-row">
                        <span class="nn-doc-source-group-name">${escapeHtml(source)}</span>
                        <span class="nn-doc-source-group-caret" aria-hidden="true">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>
                        </span>
                    </span>
                    <span class="nn-doc-source-group-meta">
                        ${(() => {
                            // Show up to 10 chips; rest stay in DOM and toggle in.
                            const MAX_VISIBLE = 10;
                            const refs = group.map((g) => ({ num: String(g.citation._refNum || g.refNumber), ref: g }));
                            const visible = refs.slice(0, MAX_VISIBLE);
                            const overflow = refs.length - visible.length;
                            const renderChip = (r, extraClass) => `<span class="nn-doc-ref-chip ${extraClass || ''}" title="Reference ${escapeHtml(r.num)}" data-ref="${escapeHtml(r.num)}">${escapeHtml(r.num)}</span>`;
                            const chipsHtml = visible.map((r) => renderChip(r, '')).join('');
                            const hiddenHtml = overflow > 0
                                ? refs.slice(MAX_VISIBLE).map((r) => renderChip(r, 'nn-doc-ref-chip--hidden')).join('')
                                : '';
                            const overflowBtn = overflow > 0
                                ? `<span class="nn-doc-ref-chip nn-doc-ref-chip--overflow" role="button" tabindex="0" data-action="toggle-refs" data-shown="${visible.length}" title="Show all ${refs.length} references">+${overflow}</span>`
                                : '';
                            return `<span class="nn-doc-source-group-refs" data-refs-total="${refs.length}">${chipsHtml}${hiddenHtml}${overflowBtn}</span>`;
                        })()}
                        ${gn
                            ? `<span class="nn-doc-source-tier nn-doc-source-tier--${gn.modifier} nn-gn-rating" aria-label="${escapeHtml(gn.label)}">${escapeHtml(gn.label)}</span>`
                            : `<span class="nn-doc-source-tier nn-doc-source-tier--${trust.modifier}" aria-label="Source factuality rating: ${trust.aria}">${escapeHtml(tierLabel)} factuality</span>`}
                        <span class="nn-doc-source-group-count">${count} ${count === 1 ? 'article' : 'articles'}</span>
                    </span>
                </span>
            </button>
            <div class="nn-doc-source-group-body">${groundNewsCreditLink(gn)}${articles}</div>
        </div>`;
}

function publisherInitials(name) {
    const s = String(name || '').trim();
    if (!s) return '·';
    const cleaned = s.replace(/\([^)]*\)/g, '').replace(/news$/i, '').trim();
    const parts = cleaned.split(/[\s.\-_:]+/).filter(Boolean);
    if (parts.length === 0) return s.charAt(0).toUpperCase();
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0].charAt(0) + parts[1].charAt(0)).toUpperCase();
}

function publisherAvatarTone(name) {
    const s = String(name || '').toLowerCase();
    if (/(reuters|associated press|ap news|bbc|guardian|nytimes|nyt|washington post|economist|le monde|spiegel|nikkei|scmp|financial times|ft\.|bloomberg)/.test(s)) return 'emerald';
    if (/(cnn|politico|axios|the hill|usa today|time|newsweek|forbes|business insider|abc news|nbc news|espn|sky news|le figaro|corriere|folha|independent|sports illustrated)/.test(s)) return 'sky';
    if (/(google|bing|yahoo|duckduckgo)/.test(s)) return 'violet';
    if (/(blog|tribune|chronicle|herald|post|times|journal|gazette|today|wire)/.test(s)) return 'amber';
    return 'slate';
}

function renderSourceCard(citation, refNumber) {
    const title = citation.title_original || citation.title || citation.url || `Reference ${refNumber}`;
    const source = citation.source || citation.journal || 'Source';
    const url = citation.url || citation.resolved_source_url || citation.source_url || '#';
    const date = citation.date || '';
    const trust = trustBadgeFor(citation);
    const gn = groundNewsRating(citation);
    return `
        <button type="button" class="nn-doc-source" data-ref="${refNumber}">
            <span class="nn-doc-source-body">
                <span class="nn-doc-source-head">
                    <span class="nn-doc-source-title">${escapeHtml(source)}</span>
                    ${gn
                        ? `<span class="nn-doc-source-tier nn-doc-source-tier--${gn.modifier} nn-gn-rating">${escapeHtml(gn.label)}</span>`
                        : `<span class="nn-doc-source-tier nn-doc-source-tier--${trust.modifier}" aria-label="${trust.aria}">${escapeHtml(trust.tier)}</span>`}
                </span>
                <span class="nn-doc-source-meta">${escapeHtml(title)}</span>
                <span class="nn-doc-source-foot">
                    ${date ? `<span>${escapeHtml(formatRelativeDate(date))}</span>` : ''}
                    <span class="nn-doc-source-open">Open →</span>
                </span>
            </span>
            <span class="nn-doc-source-link-hidden" hidden>${escapeHtml(url)}</span>
        </button>
    `;
}

// Ground News publishes an outlet-level factuality rating. Show it with credit
// and a link to that outlet's Ground News page; outlets it does not rate keep
// the existing label ("Unknown factuality"). Bias is intentionally not shown.
const GROUND_NEWS_RATINGS = {
    'very high': 'very-high',
    'high': 'high',
    'mixed': 'mixed',
    'low': 'mixed',
    'very low': 'mixed',
};

function groundNewsRating(citation) {
    const gn = citation && typeof citation._groundnews === 'object' ? citation._groundnews : null;
    if (!gn) return null;
    const rating = String(gn.factuality || '').trim();
    const modifier = GROUND_NEWS_RATINGS[rating.toLowerCase()];
    if (!modifier) return null; // "Unknown", "Not Detected", empty
    let url = '';
    try {
        const parsed = new URL(String(gn.source_url || ''));
        if (parsed.protocol === 'https:' && /(^|\.)ground\.news$/i.test(parsed.hostname)) url = parsed.href;
    } catch (_) { /* no credit link */ }
    return { rating, modifier, url, label: `ground.news factuality rating: ${rating}` };
}

function groundNewsCreditLink(gn) {
    if (!gn || !gn.url) return '';
    return `<a class="nn-gn-credit" href="${escapeHtml(gn.url)}" target="_blank" rel="noopener noreferrer">Rating source: ground.news ↗</a>`;
}

function trustBadgeFor(citation) {
    // Source catalog labels are maintained internally and have no audited
    // per-publisher rating provenance. Never infer a tier from the name.
    const raw = String(citation?.source_factuality || citation?.factuality || '').toLowerCase().replace(/[\s-]+/g, '_');
    const tiers = {
        very_high: {tier:'Very High',modifier:'very-high'},
        high: {tier:'High',modifier:'high'},
        mixed: {tier:'Mixed',modifier:'mixed'},
        low: {tier:'Low',modifier:'mixed'},
        very_low: {tier:'Very Low',modifier:'mixed'},
        unknown: {tier:'Unknown',modifier:'mixed'}
    };
    const label = tiers[raw] || tiers.unknown;
    const modifier = raw in tiers ? label.modifier : 'unknown';
    return {...label, modifier, aria: `Internal publisher catalog label: ${label.tier}; not independently verified`};
}

function formatRelativeDate(dateStr) {
    const ts = Date.parse(dateStr);
    if (!Number.isFinite(ts)) return dateStr;
    const diffMs = Date.now() - ts;
    const mins = Math.round(diffMs / 60000);
    if (mins < 1) return 'just now';
    if (mins < 60) return `${mins} min ago`;
    const hours = Math.round(mins / 60);
    if (hours < 24) return `${hours} hr ago`;
    const days = Math.round(hours / 24);
    if (days < 30) return `${days} day${days === 1 ? '' : 's'} ago`;
    try {
        return new Date(ts).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
    } catch (_) { return dateStr; }
}

// Build the "Key Evidence" cards (capped at 6).
function buildEvidenceCards(citations) {
    const items = (Array.isArray(citations) ? citations : []).slice(0, 6);
    if (!items.length) return '';
    const cards = items.map((c, idx) => {
        const title = c.title_original || c.title || c.url || 'Untitled';
        const source = c.source || c.journal || 'Source';
        const date = c.date ? formatRelativeDate(c.date) : '';
        const trust = trustBadgeFor(c);
        const gn = groundNewsRating(c);
        const url = c.url || c.resolved_source_url || c.source_url || '#';
        const snippet = truncateSnippet(c.snippet || c.summary || c.description || c.title_original || c.title || '', 180);
        return `
            <article class="nn-doc-evidence-card">
                <header class="nn-doc-evidence-card-head">
                    <span class="nn-doc-evidence-card-source">${escapeHtml(source)}</span>
                    ${gn
                        ? (gn.url
                            ? `<a class="nn-doc-source-tier nn-doc-source-tier--${gn.modifier} nn-gn-rating" href="${escapeHtml(gn.url)}" target="_blank" rel="noopener noreferrer" title="Rating from ground.news">${escapeHtml(gn.label)}</a>`
                            : `<span class="nn-doc-source-tier nn-doc-source-tier--${gn.modifier} nn-gn-rating">${escapeHtml(gn.label)}</span>`)
                        : `<span class="nn-doc-source-tier nn-doc-source-tier--${trust.modifier}">${escapeHtml(trust.tier)}</span>`}
                </header>
                <h4 class="nn-doc-evidence-card-title">
                    <a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(title)}</a>
                </h4>
                ${snippet ? `<p class="nn-doc-evidence-card-snippet">${escapeHtml(snippet)}</p>` : ''}
                <footer class="nn-doc-evidence-card-foot">
                    ${date ? `<span>${escapeHtml(date)}</span>` : ''}
                    <a class="nn-doc-evidence-card-open" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">Open →</a>
                </footer>
            </article>`;
    }).join('');
    return `<div class="nn-doc-evidence-grid">${cards}</div>`;
}

function truncateSnippet(text, maxLen) {
    const clean = String(text || '').replace(/\s+/g, ' ').trim();
    if (clean.length <= maxLen) return clean;
    return `${clean.slice(0, maxLen - 1).trimEnd()}…`;
}

// TOC labels override the data-section attribute on each <section>.
const TOC_LABELS = {
    summary:  'Summary',
    findings: 'Key findings',
    timeline: 'Publications',
    evidence: 'Evidence',
    coverage: 'Coverage',
    google:   'Coverage',
    sources:  'Sources',
    related:  'Related',
};

function buildDocumentToc() {
    const tocEl = document.getElementById('nn-doc-toc');
    if (!tocEl) return;
    const sections = [...document.querySelectorAll('#results .nn-doc-section:not([hidden])')];
    if (!sections.length) {
        tocEl.hidden = true;
        tocEl.innerHTML = '';
        return;
    }
    tocEl.hidden = false;
    tocEl.innerHTML = '<nav class="nn-doc-toc-tabs" aria-label="On this page">' +
        sections.map((s) => {
            const key = s.dataset.section || s.id;
            const label = TOC_LABELS[key] || (s.querySelector('.nn-doc-section-title')?.textContent || s.id);
            return `<a class="nn-doc-toc-tab" href="#${s.id}" data-tab="${key}">${escapeHtml(label)}</a>`;
        }).join('') +
        '</nav>';
}

function setupReadingProgress() {
    const doc = document.getElementById('results');
    const bar = document.getElementById('nn-doc-progress-bar');
    if (!doc || !bar) return;
    if (doc.dataset.progressBound === 'true') return;
    doc.dataset.progressBound = 'true';
    const update = () => {
        const rect = doc.getBoundingClientRect();
        const total = doc.scrollHeight - window.innerHeight;
        const scrolled = Math.max(0, -rect.top);
        const pct = total > 0 ? Math.min(100, (scrolled / total) * 100) : 0;
        bar.style.width = `${pct}%`;
    };
    update();
    window.addEventListener('scroll', update, { passive: true });
    window.addEventListener('resize', update);
}

function setupDocumentScrollSpy() {
    const tocLinks = [...document.querySelectorAll('#nn-doc-toc a[href^="#"]')];
    if (!tocLinks.length) return;
    if (document.body.dataset.spyBound === 'true') return;
    document.body.dataset.spyBound = 'true';
    const sections = tocLinks.map((a) => document.querySelector(a.getAttribute('href'))).filter(Boolean);
    const onScroll = () => {
        const y = window.scrollY + 120;
        let active = sections[0];
        for (const s of sections) {
            if (s.offsetTop <= y) active = s;
        }
        const activeId = active?.hidden ? (sections.find((s) => !s.hidden)?.id || '') : (active?.id || '');
        tocLinks.forEach((a) => a.classList.toggle('is-active', !a.hidden && a.getAttribute('href') === '#' + activeId));
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
}

// Calm, never-ending circular scroll for the homepage question list.
function setupQuestionsCircularScroll() {
    const track = document.getElementById('nn-questions-track');
    const original = document.getElementById('nn-questions-list');
    if (!track || !original) return;
    if (track.dataset.initialized === 'true') return;
    track.dataset.initialized = 'true';

    const clone = original.cloneNode(true);
    clone.id = 'nn-questions-list-clone';
    clone.setAttribute('aria-hidden', 'true');
    clone.querySelectorAll('button').forEach((btn) => {
        btn.setAttribute('tabindex', '-1');
        btn.setAttribute('aria-hidden', 'true');
    });
    track.appendChild(clone);

    // ~2.4s per item, floored at 45s so small lists still feel slow.
    const items = original.querySelectorAll('.nn-questions-item').length;
    const seconds = Math.max(45, items * 2.4);
    track.style.setProperty('--nn-questions-duration', `${Math.round(seconds)}s`);

    requestAnimationFrame(() => {
        track.style.transform = '';
        track.classList.add('is-scrolling');
    });
}

// Click handler for the homepage question suggestions. Uses delegation
// so it works for both the original list and the cloned (auto-scrolling) copy.
function wireHomepageQuestionClicks() {
    const track = document.getElementById('nn-questions-track');
    if (!track || track.dataset.clickBound === 'true') return;
    track.dataset.clickBound = 'true';

    track.addEventListener('click', (e) => {
        const btn = e.target.closest('.nn-questions-item');
        if (!btn) return;
        // Ignore clicks on the decorative clone (we mark its buttons tabindex=-1
        // and aria-hidden=true, but defend in depth).
        if (btn.getAttribute('aria-hidden') === 'true') return;

        const topic = btn.dataset.topic || btn.textContent.trim();
        const input = document.getElementById('question');
        const submit = document.getElementById('submit');
        if (!input || !submit) return;

        input.value = topic;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.focus({ preventScroll: false });
        submit.click();
    });
}

/**
 * Friendly empty-state when the pipeline found zero usable articles.
 *
 *   • Headline explains what happened.
 *   • Suggested actions the user can take in one click.
 *   • Each button triggers a fresh search after relaxing the matching filter.
 */
function buildNoArticlesEmptyState(answerPayload) {
    // Surface the question so the user can see exactly what we searched for.
    // Then list the reasons and a few same-topic alternatives — not a random
    // dump of jargon.
    const question = (document.getElementById('question')?.value
        || document.getElementById('nn-question-context')?.textContent
        || '').trim() || 'your question';
    const suggestions = suggestRelatedQueries(question);

    const html = `
        <div class="nn-doc-empty-state">
            <h3 class="nn-doc-empty-title">No relevant evidence found</h3>
            <p class="nn-doc-empty-lede">
                We searched for <em>${escapeHtml(question)}</em> but the matched articles didn't line up with the request closely enough to summarize.
            </p>
            <div class="nn-doc-empty-reasons">
                <p class="nn-doc-empty-subtitle">Possible reasons</p>
                <ul>
                    <li>The search was too broad or too narrow.</li>
                    <li>Recent coverage is limited for this topic.</li>
                    <li>Sources were filtered out by your Reliability, Audience, or Freshness settings.</li>
                </ul>
            </div>
            ${suggestions.length ? `
            <div class="nn-doc-empty-suggestions">
                <p class="nn-doc-empty-subtitle">Try</p>
                <ul class="nn-doc-empty-suggestion-list">
                    ${suggestions.map((q) => `
                        <li>
                            <button type="button" class="nn-doc-empty-suggestion" data-query="${escapeHtml(q)}">
                                <span class="nn-doc-empty-suggestion-text">${escapeHtml(q)}</span>
                                <span class="nn-doc-empty-suggestion-arrow" aria-hidden="true">→</span>
                            </button>
                        </li>`).join('')}
                </ul>
            </div>` : ''}
            <div class="nn-doc-empty-foot">
                <button type="button" class="nn-doc-empty-action" data-relax="freshness">
                    <span class="nn-doc-empty-action-label">Broaden freshness</span>
                    <span class="nn-doc-empty-action-sub">Search up to 30 days back with the same question.</span>
                </button>
                <button type="button" class="nn-doc-empty-action" data-relax="audience">
                    <span class="nn-doc-empty-action-label">Lower audience floor</span>
                    <span class="nn-doc-empty-action-sub">Include local publishers with the same question.</span>
                </button>
                <button type="button" class="nn-doc-empty-refine" data-action="expand-refine">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                        <path d="M3 6h18M6 12h12M9 18h6"/>
                    </svg>
                    <span>Refine search</span>
                </button>
                <button type="button" class="nn-doc-empty-knowledge" data-action="knowledge-fallback">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                        <circle cx="12" cy="12" r="9"/>
                        <path d="M12 8v4"/>
                        <path d="M12 16h.01"/>
                    </svg>
                    <span>Get an unsourced knowledge answer</span>
                </button>
            </div>
        </div>
    `;
    queueMicrotask(() => wireNoArticlesEmptyState(answerPayload));
    return html;
}

// Backend fallback when no news sources matched the question. Posts the
// question to /knowledge_answer on the backend, which uses the same LLM
// the rest of the system uses to answer from its general knowledge, with
// a clear "not source-backed" caveat. Per Prof. Shasha's 2026-08-31
// feedback: returning an empty pane when the news search fails is the
// worst product behavior. Better to fall back to a knowledge answer with
// a visible "not source-backed" pill.
async function requestKnowledgeAnswer(userQuery) {
    const base = (typeof baseURL !== 'undefined' && baseURL)
        || (window.env && window.env.NEWSNERD_API_URL)
        || '';
    if (!base) {
        return { answer: '', caveat: 'Backend URL not configured.', suggested_sources: [] };
    }
    try {
        const res = await fetch(base + '/knowledge_answer', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ user_query: userQuery }),
        });
        if (!res.ok) {
            const errText = await res.text().catch(() => '');
            return { answer: '', caveat: 'Server returned ' + res.status + '. ' + errText, suggested_sources: [] };
        }
        return await res.json();
    } catch (e) {
        console.error('knowledge_answer request failed', e);
        return { answer: '', caveat: 'Network error: ' + (e && e.message ? e.message : 'unknown'), suggested_sources: [] };
    }
}

// Render a knowledge-based answer in place of the empty SUMMARY. Visually
// distinct: an amber "Knowledge-based answer" pill in the header, an
// italic caveat beneath the heading, the answer body, and a list of
// authoritative sources as clickable links.
function renderKnowledgeAnswer(payload, userQuery) {
    const safeAnswer = String(payload && payload.answer || '').trim();
    const safeCaveat = String(payload && payload.caveat || '').trim();
    const sources = Array.isArray(payload && payload.suggested_sources) ? payload.suggested_sources : [];
    if (!safeAnswer) {
        return '<div class="nn-doc-empty nn-doc-empty--error">' +
            '<strong>Knowledge answer unavailable.</strong> ' +
            escapeHtml(safeCaveat || 'The LLM could not generate a knowledge-based answer. Please try again, or use a different question.') +
            '</div>';
    }
    // Convert the LLM's markdown-ish output (headings + bullets) to HTML
    // using the existing formatText helper so links, bullets, and inline
    // emphasis render the same way as the source-backed SUMMARY.
    const formattedBody = formatText(safeAnswer);
    const sourcesHtml = sources.length
        ? '<div class="nn-doc-knowledge-sources">' +
            '<p class="nn-doc-knowledge-sources-title">Suggested reading (not used as evidence)</p>' +
            '<ul class="nn-doc-knowledge-sources-list">' +
                sources.map((s) => (
                    '<li class="nn-doc-knowledge-source-item">' +
                        '<a class="nn-doc-knowledge-source-link" href="' + escapeHtml(s.url) + '" target="_blank" rel="noopener noreferrer">' +
                            escapeHtml(s.name) +
                            '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3h7v7"/><path d="M21 3l-9 9"/></svg>' +
                        '</a>' +
                        '<span class="nn-doc-knowledge-source-why">' + escapeHtml(s.why || '') + '</span>' +
                    '</li>'
                )).join('') +
            '</ul>' +
          '</div>'
        : '';
    return (
        '<div class="nn-doc-knowledge">' +
            '<header class="nn-doc-knowledge-head">' +
                '<span class="nn-doc-knowledge-pill">Unsourced knowledge answer</span>' +
                (userQuery ? '<span class="nn-doc-knowledge-query">for <em>' + escapeHtml(userQuery) + '</em></span>' : '') +
            '</header>' +
            (safeCaveat ? '<p class="nn-doc-knowledge-caveat">' + escapeHtml(safeCaveat) + '</p>' : '') +
            '<div class="nn-doc-knowledge-body">' + formattedBody + '</div>' +
            sourcesHtml +
        '</div>'
    );
}

// Surface 3 related queries. Strip filler words, present noun-phrase variants.
function suggestRelatedQueries(question) {
    const cleaned = String(question || '').replace(/[?.!]+$/, '').trim();
    if (!cleaned) return [];
    const stop = new Set(['what', 'who', 'when', 'where', 'why', 'how', 'is', 'are', 'was', 'were', 'the', 'a', 'an', 'about', 'tell', 'me', 'on', 'in', 'of', 'for', 'to']);
    const tokens = cleaned.toLowerCase().split(/\s+/).filter((t) => t && !stop.has(t));
    const stem = tokens.slice(0, 3).join(' ');
    if (!stem) return [];
    return [
        `${stem} latest`,
        `${stem} explained`,
        `${stem} news today`,
    ];
}

function wireNoArticlesEmptyState(answerPayload) {
    const buttons = document.querySelectorAll('.nn-doc-empty-action');
    if (!buttons.length) return;
    const question = (document.getElementById('question')?.value
        || document.getElementById('nn-question-context')?.textContent
        || '').trim();
    if (!question) return;

    document.querySelectorAll('[data-action="expand-refine"]').forEach((btn) => {
        if (btn.dataset.bound === 'true') return;
        btn.dataset.bound = 'true';
        btn.addEventListener('click', (ev) => {
            ev.preventDefault();
            try {
                if (typeof window.nnRefine === 'object' && typeof window.nnRefine.open === 'function') {
                    window.nnRefine.open();
                } else {
                    const section = document.getElementById('nn-refine');
                    if (section) {
                        section.classList.remove('hidden');
                        section.removeAttribute('hidden');
                        section.setAttribute('aria-expanded', 'true');
                    }
                    const toggle = document.getElementById('nn-refine-toggle');
                    if (toggle) toggle.setAttribute('aria-expanded', 'true');
                }
                if (typeof window.displaySearchStrategy === 'function') {
                    const q = (document.getElementById('question')?.value || '').trim();
                    if (q) window.displaySearchStrategy(q);
                }
            } catch (_) { /* non-fatal */ }
        });
    });

    // Knowledge-based answer button. When clicked, POSTs the question
    // to /knowledge_answer and replaces the SUMMARY with a knowledge-mode
    // answer + caveat + authoritative source suggestions. The user can
    // still go back and try a refined search.
    document.querySelectorAll('[data-action="knowledge-fallback"]').forEach((btn) => {
        if (btn.dataset.bound === 'true') return;
        btn.dataset.bound = 'true';
        btn.addEventListener('click', async (ev) => {
            ev.preventDefault();
            const originalLabel = btn.querySelector('span')?.textContent || 'Get an unsourced knowledge answer';
            btn.disabled = true;
            btn.classList.add('is-loading');
            const spanEl = btn.querySelector('span');
            if (spanEl) spanEl.textContent = 'Thinking…';
            try {
                const payload = await requestKnowledgeAnswer(question);
                const html = renderKnowledgeAnswer(payload, question);
                const summaryBody = document.getElementById('nn-doc-summary-body');
                const summarySkel = document.getElementById('nn-doc-summary-skel');
                if (summarySkel) summarySkel.hidden = true;
                if (summaryBody) {
                    summaryBody.innerHTML = html;
                    summaryBody.hidden = false;
                    const evidenceSection = document.getElementById('nn-doc-evidence');
                    if (evidenceSection) evidenceSection.hidden = true;
                    const evidenceNav = document.querySelector('#nn-doc-toc a[href="#nn-doc-evidence"]');
                    if (evidenceNav) { evidenceNav.hidden = true; evidenceNav.style.display = 'none'; }
                    const summaryNav = document.querySelector('#nn-doc-toc a[href="#nn-doc-summary"]');
                    if (summaryNav) summaryNav.classList.add('is-active');
                    const sourcesRail = document.getElementById('nn-doc-sources');
                    if (sourcesRail) sourcesRail.hidden = true;
                    // Persist the knowledge answer in localStorage so the
                    // user sees the same content if they refresh.
                    try {
                        const existingRaw = localStorage.getItem('generatedAnswer');
                        const existing = existingRaw ? JSON.parse(existingRaw) : {};
                        const next = Object.assign({}, existing, {
                            end_output: (payload && payload.answer) || '',
                            is_knowledge_based: true,
                            knowledge_caveat: (payload && payload.caveat) || '',
                            knowledge_sources: (payload && payload.suggested_sources) || [],
                            knowledge_query: question,
                        });
                        localStorage.setItem('generatedAnswer', JSON.stringify(next));
                        const stats = document.getElementById('nn-doc-stats');
                        if (stats) {
                            stats.innerHTML = '<div class="nn-doc-stats-hero"><span class="nn-doc-stats-line">Unsourced knowledge answer</span></div>';
                        }
                    } catch (_) { /* non-fatal */ }
                }
                // Update the empty-state foot: the user has now seen a
                // knowledge answer, so swap the primary action to a "Try
                // a fresh search" button that scrolls to the top input.
                if (typeof window.exitSearchMode === 'function') {
                    // Don't exit — the user is still in the answer view,
                    // they just want the knowledge answer to be visible.
                }
            } catch (e) {
                console.error('knowledge-fallback click failed', e);
            } finally {
                btn.disabled = false;
                btn.classList.remove('is-loading');
                if (spanEl) spanEl.textContent = originalLabel;
            }
        });
    });

    function applyRelaxations(relax) {
        const currentQuestion = document.getElementById('question');
        if (currentQuestion) currentQuestion.value = question;
        try {
            // Rebuild the normal search controls, then choose the one filter to
            // relax. Starting runGeneration directly here bypasses normal cleanup
            // and loses the visible selection when the refine sheet is recreated.
            document.getElementById('submit')?.click();
            if (relax === 'audience') {
                const local = document.querySelector('#readership-min-daily-segmented button[data-value="local"]');
                if (!local) throw new Error('Audience control unavailable');
                local.click();
            } else {
                const month = document.querySelector('#news-recency-days-presets label[data-preset="month"]');
                const radio = month?.querySelector('input[type="radio"]');
                if (!radio) throw new Error('Freshness control unavailable');
                radio.checked = true;
                radio.dispatchEvent(new Event('change', { bubbles: true }));
            }
            document.getElementById('confirm-submit')?.click();
    } catch (e) {
            console.error('Failed to re-run with broader defaults:', e);
        }
    }

    buttons.forEach((btn) => {
        if (btn.dataset.bound === 'true') return;
        btn.dataset.bound = 'true';
        btn.addEventListener('click', () => {
            const kind = btn.getAttribute('data-relax') || 'all';
            applyRelaxations(kind);
        });
    });

    document.querySelectorAll('.nn-doc-empty-suggestion').forEach((btn) => {
        if (btn.dataset.bound === 'true') return;
        btn.dataset.bound = 'true';
        btn.addEventListener('click', () => {
            const q = btn.getAttribute('data-query') || '';
            if (!q) return;
            const input = document.getElementById('question');
            if (input) {
                input.value = q;
                input.dispatchEvent(new Event('input', { bubbles: true }));
            }
            try {
                enterSearchMode();
                if (typeof window.nnShowSearching === 'function') window.nnShowSearching(true);
                if (typeof window.nnPipeline === 'object') window.nnPipeline.start();
                window.__lastLiveStage = null;
                updatePipelineLiveView('understand');
                window.__lastLiveStage = 'understand';
            } catch (_) {}
            const submit = document.getElementById('submit');
            if (submit) submit.click();
        });
    });
}

async function renderRelatedQuestions(questionText) {
    const wrap = document.getElementById('nn-doc-related');
    const list = document.getElementById('nn-doc-related-list');
    if (!wrap || !list) return;
    if (!questionText || !questionText.trim()) {
        wrap.hidden = true;
        return;
    }
    try {
        const items = await fetchSimilarQuestions(questionText, 0.6, 4);
        if (!items.length) {
            wrap.hidden = true;
            return;
        }
        list.innerHTML = items.map((item) => {
            const text = (item.input_text || item.question || '').trim();
            if (!text) return '';
            return `<button type="button" class="nn-doc-related-item" data-q="${escapeHtml(text)}"><span>${escapeHtml(text)}</span><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="13 6 19 12 13 18"/></svg></button>`;
        }).join('');
        list.querySelectorAll('.nn-doc-related-item').forEach((el) => {
            el.addEventListener('click', () => {
                const q = el.dataset.q;
                const input = document.getElementById('question');
                if (input) input.value = q;
                if (typeof handleProcessQuery === 'function') {
                    handleProcessQuery(q);
                } else {
                    document.getElementById('submit')?.click();
                }
            });
        });
        wrap.hidden = false;
    } catch (_) {
        wrap.hidden = true;
    }
}

function setupExportMenu() {
    const btn = document.getElementById('nn-doc-export-btn');
    const menu = document.getElementById('nn-doc-export-menu');
    const devToggle = document.getElementById('nn-doc-dev-toggle');
    if (!btn || !menu) return;
    if (btn.dataset.bound === 'true') return;
    btn.dataset.bound = 'true';

    const close = () => {
        menu.classList.add('hidden');
        btn.setAttribute('aria-expanded', 'false');
    };
    const open = () => {
        menu.classList.remove('hidden');
        btn.setAttribute('aria-expanded', 'true');
    };

    btn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (btn.getAttribute('aria-expanded') === 'true') close();
        else open();
    });
    document.addEventListener('click', (e) => {
        if (!menu.classList.contains('hidden') && !menu.contains(e.target) && e.target !== btn) close();
    });

    menu.querySelectorAll('[data-export]').forEach((el) => {
        el.addEventListener('click', async (e) => {
            e.preventDefault();
            const kind = el.dataset.export;
            close();
            try {
                if (kind === 'pdf') await exportAnswerAsPdf();
                else if (kind === 'markdown') await exportAnswerAsMarkdown();
                else if (kind === 'copy') await copyAnswerToClipboard();
            } catch (err) { console.error('Export failed', err); }
        });
    });

    if (devToggle) {
        devToggle.checked = localStorage.getItem('nnDocDevMode') === 'true';
        devToggle.addEventListener('change', () => {
            localStorage.setItem('nnDocDevMode', devToggle.checked ? 'true' : 'false');
            applyDevModeVisibility();
        });
        applyDevModeVisibility();
    }
}

// Wire the answer-panel "Refine" button — opens the Refine section inline.
function setupRefineButton() {
    const btn = document.getElementById('nn-doc-refine-btn');
    if (!btn || btn.dataset.bound === 'true') return;
    btn.dataset.bound = 'true';

    const syncPressedState = () => {
        const section = document.getElementById('nn-refine');
        const isOpen = section ? section.getAttribute('aria-expanded') === 'true' : false;
        btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
    };
    syncPressedState();

    const section = document.getElementById('nn-refine');
    if (section && typeof MutationObserver !== 'undefined' && !btn.dataset.boundObs) {
        btn.dataset.boundObs = 'true';
        const obs = new MutationObserver(syncPressedState);
        obs.observe(section, { attributes: true, attributeFilter: ['aria-expanded'] });
    }

    btn.addEventListener('click', (ev) => {
        ev.preventDefault();
        try {
            if (typeof window.nnRefine === 'object' && typeof window.nnRefine.open === 'function') {
                window.nnRefine.open();
            } else {
                const section = document.getElementById('nn-refine');
                if (section) {
                    section.classList.remove('hidden');
                    section.removeAttribute('hidden');
                }
                // Route through setRefineExpanded(true) so the floating
                // close (X), backdrop dim, and escape-key handler all
                // fire. A previous version of this branch set
                // `aria-expanded="true"` directly, which opened the
                // modal visually but skipped onOpen — so the X stayed
                // hidden and Escape did nothing.
                if (typeof window.setRefineExpanded === 'function') {
                    window.setRefineExpanded(true);
                } else {
                    const toggle = document.getElementById('nn-refine-toggle');
                    if (toggle) toggle.setAttribute('aria-expanded', 'true');
                }
            }
            if (typeof window.displaySearchStrategy === 'function') {
                const q = (document.getElementById('question')?.value || '').trim();
                if (q) window.displaySearchStrategy(q);
            }
        } catch (_) { /* non-fatal */ }
        // displaySearchStrategy() leaves the section collapsed on purpose
        // (the user is expected to expand it via the toggle). But this
        // button is the in-ANSWER Refine — the user clearly wants the
        // form to open right now, so force-expand the section + the
        // toggle, then scroll the form into view (it lives at the top
        // of the document, so without scrolling nothing visible moves).
        try {
            const section = document.getElementById('nn-refine');
            const toggle = document.getElementById('nn-refine-toggle');
            if (section) {
                section.classList.remove('hidden');
                section.removeAttribute('hidden');
            }
            // Route through setRefineExpanded(true) for the same
            // reason as above — keeps the X, backdrop, and Escape
            // in sync.
            if (typeof window.setRefineExpanded === 'function') {
                window.setRefineExpanded(true);
            } else if (toggle) {
                toggle.setAttribute('aria-expanded', 'true');
            }
            if (section) section.scrollIntoView({ behavior: 'smooth', block: 'start' });
        } catch (_) { /* non-fatal */ }
        syncPressedState();
    });
}

function applyDevModeVisibility() {
    const on = localStorage.getItem('nnDocDevMode') === 'true';
    const timing = document.getElementById('timing-metrics');
    if (!timing) return;
    if (on) {
        timing.classList.remove('hidden');
        timing.style.display = '';
        const stored = localStorage.getItem('timingMetrics');
        if (stored) {
            try {
                const payload = JSON.parse(stored);
                renderTimingMetrics({ timingMetrics: payload });
            } catch (_) { /* ignore */ }
        }
    } else {
        timing.classList.add('hidden');
        timing.style.display = 'none';
    }
}

async function exportAnswerAsPdf() {
    const btn = document.getElementById('generate-pdf-button');
    if (btn) {
        btn.click();
        return;
    }
    window.print();
}

async function exportAnswerAsMarkdown() {
    const md = buildAnswerMarkdown();
    await downloadBlob(md, 'newsnerd-answer.md', 'text/markdown');
}

async function copyAnswerToClipboard() {
    const md = buildAnswerMarkdown();
    try {
        await navigator.clipboard.writeText(md);
        flashExportToast('Copied to clipboard');
    } catch (e) {
        const ta = document.createElement('textarea');
        ta.value = md;
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand('copy'); flashExportToast('Copied to clipboard'); }
        catch (_) { flashExportToast('Copy failed'); }
        finally { document.body.removeChild(ta); }
    }
}

function buildAnswerMarkdown() {
    const question = document.getElementById('nn-doc-question')?.textContent || '';
    const summary = document.getElementById('nn-doc-summary-body')?.innerText || '';
    const findings = document.getElementById('nn-doc-findings-body')?.innerText || '';
    const evidence = document.getElementById('nn-doc-evidence-body')?.innerText || '';
    const citations = safeParseStoredArray(localStorage.getItem('referenceObject'), 'reference data');
    const sources = (Array.isArray(citations) ? citations : [])
        .map((c, i) => {
            if (!c || typeof c !== 'object') return `[${i + 1}] ${c}`;
            const title = c.title_original || c.title || c.url || `Reference ${i + 1}`;
            const url = c.url || c.resolved_source_url || '';
            return `- [${i + 1}] ${title}${url ? ` (${url})` : ''}`;
        })
        .join('\n');
    return [
        `# ${question}`,
        '',
        '## Summary',
        summary.trim(),
        '',
        findings.trim() ? `## Key Findings\n${findings.trim()}\n` : '',
        '## Evidence',
        evidence.trim(),
        '',
        '## Sources',
        sources,
    ].filter(Boolean).join('\n');
}

async function downloadBlob(content, filename, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

let exportToastTimer = null;
function flashExportToast(message) {
    let toast = document.getElementById('nn-doc-export-toast');
    if (!toast) {
        toast = document.createElement('div');
        toast.id = 'nn-doc-export-toast';
        toast.className = 'nn-doc-export-toast';
        document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add('is-visible');
    if (exportToastTimer) clearTimeout(exportToastTimer);
    exportToastTimer = setTimeout(() => toast.classList.remove('is-visible'), 1600);
}

async function fetchSimilarQuestions(query, threshold = 0.7, limit = 3) {
    // Suggest only this browser's saved questions. Never query global history.
    const words = text => new Set(String(text || '').toLowerCase().match(/[\p{L}\p{N}]+/gu) || []);
    const q = words(query);
    return readLocalHistory().map(item => {
        const other = words(item.question);
        const overlap = [...q].filter(word => other.has(word)).length;
        return {...item, input_text:item.question, score:overlap / Math.max(1, new Set([...q, ...other]).size)};
    }).filter(item => item.question.toLowerCase() !== String(query || '').toLowerCase() && item.score >= threshold)
      .sort((a,b) => b.score - a.score).slice(0,limit);
}

function renderSimilarSuggestions(items, originalQuestion) {
    const card = document.getElementById('similar-suggestions');
    if (!card) return;

    // Build strict block layout with inline styles to override any conflicting CSS
    const btnBaseStyle = 'display:block !important;width:600px;max-width:90%;margin:8px auto;text-align:center;white-space:normal;word-break:break-word;overflow-wrap:anywhere;border-radius:999px;padding:12px 18px;font-size:14px;cursor:pointer;';
    const chipStyle = `${btnBaseStyle}background:linear-gradient(180deg,#f8f9fa,#eef2f7);border:1px solid #dfe3e8;color:#333;`;
    const genStyle = `${btnBaseStyle}background:linear-gradient(135deg,#007bff 0%,#0056b3 100%);border:none;color:#fff;text-align:center;`;

    const chips = items.slice(0, 3).map((it, idx) => {
        const label = (it.input_text || `Similar Question ${idx+1}`).replace(/\n/g, ' ').trim();
        return `<button type="button" data-idx="${idx}" title="Show saved answer" style="${chipStyle}">${label}</button>`;
    }).join('');

    const generateBtn = `<button type="button" id="proceed-generate" style="${genStyle}">Continue to language/source options</button>`;

    card.style.cssText = 'width:80%;max-width:800px;margin:16px auto 0 auto;display:block !important;';
    card.innerHTML = `${chips}${generateBtn}`;
    card.classList.remove('hidden');

    const chipButtons = card.querySelectorAll('button[data-idx]');
    chipButtons.forEach((btn) => {
        const i = parseInt(btn.getAttribute('data-idx'));
        btn.addEventListener('click', () => {
            const chosen = items[i];
            if (chosen && chosen.result) {
                try {
                    localStorage.setItem('generatedAnswer', JSON.stringify(chosen.result));
                    card.classList.add('hidden');
                    card.innerHTML = '';
                    displayStoredAnswer(chosen.input_text || '');
                } catch (e) { console.error('Error displaying chosen similar answer', e); }
            }
        });
    });

    const proceed = document.getElementById('proceed-generate');
    if (proceed) proceed.addEventListener('click', () => {
        card.classList.add('hidden');
        card.innerHTML = '';
        displaySearchStrategy(originalQuestion);
    });
}

function displaySearchStrategy(question) {
    const existingContainer = document.getElementById('search-strategy-container');
    if (existingContainer) existingContainer.remove();

    const searchStrategyContainer = document.createElement('div');
    searchStrategyContainer.id = 'search-strategy-container';
    searchStrategyContainer.className = 'search-strategy-container';

    searchStrategyContainer.innerHTML = window.generateSearchStrategyHTML(question);

    const refineBody = document.getElementById('nn-refine-body');
    const refineSection = document.getElementById('nn-refine');
    if (refineBody) {
        refineBody.appendChild(searchStrategyContainer);
        if (refineSection) {
            refineSection.classList.remove('hidden');
            refineSection.removeAttribute('hidden');
            // Populate, but leave collapsed. The user expands via the toggle
            // pill so the pipeline / answer can render normally behind it.
        }
        if (typeof window.setRefineExpanded === 'function') {
            window.setRefineExpanded(false);
        }
    } else {
    document.getElementById('container').appendChild(searchStrategyContainer);
        searchStrategyContainer.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }

    window.setupSearchStrategyEventListeners(question);
}

// Show/hide the Refine Search body. CSS owns the actual show/hide.
function setRefineExpanded(open) {
    const section = document.getElementById('nn-refine');
    if (!section) return;
    const toggle = document.getElementById('nn-refine-toggle');
    const value = open ? 'true' : 'false';
    section.setAttribute('aria-expanded', value);
    if (toggle) toggle.setAttribute('aria-expanded', value);
    // Fire the open/close side-effects on window.__nnRefineModal so the
    // floating close (X) and the backdrop dim stay in sync. Done here
    // (rather than only on the in-Answer Refine button click) so every
    // caller of setRefineExpanded — toggle, in-answer button, search
    // strategy populator, Escape key, backdrop click — all go through
    // the same single state-transition path.
    const modal = window.__nnRefineModal;
    if (modal) {
        if (open) {
            if (typeof modal.onOpen === 'function') modal.onOpen();
        } else {
            if (typeof modal.onClose === 'function') modal.onClose();
        }
    }
}

function collapseRefineSection() {
    const section = document.getElementById('nn-refine');
    if (!section) return;
    if (section.getAttribute('aria-expanded') === 'true') {
        setRefineExpanded(false);
    }
}

window.setRefineExpanded = setRefineExpanded;
window.collapseRefineSection = collapseRefineSection;

(function initRefineToggle() {
    const toggle = document.getElementById('nn-refine-toggle');
    if (!toggle || toggle.dataset.bound === 'true') return;
    toggle.dataset.bound = 'true';
    toggle.addEventListener('click', (e) => {
        e.preventDefault();
        const section = document.getElementById('nn-refine');
        if (!section) return;
        const isOpen = section.getAttribute('aria-expanded') === 'true';
        setRefineExpanded(!isOpen);
    });
})();

// Close (X) button on the Refine modal. Because the modal is centered
// with `position: fixed + transform: translate(-50%, -50%)`, an
// absolute-positioned child of the modal gets placed relative to the
// viewport, not the modal's transformed box. So the X lives as a
// SIBLING of the section and uses `position: fixed` itself; JS
// positions it to track the modal's bounding rect on open + resize.
(function initRefineClose() {
    const btn = document.getElementById('nn-refine-close');
    if (!btn || btn.dataset.bound === 'true') return;
    btn.dataset.bound = 'true';

    // Position the X so it floats at the top-right of the modal,
    // slightly outside the modal's border so it doesn't crowd the
    // "CURRENT QUERY" pill that's already at the modal's top-right.
    function positionRefineClose() {
        const section = document.getElementById('nn-refine');
        if (!section || !btn) return;
        const r = section.getBoundingClientRect();
        if (!r.width) return;  // section not laid out yet
        // Place the X at the top-right corner of the modal, nudged
        // 4px inward so it overlaps the modal border slightly (so the
        // user sees the X as part of the modal, not floating away).
        // Floor of 60px keeps the X below the sticky compact bar
        // (height ~50px, z-index: 50) which would otherwise cover it.
        const xRight = Math.max(8, window.innerWidth - r.right + 4);
        const xTop = Math.max(60, r.top - 4);
        btn.style.right = xRight + 'px';
        btn.style.top = xTop + 'px';
    }

    // Click: close the modal and tear down the body classes that
    // trigger the backdrop dim + X visibility.
    btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        const section = document.getElementById('nn-refine');
        if (!section) return;
        setRefineExpanded(false);
        section.classList.remove('is-open');
        document.body.classList.remove('nn-refine-modal-open', 'nn-refine-open');
    });

    // Re-position the X on every animation frame while the modal is
    // visible, so the modal's open/close transform animation doesn't
    // leave the X drifting. Cheap (single getBoundingClientRect call)
    // and only runs while .nn-refine-modal-open is on <body>.
    let rafId = 0;
    function tick() {
        if (!document.body.classList.contains('nn-refine-modal-open')) {
            rafId = 0;
            return;
        }
        positionRefineClose();
        rafId = requestAnimationFrame(tick);
    }

    // Flag: set to true at the moment the modal opens so the backdrop
    // click handler can ignore the SAME click that opened the modal.
    // Without this, clicking the main #submit button (which lives
    // outside the modal) would: (1) open the modal via setRefineExpanded
    // in the button's own click handler, then (2) bubble up to the
    // document click handler, which sees nn-refine-open + a click
    // outside the modal and immediately closes it. We clear the flag
    // on the next animation frame so subsequent clicks work normally.
    let justOpenedAt = 0;
    function wasJustOpened() {
        return justOpenedAt && (performance.now() - justOpenedAt) < 250;
    }

    // Expose hooks for the rest of the app to call when the modal
    // opens/closes. Kept on window so other scripts (e.g. the
    // in-Answer Refine button handler) can wire in without coupling.
    window.__nnRefineModal = {
        onOpen() {
            justOpenedAt = performance.now();
            document.body.classList.add('nn-refine-modal-open', 'nn-refine-open');
            // First sync, then start the tick loop.
            positionRefineClose();
            if (!rafId) rafId = requestAnimationFrame(tick);
        },
        onClose() {
            justOpenedAt = 0;
            document.body.classList.remove('nn-refine-modal-open', 'nn-refine-open');
            btn.style.right = '';
            btn.style.top = '';
            if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
        },
        reposition: positionRefineClose,
        wasJustOpened,
    };
})();

// Backdrop click: clicking the dim overlay (rendered via
// body.is-search-mode.nn-refine-open::before) closes the modal. The
// backdrop is a pseudo-element so we listen for clicks on <body> and
// ignore those that land on the modal itself OR that happened in the
// same tick as the modal opening (so the click that opened the modal
// doesn't immediately close it).
(function initRefineBackdropClose() {
    if (document.documentElement.dataset.refineBackdropBound === 'true') return;
    document.documentElement.dataset.refineBackdropBound = 'true';
    document.addEventListener('click', (e) => {
        if (!document.body.classList.contains('nn-refine-open')) return;
        // Skip the click that just opened the modal — see comment on
        // justOpenedAt in initRefineClose. Without this, clicking the
        // main #submit button opens the modal in its own handler, then
        // this listener (which fires after bubble) sees the open class
        // + an outside click and immediately closes the modal.
        if (window.__nnRefineModal && typeof window.__nnRefineModal.wasJustOpened === 'function'
            && window.__nnRefineModal.wasJustOpened()) return;
        const modal = document.getElementById('nn-refine');
        if (!modal) return;
        // If the click landed inside the modal or on the close X, bail.
        if (modal.contains(e.target)) return;
        if (e.target && e.target.id === 'nn-refine-close') return;
        // Otherwise it's a backdrop click — close the modal.
        if (typeof window.setRefineExpanded === 'function') {
            window.setRefineExpanded(false);
        }
        const section = document.getElementById('nn-refine');
        if (section) section.classList.remove('is-open');
        document.body.classList.remove('nn-refine-modal-open', 'nn-refine-open');
        if (window.__nnRefineModal && typeof window.__nnRefineModal.onClose === 'function') {
            window.__nnRefineModal.onClose();
        }
    });
})();

// Escape key: closes the Refine modal when it's open. Other modals
// (export menu, etc.) can register their own Escape handlers and
// stopPropagation to claim the key.
(function initRefineEscape() {
    if (document.documentElement.dataset.refineEscapeBound === 'true') return;
    document.documentElement.dataset.refineEscapeBound = 'true';
    document.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        if (!document.body.classList.contains('nn-refine-open')) return;
        e.preventDefault();
        if (typeof window.setRefineExpanded === 'function') {
            window.setRefineExpanded(false);
        }
        const section = document.getElementById('nn-refine');
        if (section) section.classList.remove('is-open');
        document.body.classList.remove('nn-refine-modal-open', 'nn-refine-open');
        if (window.__nnRefineModal && typeof window.__nnRefineModal.onClose === 'function') {
            window.__nnRefineModal.onClose();
        }
    });
})();

function getUserFlowStrategyById(strategyId) {
    const configured = Array.isArray(window.searchStrategies)
        ? window.searchStrategies
        : window.env?.USER_FLOW?.searchStrategies;
    if (!Array.isArray(configured)) return null;
    return configured.find((strategy) => String(strategy?.id || '').trim() === String(strategyId || '').trim()) || null;
}

function getDefaultRecencyRange() {
    const recencyStrategy = getUserFlowStrategyById('news-recency-days');
    const configuredMin = Number.isFinite(Number(recencyStrategy?.defaultValue))
        ? Math.max(0, Math.round(Number(recencyStrategy.defaultValue)))
        : 0;
    const configuredMax = Number.isFinite(Number(recencyStrategy?.defaultMaxValue))
        ? Math.max(configuredMin, Math.round(Number(recencyStrategy.defaultMaxValue)))
        : (Number.isFinite(Number(recencyStrategy?.max)) ? Math.max(configuredMin, Math.round(Number(recencyStrategy.max))) : 7);
    return {
        min: configuredMin,
        max: configuredMax
    };
}

function getDefaultRecencyDays() {
    return getDefaultRecencyRange().max;
}

function getDefaultReadershipRange() {
    const readershipStrategy = getUserFlowStrategyById('readership-min-daily');
    const configuredMin = Math.max(0, Number.parseInt(String(readershipStrategy?.defaultValue || ''), 10) || 50000);
    const configuredMaxBound = Math.max(
        configuredMin,
        Number.parseInt(String(readershipStrategy?.max || ''), 10) || 20000000
    );
    const configuredMax = Math.max(
        configuredMin,
        Number.parseInt(String(readershipStrategy?.defaultMaxValue || ''), 10) || configuredMaxBound
    );
    return {
        min: configuredMin,
        max: configuredMax
    };
}

/**
 * Stream a small batch of representative publisher names into the live
 * right-side sources panel while the search stage is active. This is a
 * demo simulation only — production wiring would feed real source objects
 * in as publishers respond.
 */
// NOTE: real sources are not streamed during loading — no fake placeholder
// list is shown. The right-side panel keeps its honest "Reaching out to
// trusted publishers…" empty state until real citations populate after the
// answer arrives. See `populateSourcesFromCitations()` and
// `formatReferencesFromData()` for the real-source rendering.

// Update the live pipeline metrics + detail line per stage.
function updatePipelineLiveView(stage) {
    const p = window.nnPipeline;
    if (!p || typeof p !== 'object') return;

    if (stage === 'understand') {
        p.setDetail('understand',
            'Interpreting the request' +
            '<br>Detecting topic and intent');
        p.setMetrics('understand', [
            { value: 'Live', label: 'Intent', tone: 'accent' },
            { value: 'Auto', label: 'Language', tone: 'neutral' },
        ]);
    }

    if (stage === 'strategy') {
        p.setDetail('strategy',
            'Generating search queries' +
            '<br>Preparing multilingual plan');
        p.setMetrics('strategy', [
            { value: '8', label: 'Queries', tone: 'accent' },
            { value: '2', label: 'Languages', tone: 'neutral' },
        ]);
    }

    if (stage === 'search') {
        p.setDetail('search',
            'Reaching out to trusted publishers' +
            '<br>Filtering duplicate coverage');
        p.setMetrics('search', [
            { value: '22', label: 'Retrieved', tone: 'neutral' },
            { value: '18', label: 'Publishers', tone: 'neutral' },
            { value: '14', label: 'Selected', tone: 'positive' },
            { value: '8', label: 'Duplicates', tone: 'warning' },
        ]);
        }

    if (stage === 'compare') {
        p.setDetail('compare',
            'Comparing overlapping coverage' +
            '<br>Detecting conflicting claims');
        p.setMetrics('compare', [
            { value: 'High', label: 'Agreement', tone: 'positive' },
            { value: '6', label: 'Clusters', tone: 'neutral' },
        ]);
    }

    if (stage === 'evidence') {
        p.setDetail('evidence',
            'Extracting important facts' +
            '<br>Removing low-value information');
        p.setMetrics('evidence', [
            { value: '14', label: 'Articles used', tone: 'accent' },
            { value: '4', label: 'Quotations', tone: 'neutral' },
        ]);
    }

    if (stage === 'write') {
        p.setDetail('write',
            'Combining evidence from sources' +
            '<br>Balancing multiple viewpoints');
        p.setMetrics('write', [
            { value: 'English', label: 'Answer', tone: 'neutral' },
            { value: 'Global', label: 'Coverage', tone: 'neutral' },
            { value: '7 days', label: 'Recency', tone: 'positive' },
        ]);
    }

    if (stage === 'cite') {
        p.setDetail('cite',
            'Linking supporting articles' +
            '<br>Formatting source list');
        p.setMetrics('cite', [
            { value: '21', label: 'Citations', tone: 'accent' },
            { value: 'Ready', label: 'Status', tone: 'positive' },
        ]);
    }
}


// Live "Sources" panel — shows the publishers matching current filters
// during loading. Backed by /source_match_count so names are real.
// The middle live-sources panel was removed; publishers now render
// directly into the right-side sticky Sources sidebar
// (#nn-doc-sources-progress) so there's only ONE Sources list on the page.

// Reset to the dynamic skeleton state (shimmer rows).
function resetLiveSourcesPanel() {
    const list = document.getElementById('nn-doc-sources-progress');
    const sub = document.getElementById('nn-doc-sources-sub');
    if (!list) return;
    list.innerHTML = [
        skeletonRowHtml(),
        skeletonRowHtml(120),
        skeletonRowHtml(240),
        skeletonRowHtml(360),
        skeletonRowHtml(480)
    ].join('');
    if (sub) {
        sub.innerHTML =
            '<span class="nn-doc-sources-sub-pill"><span class="nn-doc-sources-sub-dot"></span>Discovering publishers<span class="nn-doc-sources-sub-ellipsis"><span>.</span><span>.</span><span>.</span></span></span>';
    }
}

function skeletonRowHtml(delayMs) {
    const style = delayMs ? ' style="animation-delay:' + delayMs + 'ms"' : '';
    return (
        '<li class="nn-source-progress-item is-skeleton"' + style + '>' +
            '<span class="nn-source-progress-glyph" aria-hidden="true"></span>' +
            '<span class="nn-source-progress-text">' +
                '<span class="nn-source-progress-skel"></span>' +
            '</span>' +
            '<span class="nn-source-progress-meta">' +
                '<span class="nn-source-progress-skel nn-source-progress-skel--sm"></span>' +
            '</span>' +
        '</li>'
    );
}

function clearLiveSourcesPanel() {
    const list = document.getElementById('nn-doc-sources-progress');
    const sub = document.getElementById('nn-doc-sources-sub');
    if (list) list.innerHTML = '';
    if (sub) sub.textContent = '';
}

function renderLiveSourcesFromPublishers(publishers) {
    const list = document.getElementById('nn-doc-sources-progress');
    const sub = document.getElementById('nn-doc-sources-sub');
    if (!list) return;
    if (!Array.isArray(publishers) || publishers.length === 0) {
        // No publishers — fall back to a single shimmer row so the panel
        // still looks alive.
        list.innerHTML = skeletonRowHtml();
        if (sub) sub.innerHTML = '<span class="nn-doc-sources-sub-pill"><span class="nn-doc-sources-sub-dot"></span>No publishers matched</span>';
        return;
    }
    const visible = publishers.slice(0, 16);
    list.innerHTML = visible.map((p, idx) => {
        const name = String(p && p.name || '').trim();
        if (!name) return '';
        const factuality = String(p && p.factuality || '').trim().toLowerCase();
        const toneClass = factuality === 'very_high' || factuality === 'high'
            ? ' is-high'
            : factuality === 'mixed'
                ? ' is-mixed'
                : factuality === 'low' || factuality === 'very_low'
                    ? ' is-low'
                    : '';
        const delay = Math.min(idx, 10) * 55;
        return (
            '<li class="nn-source-progress-item is-entering is-eligible' + toneClass + '" style="animation-delay:' + delay + 'ms">' +
                '<span class="nn-source-progress-glyph" aria-hidden="true"></span>' +
                '<span class="nn-source-progress-text">' + escapeHtml(name) + '</span>' +
            '</li>'
        );
    }).join('');
    if (sub) {
        const n = publishers.length;
        sub.innerHTML =
            '<span class="nn-doc-sources-sub-pill"><span class="nn-doc-sources-sub-dot"></span>' + n + ' publisher' + (n === 1 ? '' : 's') + ' eligible</span>';
    }
    // Reveal the sidebar if hidden.
    const aside = document.getElementById('nn-doc-sources');
    if (aside) aside.classList.add('is-live-eligible');
}

// Mark the live phase as complete (used by renderAnswerDocument).
function finalizeLiveSourcesPanel() {
    const aside = document.getElementById('nn-doc-sources');
    if (aside) aside.classList.add('is-finalized');
}

async function primeLiveSourcesWithEligiblePublishers() {
    clearLiveSourcesPanel();
    let base = null;
    if (typeof window.userFlowApiBaseURL === 'string' && window.userFlowApiBaseURL) {
        base = window.userFlowApiBaseURL;
    } else if (typeof window.resolveApiBaseUrlForUserFlow === 'function') {
        try { base = window.resolveApiBaseUrlForUserFlow(); } catch (_) {}
    }
    if (!base) return;
    let sourceLanguages = [];
    let factuality = 'high_or_very_high';
    let readershipMin = 0;
    let readershipMax = 20000000;
    try {
        if (typeof getCurrentSourceLanguageSelection === 'function') {
            sourceLanguages = getCurrentSourceLanguageSelection() || [];
        }
    } catch (_) {}
    try {
        if (typeof getCurrentFactualitySelection === 'function') {
            factuality = getCurrentFactualitySelection() || factuality;
        }
    } catch (_) {}
    try {
        if (typeof getCurrentReadershipRange === 'function') {
            const range = getCurrentReadershipRange() || {};
            readershipMin = Number(range.min) || 0;
            readershipMax = Number(range.max) || 20000000;
        }
    } catch (_) {}
    if (!Array.isArray(sourceLanguages) || sourceLanguages.length === 0) {
        sourceLanguages = ['english'];
    }
    const params = new URLSearchParams();
    params.set('source_languages', JSON.stringify(sourceLanguages));
    params.set('factuality', String(factuality));
    params.set('readership_min_daily', String(readershipMin));
    params.set('readership_max_daily', String(readershipMax));
    try {
        const response = await fetch(base.replace(/\/$/, '') + '/source_match_count?' + params.toString(), {
            method: 'GET',
            mode: 'cors'
        });
        if (!response.ok) return;
        const payload = await response.json();
        const publishers = Array.isArray(payload && payload.publishers) ? payload.publishers : [];
        if (publishers.length === 0 || !isProcessingQuery) return;
        renderLiveSourcesFromPublishers(publishers);
    } catch (_) { /* non-fatal */ }
}

function showSearchTerminalState(message) {
    const text = String(message || 'No results found. Try another question.');
    const output = document.getElementById('output');
    if (output) output.textContent = text;
    if (typeof renderEmptyDocument === 'function') renderEmptyDocument(text);
    const progress = document.getElementById('nn-doc-pipeline');
    if (progress) progress.hidden = true;
    const sourceProgress = document.getElementById('nn-doc-sources-progress');
    if (sourceProgress) sourceProgress.hidden = true;
    const sourceAside = document.getElementById('nn-doc-sources');
    if (sourceAside) { sourceAside.hidden = true; sourceAside.style.display = 'none'; }
    const exportButton = document.getElementById('nn-doc-export-btn');
    if (exportButton) exportButton.hidden = true;
    const evidence = document.getElementById('nn-doc-evidence');
    if (evidence) { evidence.hidden = true; evidence.style.display = 'none'; }
    document.body.classList.remove('is-search-mode-pipeline');
    const summary = document.getElementById('nn-doc-summary-body');
    if (summary) {
        summary.hidden = false; summary.closest('#nn-doc-summary')?.removeAttribute('hidden');
        const action = document.createElement('button');
        action.type = 'button'; action.className = 'nn-terminal-back'; action.textContent = 'Back to search';
        action.addEventListener('click', () => resetToHomeState({focusInput:true}));
        summary.appendChild(action);
    }
    for (const el of document.querySelectorAll('[id$="-skel"]')) el.hidden = true;
    const empty = document.querySelector('.nn-pipeline-live-sources-empty-text');
    if (empty) empty.textContent = text;
    const spinner = document.querySelector('.nn-pipeline-live-sources-empty-spinner');
    if (spinner) spinner.style.display = 'none';
    const dots = document.querySelector('.nn-pipeline-live-sources-empty-dots');
    if (dots) dots.style.display = 'none';
    const button = ensureSearchCancelButton();
    if (button) button.textContent = 'Back to home';
}

async function handleProcessQuery(question) {
    if (isProcessingQuery) {
        return;
    }
    isProcessingQuery = true;
    let requestToken = ++activeGenerationToken;
    document.getElementById('search-strategy-container').style.display = 'none';

    try {
        enterSearchMode();
        if (typeof window.nnPulseSubmit === 'function') window.nnPulseSubmit();
        if (typeof window.nnShowSearching === 'function') window.nnShowSearching(true);
        if (typeof window.nnPipeline === 'object') window.nnPipeline.start();
        const livePanel = document.getElementById('nn-pipeline-live-sources');
        if (livePanel) { livePanel.style.display = ''; livePanel.style.opacity = ''; livePanel.style.maxHeight = ''; livePanel.style.overflow = ''; livePanel.style.paddingTop = ''; livePanel.style.paddingBottom = ''; }
        window.nnPipeline?.resetLiveSources?.();
        const sourcesAside = document.getElementById('nn-doc-sources');
        if (sourcesAside) sourcesAside.style.display = '';
        const exportButton = document.getElementById('nn-doc-export-btn');
        if (exportButton) exportButton.hidden = false;
        const evidenceSection = document.getElementById('nn-doc-evidence');
        if (evidenceSection) evidenceSection.style.display = '';
        ensureSearchCancelButton();
        const empty = document.querySelector('.nn-pipeline-live-sources-empty-text');
        if (empty) empty.textContent = 'Listening to the search backend for the first source';
        for (const el of document.querySelectorAll('.nn-pipeline-live-sources-empty-spinner, .nn-pipeline-live-sources-empty-dots')) el.style.display = '';
        try {
            window.__lastLiveStage = null;
            updatePipelineLiveView('understand');
            window.__lastLiveStage = 'understand';
        } catch (_) {}
    } catch (_) { /* non-fatal */ }

    const resultsElement = document.getElementById('results');
    resultsElement.classList.remove('hidden');
    resultsElement.classList.add('is-visible');
    resultsElement.style.display = 'flex';

    const answerElement = document.getElementById('output');
    const referencesElement = document.getElementById('references');
    const googleResultsElement = document.getElementById('google-news-results');
    renderTimingMetrics(null);
    const hintElement = document.querySelector('.hint');

    // Show loading message
    answerElement.innerHTML = `<textarea readonly placeholder="Answer will load here, please wait. This may take a minute..."></textarea>`;
    if (window.referenceSection.visible) {
        referencesElement.classList.remove('hidden');
        referencesElement.style.display = 'block';
        referencesElement.innerHTML = `<textarea readonly placeholder="References will appear here..."></textarea>`;
    } else {
        referencesElement.classList.add('hidden');
        referencesElement.style.display = 'none';
        referencesElement.innerHTML = '';
    }
    if (googleResultsElement) {
        googleResultsElement.classList.add('hidden');
        googleResultsElement.style.display = 'none';
    }
    try {
        // Check if the question is valid
        const checkValid = await check_valid(question);
        if (requestToken !== activeGenerationToken) return;
        if (checkValid?.response !== 'good') {
            showSearchTerminalState(checkValid?.response || 'Could not check this question. Please try again.');
            return;
        }

        const selectedStrategies = window.getSelectedSearchStrategies();
        const uploadArticles = selectedStrategies['upload-articles']?.selected || false;
        const insertPMIDs = selectedStrategies['insert-pmids']?.selected || false;
        // search-pubmed is hidden in the UI so we hardcode true. This gates
        // collect_articles -> prefilter -> language workers on the backend.
        const searchPubmed = selectedStrategies['search-pubmed']?.selected !== false;
        const sourceLanguageSelection = selectedStrategies['source-language']?.value;
        const sourceLanguages = Array.isArray(sourceLanguageSelection) && sourceLanguageSelection.length > 0
            ? sourceLanguageSelection
            : [String(sourceLanguageSelection || 'english')];
        const factuality = selectedStrategies['factuality']?.value || 'high_or_very_high';
        const presentationLanguage = selectedStrategies['presentation-language']?.value || 'default';
        const defaultRecencyRange = getDefaultRecencyRange();
        const recencyStrategy = selectedStrategies['news-recency-days'];
        const recencyRangeValue = recencyStrategy?.value;
        // 0 is a real choice ("Today" = last 24 hours), so only fall back to
        // the default when the value is missing or not a number.
        const toRecencyDays = (value, fallback) => {
            const parsed = Number.parseInt(String(value ?? ''), 10);
            return Number.isFinite(parsed) && parsed >= 0 ? parsed : fallback;
        };
        const recencyDaysMin = recencyStrategy?.selected
            ? (
                recencyRangeValue && typeof recencyRangeValue === 'object'
                    ? toRecencyDays(recencyRangeValue.min, defaultRecencyRange.min)
                    : toRecencyDays(recencyRangeValue, defaultRecencyRange.min)
            )
            : defaultRecencyRange.min;
        const recencyDaysMax = recencyStrategy?.selected
            ? (
                recencyRangeValue && typeof recencyRangeValue === 'object'
                    ? Math.max(recencyDaysMin, toRecencyDays(recencyRangeValue.max, defaultRecencyRange.max))
                    : defaultRecencyRange.max
            )
            : defaultRecencyRange.max;
        const defaultReadershipRange = getDefaultReadershipRange();
        const readershipStrategy = selectedStrategies['readership-min-daily'];
        const readershipRangeValue = readershipStrategy?.value;
        const readershipMinDaily = readershipStrategy?.selected
            ? (
                readershipRangeValue && typeof readershipRangeValue === 'object'
                    ? (Number.isFinite(Number(readershipRangeValue.min)) ? Math.max(0, Number.parseInt(String(readershipRangeValue.min), 10) || 0) : defaultReadershipRange.min)
                    : (Number.parseInt(String(readershipRangeValue || defaultReadershipRange.min), 10) || defaultReadershipRange.min)
            )
            : defaultReadershipRange.min;
        const readershipMaxDaily = readershipStrategy?.selected
            ? (
                readershipRangeValue && typeof readershipRangeValue === 'object'
                    ? (Number.parseInt(String(readershipRangeValue.max || defaultReadershipRange.max), 10) || defaultReadershipRange.max)
                    : defaultReadershipRange.max
            )
            : defaultReadershipRange.max;
        const pmids = insertPMIDs ? selectedStrategies['insert-pmids'].value.split(';').map(pmid => pmid.trim()) : [];
        const pdfFiles = uploadArticles ? selectedStrategies['upload-articles'].files || [] : [];

        const generationPromise = runGeneration(
            question,
            uploadArticles,
            insertPMIDs,
            searchPubmed,
            pmids,
            pdfFiles,
            sourceLanguages,
            factuality,
            presentationLanguage,
            recencyDaysMax,
            recencyDaysMin,
            recencyDaysMax,
            readershipMinDaily,
            readershipMaxDaily
        );
        const generationToken = activeGenerationToken;
        requestToken = generationToken;
        await generationPromise;
        if (generationToken !== activeGenerationToken) return;

        const answerPayload = await getAnswer(question);

        if (generationToken !== activeGenerationToken) return;
        if (answerPayload && answerPayload.mainContent) {
            resultsElement.classList.remove('hidden');
            resultsElement.classList.add('is-visible');
            resultsElement.style.display = 'flex';
            const formattedAnswer = addInlineCitationHyperlinks(formatText(answerPayload.mainContent), Array.isArray(answerPayload.citationsObj) ? answerPayload.citationsObj : [], 'main');
            const formattedReferences = formatReferences();
            const citations = Array.isArray(answerPayload.citationsObj) ? answerPayload.citationsObj : [];
            const needsPlaceholder = /no relevant articles|not enough information|no articles were available|no configured sources matched/i.test(answerPayload.mainContent || '');
            answerElement.innerHTML = renderContentWithVisuals(
                formattedAnswer,
                citations,
                {
                    emptyState: needsPlaceholder,
                    featuredArticle: answerPayload?.featuredArticleImage || null,
                }
            );
            
            if (window.referenceSection.visible) {
                referencesElement.classList.remove('hidden');
                referencesElement.style.display = 'block';
                referencesElement.innerHTML = formattedReferences;
            } else {
                referencesElement.classList.add('hidden');
                referencesElement.style.display = 'none';
                referencesElement.innerHTML = '';
            }

            renderGoogleNewsSection(answerPayload);
            renderTimingMetrics(answerPayload);
            
            try {
                if (typeof renderAnswerDocument === 'function') {
                    renderAnswerDocument(answerPayload);
                }
            } catch (_) { /* non-fatal */ }
            try {
                if (typeof applyDevModeVisibility === 'function') applyDevModeVisibility();
            } catch (_) { /* non-fatal */ }
            try {
                if (typeof renderRelatedQuestions === 'function') {
                    renderRelatedQuestions(question || document.getElementById('question')?.value || '');
                }
            } catch (_) { /* non-fatal */ }

            const generatePdfButton = document.getElementById('generate-pdf-button');
            generatePdfButton.classList.remove("hidden");
            hideSearchCancelButton();
            const exportButton = document.getElementById('nn-doc-export-btn');
            if (exportButton) exportButton.hidden = false;

        } else {
            showSearchTerminalState('No answer was returned. Try a clearer question or a wider freshness window.');
            renderTimingMetrics(null);
        }

    } catch (error) {
        if (requestToken !== activeGenerationToken) return;
        console.error('Error processing query:', error);
        const message = String(error?.message || '');
        showSearchTerminalState(/No sources returned/i.test(message)
            ? 'No sources were returned after two minutes. Try another question or a wider freshness window.'
            : /timed out/i.test(message)
            ? 'Search timed out. You can try again or broaden the filters.'
            : /Failed to fetch|NetworkError|ERR_CONNECTION_REFUSED|Load failed/i.test(message)
            ? 'The search service is unavailable. Please try again shortly.'
            : 'This search could not finish. Please try again, or refine the question.');
    } finally {
        // A canceled search must not clear the controls belonging to a newer search.
        if (requestToken === activeGenerationToken) {
            isProcessingQuery = false; activeSearchCancel = null;
            if (!document.querySelector('.nn-search-cancel')?.textContent?.includes('Back to home')) hideSearchCancelButton();
            if (typeof window.nnShowSearching === 'function') window.nnShowSearching(false);
        }
    }
}



document.getElementById('generate-pdf-button').addEventListener('click', async(event) => {
    const button = event.target;
    const originalHTML = button.innerHTML;
    const origBg = button.style.backgroundColor;
    let timedOut = false;
    // 30-second watchdog. If generatePDF() blocks the main thread for more
    // than 30 seconds (e.g. the references table hangs on a slow
    // splitTextToSize loop, or the browser's download dialog is waiting
    // on user input from a previous attempt), the user gets a clear
    // "Taking too long" message instead of a silent "Downloading..." that
    // never resolves. Per Prof. Shasha's feedback on 2026-08-31: a
    // download that hangs for 6 hours without feedback is the worst
    // possible failure mode for a research tool.
    const watchdog = setTimeout(() => {
        timedOut = true;
        button.innerHTML = '<i class="fas fa-exclamation-triangle"></i> Taking too long';
        button.style.backgroundColor = '#dc3545';
        button.disabled = false;
        button.classList.remove('downloading');
        flashExportToast('PDF is taking too long. Check your browser\'s download list for a pending dialog, or refresh the page.');
    }, 30000);

    try {
        button.classList.add('downloading');
        button.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Preparing PDF…';
        button.disabled = true;
        button.style.backgroundColor = '#ccc';
        // Show the toast BEFORE generation so the user sees immediate
        // feedback even if jsPDF blocks the main thread. The toast is
        // deliberately short-lived (1.6s) so it can be replaced by
        // "Downloaded" once generation completes.
        flashExportToast('Preparing your PDF…');
        if (!generatePDF()) throw new Error('PDF was not generated');
        // If the watchdog already fired, don't overwrite its state.
        if (!timedOut) {
            clearTimeout(watchdog);
            button.innerHTML = originalHTML;
            button.disabled = false;
            button.style.backgroundColor = origBg;
            button.classList.remove('downloading');
            flashExportToast('Downloaded — check your browser\'s downloads');
        }
    } catch (error) {
        clearTimeout(watchdog);
        console.error('Error in PDF generation:', error);
        if (!timedOut) {
            button.innerHTML = '<i class="fas fa-exclamation-triangle"></i> Error - Try Again';
            button.style.backgroundColor = '#dc3545';
            setTimeout(() => {
                button.innerHTML = originalHTML;
                button.disabled = false;
                button.style.backgroundColor = origBg;
                button.classList.remove('downloading');
            }, 3000);
        }
    }
});

// Event listener for the enter key on the input field
document.getElementById('question').addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
        const submitBtn = document.getElementById('submit');
        const hasText = (event.target.value || '').trim().length > 0;
        if (!hasText || submitBtn.disabled) {
            event.preventDefault();
            return;
        }
        event.preventDefault();
        submitBtn.click();
    }
});

// Resize functionality for answer and references sections
let isResizing = false;
let startY = 0;
let startHeight = 0;
let minHeight = 200;
let maxHeight = 800;

function initializeResizeHandle() {
    const resizeHandle = document.getElementById('resize-handle');
    const output = document.getElementById('output');
    const references = document.getElementById('references');
    const siteLogo = document.getElementById('site-logo');
    if (!resizeHandle || !output || !references) return;
    
    const initialHeight = 600;
    output.style.height = `${initialHeight}px`;
    references.style.height = `${initialHeight}px`;
    
    resizeHandle.addEventListener('mousedown', function(e) {
        isResizing = true;
        startY = e.clientY;
        startHeight = parseInt(output.style.height) || initialHeight;
        const container = document.getElementById('container');
        if (container) {
            container.style.minHeight = 'calc(100vh - 40px)';
        }
        document.body.style.cursor = 'ns-resize';
        document.body.style.userSelect = 'none';
        e.preventDefault();
    });
    
    document.addEventListener('mousemove', function(e) {
        if (!isResizing) return;
        const deltaY = e.clientY - startY;
        let newHeight = startHeight + deltaY;
        newHeight = Math.max(minHeight, Math.min(maxHeight, newHeight));
        output.style.height = `${newHeight}px`;
        references.style.height = `${newHeight}px`;
        const container = document.getElementById('container');
        if (container) {
            const currentHeight = Math.max(newHeight, 600);
            const additionalHeight = currentHeight - 600;
            container.style.minHeight = `calc(100vh + ${additionalHeight}px)`;
        }
        if (siteLogo) {
            const logoRect = siteLogo.getBoundingClientRect();
            const resultsRect = document.getElementById('results').getBoundingClientRect();
            if (resultsRect.top - logoRect.bottom < 50) {
                siteLogo.style.opacity = '0.2';
                siteLogo.style.transform = 'scale(0.95)';
            } else if (resultsRect.top - logoRect.bottom < 100) {
                siteLogo.style.opacity = '0.4';
                siteLogo.style.transform = 'scale(0.98)';
            } else {
                siteLogo.style.opacity = '0.85';
                siteLogo.style.transform = 'scale(1)';
            }
        }
    });
    
    document.addEventListener('mouseup', function() {
        if (isResizing) {
            isResizing = false;
            document.body.style.cursor = '';
            document.body.style.userSelect = '';
        }
    });
    
    resizeHandle.addEventListener('selectstart', function(e) {
        e.preventDefault();
    });
}

function handleNavigationTransition(event) {
    const link = event.currentTarget;
    const href = link.getAttribute('href');
    if (href && (href.endsWith('.html') || href === 'index.html' || href === '/')) {
        event.preventDefault();
        link.classList.add('nav-loading');
        document.body.classList.add('page-exit');
        setTimeout(() => {
            window.location.href = href;
        }, 300);
    }
}

function initializePageTransitions() {
    document.body.classList.add('page-transition');
    setTimeout(() => {
        document.body.classList.add('loaded');
    }, 100);
    const navLinks = document.querySelectorAll('.toolbar a');
    navLinks.forEach(link => {
        link.addEventListener('click', handleNavigationTransition);
    });
}

/**
 * Check for missing modules and display warning banner
 */
async function checkMissingModules() {
    try {
        const response = await fetch(`${baseURL}/check_missing_modules`, {
            method: 'GET',
            headers: {
                'Accept': 'application/json',
            },
            mode: 'cors'
        });

        if (!response.ok) {
            // If endpoint fails, hide warning (backend might not be running)
            hideMissingModulesWarning();
            return;
        }

        const result = await response.json();
        const warningEl = document.getElementById('missing-modules-warning');
        const detailsEl = document.getElementById('warning-details');
        const closeBtn = document.getElementById('close-warning');

        if (!warningEl || !detailsEl || !closeBtn) {
            return; // Elements not found
        }

        const allWarnings = result.warnings || {};
        
        // Keep dismissed keys that still appear
        const dismissedWarnings = JSON.parse(localStorage.getItem('dismissedWarnings') || '[]');
        const currentWarningKeys = Object.keys(allWarnings);
        
        // Clear dismissed keys that no longer appear (they've been fixed)
        const stillDismissed = dismissedWarnings.filter(key => currentWarningKeys.includes(key));
        if (stillDismissed.length !== dismissedWarnings.length) {
            localStorage.setItem('dismissedWarnings', JSON.stringify(stillDismissed));
        }

        const activeWarnings = {};
        for (const [key, value] of Object.entries(allWarnings)) {
            if (!stillDismissed.includes(key)) {
                activeWarnings[key] = value;
            }
        }

        if (Object.keys(activeWarnings).length === 0) {
            hideMissingModulesWarning();
            return;
        }

        let warningHTML = '';
        const warningEntries = Object.entries(activeWarnings);
        for (let i = 0; i < warningEntries.length; i++) {
            const [warningKey, warningInfo] = warningEntries[i];
            const description = warningInfo.description || warningKey;
            const solution = warningInfo.solution || '';
            
            if (warningInfo.type === 'missing_module') {
                // Extract module name from solution (pip install <module>)
                const moduleMatch = solution.match(/pip install (.+)/);
                const moduleName = moduleMatch ? moduleMatch[1] : warningKey.replace('module_', '');
                warningHTML += `${description}: Missing module <code>${moduleName}</code>. Install with: <code>${solution}</code>`;
            } else if (warningInfo.type === 'missing_api_key') {
                warningHTML += `${description}: ${warningInfo.message}. ${solution}`;
            } else {
                warningHTML += `${description}: ${warningInfo.message || ''}`;
            }
            
            if (i < warningEntries.length - 1) {
                warningHTML += '<br>';
            }
        }

        detailsEl.innerHTML = warningHTML;
        warningEl.classList.remove('hidden');
        document.body.classList.add('warning-visible');

        // Add close button handler
        closeBtn.onclick = function() {
            // Store dismissed warnings in localStorage
            const allWarningKeys = Object.keys(result.warnings || {});
            localStorage.setItem('dismissedWarnings', JSON.stringify(allWarningKeys));
            hideMissingModulesWarning();
        };

    } catch (error) {
        console.error('Error checking for missing modules:', error);
        // Hide warning on error (backend might not be available)
        hideMissingModulesWarning();
    }
}

/**
 * Hide the missing modules warning banner
 */
function hideMissingModulesWarning() {
    const warningEl = document.getElementById('missing-modules-warning');
    if (warningEl) {
        warningEl.classList.add('hidden');
        document.body.classList.remove('warning-visible');
    }
}

document.addEventListener('DOMContentLoaded', function() {
    const questionInput = document.getElementById('question');
    const submitButton = document.getElementById('submit');
    const exampleQuestions = document.querySelectorAll('.example-question');
    
    setupExportMenu();
    setupRefineButton();
    applyDevModeVisibility();

    // Compact search bar (visible only when an answer is showing).
    const compactInput = document.getElementById('compact-question');
    const compactSubmit = document.getElementById('compact-submit');
    if (compactInput && compactSubmit) {
        const syncCompact = () => {
            const hasText = (compactInput.value || '').trim().length > 0;
            compactSubmit.disabled = !hasText;
        };
        syncCompact();
        compactInput.addEventListener('input', syncCompact);
        compactInput.addEventListener('keydown', (ev) => {
            if (ev.key === 'Enter' && !compactSubmit.disabled) {
                ev.preventDefault();
                compactSubmit.click();
            }
        });
        compactSubmit.addEventListener('click', () => {
            const q = (compactInput.value || '').trim();
            if (!q) return;
            if (document.body.classList.contains('is-search-mode')) {
                resetToHomeState({ focusInput: false });
                questionInput.value = q;
                questionInput.dispatchEvent(new Event('input', { bubbles: true }));
                submitButton.click();
            }
        });
    }

    // Returning from same-tab Article Analysis: restore only the exact
    // completed answer saved by the search, and only when the question is
    // still present. Fresh visits remain on the normal homepage.
    try {
        if (sessionStorage.getItem('nn-return-from-analysis') === '1') {
            sessionStorage.removeItem('nn-return-from-analysis');
            const storedQuestion = (localStorage.getItem('answerQuestion') || '').trim();
            if (storedQuestion && localStorage.getItem('generatedAnswer')) {
                enterSearchMode();
                const compactQuestion = document.getElementById('compact-question');
                if (compactQuestion) compactQuestion.value = storedQuestion;
                displayStoredAnswer(storedQuestion);
            }
        }
    } catch (_) { /* keep homepage usable if storage is unavailable */ }

    setupQuestionsCircularScroll();
    wireHomepageQuestionClicks();

    initializeResizeHandle();
    updateGlassElementColors();
    initializePageTransitions();

    // Keep Search disabled until the input has text.
    const inputWrap = questionInput.closest('.nn-input-wrap');
    const updateSubmitState = () => {
        const hasText = (questionInput.value || '').trim().length > 0;
        submitButton.disabled = !hasText;
        submitButton.setAttribute('aria-disabled', (!hasText).toString());
    };
    updateSubmitState();
    questionInput.addEventListener('input', updateSubmitState);

    exampleQuestions.forEach(question => {
        question.addEventListener('click', function() {
            questionInput.value = this.textContent;
            updateSubmitState();
            submitButton.click();
        });
    });

    // Make the brand logo and the "Home" nav link reset to the home state
    // instead of doing a full page reload. From `about.html` / `contact.html`
    // the link still navigates normally (different page), so we only intercept
    // the click when we're already on `index.html`.
    const isHomePage = !/(about|contact)\.html(\?|#|$)/.test(window.location.pathname + window.location.search + window.location.hash);
    if (isHomePage) {
        const homeAnchors = document.querySelectorAll(
            'a.nn-brand, ' +
            'nav.nn-links a[href$="index.html"], ' +
            'a.nn-compact-brand, ' +
            'nav.nn-compact-nav a[href$="index.html"]'
        );
        homeAnchors.forEach((anchor) => {
            anchor.addEventListener('click', function(event) {
                event.preventDefault();
                resetToHomeState({ focusInput: true });
            });
        });
    }

    // Load recent questions if chat history is enabled
    try {
        const chatHistoryEnabled = (window.env && window.env.USER_FLOW && window.env.USER_FLOW.chat_history && window.env.USER_FLOW.chat_history.visible) || false;
        renderRecentQuestions();
    } catch (e) { console.warn('Could not determine chat history setting', e); }

    checkMissingModules();
    setInterval(checkMissingModules, 30000);
});
