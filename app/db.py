"""SQLite + FTS5 database management, search queries, cache, and policy storage."""

from __future__ import annotations

import html
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.config import AppSettings, APPEARANCE_PRESETS, default_appearance, default_policy

SNIPPET_START_SENTINEL = "\x02"
SNIPPET_END_SENTINEL = "\x03"
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_CLOSE_STYLE_RE = re.compile(r"</\s*style", re.IGNORECASE)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def get_connection(db_path: Path | str) -> Iterator[sqlite3.Connection]:
    """Open a short-lived WAL-mode SQLite connection and close it safely."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str, settings: AppSettings | None = None) -> None:
    """Create schema, FTS5 virtual table, triggers, default policy, and stats rows."""
    cfg = settings or AppSettings.from_env(db_path_override=db_path)
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS pages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL UNIQUE,
                canonical_url TEXT NOT NULL,
                domain TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                headings TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT 'General',
                source_type TEXT NOT NULL DEFAULT 'crawled',
                crawled_at TEXT NOT NULL,
                http_status INTEGER NOT NULL DEFAULT 200,
                word_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_pages_domain ON pages(domain);
            CREATE INDEX IF NOT EXISTS idx_pages_title ON pages(title);

            CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
                title,
                headings,
                description,
                body,
                url,
                content='pages',
                content_rowid='id',
                tokenize='porter unicode61'
            );

            CREATE TRIGGER IF NOT EXISTS pages_ai AFTER INSERT ON pages BEGIN
                INSERT INTO pages_fts(rowid, title, headings, description, body, url)
                VALUES (new.id, new.title, new.headings, new.description, new.body, new.url);
            END;

            CREATE TRIGGER IF NOT EXISTS pages_ad AFTER DELETE ON pages BEGIN
                INSERT INTO pages_fts(pages_fts, rowid, title, headings, description, body, url)
                VALUES ('delete', old.id, old.title, old.headings, old.description, old.body, old.url);
            END;

            CREATE TRIGGER IF NOT EXISTS pages_au AFTER UPDATE ON pages BEGIN
                INSERT INTO pages_fts(pages_fts, rowid, title, headings, description, body, url)
                VALUES ('delete', old.id, old.title, old.headings, old.description, old.body, old.url);
                INSERT INTO pages_fts(rowid, title, headings, description, body, url)
                VALUES (new.id, new.title, new.headings, new.description, new.body, new.url);
            END;

            CREATE TABLE IF NOT EXISTS crawl_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                seed_url TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                max_pages INTEGER NOT NULL DEFAULT 15,
                max_depth INTEGER NOT NULL DEFAULT 2,
                same_domain_only INTEGER NOT NULL DEFAULT 1,
                pages_crawled INTEGER NOT NULL DEFAULT 0,
                pages_indexed INTEGER NOT NULL DEFAULT 0,
                pages_skipped INTEGER NOT NULL DEFAULT 0,
                pages_blocked INTEGER NOT NULL DEFAULT 0,
                error_message TEXT NOT NULL DEFAULT '',
                started_at TEXT NOT NULL,
                finished_at TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS search_cache (
                cache_key TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                query TEXT NOT NULL,
                results_json TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS stats (
                key TEXT PRIMARY KEY,
                value INTEGER NOT NULL DEFAULT 0
            );
            """
        )

        # Initialize default policy if missing
        row = conn.execute("SELECT value_json FROM settings WHERE key = 'policy'").fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO settings (key, value_json) VALUES (?, ?)",
                ("policy", json.dumps(default_policy(cfg))),
            )

        # Initialize default appearance if missing
        app_row = conn.execute(
            "SELECT value_json FROM settings WHERE key = 'appearance'"
        ).fetchone()
        if app_row is None:
            conn.execute(
                "INSERT INTO settings (key, value_json) VALUES (?, ?)",
                ("appearance", json.dumps(default_appearance())),
            )

        # Initialize privacy-safe aggregate counters
        for stat_key in ("total_searches", "blocked_searches", "cache_hits"):
            conn.execute(
                "INSERT OR IGNORE INTO stats (key, value) VALUES (?, 0)",
                (stat_key,),
            )


def build_fts5_query(raw_query: str, operator: str = "AND") -> str:
    """Sanitize a user query into safe double-quoted FTS5 terms."""
    tokens = _WORD_RE.findall(raw_query.strip())
    if not tokens:
        return ""
    op = "OR" if operator.upper() == "OR" else "AND"
    quoted = [f'"{tok.replace(chr(34), "")}"' for tok in tokens if tok]
    if not quoted:
        return ""
    return f" {op} ".join(quoted)


