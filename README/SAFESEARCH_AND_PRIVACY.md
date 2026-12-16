[← Back to README](../README.md)

# SafeSearch & Privacy

## Defense-in-Depth SafeSearch (`app/safesearch.py`)

SafeSearch is locked strictly at the server (`safesearch_locked = True`). Client query parameters such as `?safesearch=off` are ignored, and all external providers hardcode strict SafeSearch flags.

Filtering runs across four layers:

1. **Query Screening**: Normalizes Unicode (NFKD), strips zero-width characters, applies token-level leetspeak normalization (`0->o`, `1->i`, `3->e`, `4->a`, `5->s`, `@->a`, `$->s`), and matches built-in + custom blocked terms on whole-word boundaries to avoid false positives on benign academic terms.
2. **URL & Domain Rules**: Blocks non-`http(s)` schemes, matches `blocked_domains` (including subdomains like `sub.blocked.com`), and optionally enforces `allowlist_only_mode` against `allowed_domains`.
3. **HTML Rating Tags**: During crawling, rejects pages declaring adult `rating` meta tags (`adult`, `mature`, `restricted`, `18+`, `x`, or `RTA-5042-1996-1400-1577-RTA`).
4. **Result Post-Filtering**: Filters every local and external search result (including cached external results) against current policy rules before returning JSON to the browser.

## Privacy Guarantees

- **No Tracking**: Zero user accounts, zero cookies/analytics, zero IP logging, and zero individual search-history storage.
- **Aggregate Counters Only**: Only `total_searches`, `blocked_searches`, and `cache_hits` integer counters are stored in SQLite.
- **Zero External Frontend Requests**: All HTML, CSS, and JavaScript assets are served locally from `static/` with `<meta name="referrer" content="no-referrer">` and no third-party fonts or CDNs.

---

[← Back to README](../README.md)
