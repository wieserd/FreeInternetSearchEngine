"""Tests for smart local search (phrases, exclusions, site:, prefix, fuzzy) and live academic APIs."""

import asyncio

import httpx
from fastapi.testclient import TestClient

from app.config import AppSettings
from app.db import (
    get_connection,
    init_db,
    parse_search_query,
    search_local_index_smart,
    upsert_page,
)
from app.main import create_app
from app.providers import (
    AcademicMetaProvider,
    ArxivProvider,
    OpenAlexProvider,
    ProviderResponse,
    PubMedProvider,
    reconstruct_openalex_abstract,
)


def _setup_local_db(tmp_path):
    db_path = tmp_path / "smart_search.db"
    init_db(db_path)
    with get_connection(db_path) as conn:
        upsert_page(
            conn,
            url="https://simple.wikipedia.org/wiki/Photosynthesis",
            canonical_url="https://simple.wikipedia.org/wiki/Photosynthesis",
            domain="simple.wikipedia.org",
            title="Photosynthesis — Plant Energy",
            description="How plants use sunlight",
            body="Chloroplasts contain chlorophyll and carry out photosynthesis in green leaves.",
        )
        upsert_page(
            conn,
            url="https://science.nasa.gov/earth/plants",
            canonical_url="https://science.nasa.gov/earth/plants",
            domain="science.nasa.gov",
            title="Monitoring Earth Vegetation from Space",
            description="Satellite photosynthesis observations",
            body="NASA satellites track plant photosynthesis globally without measuring leaf chlorophyll directly.",
        )
        upsert_page(
            conn,
            url="https://simple.wikipedia.org/wiki/DNA",
            canonical_url="https://simple.wikipedia.org/wiki/DNA",
            domain="simple.wikipedia.org",
            title="DNA Structure",
            description="Genetic blueprint",
            body="DNA forms a double helix inside the cell nucleus.",
        )
        upsert_page(
            conn,
            url="https://simple.wikipedia.org/wiki/Helix_Note",
            canonical_url="https://simple.wikipedia.org/wiki/Helix_Note",
            domain="simple.wikipedia.org",
            title="Helix Note",
            description="Unordered words",
            body="A helix can have a double spiral staircase shape.",
        )
    return db_path


def test_parse_search_query_operators():
    parsed = parse_search_query('"double helix" quantum -jupiter -"black hole" site:https://www.arxiv.org/list')
    assert parsed.phrases == ["double helix"]
    assert parsed.include_terms == ["quantum"]
    assert parsed.exclude_terms == ["jupiter"]
    assert parsed.exclude_phrases == ["black hole"]
    assert parsed.site_filters == ["arxiv.org"]
    assert parsed.cleaned_text_for_external() == '"double helix" quantum -"black hole" -jupiter'


def test_exact_phrase_exclusion_site_prefix_and_fuzzy(tmp_path):
    db_path = _setup_local_db(tmp_path)
    with get_connection(db_path) as conn:
        # 1. Exact phrase matches adjacent "double helix" only, not separated words
        phrase_res = search_local_index_smart(conn, '"double helix"')
        assert len(phrase_res["results"]) == 1
        assert phrase_res["results"][0]["url"] == "https://simple.wikipedia.org/wiki/DNA"

        # 2. Negation excludes page mentioning chloroplasts
        excl_res = search_local_index_smart(conn, "photosynthesis -chloroplasts")
        assert len(excl_res["results"]) == 1
        assert excl_res["results"][0]["domain"] == "science.nasa.gov"

        # 3. site: filter matches subdomain cleanly and supports site:-only queries
        site_res = search_local_index_smart(conn, "photosynthesis site:nasa.gov")
        assert len(site_res["results"]) == 1
        assert site_res["results"][0]["domain"] == "science.nasa.gov"

        site_only = search_local_index_smart(conn, "site:nasa.gov")
        assert len(site_only["results"]) == 1
        assert site_only["results"][0]["domain"] == "science.nasa.gov"

        # 4. Prefix matching ("photo" matches "photosynthesis")
        prefix_res = search_local_index_smart(conn, "photo")
        assert len(prefix_res["results"]) >= 2

        # 5. Fuzzy typo fallback ("photosyntesis" -> "photosynthesis")
        fuzzy_res = search_local_index_smart(conn, "photosyntesis")
        assert len(fuzzy_res["results"]) >= 1
        assert fuzzy_res["fuzzy_applied"] is True
        assert fuzzy_res["did_you_mean"] == "photosynthesis"


