// Run from newsnerd/customnerd-website: node tests/newsnerd_frontend_regression.test.js
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');

const indexJs = fs.readFileSync('index.js', 'utf8');
const referenceJs = fs.readFileSync('reference.js', 'utf8');

function slice(startMarker) {
  const start = indexJs.indexOf(startMarker);
  assert(start >= 0, `missing ${startMarker}`);
  return indexJs.slice(start, indexJs.indexOf('\n}', start) + 2);
}

assert(!indexJs.includes('DietNerd is an exploratory tool'), 'NewsNerd must not show DietNerd fallback copy');
assert(indexJs.includes('NewsNerd is an exploratory news-research tool'));
assert(!/decodeHTML\(format/.test(indexJs), 'escaped markup must not be decoded before innerHTML');
assert(!indexJs.includes('decodeHTML(formattedReferences)'));
assert(!indexJs.includes('decodeHTML(formattedGoogleReferences)'));
assert(referenceJs.includes("['http:', 'https:'].includes(parsed.protocol)"), 'reference URLs must be protocol-checked');
{ const a = indexJs.slice(indexJs.indexOf('const analysisUrl = `reference.html?'), indexJs.indexOf('\n', indexJs.indexOf('const analysisUrl = `reference.html?'))); assert(a.includes('&result=${encodeURIComponent(referenceResultId)}'), 'Sources-panel Analyze links must carry the answer snapshot id (PR #9)'); }

const sandbox = {};
vm.runInNewContext([
  // index.js global from PR #9 (citation snapshots); null = no saved snapshot.
  'var referenceResultId = null;',
  slice('function escapeHtml(value) {'),
  slice('const formatText = (input, disclaimer) => {'),
  slice('function getCitationScopeNote(citation) {'),
  slice('function withCitationScopeNote(title, citation) {'),
  slice('const formatRawReferences = (rawText) => {'),
  slice('function formatReferencesFromData('),
  'this.formatText = formatText; this.formatReferencesFromData = formatReferencesFromData;'
].join('\n'), sandbox);

const payload = '<img src=x onerror="globalThis.__xss=1"> **safe bold**';
const rendered = sandbox.formatText(payload);
assert(rendered.includes('&lt;img src=x onerror=&quot;globalThis.__xss=1&quot;&gt;'));
assert(!rendered.includes('<img'));
assert(rendered.includes('<strong>safe bold</strong>'));
assert(sandbox.formatText('### Heading').includes('<h3 class="nn-doc-h3">Heading</h3>'), 'headings still render');

const refs = sandbox.formatReferencesFromData([
  { title: '<img src=x onerror=alert(1)>Title', source: '<b>src</b>', journal: 'J' }
], '', 'References:', 'main');
assert(!refs.includes('<img'), 'citation title must be escaped');
assert(refs.includes('&lt;img src=x onerror=alert(1)&gt;Title'));
const raw = sandbox.formatReferencesFromData([], '[1] <script>x()</script> https://example.com/a', 'References:', 'main');
assert(!raw.includes('<script>'), 'raw references must be escaped');
assert(raw.includes('<a href="https://example.com/a" target="_blank" rel="noopener noreferrer">'), 'raw reference links still render with clean attributes');
const quoted = sandbox.formatReferencesFromData([], '[2] Smith. "Quoted title" https://example.com/b', 'References:', 'main');
assert(quoted.includes('<em>&quot;Quoted title&quot;</em>'), 'quoted titles still italicised');
assert(quoted.includes('<a href="https://example.com/b" target="_blank"'), 'links next to quoted titles keep clean attributes');
console.log('NewsNerd frontend regression checks passed');