def format_safe_snippet(raw_snippet: str, fallback_text: str = "") -> str:
    """Escape HTML in FTS5 snippet while preserving sentinel <mark> tags."""
    if not raw_snippet:
        text = fallback_text.strip()
        if len(text) > 220:
            text = text[:217].rsplit(" ", 1)[0] + "…"
        return html.escape(text)
    escaped = html.escape(raw_snippet)
    return escaped.replace(SNIPPET_START_SENTINEL, "<mark>").replace(
        SNIPPET_END_SENTINEL, "</mark>"
    )


def upsert_page(
    conn: sqlite3.Connection,
    *,
    url: str,
    canonical_url: str,
    domain: str,
    title: str,
    description: str = "",
    headings: str = "",
    body: str = "",
    category: str = "General",
    source_type: str = "crawled",
    http_status: int = 200,
) -> int:
    """Insert or update an indexed page and return its row id."""
    word_count = len(_WORD_RE.findall(body))
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO pages (
            url, canonical_url, domain, title, description, headings,
            body, category, source_type, crawled_at, http_status, word_count
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            canonical_url = excluded.canonical_url,
            domain = excluded.domain,
            title = excluded.title,
            description = excluded.description,
            headings = excluded.headings,
            body = excluded.body,
            category = excluded.category,
            source_type = excluded.source_type,
            crawled_at = excluded.crawled_at,
            http_status = excluded.http_status,
            word_count = excluded.word_count
        """,
        (
            url,
            canonical_url,
            domain,
            title.strip(),
            description.strip(),
            headings.strip(),
            body.strip(),
            category.strip() or "General",
            source_type,
            now,
            http_status,
            word_count,
        ),
    )
    row = conn.execute("SELECT id FROM pages WHERE url = ?", (url,)).fetchone()
    return int(row["id"])


def search_local_index(
    conn: sqlite3.Connection, query: str, limit: int = 20, offset: int = 0
) -> list[dict]:
    """Query SQLite FTS5 with BM25 weighting, falling back from AND to OR."""
    fts_and = build_fts5_query(query, operator="AND")
    if not fts_and:
        return []

    sql = """
        SELECT
            p.id,
            p.url,
            p.canonical_url,
            p.domain,
            p.title,
            p.description,
            p.body,
            p.category,
            p.source_type,
            p.crawled_at,
            p.word_count,
            snippet(pages_fts, 3, char(2), char(3), ' … ', 28) AS raw_snippet,
            bm25(pages_fts, 10.0, 5.0, 3.0, 1.0, 2.0) AS score
        FROM pages_fts
        JOIN pages p ON p.id = pages_fts.rowid
        WHERE pages_fts MATCH ?
        ORDER BY score ASC
        LIMIT ? OFFSET ?
    """

    rows = conn.execute(sql, (fts_and, limit, offset)).fetchall()
    if not rows:
        fts_or = build_fts5_query(query, operator="OR")
        if fts_or and fts_or != fts_and:
            rows = conn.execute(sql, (fts_or, limit, offset)).fetchall()

    results: list[dict] = []
    for idx, row in enumerate(rows, start=1):
        fallback = row["description"] or row["body"]
        snippet_html = format_safe_snippet(row["raw_snippet"] or "", fallback)
        results.append(
            {
                "id": row["id"],
                "title": row["title"],
                "url": row["url"],
                "canonical_url": row["canonical_url"],
                "domain": row["domain"],
                "snippet": snippet_html,
                "category": row["category"],
                "source_label": "Local Index",
                "source_type": "local",
                "origin_kind": row["source_type"],
                "rank": idx,
                "score": float(row["score"]),
            }
        )
    return results


def suggest_titles(conn: sqlite3.Connection, prefix: str, limit: int = 6) -> list[str]:
    """Return matching local page titles for instant query suggestions."""
    cleaned = prefix.strip()
    if len(cleaned) < 2:
        return []
    like_pattern = f"%{cleaned}%"
    rows = conn.execute(
        """
        SELECT title FROM pages
        WHERE title LIKE ?
        ORDER BY CASE WHEN lower(title) LIKE lower(?) THEN 0 ELSE 1 END, length(title) ASC
        LIMIT ?
        """,
        (like_pattern, f"{cleaned}%", limit),
    ).fetchall()
    return [row["title"] for row in rows]


def count_pages(conn: sqlite3.Connection) -> int:
    """Return total count of indexed pages."""
    row = conn.execute("SELECT COUNT(*) AS cnt FROM pages").fetchone()
    return int(row["cnt"]) if row else 0


def list_pages(
    conn: sqlite3.Connection, query: str = "", limit: int = 50, offset: int = 0
) -> tuple[list[dict], int]:
    """List indexed pages for the Admin Console with optional substring filter."""
    q = query.strip()
    if q:
        like_q = f"%{q}%"
        total_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM pages WHERE title LIKE ? OR url LIKE ? OR domain LIKE ?",
            (like_q, like_q, like_q),
        ).fetchone()
        rows = conn.execute(
            """
            SELECT id, url, domain, title, category, source_type, crawled_at, word_count
            FROM pages
            WHERE title LIKE ? OR url LIKE ? OR domain LIKE ?
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (like_q, like_q, like_q, limit, offset),
        ).fetchall()
    else:
        total_row = conn.execute("SELECT COUNT(*) AS cnt FROM pages").fetchone()
        rows = conn.execute(
            """
            SELECT id, url, domain, title, category, source_type, crawled_at, word_count
            FROM pages
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

    return [dict(r) for r in rows], int(total_row["cnt"]) if total_row else 0


def delete_page(conn: sqlite3.Connection, page_id: int) -> bool:
    """Delete a page by ID and return whether a row was removed."""
    cur = conn.execute("DELETE FROM pages WHERE id = ?", (page_id,))
    return cur.rowcount > 0


def get_policy(conn: sqlite3.Connection, settings: AppSettings | None = None) -> dict:
    """Load the runtime policy merged with defaults."""
    cfg = settings or AppSettings.from_env()
    base = default_policy(cfg)
    row = conn.execute("SELECT value_json FROM settings WHERE key = 'policy'").fetchone()
    if row:
        try:
            stored = json.loads(row["value_json"])
            if isinstance(stored, dict):
                base.update(stored)
        except json.JSONDecodeError:
            pass
    # SafeSearch lock is immutable on the server
    base["safesearch_locked"] = True
    return base


def update_policy(
    conn: sqlite3.Connection, patch: dict, settings: AppSettings | None = None
) -> dict:
    """Merge validated policy updates and persist to SQLite."""
    current = get_policy(conn, settings)
    allowed_keys = {
        "allowlist_only_mode",
        "default_search_mode",
        "force_local_only",
        "active_provider",
        "cache_ttl_seconds",
        "brave_api_key",
        "mojeek_api_key",
        "searxng_url",
        "blocked_domains",
        "allowed_domains",
        "custom_blocked_keywords",
    }
    for key, value in patch.items():
        if key not in allowed_keys or value is None:
            continue
        if key in ("blocked_domains", "allowed_domains", "custom_blocked_keywords"):
            cleaned = []
            seen = set()
            for item in value:
                norm = str(item).strip().lower()
                if key in ("blocked_domains", "allowed_domains"):
                    norm = norm.removeprefix("https://").removeprefix("http://").split("/")[0]
                    if norm.startswith("www."):
                        norm = norm[4:]
                if norm and norm not in seen:
                    seen.add(norm)
                    cleaned.append(norm)
            current[key] = cleaned
        elif key == "searxng_url":
            current[key] = str(value).strip().rstrip("/")
        elif key == "cache_ttl_seconds":
            current[key] = max(0, min(86400, int(value)))
        elif key == "default_search_mode":
            if value in ("hybrid", "local_only", "web_only"):
                current[key] = value
        elif key == "active_provider":
            if value in ("brave", "mojeek", "searxng", "wikipedia", "simple_wikipedia", "none"):
                current[key] = value
        else:
            current[key] = value

    current["safesearch_locked"] = True
    conn.execute(
        """
        INSERT INTO settings (key, value_json) VALUES ('policy', ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json
        """,
        (json.dumps(current),),
    )
    return current


def get_appearance(conn: sqlite3.Connection) -> dict:
    """Load the runtime appearance configuration merged with defaults."""
    base = default_appearance()
    row = conn.execute("SELECT value_json FROM settings WHERE key = 'appearance'").fetchone()
    if row:
        try:
            stored = json.loads(row["value_json"])
            if isinstance(stored, dict):
                base.update(stored)
        except json.JSONDecodeError:
            pass
    return base


def update_appearance(conn: sqlite3.Connection, patch: dict) -> dict:
    """Validate and persist appearance/branding updates."""
    current = get_appearance(conn)
    color_keys = ("primary_color", "bg_color", "surface_color", "link_color")
    text_limits = {
        "site_name": 80,
        "page_title": 140,
        "hero_title": 120,
        "hero_subtitle": 400,
        "footer_text": 200,
        "brand_mark_text": 3,
        "logo_url": 300,
    }
    bool_keys = ("show_quick_topics", "show_privacy_badges", "show_hero_subtitle")

    for key, value in patch.items():
        if value is None:
            continue
        if key in color_keys:
            val_str = str(value).strip()
            if not _HEX_COLOR_RE.match(val_str):
                raise ValueError(f"Invalid hex color for '{key}': expected #RRGGBB.")
            current[key] = val_str.lower()
        elif key == "preset":
            preset_str = str(value).strip()
            if preset_str in APPEARANCE_PRESETS or preset_str == "custom":
                current["preset"] = preset_str
        elif key == "corner_style":
            if value in ("sharp", "rounded", "pill"):
                current["corner_style"] = value
        elif key == "density":
            if value in ("compact", "comfortable"):
                current["density"] = value
        elif key in text_limits:
            cleaned = str(value).strip()[: text_limits[key]]
            if key == "site_name" and not cleaned:
                cleaned = "FreeInternetSearchEngine"
            if key == "brand_mark_text" and not cleaned:
                cleaned = "F"
            current[key] = cleaned
        elif key in bool_keys:
            current[key] = bool(value)
        elif key == "quick_topics":
            if isinstance(value, list):
                topics: list[str] = []
                seen: set[str] = set()
                for item in value:
                    topic = " ".join(str(item).split())[:80]
                    if topic and topic.lower() not in seen:
                        seen.add(topic.lower())
                        topics.append(topic)
                    if len(topics) >= 12:
                        break
                current["quick_topics"] = topics
        elif key == "custom_css":
            css_str = str(value)[:15_000]
            css_str = _CLOSE_STYLE_RE.sub("/* blocked */", css_str)
            current["custom_css"] = css_str

    conn.execute(
        """
        INSERT INTO settings (key, value_json) VALUES ('appearance', ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json
        """,
        (json.dumps(current),),
    )
    return current


def reset_appearance(conn: sqlite3.Connection) -> dict:
    """Restore default appearance settings in SQLite."""
    fresh = default_appearance()
    conn.execute(
        """
        INSERT INTO settings (key, value_json) VALUES ('appearance', ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json
        """,
        (json.dumps(fresh),),
    )
    return fresh


def get_cached_search(
    conn: sqlite3.Connection, cache_key: str, ttl_seconds: int
) -> list[dict] | None:
    """Return cached raw search results if present and within TTL."""
    if ttl_seconds <= 0:
        return None
    row = conn.execute(
        "SELECT results_json, created_at FROM search_cache WHERE cache_key = ?",
        (cache_key,),
    ).fetchone()
    if not row:
        return None
    age = int(time.time()) - int(row["created_at"])
    if age > ttl_seconds:
        conn.execute("DELETE FROM search_cache WHERE cache_key = ?", (cache_key,))
        return None
    try:
        data = json.loads(row["results_json"])
        return data if isinstance(data, list) else None
    except json.JSONDecodeError:
        return None


def set_cached_search(
    conn: sqlite3.Connection, cache_key: str, provider: str, query: str, results: list[dict]
) -> None:
    """Store raw provider search results in SQLite cache."""
    conn.execute(
        """
        INSERT INTO search_cache (cache_key, provider, query, results_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            provider = excluded.provider,
            query = excluded.query,
            results_json = excluded.results_json,
            created_at = excluded.created_at
        """,
        (cache_key, provider, query, json.dumps(results), int(time.time())),
    )


def clear_search_cache(conn: sqlite3.Connection) -> int:
    """Delete all cached external search entries and return rows cleared."""
    cur = conn.execute("DELETE FROM search_cache")
    return cur.rowcount


def increment_stat(conn: sqlite3.Connection, key: str, delta: int = 1) -> None:
    """Increment an aggregate privacy-safe counter."""
    conn.execute(
        """
        INSERT INTO stats (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = value + ?
        """,
        (key, delta, delta),
    )


def get_stats(conn: sqlite3.Connection) -> dict[str, int]:
    """Return aggregate usage counters."""
    rows = conn.execute("SELECT key, value FROM stats").fetchall()
    result = {"total_searches": 0, "blocked_searches": 0, "cache_hits": 0}
    for row in rows:
        result[row["key"]] = int(row["value"])
    return result


def create_crawl_job(
    conn: sqlite3.Connection,
    *,
    seed_url: str,
    max_pages: int,
    max_depth: int,
    same_domain_only: bool,
) -> int:
    """Create a crawl job record and return its id."""
    cur = conn.execute(
        """
        INSERT INTO crawl_jobs (
            seed_url, status, max_pages, max_depth, same_domain_only, started_at
        )
        VALUES (?, 'queued', ?, ?, ?, ?)
        """,
        (seed_url, max_pages, max_depth, 1 if same_domain_only else 0, utc_now_iso()),
    )
    return int(cur.lastrowid)


def update_crawl_job(conn: sqlite3.Connection, job_id: int, **fields) -> None:
    """Update columns of a crawl_jobs record."""
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields.keys())
    vals = list(fields.values()) + [job_id]
    conn.execute(f"UPDATE crawl_jobs SET {cols} WHERE id = ?", vals)


def get_crawl_job(conn: sqlite3.Connection, job_id: int) -> dict | None:
    """Fetch a single crawl job by ID."""
    row = conn.execute("SELECT * FROM crawl_jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def list_crawl_jobs(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    """List recent crawl jobs newest-first."""
    rows = conn.execute(
        "SELECT * FROM crawl_jobs ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]