def test_reconstruct_openalex_abstract():
    idx = {"Quantum": [0], "mechanics": [1], "describes": [2], "atoms.": [3]}
    assert reconstruct_openalex_abstract(idx) == "Quantum mechanics describes atoms."
    assert reconstruct_openalex_abstract(None) == ""


def test_academic_providers_and_meta_merge(monkeypatch):
    arxiv_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
      <entry>
        <id>http://arxiv.org/abs/2401.12345v1</id>
        <published>2024-01-22T00:00:00Z</published>
        <title>Attention Is All You Need Revisited</title>
        <summary>We analyze transformer scaling laws in detail.</summary>
        <author><name>Ada Lovelace</name></author>
        <author><name>Alan Turing</name></author>
        <arxiv:primary_category term="cs.LG"/>
        <link title="pdf" type="application/pdf" href="http://arxiv.org/pdf/2401.12345v1"/>
      </entry>
    </feed>
    """

    openalex_json = {
        "results": [
            {
                "display_name": "Neural Scaling Laws",
                "publication_year": 2023,
                "cited_by_count": 42,
                "primary_location": {
                    "landing_page_url": "https://example.edu/neural-scaling",
                    "source": {"display_name": "Journal of ML"},
                },
                "best_oa_location": {"pdf_url": "https://example.edu/neural-scaling.pdf"},
                "authorships": [{"author": {"display_name": "Grace Hopper"}}],
                "abstract_inverted_index": {"Scaling": [0], "laws": [1], "hold": [2]},
            }
        ]
    }

    pubmed_esearch = {"esearchresult": {"idlist": ["998877"]}}
    pubmed_esummary = {
        "result": {
            "998877": {
                "title": "Cellular Photosynthesis Pathways.",
                "pubdate": "2022 May 10",
                "fulljournalname": "Plant Biology Review",
                "authors": [{"name": "Linus Pauling"}],
            }
        }
    }

    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, params=None, headers=None):
            u = str(url)
            req = httpx.Request("GET", u)
            if "export.arxiv.org" in u:
                return httpx.Response(200, text=arxiv_xml, request=req)
            if "api.openalex.org" in u:
                return httpx.Response(200, json=openalex_json, request=req)
            if "esearch.fcgi" in u:
                return httpx.Response(200, json=pubmed_esearch, request=req)
            if "esummary.fcgi" in u:
                return httpx.Response(200, json=pubmed_esummary, request=req)
            return httpx.Response(404, request=req)

    monkeypatch.setattr("app.providers.httpx.AsyncClient", DummyClient)

    async def run_all():
        arx = await ArxivProvider().search("transformer", limit=5)
        oa = await OpenAlexProvider().search("scaling", limit=5)
        pm = await PubMedProvider().search("photosynthesis", limit=5)
        meta = await AcademicMetaProvider().search("science", limit=10)
        return arx, oa, pm, meta

    arx, oa, pm, meta = asyncio.run(run_all())
    assert arx.status == "ok" and len(arx.results) == 1
    assert arx.results[0]["url"] == "https://arxiv.org/abs/2401.12345v1"
    assert arx.results[0]["academic"]["pdf_url"] == "https://arxiv.org/pdf/2401.12345v1"
    assert arx.results[0]["academic"]["year"] == "2024"
    assert arx.results[0]["academic"]["venue"] == "arXiv (cs.LG)"

    assert oa.status == "ok" and len(oa.results) == 1
    assert oa.results[0]["academic"]["citations"] == 42
    assert "Scaling laws hold" in oa.results[0]["snippet"]

    assert pm.status == "ok" and len(pm.results) == 1
    assert pm.results[0]["url"] == "https://pubmed.ncbi.nlm.nih.gov/998877/"
    assert pm.results[0]["academic"]["year"] == "2022"

    assert meta.status == "ok"
    assert len(meta.results) == 3
    labels = {r["source_label"] for r in meta.results}
    assert labels == {"arXiv", "OpenAlex", "PubMed"}


def test_academic_search_endpoint_cache_site_filter_and_lock(tmp_path, monkeypatch):
    calls = {"count": 0}

    class FakeAcademicProvider:
        name = "academic"
        label = "Academic (arXiv, OpenAlex, PubMed)"

        async def search(
            self, query: str, limit: int = 15, lang: str = "any"
        ) -> ProviderResponse:
            calls["count"] += 1
            return ProviderResponse(
                provider="academic",
                provider_label=self.label,
                status="ok",
                results=[
                    {
                        "title": "Quantum Field Theory Paper",
                        "url": "https://arxiv.org/abs/2402.00001",
                        "canonical_url": "https://arxiv.org/abs/2402.00001",
                        "domain": "arxiv.org",
                        "snippet": "Preprint on quantum fields.",
                        "source_label": "arXiv",
                        "source_type": "academic",
                        "rank": 1,
                        "academic": {
                            "authors": ["E. Noether"],
                            "year": "2024",
                            "venue": "arXiv (hep-th)",
                            "pdf_url": "https://arxiv.org/pdf/2402.00001",
                            "citations": None,
                        },
                    },
                    {
                        "title": "OpenAlex Quantum Study",
                        "url": "https://example.edu/quantum-study",
                        "canonical_url": "https://example.edu/quantum-study",
                        "domain": "example.edu",
                        "snippet": "Peer-reviewed study.",
                        "source_label": "OpenAlex",
                        "source_type": "academic",
                        "rank": 2,
                        "academic": {
                            "authors": ["N. Bohr"],
                            "year": "2023",
                            "venue": "Physics Letters",
                            "pdf_url": "",
                            "citations": 15,
                        },
                    },
                ],
            )

    monkeypatch.setattr(
        "app.search_service.get_academic_provider", lambda: FakeAcademicProvider()
    )

    settings = AppSettings(
        db_path=tmp_path / "acad_api.db",
        admin_pin="acad-pin",
        brave_api_key="",
        mojeek_api_key="",
        searxng_url="",
        host="127.0.0.1",
        port=8000,
    )
    with TestClient(create_app(settings)) as client:
        # 1. Academic search returns merged academic papers and caches result
        r1 = client.get("/api/search?q=quantum&mode=academic").json()
        assert calls["count"] == 1
        assert r1["mode"] == "academic"
        assert r1["cached"] is False
        assert r1["total"] >= 2
        assert any(item["source_type"] == "academic" for item in r1["results"])

        # 2. Second identical query hits cache
        r2 = client.get("/api/search?q=quantum&mode=academic").json()
        assert calls["count"] == 1
        assert r2["cached"] is True

        # 3. site:arxiv.org filters results down to arxiv.org only
        r_site = client.get("/api/search?q=quantum+site:arxiv.org&mode=academic").json()
        assert r_site["total"] == 1
        assert r_site["results"][0]["domain"] == "arxiv.org"

        # 4. force_local_only locks out academic mode as well
        client.put(
            "/api/admin/policy",
            headers={"X-Admin-Token": "acad-pin"},
            json={"force_local_only": True},
        )
        r_locked = client.get("/api/search?q=quantum&mode=academic").json()
        assert r_locked["mode"] == "local_only"
