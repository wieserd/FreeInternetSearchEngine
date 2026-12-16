"""Application configuration and default SafeSearch policy."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "school_search.db"

DEFAULT_BLOCKED_DOMAINS: list[str] = [
    "pornhub.com",
    "xvideos.com",
    "xnxx.com",
    "xhamster.com",
    "redtube.com",
    "youporn.com",
    "onlyfans.com",
    "chaturbate.com",
    "bet365.com",
    "draftkings.com",
    "fanduel.com",
    "pokerstars.com",
    "888casino.com",
    "4chan.org",
    "8kun.top",
    "omegle.com",
    "croxyproxy.com",
    "proxysite.com",
]

DEFAULT_ALLOWED_DOMAINS: list[str] = [
    "wikipedia.org",
    "simple.wikipedia.org",
    "nasa.gov",
    "khanacademy.org",
    "britannica.com",
    "nationalgeographic.org",
    "smithsonianmag.com",
    "mit.edu",
    "pbslearningmedia.org",
    "developer.mozilla.org",
    "openstax.org",
    "noaa.gov",
]

PROVIDER_LABELS: dict[str, str] = {
    "brave": "Brave Search",
    "mojeek": "Mojeek",
    "searxng": "SearXNG",
    "wikipedia": "Wikipedia (EN)",
    "simple_wikipedia": "Simple Wikipedia",
    "none": "Disabled",
}


@dataclass(frozen=True)
class AppSettings:
    """Environment-backed runtime settings."""

    db_path: Path
    admin_pin: str
    brave_api_key: str
    mojeek_api_key: str
    searxng_url: str
    host: str
    port: int

    @classmethod
    def from_env(cls, db_path_override: Path | str | None = None) -> "AppSettings":
        """Build settings from environment variables with safe defaults."""
        raw_db = db_path_override or os.getenv("SCHOOL_SEARCH_DB_PATH")
        db_path = Path(raw_db) if raw_db else DEFAULT_DB_PATH
        return cls(
            db_path=db_path,
            admin_pin=os.getenv("SCHOOL_SEARCH_ADMIN_PIN", "school-admin"),
            brave_api_key=os.getenv("BRAVE_API_KEY", "").strip(),
            mojeek_api_key=os.getenv("MOJEEK_API_KEY", "").strip(),
            searxng_url=os.getenv("SEARXNG_URL", "").strip().rstrip("/"),
            host=os.getenv("SCHOOL_SEARCH_HOST", "127.0.0.1"),
            port=int(os.getenv("SCHOOL_SEARCH_PORT", "8000")),
        )


def default_policy(settings: AppSettings) -> dict:
    """Return the initial SafeSearch and provider policy stored in SQLite."""
    if settings.brave_api_key:
        initial_provider = "brave"
    elif settings.mojeek_api_key:
        initial_provider = "mojeek"
    elif settings.searxng_url:
        initial_provider = "searxng"
    else:
        initial_provider = "wikipedia"

    return {
        "safesearch_locked": True,
        "allowlist_only_mode": False,
        "default_search_mode": "hybrid",
        "force_school_only": False,
        "active_provider": initial_provider,
        "cache_ttl_seconds": 3600,
        "brave_api_key": "",
        "mojeek_api_key": "",
        "searxng_url": "",
        "blocked_domains": list(DEFAULT_BLOCKED_DOMAINS),
        "allowed_domains": list(DEFAULT_ALLOWED_DOMAINS),
        "custom_blocked_keywords": [],
    }
