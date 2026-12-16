[← Back to README](../README.md)

# Configuration & External Providers

## Environment Variables

| Variable | Description | Default |
|---|---|---|
| `SEARCH_ENGINE_ADMIN_PIN` | Administrator PIN for `/admin` and `/api/admin/*` | `admin` |
| `BRAVE_API_KEY` | Brave Search API key (`safesearch=strict`) | _(unset)_ |
| `MOJEEK_API_KEY` | Mojeek API key (`safe=1`) | _(unset)_ |
| `SEARXNG_URL` | Base URL for a self-hosted SearXNG instance (`safesearch=2`) | _(unset)_ |
| `SEARCH_ENGINE_DB_PATH` | Path to the SQLite database file | `data/search_engine.db` |
| `SEARCH_ENGINE_HOST` | Bind host | `127.0.0.1` |
| `SEARCH_ENGINE_PORT` | Bind port | `8000` |

## Independent Web Search Providers

FreeInternetSearchEngine never depends on Google Search. You can switch providers at runtime from the **Admin Console** (`/admin` -> **Independent Web Index**) or via environment variables:

| Provider | Key / URL Required | SafeSearch Parameter | Notes |
|---|---|---|---|
| **Wikipedia (EN)** | None | Built-in editorial scope | Default when no API keys are set |
| **Simple Wikipedia** | None | Built-in editorial scope | Easy-to-read summaries |
| **Brave Search API** | `BRAVE_API_KEY` | `safesearch=strict` | Independent full-web index |
| **Mojeek API** | `MOJEEK_API_KEY` | `safe=1` | Independent crawler & index |
| **Self-Hosted SearXNG** | `SEARXNG_URL` | `safesearch=2` | Queries `brave,mojeek,duckduckgo,wikipedia,qwant` (excludes Google) |
| **Disabled (`none`)** | None | N/A | Searches the **Local Index** only |

## Query Caching

External web results are cached in SQLite (`search_cache`) for `cache_ttl_seconds` (default `3600` seconds) to reduce latency and external API usage. SafeSearch allowlist/blocklist filters are still evaluated dynamically on cached entries so policy changes take effect immediately.

---

[← Back to README](../README.md)
