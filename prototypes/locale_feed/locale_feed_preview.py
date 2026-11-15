"""Build an offline locale-feed review page from saved NewsNerd result JSON.
No imports from the application, requests, scraping, models, or live defaults.
"""
import argparse
import html
import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
import zipfile

UNKNOWN = 'unknown'
UNMAPPED = 'Unmapped locale'
MAX_BYTES = 10 * 1024 * 1024


def safe_url(value):
    if not isinstance(value, str) or any(ord(c) < 33 for c in value):
        return ''
    try:
        u = urlsplit(value)
        if u.scheme.lower() not in ('http', 'https') or not u.hostname or u.username or u.password:
            return ''
        u.port  # reject malformed ports
        return urlunsplit((u.scheme.lower(), u.netloc.lower(), u.path, u.query, ''))
    except ValueError:
        return ''


def text(value, fallback=''):
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def normalize(records, locales=None):
    """Keep exact URL-query identity. Never infer place from language or story text.

    locales is an optional explicit hostname -> {label, evidence_url} mapping.
    It must be reviewed separately; evidence_url is provenance, not verification.
    """
    locales = locales or {}
    by_url = {}
    rejected = 0
    for origin, document in records:
        if not isinstance(document, dict):
            rejected += 1
            continue
        result = document.get('result', document)
        if not isinstance(result, dict) or not isinstance(result.get('citations_obj', []), list):
            rejected += 1
            continue
        for raw in result.get('citations_obj', []):
            if not isinstance(raw, dict):
                rejected += 1
                continue
            url = safe_url(raw.get('url'))
            if not url:
                rejected += 1
                continue
            if url in by_url:
                if origin not in by_url[url]['saved_in']:
                    by_url[url]['saved_in'].append(origin)
                continue
            host = urlsplit(url).hostname
            mapping = locales.get(host, {})
            mapping = mapping if isinstance(mapping, dict) else {}
            evidence = safe_url(mapping.get('evidence_url'))
            label = text(mapping.get('label')) if evidence else ''
            rating = text(raw.get('source_factuality'), UNKNOWN).lower().replace(' ', '_')
            if rating not in ('very_high', 'high', 'mixed', 'low', 'very_low'):
                rating = UNKNOWN
            # Readership must be per-article source metadata, not a run filter.
            visits = raw.get('daily_visits_snapshot')
            if isinstance(visits, bool) or not isinstance(visits, (int, float)) or visits < 0 or visits != visits or visits == float('inf'):
                visits = None
            by_url[url] = {
                'number': len(by_url) + 1,
                'title': text(raw.get('title'), 'Untitled saved item'),
                'source': text(raw.get('source'), host),
                'url': url,
                'locale': label or UNMAPPED,
                'locale_evidence': evidence if label else '',
                'language': text(raw.get('source_language'), UNKNOWN).lower(),
                'factuality': rating,
                'daily_visits': visits,
                'saved_in': [origin],
            }
    return {'items': list(by_url.values()), 'rejected': rejected, 'input_records': len(records)}


def load_records(paths):
    records = []
    for path in paths:
        path = Path(path)
        if path.suffix.lower() == '.zip':
            with zipfile.ZipFile(path) as archive:
                names = [n for n in archive.infolist() if n.filename.endswith('.json') and not n.is_dir()]
                if len(names) > 250:
                    raise ValueError('Too many JSON records in archive (maximum 250)')
                if sum(n.file_size for n in names) > 25 * MAX_BYTES:
                    raise ValueError('Archive JSON exceeds 250 MiB')
                for item in sorted(names, key=lambda n: n.filename):
                    if item.file_size > MAX_BYTES:
                        raise ValueError('JSON record exceeds 10 MiB')
                    # Read bytes only. Never extract archive paths to the filesystem.
                    records.append((Path(item.filename).name, json.loads(archive.read(item))))
        else:
            if path.stat().st_size > MAX_BYTES:
                raise ValueError('JSON record exceeds 10 MiB')
            records.append((path.name, json.loads(path.read_text(encoding='utf-8'))))
    return records


