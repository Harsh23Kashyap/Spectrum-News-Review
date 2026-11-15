# Offline locale-feed review

This standalone prototype turns saved NewsNerd `result.citations_obj` records into a self-contained HTML review page. It does not import application modules or change the live UI, filters, deployment, source collection or model calls. Python standard library only.

## Use

From this directory:

```sh
python locale_feed_preview.py /path/to/saved-results.zip --output preview.html
python -m unittest -v
```

You can pass several saved JSON files instead of a ZIP. Open the generated HTML file locally. The ZIP reader reads JSON in memory and never extracts archive paths. It rejects oversized records and archives with more than 250 JSON records.

The page has locale, source-language, saved-factuality and explicit readership-minimum/maximum filters. Unknown factuality stays distinct from Mixed; missing readership is included by default, with a visible opt-out. Invalid ranges and empty selections have clear states. Reset restores broad discovery. Article numbers stay fixed through filtering.

## Locale mapping

No geography is inferred from source language, an outlet's name, the URL suffix or article text. Without a reviewed mapping, items stay in **Unmapped locale**. Supply an exact-hostname mapping with `--locales /path/to/locales.json`, for example:

```json
{
  "publisher.example": {
    "label": "Example locale",
    "evidence_url": "https://publisher.example/about"
  }
}
```

That example is illustrative, not a verified publisher. The evidence URL records the mapping's provenance; the prototype does not verify it. Each mapped card links to the supplied evidence. Publication locale is separate from the geography discussed in a story.

## Evidence and limits

- A saved query's citations are not a representative front page or a top-story ranking. Input order is preserved; no clustering, ranking, translation or synthesis is attempted.
- Titles, source names, language and rating badges are copied from supplied records and visibly labeled unverified saved output. The page does not establish whether a report is true.
- Identical normalized URLs (fragment removed, query retained) are collapsed in first-seen order. The first item's display metadata is retained and each distinct input filename is kept as provenance. This is not canonical-article or content-level deduplication.
- Readership is read only from an item's `daily_visits_snapshot`. A run's filter bounds are never used as an outlet estimate. Missing or invalid estimates remain unavailable.
- Broad discovery here is a prototype choice, not a recommendation to change production defaults. There is no hidden 20M readership maximum.
- The generated page has no external assets or fetches. Clicking a source or evidence link is a separate, explicit navigation. No source credentials or model keys are accepted or needed.
- Python tests cover input validation, URL safety, escaping, provenance, unknown labels, mappings, missing readership and archive handling. Browser checks should also cover filters, reset, empty states and narrow-screen layout.

For the supplied five saved runs, the prototype produced six saved citation cards, all English, all without a reviewed locale mapping or a per-item readership estimate. This checks the saved-output adapter and review UI, not live collection, factual accuracy, editorial coverage or multilingual quality. A real locale front page still needs a reviewed outlet catalog and a separately scoped collector.
