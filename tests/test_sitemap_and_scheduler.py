"""Tests for sitemap.xml discovery, dead-link pruning, and scheduled background recrawls."""

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient

from app.config import AppSettings
from app.crawler import WebCrawler, parse_sitemap_xml
from app.db import (
    create_crawl_job,
    create_crawl_schedule,
    get_connection,
    get_crawl_schedule,
    init_db,
    search_local_index,
    upsert_page,
)
from app.main import create_app
from app.scheduler import CrawlScheduler


def test_parse_sitemap_xml_urlset_and_index():
    urlset_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://edu.test/biology</loc></url>
      <url><loc>https://edu.test/physics</loc></url>
    </urlset>
    """
    pages, children = parse_sitemap_xml(urlset_xml)
    assert pages == ["https://edu.test/biology", "https://edu.test/physics"]
    assert children == []

    index_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://edu.test/sitemap-science.xml</loc></sitemap>
      <sitemap><loc>https://edu.test/sitemap-math.xml</loc></sitemap>
    </sitemapindex>
    """
    pages2, children2 = parse_sitemap_xml(index_xml)
    assert pages2 == []
    assert children2 == [
        "https://edu.test/sitemap-science.xml",
        "https://edu.test/sitemap-math.xml",
    ]


def test_sitemap_discovery_via_robots_and_child_index(tmp_path):
    db_path = tmp_path / "sitemap_crawl.db"
    init_db(db_path)

    responses = {
        "https://academy.test/robots.txt": (
            200,
            "text/plain",
            "User-agent: *\nAllow: /\nSitemap: https://academy.test/custom-index.xml\n",
        ),
        "https://academy.test/custom-index.xml": (
            200,
            "application/xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <sitemap><loc>https://academy.test/child-sitemap.xml</loc></sitemap>
            </sitemapindex>
            """,
        ),
        "https://academy.test/child-sitemap.xml": (
            200,
            "application/xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url><loc>https://academy.test/calculus</loc></url>
              <url><loc>https://academy.test/porn-bad-link</loc></url>
              <url><loc>https://other.test/offsite</loc></url>
            </urlset>
            """,
        ),
        "https://academy.test/calculus": (
            200,
            "text/html",
            "<html><head><title>Calculus Basics</title></head><body>Derivatives and integrals explained.</body></html>",
        ),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if u in responses:
            status, ctype, body = responses[u]
            return httpx.Response(status, headers={"content-type": ctype}, text=body)
        return httpx.Response(404, text="Not found")

    async def run():
        with get_connection(db_path) as conn:
            job_id = create_crawl_job(
                conn,
                seed_url="https://academy.test/",
                max_pages=10,
                max_depth=0,
                same_domain_only=True,
                use_sitemap=True,
            )
        crawler = WebCrawler(db_path, allow_private_hosts=True, crawl_delay_seconds=0.0)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await crawler.run_crawl_job(
                job_id,
                "https://academy.test/",
                max_pages=10,
                max_depth=0,
                same_domain_only=True,
                use_sitemap=True,
                client=client,
            )

    summary = asyncio.run(run())
    assert summary["status"] == "completed"
    assert summary["pages_indexed"] == 1

    with get_connection(db_path) as conn:
        hits = search_local_index(conn, "derivatives")
        assert len(hits) == 1
        assert hits[0]["title"] == "Calculus Basics"


def test_dead_link_pruning_and_scheduler_recrawl(tmp_path):
    db_path = tmp_path / "sched.db"
    init_db(db_path)

    # Pre-populate a crawled page that will return 404, plus a seed page on same domain that must NEVER be pruned
    with get_connection(db_path) as conn:
        upsert_page(
            conn,
            url="https://campus.test/old-removed-page",
            canonical_url="https://campus.test/old-removed-page",
            domain="campus.test",
            title="Old Removed Page",
            body="Legacy announcement about robotics club.",
            source_type="crawled",
        )
        upsert_page(
            conn,
            url="https://campus.test/protected-seed",
            canonical_url="https://campus.test/protected-seed",
            domain="campus.test",
            title="Protected Seed Resource",
            body="Permanent seed guide for chemistry.",
            source_type="seed",
        )

        past_iso = (datetime.now(timezone.utc) - timedelta(minutes=5)).replace(
            microsecond=0
        ).isoformat()
        sched = create_crawl_schedule(
            conn,
            seed_url="https://campus.test/",
            interval_hours=24,
            max_pages=10,
            max_depth=1,
            same_domain_only=True,
            use_sitemap=True,
            prune_dead_links=True,
            enabled=True,
            next_run_at=past_iso,
        )

    pages_map = {
        "https://campus.test/robots.txt": (200, "text/plain", "User-agent: *\nAllow: /\n"),
        "https://campus.test/sitemap.xml": (
            200,
            "application/xml",
            """<?xml version="1.0" encoding="UTF-8"?>
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <url><loc>https://campus.test/astronomy-club</loc></url>
            </urlset>
            """,
        ),
        "https://campus.test/astronomy-club": (
            200,
            "text/html",
            "<html><head><title>Astronomy Club</title></head><body>Weekly telescope nights on campus.</body></html>",
        ),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        if u in pages_map:
            status, ctype, body = pages_map[u]
            return httpx.Response(status, headers={"content-type": ctype}, text=body)
        return httpx.Response(404, text="Gone")

    async def run():
        scheduler = CrawlScheduler(
            db_path, allow_private_hosts=True, crawl_delay_seconds=0.0
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await scheduler.run_due_schedules_once(client=client)

    outcomes = asyncio.run(run())
    assert len(outcomes) == 1
    assert outcomes[0]["status"] == "completed"
    assert outcomes[0]["pages_indexed"] == 1
    assert outcomes[0]["pages_pruned"] == 1

    with get_connection(db_path) as conn:
        # Newly crawled page exists
        assert len(search_local_index(conn, "telescope")) == 1
        # Dead 404 crawled page was pruned
        assert search_local_index(conn, "robotics") == []
        # Seed page on same domain was NOT pruned
        assert len(search_local_index(conn, "chemistry")) == 1

        updated_sched = get_crawl_schedule(conn, sched["id"])
        assert updated_sched["last_status"] == "completed"
        assert updated_sched["last_pruned"] == 1
        assert updated_sched["next_run_at"] > updated_sched["last_run_at"]


def test_admin_schedule_api_and_auth(tmp_path):
    settings = AppSettings(
        db_path=tmp_path / "sched_api.db",
        admin_pin="sched-pin",
        brave_api_key="",
        mojeek_api_key="",
        searxng_url="",
        host="127.0.0.1",
        port=8000,
    )
    app = create_app(settings, start_scheduler=False)
    with TestClient(app) as client:
        assert client.get("/api/admin/schedules").status_code == 401
        headers = {"X-Admin-Token": "sched-pin"}

        # Reject private SSRF target
        bad = client.post(
            "/api/admin/schedules",
            headers=headers,
            json={"seed_url": "http://127.0.0.1/secret", "interval_hours": 24},
        )
        assert bad.status_code == 400

        # Seed a schedule directly via monkeypatched SSRF guard to test full CRUD offline
        from app import main as main_mod

        orig_guard = main_mod.is_safe_crawl_target
        main_mod.is_safe_crawl_target = lambda _u, **_kw: (True, "")
        try:
            created = client.post(
                "/api/admin/schedules",
                headers=headers,
                json={
                    "seed_url": "https://docs.python.org/3/",
                    "interval_hours": 168,
                    "max_pages": 30,
                    "max_depth": 2,
                    "same_domain_only": True,
                    "use_sitemap": True,
                    "prune_dead_links": True,
                },
            )
            assert created.status_code == 200
            sched_id = created.json()["schedule"]["id"]

            listed = client.get("/api/admin/schedules", headers=headers).json()
            assert len(listed["schedules"]) == 1
            assert listed["schedules"][0]["use_sitemap"] == 1

            toggled = client.put(
                f"/api/admin/schedules/{sched_id}",
                headers=headers,
                json={"enabled": False},
            )
            assert toggled.status_code == 200
            assert toggled.json()["schedule"]["enabled"] == 0

            deleted = client.delete(f"/api/admin/schedules/{sched_id}", headers=headers)
            assert deleted.status_code == 200
        finally:
            main_mod.is_safe_crawl_target = orig_guard
