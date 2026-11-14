// Run from newsnerd/customnerd-website: node tests/unit/test_groundnews_rating.js
'use strict';
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const src = fs.readFileSync(path.resolve(__dirname, '..', '..', 'index.js'), 'utf8');
const slice = (marker) => {
    const start = src.indexOf(marker);
    assert(start >= 0, `missing ${marker}`);
    return src.slice(start, src.indexOf('\n}', start) + 2);
};
const ratingsTable = src.slice(src.indexOf('const GROUND_NEWS_RATINGS'), src.indexOf('};', src.indexOf('const GROUND_NEWS_RATINGS')) + 2);
const sandbox = { URL };
vm.runInNewContext([
    ratingsTable,
    slice('function escapeHtml(value) {'),
    slice('function groundNewsRating(citation) {'),
    slice('function groundNewsCreditLink(gn) {'),
    'this.groundNewsRating = groundNewsRating; this.groundNewsCreditLink = groundNewsCreditLink;',
].join('\n'), sandbox);
const { groundNewsRating, groundNewsCreditLink } = sandbox;
const gn = (factuality, source_url = 'https://ground.news/interest/nbc-news') => ({ _groundnews: { factuality, source_url, bias: 'Lean Left' } });

let n = 0;
const t = (name, fn) => { fn(); n++; console.log(`  PASS  ${name}`); };

t('rated outlet shows a ground.news label', () => {
    const r = groundNewsRating(gn('Very High'));
    assert.strictEqual(r.label, 'ground.news factuality rating: Very High');
    assert.strictEqual(r.modifier, 'very-high');
    assert.strictEqual(r.url, 'https://ground.news/interest/nbc-news');
});
t('every published rating maps to a style', () => {
    for (const v of ['Very High', 'High', 'Mixed', 'Low', 'Very Low']) assert(groundNewsRating(gn(v)), v);
});
t('unrated outlets fall back (Unknown / Not Detected / empty / missing)', () => {
    for (const v of ['Unknown', 'Not Detected', '', null]) assert.strictEqual(groundNewsRating(gn(v)), null, String(v));
    assert.strictEqual(groundNewsRating({}), null);
    assert.strictEqual(groundNewsRating({ _groundnews: 'Not Detected' }), null);
});
t('credit link only to https ground.news pages', () => {
    assert.strictEqual(groundNewsRating(gn('High', 'javascript:alert(1)')).url, '');
    assert.strictEqual(groundNewsRating(gn('High', 'https://ground.news.evil.example/x')).url, '');
    assert.strictEqual(groundNewsRating(gn('High', 'http://ground.news/interest/x')).url, '');
    assert.strictEqual(groundNewsRating(gn('High', 'Not Detected')).url, '');
});
t('bias is never part of the label', () => {
    assert(!/lean|left|right|bias/i.test(groundNewsRating(gn('High')).label));
});
t('credit link markup is escaped and empty without a url', () => {
    assert(groundNewsCreditLink(groundNewsRating(gn('High'))).includes('href="https://ground.news/interest/nbc-news"'));
    assert.strictEqual(groundNewsCreditLink(groundNewsRating(gn('High', ''))), '');
    assert.strictEqual(groundNewsCreditLink(null), '');
});
console.log(`\nAll ${n} tests passed.`);
