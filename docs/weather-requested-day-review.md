# Requested weather day follow-on

Stacked on upstream PR28 at780ee503dcec21f4bfb3c5b9fa4676fa50d0e4e6.

A tomorrow question previously received current conditions and today's range. This fix selects Open-Meteo daily rows by the target provider-local date, separates cache entries by requested day, invalidates cache entries across provider-local midnight, and abstains for unavailable or unsupported horizons. Missing temperatures are not converted to zero or missing codes to clear skies. wttr remains a current-only fallback because this response does not give a reliable timezone offset for validating tomorrow.

Verification: 24 new day/boundary checks plus31 existing live-source checks, 55 passed in the full fetched checkout. Tests use mocked HTTP. Original source on the17 initial regression cases:13 failed/4 passed. A complete backend-suite attempt stopped at8collection errors, including missing newsapi/json5 and existing test module-stub contamination. No full-suite-green claim or live provider/browser qualification. Geocoding ambiguity and sports date semantics remain outside this change.

No merge, deployment, or paid calls. Review this as a follow-on to PR28, not as a second independent implementation of its sources.
