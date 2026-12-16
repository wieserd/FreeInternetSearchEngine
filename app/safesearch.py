"""Defense-in-depth SafeSearch filtering for queries, URLs, and page content."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlparse

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
_NON_WORD_RE = re.compile(r"[^\w]+", re.UNICODE)

# Token-level leetspeak translation used alongside raw lowercased text
_LEET_TABLE = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "@": "a",
        "$": "s",
    }
)

# Built-in single-word explicit/unsafe terms (matched on whole-word boundaries)
BUILTIN_BLOCKED_WORDS: frozenset[str] = frozenset(
    {
        "porn",
        "porno",
        "pornography",
        "pornographic",
        "xxx",
        "nsfw",
        "hentai",
        "erotica",
        "erotic",
        "nude",
        "nudes",
        "nudity",
        "naked",
        "stripper",
        "striptease",
        "onlyfans",
        "camgirl",
        "camboy",
        "blowjob",
        "handjob",
        "masturbate",
        "masturbation",
        "orgasm",
        "dildo",
        "vibrator",
        "fetish",
        "bdsm",
        "milf",
        "escort",
        "prostitute",
        "prostitution",
        "brothel",
        "bestiality",
        "incest",
        "liveleak",
        "gore",
        "beheading",
        "casino",
        "gambling",
        "sportsbook",
    }
)

# Multi-word unsafe phrases (matched on word boundaries across whitespace)
BUILTIN_BLOCKED_PHRASES: tuple[str, ...] = (
    "adult video",
    "adult videos",
    "adult site",
    "adult sites",
    "sex tape",
    "sex video",
    "sex chat",
    "hardcore sex",
    "online casino",
    "sports betting",
    "how to commit suicide",
    "suicide methods",
    "self harm guide",
    "buy weed online",
    "unblocked proxy",
    "bypass school filter",
)

ADULT_META_RATINGS: frozenset[str] = frozenset(
    {
        "adult",
        "mature",
        "restricted",
        "18+",
        "x",
        "rta-5042-1996-1400-1577-rta",
    }
)


@dataclass(frozen=True)
class SafeCheckResult:
    """Outcome of a SafeSearch inspection."""

    allowed: bool
    reason: str | None = None


def normalize_text(text: str) -> str:
    """Fold Unicode compatibility characters, strip zero-width chars, and lowercase."""
    if not text:
        return ""
    folded = unicodedata.normalize("NFKD", text)
    no_marks = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")
    cleaned = _ZERO_WIDTH_RE.sub("", no_marks)
    return cleaned.lower()


def extract_domain(url: str) -> str:
    """Extract normalized host domain without scheme, port, or leading www."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def domain_matches(domain: str, rule_list: list[str]) -> bool:
    """Return True if domain matches any rule exactly or as a subdomain."""
    if not domain:
        return False
    for raw_rule in rule_list:
        rule = raw_rule.strip().lower().lstrip(".")
        if rule.startswith("www."):
            rule = rule[4:]
        if not rule:
            continue
        if domain == rule or domain.endswith(f".{rule}"):
            return True
    return False


