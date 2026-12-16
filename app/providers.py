"""Independent (non-Google) external search index providers with strict SafeSearch."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.config import AppSettings, PROVIDER_LABELS, SUPPORTED_LANGUAGES
from app.safesearch import extract_domain

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def normalize_lang(lang: str | None) -> str:
    """Normalize a requested result language code against supported languages."""
    clean = (lang or "any").strip().lower()
    if clean in SUPPORTED_LANGUAGES:
        return clean
    return "any"


def clean_external_snippet(raw_text: str) -> str:
    """Strip remote HTML markup and escape text safely for rendering."""
    if not raw_text:
        return ""
    unescaped = html.unescape(raw_text)
    stripped = _HTML_TAG_RE.sub("", unescaped)
    collapsed = " ".join(stripped.split())
    return html.escape(collapsed)


@dataclass
class ProviderResponse:
    """Normalized response from an external search provider."""

    provider: str
    provider_label: str
    status: str  # 'ok' | 'unconfigured' | 'disabled' | 'error'
    results: list[dict]
    message: str = ""


class SearchProvider(Protocol):
    """Protocol implemented by all independent external search providers."""

    name: str
    label: str

    async def search(
        self, query: str, limit: int = 10, lang: str = "any"
    ) -> ProviderResponse:
        ...


class NoneProvider:
    """Placeholder provider when external web search is disabled."""

    name = "none"
    label = PROVIDER_LABELS["none"]

    async def search(
        self, query: str, limit: int = 10, lang: str = "any"
    ) -> ProviderResponse:
        return ProviderResponse(
            provider=self.name,
            provider_label=self.label,
            status="disabled",
            results=[],
            message="External web search is disabled; searching Local Index only.",
        )


class BraveSearchProvider:
    """Brave Search independent index with safesearch=strict enforced."""

    name = "brave"
    label = PROVIDER_LABELS["brave"]
    endpoint = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key.strip()

    async def search(
        self, query: str, limit: int = 10, lang: str = "any"
    ) -> ProviderResponse:
        if not self.api_key:
            return ProviderResponse(
                provider=self.name,
                provider_label=self.label,
                status="unconfigured",
                results=[],
                message="Brave Search API key is not configured.",
            )
        headers = {
            "Accept": "application/json",
            "X-Subscription-Token": self.api_key,
        }
        clean_lang = normalize_lang(lang)
        params = {
            "q": query,
            "count": max(1, min(20, limit)),
            "safesearch": "strict",
            "text_decorations": "false",
        }
        if clean_lang != "any":
            params["search_lang"] = clean_lang
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(self.endpoint, headers=headers, params=params)
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            return ProviderResponse(
                provider=self.name,
                provider_label=self.label,
                status="error",
                results=[],
                message=f"Brave Search request failed: {exc}",
            )

        web_items = payload.get("web", {}).get("results", [])
        results: list[dict] = []
        for idx, item in enumerate(web_items[:limit], start=1):
            url = str(item.get("url", "")).strip()
            if not url:
                continue
            results.append(
                {
                    "title": str(item.get("title", "")).strip() or extract_domain(url),
                    "url": url,
                    "canonical_url": url,
                    "domain": extract_domain(url),
                    "snippet": clean_external_snippet(str(item.get("description", ""))),
                    "source_label": self.label,
                    "source_type": "web",
                    "rank": idx,
                }
            )
        return ProviderResponse(
            provider=self.name,
            provider_label=self.label,
            status="ok",
            results=results,
        )


class MojeekSearchProvider:
    """Mojeek independent crawler/index API with safe=1 enforced."""

    name = "mojeek"
    label = PROVIDER_LABELS["mojeek"]
    endpoint = "https://api.mojeek.com/search"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key.strip()

    async def search(
        self, query: str, limit: int = 10, lang: str = "any"
    ) -> ProviderResponse:
        if not self.api_key:
            return ProviderResponse(
                provider=self.name,
                provider_label=self.label,
                status="unconfigured",
                results=[],
                message="Mojeek API key is not configured.",
            )
        clean_lang = normalize_lang(lang)
        params = {
            "api_key": self.api_key,
            "q": query,
            "fmt": "json",
            "t": max(1, min(20, limit)),
            "safe": "1",
        }
        if clean_lang != "any":
            params["lb"] = clean_lang
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(self.endpoint, params=params)
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            return ProviderResponse(
                provider=self.name,
                provider_label=self.label,
                status="error",
                results=[],
                message=f"Mojeek request failed: {exc}",
            )

        items = payload.get("response", {}).get("results", [])
        results: list[dict] = []
        for idx, item in enumerate(items[:limit], start=1):
            url = str(item.get("url", "")).strip()
            if not url:
                continue
            results.append(
                {
                    "title": str(item.get("title", "")).strip() or extract_domain(url),
                    "url": url,
                    "canonical_url": url,
                    "domain": extract_domain(url),
                    "snippet": clean_external_snippet(str(item.get("desc", ""))),
                    "source_label": self.label,
                    "source_type": "web",
                    "rank": idx,
                }
            )
        return ProviderResponse(
            provider=self.name,
            provider_label=self.label,
            status="ok",
            results=results,
        )


class SearXNGProvider:
    """Self-hosted SearXNG meta-search with safesearch=2 and Google excluded."""

    name = "searxng"
    label = PROVIDER_LABELS["searxng"]

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.strip().rstrip("/")

    async def search(
        self, query: str, limit: int = 10, lang: str = "any"
    ) -> ProviderResponse:
        if not self.base_url:
            return ProviderResponse(
                provider=self.name,
                provider_label=self.label,
                status="unconfigured",
                results=[],
                message="SearXNG instance URL is not configured.",
            )
        clean_lang = normalize_lang(lang)
        params = {
            "q": query,
            "format": "json",
            "safesearch": "2",
            "engines": "brave,mojeek,duckduckgo,wikipedia,qwant",
        }
        if clean_lang != "any":
            params["language"] = clean_lang
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(f"{self.base_url}/search", params=params)
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            return ProviderResponse(
                provider=self.name,
                provider_label=self.label,
                status="error",
                results=[],
                message=f"SearXNG request failed: {exc}",
            )

        items = payload.get("results", [])
        results: list[dict] = []
        for idx, item in enumerate(items[:limit], start=1):
            url = str(item.get("url", "")).strip()
            if not url:
                continue
            results.append(
                {
                    "title": str(item.get("title", "")).strip() or extract_domain(url),
                    "url": url,
                    "canonical_url": url,
                    "domain": extract_domain(url),
                    "snippet": clean_external_snippet(str(item.get("content", ""))),
                    "source_label": self.label,
                    "source_type": "web",
                    "rank": idx,
                }
            )
        return ProviderResponse(
            provider=self.name,
            provider_label=self.label,
            status="ok",
            results=results,
        )


class WikipediaProvider:
    """Free, zero-key Wikimedia Search API provider (Wikipedia or Simple Wikipedia)."""

    def __init__(self, simple: bool = False) -> None:
        self.simple = simple
        self.name = "simple_wikipedia" if simple else "wikipedia"
        self.label = PROVIDER_LABELS[self.name]
        self.host = "simple.wikipedia.org" if simple else "en.wikipedia.org"
        self.endpoint = f"https://{self.host}/w/api.php"

    async def search(
        self, query: str, limit: int = 10, lang: str = "any"
    ) -> ProviderResponse:
        clean_lang = normalize_lang(lang)
        if not self.simple and clean_lang != "any":
            host = f"{clean_lang}.wikipedia.org"
            endpoint = f"https://{host}/w/api.php"
            label = f"Wikipedia ({clean_lang.upper()})"
        else:
            host = self.host
            endpoint = self.endpoint
            label = self.label

        params = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": max(1, min(15, limit)),
            "format": "json",
            "utf8": "1",
        }
        headers = {"User-Agent": "FreeInternetSearchEngine/1.0 (https://github.com/wieserd/FreeInternetSearchEngine)"}
        try:
            async with httpx.AsyncClient(timeout=8.0, headers=headers) as client:
                resp = await client.get(endpoint, params=params)
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            return ProviderResponse(
                provider=self.name,
                provider_label=label,
                status="error",
                results=[],
                message=f"{label} request failed: {exc}",
            )

        items = payload.get("query", {}).get("search", [])
        results: list[dict] = []
        for idx, item in enumerate(items[:limit], start=1):
            title = str(item.get("title", "")).strip()
            if not title:
                continue
            slug = title.replace(" ", "_")
            url = f"https://{host}/wiki/{slug}"
            results.append(
                {
                    "title": title,
                    "url": url,
                    "canonical_url": url,
                    "domain": host,
                    "snippet": clean_external_snippet(str(item.get("snippet", ""))),
                    "source_label": label,
                    "source_type": "web",
                    "rank": idx,
                }
            )
        return ProviderResponse(
            provider=self.name,
            provider_label=label,
            status="ok",
            results=results,
        )


def get_provider(
    policy: dict, settings: AppSettings, provider_override: str | None = None
) -> SearchProvider:
    """Instantiate the active independent search provider from policy + env."""
    name = (provider_override or policy.get("active_provider") or "wikipedia").strip()
    if name == "brave":
        key = str(policy.get("brave_api_key") or settings.brave_api_key or "").strip()
        return BraveSearchProvider(key)
    if name == "mojeek":
        key = str(policy.get("mojeek_api_key") or settings.mojeek_api_key or "").strip()
        return MojeekSearchProvider(key)
    if name == "searxng":
        url = str(policy.get("searxng_url") or settings.searxng_url or "").strip()
        return SearXNGProvider(url)
    if name == "simple_wikipedia":
        return WikipediaProvider(simple=True)
    if name == "none":
        return NoneProvider()
    return WikipediaProvider(simple=False)


async def test_provider_connection(
    policy: dict, settings: AppSettings, provider_override: str | None = None
) -> dict:
    """Run a harmless educational test query against a provider for the Admin Console."""
    provider = get_provider(policy, settings, provider_override=provider_override)
    resp = await provider.search("photosynthesis", limit=3)
    return {
        "provider": resp.provider,
        "provider_label": resp.provider_label,
        "status": resp.status,
        "result_count": len(resp.results),
        "message": resp.message
        or (f"Connected successfully ({len(resp.results)} sample results)."),
    }
