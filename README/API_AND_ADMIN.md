[← Back to README](../README.md)

# API & Admin Console

## Public Endpoints

- `GET /` — Search web interface
- `GET /admin` — Administrator console
- `GET /api/health` — Health status and indexed page count
- `GET /api/policy/public` — Active public policy flags (`safesearch_locked`, `allowlist_only_mode`, `force_local_only`, `default_search_mode`, `active_provider_label`, `indexed_page_count`)
- `GET /api/search?q=...&mode=...&limit=...&lang=...` — SafeSearch-enforced search across `hybrid`, `local_only`, or `web_only` with optional result language filter (`any`, `en`, `de`, `es`, `fr`)
- `GET /api/suggestions?q=...` — SafeSearch-filtered local title suggestions

## Admin Endpoints

All `/api/admin/*` routes require the `X-Admin-Token` header matching `SEARCH_ENGINE_ADMIN_PIN` (default `admin`).

- `GET /api/admin/overview` — Masked policy settings, aggregate stats, indexed count, and recent crawl jobs
- `PUT /api/admin/policy` — Update `force_local_only`, `allowlist_only_mode`, `default_search_mode`, `active_provider`, API keys/URLs, `cache_ttl_seconds`, `allowed_domains`, `blocked_domains`, and `custom_blocked_keywords`
- `POST /api/admin/provider/test` — Test connectivity to the selected external provider
- `POST /api/admin/cache/clear` — Clear cached external search results
- `GET /api/admin/pages` / `POST /api/admin/pages` / `DELETE /api/admin/pages/{page_id}` — Search, manually add (with SafeSearch check), or delete Local Index pages
- `POST /api/admin/crawl` / `GET /api/admin/crawl` / `GET /api/admin/crawl/{job_id}` — Launch and monitor background BFS crawl jobs

---

[← Back to README](../README.md)