def render(data):
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    return PAGE.replace('__PAYLOAD__', payload)


PAGE = r'''<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Locale feed - offline review</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f2ec;color:#202822;font:16px/1.5 system-ui,sans-serif}main{max-width:1060px;margin:auto;padding:40px 28px}h1{font:600 clamp(30px,5vw,48px)/1.15 Georgia,serif;margin:10px 0 18px}h2{font:600 25px/1.3 Georgia,serif;margin:28px 0 12px}.eyebrow{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#49654f}p{max-width:76ch}.notice{border-left:4px solid #ae7833;background:#fff9ed;padding:14px 18px}.filters{padding:20px;background:#fff;border:1px solid #d4dbd2;border-radius:10px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:24px 0 12px}label{font-size:13px;color:#354737}select,input[type=number]{width:100%;display:block;font:inherit;padding:9px;margin-top:4px;min-width:0;border:1px solid #98aa98;border-radius:5px;background:#fff;color:#202822}.check{display:flex;gap:8px;align-items:center;grid-column:1/-1}button{padding:8px 14px;border:1px solid #49654f;border-radius:5px;background:#fff;color:#354737;font:inherit;cursor:pointer}button:hover{background:#eef3ed}:focus-visible{outline:3px solid #b7782b;outline-offset:3px}.summary{color:#526055;font-size:14px}.card{padding:20px;background:#fff;border:1px solid #d4dbd2;border-radius:8px;margin:12px 0}.source{font-size:13px;color:#526055}.card h3{font-size:19px;line-height:1.4;margin:8px 0;overflow-wrap:anywhere}a{color:#254e39;text-decoration-thickness:1px;text-underline-offset:3px}.tags{font-size:12px;color:#526055;display:flex;gap:8px;flex-wrap:wrap}.tag{background:#f1f4ef;padding:3px 8px;border-radius:4px}.provenance{font-size:12px;color:#526055;overflow-wrap:anywhere}footer{margin-top:30px;border-top:1px solid #bdcabc;padding-top:16px;font-size:13px;color:#526055}#empty{padding:24px;background:white;border:1px dashed #98aa98;border-radius:8px}@media(max-width:600px){main{padding:24px 16px}.filters{grid-template-columns:1fr;padding:16px}.card{padding:16px}}
</style>
<main><div class="eyebrow">NewsNerd / design prototype</div><h1>A front page by locale</h1>
<p>Review grouping and discovery filters using saved citations. This page runs offline and makes no network or model calls.</p>
<p class="notice"><strong>Saved query output, not a news front page.</strong> Titles and source labels below are copied from supplied records, not independently verified here. Input order is preserved, not a popularity or importance ranking. No publication-location mapping is inferred from language, outlet names or story text.</p>
<section class="filters" aria-label="Discovery filters">
<label>Publication locale<select id="locale"><option value="">All locales</option></select></label>
<label>Source language<select id="language"><option value="">All languages</option></select></label>
<label>Saved factuality label<select id="rating"><option value="">All labels</option><option value="high,very_high">High / very high only</option><option value="mixed">Mixed only</option><option value="unknown">Unknown only</option></select></label>
<label>Minimum daily visits<input id="minimum" type="number" min="0" placeholder="No minimum" aria-describedby="visits-note"></label>
<label>Maximum daily visits<input id="maximum" type="number" min="0" placeholder="No maximum" aria-describedby="visits-note"></label>
<label class="check"><input id="missing" type="checkbox" checked>Keep items with no readership estimate</label>
<button id="reset" type="button">Reset filters</button>
</section><p id="visits-note" class="summary">Readership is a saved estimate when provided, not a live count. A run's selected filter bounds are never copied into an outlet's estimate. Unknown factuality is separate from Mixed.</p>
<p id="status" class="summary" role="status" aria-live="polite"></p><div id="feed"></div><p id="empty" hidden></p>
<noscript>This offline preview needs JavaScript to display saved items and filters.</noscript>
<footer>No live defaults changed. No source scraping, story clustering, translation, synthesis or paid calls. A front-page collector and reviewed outlet-locale mapping are separate next steps. Locale evidence links, if configured, are supplied mapping provenance, not a verification result.</footer></main>
<script type="application/json" id="data">__PAYLOAD__</script>
<script>
'use strict';
const model=JSON.parse(document.getElementById('data').textContent), items=model.items;
const byId=id=>document.getElementById(id), feed=byId('feed');
const controls=['locale','language','rating','minimum','maximum','missing'];
for(const [id,key] of [['locale','locale'],['language','language']])for(const value of [...new Set(items.map(x=>x[key]))].sort()){const option=document.createElement('option');option.value=value;option.textContent=value;byId(id).append(option)}
function node(tag,text,cls){const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e}
function link(text,url){const e=node('a',text);e.href=url;e.target='_blank';e.rel='noopener noreferrer';return e}
function render(){
 const lo=byId('minimum').value===''?null:Number(byId('minimum').value),hi=byId('maximum').value===''?null:Number(byId('maximum').value);
 const invalid=(lo!==null&&(!Number.isFinite(lo)||lo<0))||(hi!==null&&(!Number.isFinite(hi)||hi<0))||(lo!==null&&hi!==null&&lo>hi);
 const shown=invalid?[]:items.filter(x=>(!byId('locale').value||x.locale===byId('locale').value)&&(!byId('language').value||x.language===byId('language').value)&&(!byId('rating').value||byId('rating').value.split(',').includes(x.factuality))&&(x.daily_visits===null?byId('missing').checked:((lo===null||x.daily_visits>=lo)&&(hi===null||x.daily_visits<=hi))));
 feed.replaceChildren();
 for(const locale of [...new Set(shown.map(x=>x.locale))]){
  const section=document.createElement('section');section.append(node('h2',locale));
  for(const x of shown.filter(x=>x.locale===locale)){
   const card=node('article','','card');card.append(node('div',x.source,'source'));
   const heading=node('h3','');heading.append(link(x.number+'. '+x.title,x.url));card.append(heading);
   const tags=node('div','','tags');for(const t of [x.language,x.factuality.replaceAll('_',' '),x.daily_visits===null?'Readership unavailable':'~'+x.daily_visits.toLocaleString()+' visits/day'])tags.append(node('span',t,'tag'));card.append(tags);
   card.append(node('p','Saved in: '+x.saved_in.join(', '),'provenance'));
   if(x.locale_evidence){const p=node('p','','provenance');p.append(link('Supplied locale mapping evidence',x.locale_evidence));card.append(p)}section.append(card);
  }feed.append(section);
 }
 byId('status').textContent=shown.length+' of '+items.length+' saved items shown / '+model.input_records+' input records / '+model.rejected+' invalid entries skipped';
 byId('empty').hidden=shown.length>0;byId('empty').textContent=invalid?'Enter non-negative readership bounds with minimum no greater than maximum.':(items.length?'No saved items match these filters. Reset filters to broaden discovery.':'No usable citation records were supplied. No stories have been invented.');
}
for(const id of controls)byId(id).addEventListener('input',render);
byId('reset').addEventListener('click',()=>{for(const id of controls)if(id==='missing')byId(id).checked=true;else byId(id).value='';render()});render();
</script></html>'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inputs', nargs='+', help='Saved result JSON files or ZIP of saved JSON records')
    parser.add_argument('--locales', type=Path, help='Reviewed hostname mapping JSON, with label and evidence_url')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    mapping = json.loads(args.locales.read_text(encoding='utf-8')) if args.locales else {}
    if not isinstance(mapping, dict):
        parser.error('Locale mapping must be a JSON object')
    data = normalize(load_records(args.inputs), mapping)
    args.output.write_text(render(data), encoding='utf-8')
    print(str(args.output) + ': ' + str(len(data['items'])) + ' saved items; no network calls')


if __name__ == '__main__':
    main()
