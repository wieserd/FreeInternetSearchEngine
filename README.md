![FreeInternetSearchEngine](README/banner.jpg)

# FreeInternetSearchEngine

**A free web search for schools, organizations, etc.**

FreeInternetSearchEngine is a self-hosted, Google-independent search engine combining a **custom polite web crawler + SQLite FTS5 index** with **independent external search providers** (Brave Search, Mojeek, self-hosted SearXNG, or Wikipedia/Simple Wikipedia) and **server-locked SafeSearch** with zero user tracking.

## Key Features

- **Google-Independent Web & Academic Search** — Backed by Brave Search API, Mojeek API, self-hosted SearXNG (excluding Google), Wikipedia / Simple Wikipedia, and a dedicated **Academic** tab querying **arXiv**, **OpenAlex**, and **PubMed** live with direct PDF links and APA/MLA/BibTeX citations.
- **Smart Local FTS5 Index & Polite Crawler** — Crawl approved websites (`robots.txt`-compliant, `sitemap.xml` discovery, scheduled background recrawls, dead `404`/`410` link pruning, SSRF-guarded, BM25-ranked) with exact `"phrase"` matching, `-exclusions`, `site:` domain filters, prefix matching, and typo-tolerant fuzzy fallback.
- **Server-Locked SafeSearch** — Enforced across queries, URLs, domain allowlists/blocklists (preloaded with arXiv, Wikipedia, NASA, OpenStax, Gutenberg, and more), HTML `rating`/`RTA` meta tags, and search results; cannot be disabled by users.
- **No-Code Appearance & Branding** — Customize site title, colors, presets, logo upload, quick-topic chips, layout density, and optional custom CSS directly from `/admin` with JSON theme export/import.
- **Accessible & Multilingual** — Built-in Light, Dark, and High-Contrast themes, text size scaling, dyslexia-friendly reading mode, keyboard shortcuts, and 4 UI/result languages (`EN`, `DE`, `ES`, `FR`).
- **Zero Tracking & Zero Ads** — No accounts, no IP logging, no search-history logs, and no external frontend CDNs or fonts.

## Quick Start

```bash
python3 run.py
```

- **Search UI**: `http://127.0.0.1:8000`
- **Admin Console**: `http://127.0.0.1:8000/admin` (default dev PIN: `admin`, configurable via `SEARCH_ENGINE_ADMIN_PIN`)

## Documentation

| Section | Description |
|---|---|
| [Quick Start](README/QUICKSTART.md) | Setup, running locally, and executing the offline test suite |
| [Configuration & Providers](README/CONFIGURATION.md) | `SEARCH_ENGINE_*` environment variables, external providers, and caching |
| [Architecture & Crawler](README/ARCHITECTURE.md) | Hybrid search flow, SQLite FTS5 ranking, `WebCrawler`, and project layout |
| [SafeSearch & Privacy](README/SAFESEARCH_AND_PRIVACY.md) | Multi-layer SafeSearch filtering and zero-tracking guarantees |
| [API & Admin Console](README/API_AND_ADMIN.md) | Public and PIN-protected REST endpoints and Admin Console features |

## License

Licensed under the MIT License — see [LICENSE.md](LICENSE.md).
