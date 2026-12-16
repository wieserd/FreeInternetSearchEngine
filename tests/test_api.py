"""End-to-end FastAPI tests for search, SafeSearch enforcement, caching, and admin APIs."""

from fastapi.testclient import TestClient

from app.config import AppSettings
from app.main import create_app
from app.providers import ProviderResponse


def _make_test_client(tmp_path) -> TestClient:
    db_path = tmp_path / "test_engine.db"
    settings = AppSettings(
        db_path=db_path,
        admin_pin="test-pin-123",
        brave_api_key="",
        mojeek_api_key="",
        searxng_url="",
        host="127.0.0.1",
        port=8000,
    )
    app = create_app(settings)
    return TestClient(app)


def test_default_admin_pin_is_neutral(tmp_path):
    cfg = AppSettings.from_env(db_path_override=tmp_path / "default_pin.db")
    assert cfg.admin_pin == "admin"


def test_pages_and_public_endpoints(tmp_path):
    with _make_test_client(tmp_path) as client:
        root_html = client.get("/")
        admin_html = client.get("/admin")
        assert root_html.status_code == 200
        assert admin_html.status_code == 200
        assert "a11y-popover" in root_html.text
        assert "result-lang-select" in root_html.text
        assert "a11y-popover" in admin_html.text

        assert client.get("/static/i18n.js").status_code == 200
        assert client.get("/static/a11y.js").status_code == 200

        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["indexed_pages"] >= 22

        policy = client.get("/api/policy/public").json()
        assert policy["safesearch_locked"] is True
        assert "de" in policy["supported_languages"]

        # Local seeded search works for both photosynthesis and newly seeded arXiv
        res = client.get("/api/search?q=photosynthesis&mode=local_only&safesearch=off")
        assert res.status_code == 200
        payload = res.json()
        assert payload["safesearch_enforced"] is True
        assert payload["blocked"] is False
        assert payload["total"] >= 1
        assert payload["results"][0]["source_label"] == "Local Index"

        arxiv_res = client.get("/api/search?q=arXiv&mode=local_only").json()
        assert arxiv_res["total"] >= 1
        assert any("arxiv.org" in item["domain"] for item in arxiv_res["results"])

        # Suggestions endpoint returns matching local titles
        sug = client.get("/api/suggestions?q=Photo").json()
        assert any("Photosynthesis" in t for t in sug["suggestions"])


def test_unsafe_query_blocked_and_stat_incremented(tmp_path):
    with _make_test_client(tmp_path) as client:
        res = client.get("/api/search?q=porn+videos&safesearch=off")
        assert res.status_code == 200
        data = res.json()
        assert data["blocked"] is True
        assert data["total"] == 0
        assert data["results"] == []

        overview = client.get(
            "/api/admin/overview", headers={"X-Admin-Token": "test-pin-123"}
        ).json()
        assert overview["stats"]["blocked_searches"] == 1
        assert overview["stats"]["total_searches"] == 1


def test_hybrid_search_dedup_cache_and_result_filtering(tmp_path, monkeypatch):
    call_counter = {"count": 0}

    seen_langs: list[str] = []

    class FakeBraveProvider:
        name = "brave"
        label = "Brave Search"

        async def search(
            self, query: str, limit: int = 10, lang: str = "any"
        ) -> ProviderResponse:
            call_counter["count"] += 1
            seen_langs.append(lang)
            return ProviderResponse(
                provider="brave",
                provider_label="Brave Search",
                status="ok",
                results=[
                    # Duplicate of seeded Photosynthesis page (should deduplicate in favor of Local Index)
                    {
                        "title": "Photosynthesis (External Duplicate)",
                        "url": "https://simple.wikipedia.org/wiki/Photosynthesis",
                        "canonical_url": "https://simple.wikipedia.org/wiki/Photosynthesis",
                        "domain": "simple.wikipedia.org",
                        "snippet": "External duplicate snippet",
                        "source_label": "Brave Search",
                        "source_type": "web",
                        "rank": 1,
                    },
                    # Safe external educational link
                    {
                        "title": "Photosynthesis Overview — Khan Academy",
                        "url": "https://www.khanacademy.org/science/biology/photosynthesis-in-plants",
                        "canonical_url": "https://www.khanacademy.org/science/biology/photosynthesis-in-plants",
                        "domain": "khanacademy.org",
                        "snippet": "Explore light reactions and the Calvin cycle.",
                        "source_label": "Brave Search",
                        "source_type": "web",
                        "rank": 2,
                    },
                    # Unsafe result leaked by external API (must be stripped by SafeSearch filter!)
                    {
                        "title": "Blocked Casino Ad",
                        "url": "https://bet365.com/promo",
                        "canonical_url": "https://bet365.com/promo",
                        "domain": "bet365.com",
                        "snippet": "Online casino betting bonus",
                        "source_label": "Brave Search",
                        "source_type": "web",
                        "rank": 3,
                    },
                ],
            )

    monkeypatch.setattr(
        "app.search_service.get_provider", lambda _policy, _cfg: FakeBraveProvider()
    )

    with _make_test_client(tmp_path) as client:
        # First query hits provider and caches raw results
        r1 = client.get("/api/search?q=photosynthesis&mode=hybrid").json()
        assert call_counter["count"] == 1
        assert r1["cached"] is False
        assert r1["filtered_count"] == 1
        urls = [item["url"] for item in r1["results"]]
        assert "https://bet365.com/promo" not in urls
        assert "https://www.khanacademy.org/science/biology/photosynthesis-in-plants" in urls
        # Duplicate URL appears only once, keeping Local Index badge
        wiki_matches = [
            item
            for item in r1["results"]
            if item["url"] == "https://simple.wikipedia.org/wiki/Photosynthesis"
        ]
        assert len(wiki_matches) == 1
        assert wiki_matches[0]["source_label"] == "Local Index"

        # Second identical query uses cache (does not call provider again)
        r2 = client.get("/api/search?q=photosynthesis&mode=hybrid").json()
        assert call_counter["count"] == 1
        assert r2["cached"] is True
        assert r2["lang"] == "any"

        # Different result language bypasses 'any' cache and forwards lang='de'
        r3 = client.get("/api/search?q=photosynthesis&mode=hybrid&lang=de").json()
        assert call_counter["count"] == 2
        assert r3["cached"] is False
        assert r3["lang"] == "de"
        assert seen_langs == ["any", "de"]


