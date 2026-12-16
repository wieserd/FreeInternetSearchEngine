"""Unit tests for SafeSearch query, URL, domain, and meta-tag filtering."""

from app.config import AppSettings, default_policy
from app.safesearch import SafeSearchEngine


def _make_engine(**overrides) -> SafeSearchEngine:
    policy = default_policy(AppSettings.from_env())
    policy.update(overrides)
    return SafeSearchEngine(policy)


def test_blocks_explicit_queries_and_leetspeak():
    engine = _make_engine(custom_blocked_keywords=["unblocked games"])
    for bad_query in [
        "free porn videos",
        "P0RN sites",
        "n$fw art",
        "online casino bonus",
        "unblocked games at school",
    ]:
        res = engine.check_query(bad_query)
        assert not res.allowed, f"Expected query to be blocked: {bad_query}"
        assert res.reason


def test_allows_academic_words_without_false_positives():
    engine = _make_engine()
    for safe_query in [
        "Charles Dickens biography",
        "science class assignment",
        "butterfly metamorphosis",
        "arsenic periodic table",
        "cellular respiration biology",
        "Essex and Sussex history",
        "Scunthorpe geography",
        "data analysis methods",
    ]:
        res = engine.check_query(safe_query)
        assert res.allowed, f"Unexpected false positive for: {safe_query}"


def test_domain_blocklist_and_subdomain_matching():
    engine = _make_engine(blocked_domains=["pornhub.com", "bet365.com"])
    assert not engine.check_url("https://pornhub.com/watch").allowed
    assert not engine.check_url("https://m.pornhub.com/").allowed
    assert not engine.check_url("https://sports.bet365.com/").allowed
    assert engine.check_url("https://simple.wikipedia.org/wiki/Biology").allowed


def test_allowlist_only_mode():
    engine = _make_engine(
        allowlist_only_mode=True,
        allowed_domains=["nasa.gov", "simple.wikipedia.org"],
    )
    assert engine.check_url("https://science.nasa.gov/solar-system/").allowed
    assert engine.check_url("https://simple.wikipedia.org/wiki/Atom").allowed
    assert not engine.check_url("https://example.com/random").allowed


def test_adult_meta_rating_and_rta_blocked():
    engine = _make_engine()
    assert not engine.check_content(
        url="https://example.org/page",
        title="Example Page",
        text="General text",
        meta_rating="adult",
    ).allowed
    assert not engine.check_content(
        url="https://example.org/page",
        title="Example Page",
        text="General text",
        meta_rating="RTA-5042-1996-1400-1577-RTA",
    ).allowed
    assert engine.check_content(
        url="https://example.org/page",
        title="Photosynthesis",
        text="Plants convert sunlight into chemical energy.",
        meta_rating="general",
    ).allowed


def test_default_allowed_domains_include_arxiv_and_open_knowledge():
    engine = _make_engine(allowlist_only_mode=True)
    for url in [
        "https://arxiv.org/abs/2401.00001",
        "https://export.arxiv.org/pdf/2401.00001",
        "https://pubmed.ncbi.nlm.nih.gov/123456/",
        "https://plato.stanford.edu/entries/logic-classical/",
        "https://www.gutenberg.org/ebooks/1342",
        "https://docs.python.org/3/library/sqlite3.html",
        "https://www.esa.int/Science_Exploration/Space_Science",
        "https://ourworldindata.org/co2-and-greenhouse-gas-emissions",
        "https://www.loc.gov/collections/",
        "https://www.reuters.com/world/",
        "https://apnews.com/science",
        "https://www.dw.com/en/top-stories/s-9097",
        "https://www.tagesschau.de/",
        "https://science.orf.at/",
        "https://www.france24.com/en/",
        "https://theconversation.com/global",
        "https://www.quantamagazine.org/",
        "https://www.snexplores.org/",
    ]:
        assert engine.check_url(url).allowed, f"Expected allowlisted domain for {url}"
    assert not engine.check_url("https://random-unverified-blog.example/post").allowed
