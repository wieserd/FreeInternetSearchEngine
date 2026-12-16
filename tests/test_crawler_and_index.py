"""Tests for SQLite FTS5 ranking, snippet XSS escaping, SSRF guard, and polite crawler."""

import asyncio

import httpx

from app.crawler import SchoolCrawler, is_safe_crawl_target
from app.db import (
    create_crawl_job,
    get_connection,
    get_crawl_job,
    init_db,
    search_local_index,
    upsert_page,
)


def test_fts5_bm25_ranking_and_xss_safe_snippets(tmp_path):
    db_path = tmp_path / "index.db"
    init_db(db_path)

    with get_connection(db_path) as conn:
        upsert_page(
            conn,
            url="https://edu.example.org/body-only",
            canonical_url="https://edu.example.org/body-only",
            domain="edu.example.org",
            title="General Biology Notes",
            description="Overview of cellular systems",
            body="In plant biology, photosynthesis converts sunlight and <script>alert(1)</script> into sugar.",
        )
        upsert_page(
            conn,
            url="https://edu.example.org/title-match",
            canonical_url="https://edu.example.org/title-match",
            domain="edu.example.org",
            title="Photosynthesis Guide for Students",
            description="Deep dive into photosynthesis",
            body="Chloroplasts perform photosynthesis in green leaves.",
        )

        results = search_local_index(conn, "photosynthesis")
        assert len(results) == 2
        # Title match should rank first due to higher BM25 title weight
        assert results[0]["url"] == "https://edu.example.org/title-match"

        # Script tag in body must be HTML-escaped while <mark> highlights remain intact
        body_match = results[1]
        assert "<script>" not in body_match["snippet"]
        assert "&lt;script&gt;" in body_match["snippet"]
        assert "<mark>" in body_match["snippet"]

        # Special characters must never trigger FTS5 syntax errors
        special = search_local_index(conn, 'C++ (2024): "foo-bar"* AND OR :')
        assert isinstance(special, list)


def test_ssrf_guard_blocks_local_and_private_targets():
    for bad_url in [
        "http://127.0.0.1:8000/admin",
        "http://localhost/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.1/",
        "file:///etc/passwd",
        "ftp://example.org/file",
    ]:
        ok, err = is_safe_crawl_target(bad_url)
        assert not ok, f"Expected SSRF guard to block {bad_url}"
        assert err


def test_crawler_respects_robots_depth_and_safesearch(tmp_path):
    db_path = tmp_path / "crawl.db"
    init_db(db_path)

    pages_map = {
        "https://science.edu.test/robots.txt": (
            200,
            "text/plain",
            "User-agent: *\nDisallow: /private/\n",
        ),
        "https://science.edu.test/": (
            200,
            "text/html",
            """
            <html>
              <head>
                <title>Science Portal</title>
                <meta name="description" content="Educational science resources">
              </head>
              <body>
                <h1>Welcome to Science Portal</h1>
                <p>Explore astronomy and physics lessons.</p>
                <a href="/astronomy">Astronomy</a>
                <a href="/private/secret">Private Admin</a>
                <a href="/adult-page">Adult Link</a>
                <a href="https://external.other.test/page">External Site</a>
              </body>
            </html>
            """,
        ),
        "https://science.edu.test/astronomy": (
            200,
            "text/html",
            """
            <html>
              <head><title>Astronomy 101</title></head>
              <body>
                <h1>Planets and Stars</h1>
                <p>Telescopes help astronomers observe distant nebulae and exoplanets.</p>
              </body>
            </html>
            """,
        ),
        "https://science.edu.test/private/secret": (
            200,
            "text/html",
            "<html><head><title>Secret</title></head><body>Disallowed by robots.txt</body></html>",
        ),
        "https://science.edu.test/adult-page": (
            200,
            "text/html",
            """
            <html>
              <head>
                <title>Restricted Content</title>
                <meta name="rating" content="RTA-5042-1996-1400-1577-RTA">
              </head>
              <body><p>Should not be indexed.</p></body>
            </html>
            """,
        ),
        "https://external.other.test/page": (
            200,
            "text/html",
            "<html><head><title>Other Domain</title></head><body>Should be skipped</body></html>",
        ),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url in pages_map:
            status, ctype, body = pages_map[url]
            return httpx.Response(status, headers={"content-type": ctype}, text=body)
        return httpx.Response(404, text="Not found")

    async def run():
        with get_connection(db_path) as conn:
            job_id = create_crawl_job(
                conn,
                seed_url="https://science.edu.test/",
                max_pages=10,
                max_depth=1,
                same_domain_only=True,
            )

        crawler = SchoolCrawler(
            db_path, allow_private_hosts=True, crawl_delay_seconds=0.0
        )
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            summary = await crawler.run_crawl_job(
                job_id,
                "https://science.edu.test/",
                max_pages=10,
                max_depth=1,
                same_domain_only=True,
                client=client,
            )
        return job_id, summary

    job_id, summary = asyncio.run(run())
    assert summary["status"] == "completed"
    assert summary["pages_indexed"] == 2
    assert summary["pages_blocked"] == 1

    with get_connection(db_path) as conn:
        job = get_crawl_job(conn, job_id)
        assert job["status"] == "completed"
        assert job["pages_indexed"] == 2

        exo_hits = search_local_index(conn, "exoplanets")
        assert len(exo_hits) == 1
        assert exo_hits[0]["title"] == "Astronomy 101"

        # Disallowed robots.txt path and RTA adult page must not be indexed
        assert search_local_index(conn, "Disallowed") == []
        assert search_local_index(conn, "Restricted Content") == []
        assert search_local_index(conn, "Other Domain") == []
