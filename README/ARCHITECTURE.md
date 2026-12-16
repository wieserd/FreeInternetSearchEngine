[← Back to README](../README.md)

# Architecture & Custom Crawler

## Hybrid Search Flow

1. **Query Screening**: `SafeSearchEngine.check_query()` inspects every incoming query before any local lookup or external API call runs.
2. **Local Index (`app/db.py`)**: SQLite FTS5 (`pages_fts` using `porter unicode61` tokenization) parses exact `"phrases"`, `-exclusions`, and `site:` domain filters, ranks with BM25 (`title`, `headings`, `description`, `body`, `url`), falls back across prefix `AND` -> `OR` -> `difflib` fuzzy typo correction ("Did you mean"), and produces HTML-escaped `<mark>` snippets.
3. **External Web & Academic Indexes (`app/providers.py`)**: In `hybrid` or `web_only` mode, `SearchService` queries the configured non-Google provider; in `academic` mode, `AcademicMetaProvider` queries **arXiv**, **OpenAlex**, and **PubMed** concurrently (zero API keys required) and returns structured author/year/venue/citation/PDF metadata.
4. **Merge & Filter (`app/search_service.py`)**: Local and external results are deduplicated by normalized URL (preferring the **Local Index** badge in hybrid mode), filtered by any `site:` operator and SafeSearch rules, and returned cleanly.

## Custom Polite Web Crawler (`app/crawler.py`)

`WebCrawler` performs asynchronous breadth-first crawling (`max_pages` 1–100, `max_depth` 0–3) from `/admin`:

- **SSRF Protection**: `is_safe_crawl_target()` permits only `http://` and `https://` and blocks `localhost`, `.local`, `.internal`, and resolved private, loopback, link-local, multicast, or reserved IP ranges.
- **`robots.txt` & `sitemap.xml` Discovery**: Parses `/robots.txt` per origin via `RobotFileParser` and extracts `Sitemap:` directives (falling back to `/sitemap.xml`), supporting `.xml`, gzipped `.xml.gz`, and `<sitemapindex>` child sitemaps.
- **Scheduled Recrawls & Dead-Link Pruning (`app/scheduler.py`)**: `CrawlScheduler` periodically refreshes configured sites and prunes crawled pages returning HTTP `404` or `410` while keeping manual/seed entries intact.
- **Pre-Index SafeSearch**: Checks URLs, HTML `rating` / `RTA` meta tags, titles, and extracted body text before inserting into `pages` / `pages_fts`.

## Project Layout

```text
.
├── app/
│   ├── config.py          # Environment settings & default policy
│   ├── db.py              # SQLite + FTS5 schema, BM25 search, cache, policy & stats
│   ├── safesearch.py      # Query, URL, domain, meta-tag & content filtering
│   ├── seed_data.py       # 22 starter educational & research documents
│   ├── crawler.py         # Polite BFS & sitemap.xml WebCrawler with dead-link pruning
│   ├── scheduler.py       # Background recurring recrawl & pruning scheduler
│   ├── providers.py       # Brave, Mojeek, SearXNG, Wikipedia, arXiv, OpenAlex & PubMed providers
│   ├── search_service.py  # Hybrid search orchestrator & deduplication
│   └── main.py            # FastAPI routes, lifespan, and admin auth
├── static/                # Zero-CDN HTML/CSS/JS for Search UI & Admin Console
├── tests/                 # Offline pytest suite
├── README/                # Modular documentation & banner
└── run.py                 # Uvicorn entrypoint
```

---

[← Back to README](../README.md)
