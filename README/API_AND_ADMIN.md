[← Back to README](../README.md)

# API & Admin Console

## Public Endpoints

- `GET /` — Search web interface
- `GET /admin` — Administrator console
- `GET /api/health` — Health status and indexed page count
- `GET /api/policy/public` — Active public policy flags (`safesearch_locked`, `allowlist_only_mode`, `force_local_only`, `default_search_mode`, `active_provider_label`, `indexed_page_count`)
- `GET /api/search?q=...&mode=...&limit=...&lang=...` — SafeSearch-enforced search across `hybrid`, `local_only`, `web_only`, or `academic` (arXiv + OpenAlex + PubMed), supporting `"exact phrase"`, `-exclude`, `site:`, and optional result language filter (`any`, `en`, `de`, `es`, `fr`)
- `GET /api/suggestions?q=...` — SafeSearch-filtered local title suggestions
- `GET /api/branding` — Public appearance settings (colors, site identity, layout, quick-topic chips)
- `GET /api/branding/logo` — Uploaded custom PNG/JPEG/WebP organization logo (if configured)
- `GET /api/branding/custom.css` — Optional admin-defined CSS stylesheet (`text/css`)

## Admin Endpoints

All `/api/admin/*` routes require the `X-Admin-Token` header matching `SEARCH_ENGINE_ADMIN_PIN` (default `admin`).

- `GET /api/admin/overview` — Masked policy settings, aggregate stats, indexed count, and recent crawl jobs
- `PUT /api/admin/policy` — Update `force_local_only`, `allowlist_only_mode`, `default_search_mode` (`hybrid`, `local_only`, `web_only`, `academic`), `active_provider`, API keys/URLs, `cache_ttl_seconds`, `allowed_domains`, `blocked_domains`, and `custom_blocked_keywords`
- `POST /api/admin/provider/test` — Test connectivity to the selected external provider
- `POST /api/admin/cache/clear` — Clear cached external search results
- `GET /api/admin/pages` / `POST /api/admin/pages` / `DELETE /api/admin/pages/{page_id}` — Search, manually add (with SafeSearch check), or delete Local Index pages
- `POST /api/admin/crawl` / `GET /api/admin/crawl` / `GET /api/admin/crawl/{job_id}` — Launch and monitor background BFS/sitemap crawl jobs (supports `use_sitemap` and `prune_dead_links`)
- `GET /api/admin/schedules` / `POST /api/admin/schedules` / `PUT /api/admin/schedules/{schedule_id}` / `DELETE /api/admin/schedules/{schedule_id}` / `POST /api/admin/schedules/{schedule_id}/run` — Manage and trigger recurring background recrawl schedules
- `POST /api/admin/prune` — Check crawled URLs and remove dead `404`/`410` pages
- `GET /api/admin/branding` / `PUT /api/admin/branding` / `POST /api/admin/branding/reset` — Read, update, or reset Appearance & Branding settings
- `POST /api/admin/branding/logo` / `DELETE /api/admin/branding/logo` — Upload (JSON base64 PNG/JPEG/WebP, max 1 MB) or remove custom logo

---

[← Back to README](../README.md)