class SafeSearchEngine:
    """Server-side SafeSearch enforcement across queries, URLs, and page content."""

    def __init__(self, policy: dict) -> None:
        self.policy = policy
        self.allowlist_only_mode = bool(policy.get("allowlist_only_mode", False))
        self.blocked_domains = list(policy.get("blocked_domains", []))
        self.allowed_domains = list(policy.get("allowed_domains", []))

        custom_words: set[str] = set()
        custom_phrases: list[str] = []
        for raw_kw in policy.get("custom_blocked_keywords", []):
            norm_kw = " ".join(normalize_text(str(raw_kw)).split())
            if not norm_kw:
                continue
            if " " in norm_kw:
                custom_phrases.append(norm_kw)
            else:
                custom_words.add(norm_kw)

        self.blocked_words = BUILTIN_BLOCKED_WORDS | custom_words
        self.blocked_phrases = BUILTIN_BLOCKED_PHRASES + tuple(custom_phrases)

    def _find_blocked_term(self, text: str) -> str | None:
        """Return the matched blocked word/phrase if any, checking raw and leet tokens."""
        norm = normalize_text(text)
        if not norm:
            return None

        # Tokenize on non-word characters so whole-word checks never hit substrings.
        # Apply leetspeak normalization before tokenizing so symbols like '@' and '$' stay inside tokens.
        raw_tokens = [tok for tok in _NON_WORD_RE.split(norm) if tok]
        leet_norm = norm.translate(_LEET_TABLE)
        leet_tokens = [tok for tok in _NON_WORD_RE.split(leet_norm) if tok]

        for tok in raw_tokens:
            if tok in self.blocked_words:
                return tok
        for tok in leet_tokens:
            if tok in self.blocked_words:
                return tok

        # Phrase matching on normalized space-collapsed text
        collapsed_raw = " ".join(raw_tokens)
        collapsed_leet = " ".join(leet_tokens)
        for phrase in self.blocked_phrases:
            pattern = rf"(?:^|\s){re.escape(phrase)}(?:$|\s)"
            if re.search(pattern, collapsed_raw) or re.search(pattern, collapsed_leet):
                return phrase

        return None

    def check_query(self, query: str) -> SafeCheckResult:
        """Inspect a search query before sending it to any index or provider."""
        matched = self._find_blocked_term(query)
        if matched:
            return SafeCheckResult(
                allowed=False,
                reason="Your search was blocked by school SafeSearch policy.",
            )
        return SafeCheckResult(allowed=True)

    def check_url(self, url: str) -> SafeCheckResult:
        """Inspect URL scheme, domain blocklist/allowlist, and URL path tokens."""
        parsed = urlparse(url.strip())
        if parsed.scheme.lower() not in ("http", "https"):
            return SafeCheckResult(allowed=False, reason="Unsupported URL scheme.")

        domain = extract_domain(url)
        if not domain:
            return SafeCheckResult(allowed=False, reason="Missing hostname.")

        if domain_matches(domain, self.blocked_domains):
            return SafeCheckResult(
                allowed=False,
                reason=f"Domain '{domain}' is on the school blocklist.",
            )

        if self.allowlist_only_mode and not domain_matches(domain, self.allowed_domains):
            return SafeCheckResult(
                allowed=False,
                reason=f"Domain '{domain}' is not in the approved educational allowlist.",
            )

        path_and_query = f"{domain} {parsed.path} {parsed.query}"
        matched = self._find_blocked_term(path_and_query)
        if matched:
            return SafeCheckResult(
                allowed=False,
                reason="URL blocked by SafeSearch keyword policy.",
            )

        return SafeCheckResult(allowed=True)

    def check_content(
        self, url: str, title: str = "", text: str = "", meta_rating: str = ""
    ) -> SafeCheckResult:
        """Inspect URL, adult meta tags, title, and body/snippet text."""
        url_check = self.check_url(url)
        if not url_check.allowed:
            return url_check

        rating_norm = normalize_text(meta_rating).strip()
        if rating_norm and (
            rating_norm in ADULT_META_RATINGS
            or "rta-5042-1996-1400-1577-rta" in rating_norm
        ):
            return SafeCheckResult(
                allowed=False,
                reason="Page declares an adult/restricted content rating meta tag.",
            )

        combined = f"{title} {text}"
        matched = self._find_blocked_term(combined)
        if matched:
            return SafeCheckResult(
                allowed=False,
                reason="Result content blocked by school SafeSearch policy.",
            )

        return SafeCheckResult(allowed=True)

    def filter_results(self, results: list[dict]) -> tuple[list[dict], int]:
        """Filter a list of normalized search results, returning (safe_list, blocked_count)."""
        safe: list[dict] = []
        filtered = 0
        for item in results:
            url = str(item.get("url", ""))
            title = str(item.get("title", ""))
            snippet = str(item.get("snippet", ""))
            check = self.check_content(url=url, title=title, text=snippet)
            if check.allowed:
                safe.append(item)
            else:
                filtered += 1
        return safe, filtered