def test_admin_auth_policy_updates_and_page_crud(tmp_path):
    with _make_test_client(tmp_path) as client:
        # Missing or wrong PIN returns 401
        assert client.get("/api/admin/overview").status_code == 401
        assert (
            client.get(
                "/api/admin/overview", headers={"X-Admin-Token": "wrong-pin"}
            ).status_code
            == 401
        )

        headers = {"X-Admin-Token": "test-pin-123"}

        # Add manual curated page
        add_resp = client.post(
            "/api/admin/pages",
            headers=headers,
            json={
                "url": "https://science.nasa.gov/earth/",
                "title": "Planet Earth Overview",
                "description": "NASA Earth science guide",
                "category": "Earth Science",
                "body": "Earth has liquid water oceans and a protective nitrogen-oxygen atmosphere.",
            },
        )
        assert add_resp.status_code == 200
        created_id = add_resp.json()["id"]

        # Reject unsafe manual page
        bad_add = client.post(
            "/api/admin/pages",
            headers=headers,
            json={
                "url": "https://pornhub.com/test",
                "title": "Bad",
                "body": "Bad",
            },
        )
        assert bad_add.status_code == 400

        # Force local-only mode overrides mode=web_only on search
        put_resp = client.put(
            "/api/admin/policy",
            headers=headers,
            json={
                "force_local_only": True,
                "allowlist_only_mode": True,
                "allowed_domains": ["nasa.gov"],
            },
        )
        assert put_resp.status_code == 200

        search_res = client.get("/api/search?q=Earth&mode=web_only").json()
        assert search_res["mode"] == "local_only"
        assert search_res["allowlist_only_mode"] is True
        # Only nasa.gov pages remain visible under allowlist_only_mode=["nasa.gov"]
        assert all(item["domain"].endswith("nasa.gov") for item in search_res["results"])

        # Delete created page
        del_resp = client.delete(f"/api/admin/pages/{created_id}", headers=headers)
        assert del_resp.status_code == 200

        # Clear cache
        clear_resp = client.post("/api/admin/cache/clear", headers=headers)
        assert clear_resp.status_code == 200


def test_provider_language_routing(monkeypatch):
    import asyncio
    import httpx
    from app.providers import BraveSearchProvider, SearXNGProvider, WikipediaProvider

    captured: list[tuple[str, dict]] = []

    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, params=None, headers=None):
            captured.append((str(url), dict(params or {})))
            if "wikipedia.org" in str(url):
                return httpx.Response(
                    200,
                    json={"query": {"search": [{"title": "Photosynthese", "snippet": "Test"}]}},
                    request=httpx.Request("GET", url),
                )
            if "brave.com" in str(url):
                return httpx.Response(
                    200,
                    json={"web": {"results": []}},
                    request=httpx.Request("GET", url),
                )
            return httpx.Response(
                200,
                json={"results": []},
                request=httpx.Request("GET", url),
            )

    monkeypatch.setattr("app.providers.httpx.AsyncClient", DummyClient)

    async def run_all():
        wiki_de = await WikipediaProvider().search("Photosynthese", limit=3, lang="de")
        brave_fr = await BraveSearchProvider("key").search("photosynthese", limit=3, lang="fr")
        searx_es = await SearXNGProvider("https://searx.example").search(
            "fotosintesis", limit=3, lang="es"
        )
        return wiki_de, brave_fr, searx_es

    wiki_de, brave_fr, searx_es = asyncio.run(run_all())
    assert wiki_de.status == "ok"
    assert wiki_de.results[0]["domain"] == "de.wikipedia.org"
    assert captured[0][0] == "https://de.wikipedia.org/w/api.php"
    assert captured[1][1]["search_lang"] == "fr"
    assert captured[1][1]["safesearch"] == "strict"
    assert captured[2][1]["language"] == "es"
    assert captured[2][1]["safesearch"] == "2"
    assert brave_fr.status == "ok"
    assert searx_es.status == "ok"
