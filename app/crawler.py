"""Polite BFS web crawler with SSRF protection, robots.txt compliance, and SafeSearch screening."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from app.db import (
    get_connection,
    get_policy,
    update_crawl_job,
    upsert_page,
    utc_now_iso,
)
from app.safesearch import SafeSearchEngine, extract_domain

USER_AGENT = "FreeInternetSearchEngineBot/1.0 (+https://github.com/wieserd/FreeInternetSearchEngine; SafeSearch educational crawler)"
MAX_HTML_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_BODY_CHARS = 50_000


@dataclass
class ExtractedPage:
    """Structured content parsed from an HTML page."""

    url: str
    canonical_url: str
    domain: str
    title: str
    description: str
    headings: str
    body: str
    meta_rating: str
    links: list[str]


def _is_forbidden_ip(ip_str: str) -> bool:
    """Return True if an IP belongs to loopback, private, link-local, multicast, or reserved space."""
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def is_safe_crawl_target(url: str, *, allow_private_hosts: bool = False) -> tuple[bool, str]:
    """Validate URL scheme and guard against SSRF into local/private network addresses."""
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in ("http", "https"):
        return False, "Only http:// and https:// URLs are allowed."

    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "Missing hostname in URL."

    if allow_private_hosts:
        return True, ""

    if host in ("localhost", "localhost.localdomain") or host.endswith(
        (".local", ".internal", ".localhost")
    ):
        return False, f"Refusing local/internal hostname '{host}'."

    # Direct IP literal check
    try:
        ipaddress.ip_address(host)
        if _is_forbidden_ip(host):
            return False, f"Refusing private or reserved IP address '{host}'."
        return True, ""
    except ValueError:
        pass

    # Resolve DNS to prevent DNS rebinding / private IP targeting
    try:
        addr_info = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror:
        # Allow DNS failure here if network is unavailable during offline checks? No: reject unresolvable in live mode
        return False, f"Could not resolve hostname '{host}'."

    for entry in addr_info:
        ip_addr = entry[4][0]
        if _is_forbidden_ip(ip_addr):
            return False, f"Hostname '{host}' resolves to a restricted IP address."

    return True, ""


def normalize_crawl_url(url: str) -> str:
    """Strip fragments and normalize scheme/host casing."""
    clean, _frag = urldefrag(url.strip())
    parsed = urlparse(clean)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path or "/"
    rebuilt = f"{scheme}://{netloc}{path}"
    if parsed.query:
        rebuilt += f"?{parsed.query}"
    return rebuilt


def extract_page_data(url: str, html_text: str) -> ExtractedPage:
    """Parse HTML into clean title, meta tags, headings, body text, and outgoing links."""
    soup = BeautifulSoup(html_text, "lxml")

    title = ""
    if soup.title and soup.title.string:
        title = " ".join(soup.title.string.split())

    description = ""
    meta_desc = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "description"})
    if meta_desc and meta_desc.get("content"):
        description = " ".join(str(meta_desc["content"]).split())

    meta_rating = ""
    for meta in soup.find_all("meta"):
        name = str(meta.get("name", "")).lower().strip()
        content = str(meta.get("content", "")).strip()
        if name == "rating" and content:
            meta_rating = content
            break
        if "rta-5042-1996-1400-1577-rta" in content.lower():
            meta_rating = content
            break

    canonical_url = url
    canonical_tag = soup.find("link", attrs={"rel": lambda r: r and "canonical" in [x.lower() for x in (r if isinstance(r, list) else [r])]})
    if canonical_tag and canonical_tag.get("href"):
        cand = urljoin(url, str(canonical_tag["href"]).strip())
        if urlparse(cand).scheme.lower() in ("http", "https"):
            canonical_url = normalize_crawl_url(cand)

    headings_list: list[str] = []
    for tag_name in ("h1", "h2", "h3"):
        for h in soup.find_all(tag_name):
            txt = " ".join(h.get_text(" ", strip=True).split())
            if txt:
                headings_list.append(txt)
    headings = "; ".join(headings_list[:20])

    # Collect outgoing links before stripping nav/footer
    links: list[str] = []
    seen_links: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        raw_href = str(anchor["href"]).strip()
        if not raw_href or raw_href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        joined = urljoin(url, raw_href)
        parsed = urlparse(joined)
        if parsed.scheme.lower() not in ("http", "https"):
            continue
        norm_link = normalize_crawl_url(joined)
        if norm_link not in seen_links:
            seen_links.add(norm_link)
            links.append(norm_link)

    # Remove noisy/non-content elements before extracting body text
    for unwanted in soup(["script", "style", "noscript", "svg", "nav", "footer", "aside"]):
        unwanted.decompose()

    body_text = " ".join(soup.get_text(" ", strip=True).split())
    if len(body_text) > MAX_BODY_CHARS:
        body_text = body_text[:MAX_BODY_CHARS]

    if not title:
        title = headings_list[0] if headings_list else extract_domain(url)

    return ExtractedPage(
        url=url,
        canonical_url=canonical_url,
        domain=extract_domain(url),
        title=title[:300],
        description=description[:600],
        headings=headings[:800],
        body=body_text,
        meta_rating=meta_rating,
        links=links,
    )


class SchoolCrawler:
    """Polite asynchronous breadth-first crawler with SafeSearch enforcement."""

    def __init__(
        self,
        db_path: Path | str,
        *,
        allow_private_hosts: bool = False,
        crawl_delay_seconds: float = 0.35,
    ) -> None:
        self.db_path = db_path
        self.allow_private_hosts = allow_private_hosts
        self.crawl_delay_seconds = crawl_delay_seconds
        self._robots_cache: dict[str, RobotFileParser | None] = {}

    async def _get_robots(
        self, client: httpx.AsyncClient, origin: str
    ) -> RobotFileParser | None:
        if origin in self._robots_cache:
            return self._robots_cache[origin]
        rp = RobotFileParser()
        robots_url = f"{origin}/robots.txt"
        try:
            resp = await client.get(robots_url, timeout=6.0)
            if resp.status_code == 200 and resp.text:
                rp.parse(resp.text.splitlines())
                self._robots_cache[origin] = rp
                return rp
        except Exception:
            pass
        self._robots_cache[origin] = None
        return None

    async def run_crawl_job(
        self,
        job_id: int,
        seed_url: str,
        *,
        max_pages: int = 15,
        max_depth: int = 2,
        same_domain_only: bool = True,
        client: httpx.AsyncClient | None = None,
    ) -> dict:
        """Execute a BFS crawl job starting from seed_url and persist indexed pages."""
        max_pages = max(1, min(100, int(max_pages)))
        max_depth = max(0, min(3, int(max_depth)))
        seed_norm = normalize_crawl_url(seed_url)
        seed_domain = extract_domain(seed_norm)

        with get_connection(self.db_path) as conn:
            policy = get_policy(conn)
            update_crawl_job(conn, job_id, status="running")

        safesearch = SafeSearchEngine(policy)

        # Validate seed URL against SSRF & SafeSearch
        ssrf_ok, ssrf_err = is_safe_crawl_target(
            seed_norm, allow_private_hosts=self.allow_private_hosts
        )
        if not ssrf_ok:
            with get_connection(self.db_path) as conn:
                update_crawl_job(
                    conn,
                    job_id,
                    status="failed",
                    error_message=ssrf_err,
                    finished_at=utc_now_iso(),
                )
            return {"status": "failed", "error": ssrf_err}

        seed_safe = safesearch.check_url(seed_norm)
        if not seed_safe.allowed:
            with get_connection(self.db_path) as conn:
                update_crawl_job(
                    conn,
                    job_id,
                    status="failed",
                    pages_blocked=1,
                    error_message=seed_safe.reason or "Seed URL blocked by SafeSearch.",
                    finished_at=utc_now_iso(),
                )
            return {"status": "failed", "error": seed_safe.reason}

        pages_crawled = 0
        pages_indexed = 0
        pages_skipped = 0
        pages_blocked = 0

        queue: deque[tuple[str, int]] = deque([(seed_norm, 0)])
        visited: set[str] = set()

        owns_client = client is None
        if owns_client:
            client = httpx.AsyncClient(
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
                timeout=10.0,
            )

        try:
            while queue and pages_crawled < max_pages:
                current_url, depth = queue.popleft()
                if current_url in visited:
                    continue
                visited.add(current_url)

                # SSRF + SafeSearch URL check
                target_ok, _ = is_safe_crawl_target(
                    current_url, allow_private_hosts=self.allow_private_hosts
                )
                if not target_ok:
                    pages_skipped += 1
                    continue

                url_check = safesearch.check_url(current_url)
                if not url_check.allowed:
                    pages_blocked += 1
                    continue

                parsed = urlparse(current_url)
                origin = f"{parsed.scheme}://{parsed.netloc}"
                rp = await self._get_robots(client, origin)
                if rp is not None and not rp.can_fetch(USER_AGENT, current_url):
                    pages_skipped += 1
                    continue

                if pages_crawled > 0 and self.crawl_delay_seconds > 0:
                    await asyncio.sleep(self.crawl_delay_seconds)

                try:
                    resp = await client.get(current_url)
                except Exception:
                    pages_skipped += 1
                    continue

                pages_crawled += 1
                if resp.status_code >= 400:
                    pages_skipped += 1
                    continue

                final_url = normalize_crawl_url(str(resp.url))
                final_ok, _ = is_safe_crawl_target(
                    final_url, allow_private_hosts=self.allow_private_hosts
                )
                if not final_ok:
                    pages_skipped += 1
                    continue

                content_type = resp.headers.get("content-type", "").lower()
                if "text/html" not in content_type and "application/xhtml" not in content_type:
                    pages_skipped += 1
                    continue

                raw_bytes = resp.content
                if len(raw_bytes) > MAX_HTML_BYTES:
                    pages_skipped += 1
                    continue

                page = extract_page_data(final_url, resp.text)

                # SafeSearch content inspection BEFORE storing in index
                content_check = safesearch.check_content(
                    url=page.url,
                    title=page.title,
                    text=f"{page.description} {page.headings} {page.body[:8000]}",
                    meta_rating=page.meta_rating,
                )
                if not content_check.allowed:
                    pages_blocked += 1
                    with get_connection(self.db_path) as conn:
                        update_crawl_job(
                            conn,
                            job_id,
                            pages_crawled=pages_crawled,
                            pages_indexed=pages_indexed,
                            pages_skipped=pages_skipped,
                            pages_blocked=pages_blocked,
                        )
                    continue

                with get_connection(self.db_path) as conn:
                    upsert_page(
                        conn,
                        url=page.url,
                        canonical_url=page.canonical_url,
                        domain=page.domain,
                        title=page.title,
                        description=page.description,
                        headings=page.headings,
                        body=page.body,
                        category="Crawled Web",
                        source_type="crawled",
                        http_status=resp.status_code,
                    )
                    pages_indexed += 1
                    update_crawl_job(
                        conn,
                        job_id,
                        pages_crawled=pages_crawled,
                        pages_indexed=pages_indexed,
                        pages_skipped=pages_skipped,
                        pages_blocked=pages_blocked,
                    )

                # Enqueue outgoing links if depth allows
                if depth < max_depth:
                    for link in page.links:
                        if link in visited:
                            continue
                        link_domain = extract_domain(link)
                        if same_domain_only and link_domain != seed_domain:
                            continue
                        if not safesearch.check_url(link).allowed:
                            continue
                        queue.append((link, depth + 1))

            with get_connection(self.db_path) as conn:
                update_crawl_job(
                    conn,
                    job_id,
                    status="completed",
                    pages_crawled=pages_crawled,
                    pages_indexed=pages_indexed,
                    pages_skipped=pages_skipped,
                    pages_blocked=pages_blocked,
                    finished_at=utc_now_iso(),
                )
            return {
                "status": "completed",
                "pages_crawled": pages_crawled,
                "pages_indexed": pages_indexed,
                "pages_skipped": pages_skipped,
                "pages_blocked": pages_blocked,
            }
        except Exception as exc:
            with get_connection(self.db_path) as conn:
                update_crawl_job(
                    conn,
                    job_id,
                    status="failed",
                    pages_crawled=pages_crawled,
                    pages_indexed=pages_indexed,
                    pages_skipped=pages_skipped,
                    pages_blocked=pages_blocked,
                    error_message=str(exc)[:400],
                    finished_at=utc_now_iso(),
                )
            return {"status": "failed", "error": str(exc)}
        finally:
            if owns_client and client is not None:
                await client.aclose()
