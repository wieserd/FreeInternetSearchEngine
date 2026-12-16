# FreeInternetSearchEngine

**A free web search for schools, organizations, etc.**

FreeInternetSearchEngine is a self-hosted, Google-independent search web application built for schools, organizations, and communities. It combines:

1. **Custom Educational Crawler + SQLite FTS5 Search Index**: Crawl approved educational websites politely (`robots.txt`-compliant, SSRF-protected, SafeSearch-screened) and search them with BM25 ranking and highlighted snippets. Comes pre-seeded with 16 starter educational articles across science, math, history, literature, and computer science.
2. **Independent External Web Index**: Connect to non-Google search indexes (**Brave Search API**, **Mojeek API**, self-hosted **SearXNG** with Google excluded, or zero-key **Wikipedia / Simple Wikipedia**).
3. **Server-Enforced SafeSearch & Privacy**:
   - SafeSearch is locked strictly on the server (query screening, domain blocklist + subdomain matching, optional allowlist-only mode, HTML `rating` / `RTA` meta tag screening, and result content filtering).
   - Zero ads, zero student accounts, zero IP or search-history logging, and zero external CDN/font requests.

## Quick Start

```bash
python3 run.py
```

Then open:
- Student Search UI: `http://127.0.0.1:8000`
- Admin Console: `http://127.0.0.1:8000/admin` (default dev PIN: `school-admin`)

## Environment Configuration

| Variable | Description | Default |
|---|---|---|
| `SCHOOL_SEARCH_ADMIN_PIN` | Administrator PIN for `/admin` and `/api/admin/*` | `school-admin` |
| `BRAVE_API_KEY` | Brave Search API key (`safesearch=strict`) | _(unset)_ |
| `MOJEEK_API_KEY` | Mojeek API key (`safe=1`) | _(unset)_ |
| `SEARXNG_URL` | Base URL for a self-hosted SearXNG instance (`safesearch=2`) | _(unset)_ |
| `SCHOOL_SEARCH_DB_PATH` | Path to the SQLite database file | `data/school_search.db` |
| `SCHOOL_SEARCH_HOST` | Bind host | `127.0.0.1` |
| `SCHOOL_SEARCH_PORT` | Bind port | `8000` |

If no external API keys are set, FreeInternetSearchEngine defaults to **Wikipedia (EN)** alongside the local **School Index** and can also be locked to **School Index Only** from the Admin Console.

## Running Tests

```bash
python3 -m pytest -v
```

## License

Licensed under the MIT License — see [LICENSE.md](LICENSE.md).
