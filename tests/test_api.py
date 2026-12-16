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
        assert client.get("/").status_code == 200
        assert client.get("/admin").status_code == 200

        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["indexed_pages"] >= 16

        policy = client.get("/api/policy/public").json()
        assert policy["safesearch_locked"] is True

        # Local seeded search works and ignores safesearch=off
        res = client.get("/api/search?q=photosynthesis&mode=local_only&safesearch=off")
        assert res.status_code == 200
        payload = res.json()
        assert payload["safesearch_enforced"] is True
        assert payload["blocked"] is False
        assert payload["total"] >= 1
        assert payload["results"][0]["source_label"] == "Local Index"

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

    class FakeBraveProvider:
        name = "brave"
        label = "Brave Search"

        async def search(self, query: str, limit: int = 10) -> ProviderResponse:
            call_counter["count"] += 1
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
