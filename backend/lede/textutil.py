"""Small, pure text helpers used by ingestion and clustering (unit-tested)."""
from __future__ import annotations

import hashlib
import html
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

_TRACKING_PARAMS = re.compile(
    r"^(utm_.*|fbclid|gclid|dclid|mc_cid|mc_eid|ocid|cmpid|smid|smtyp|ref|ref_src|ref_url|"
    r"src|s|t|taid|at_medium|at_campaign|at_link|at_link_id|at_ptr_name|at_bbc_team|"
    r"guccounter|guce_referrer|guce_referrer_sig|ito|rss|feed|partner|xtor|__twitter_impression)$",
    re.I)


def canonical_url(url: str) -> str:
    """Normalise a URL so the same article reached through different links
    (tracking params, AMP, http/https, trailing slash, mobile host) dedups to one key."""
    url = (url or "").strip()
    if not url:
        return url
    parts = urlsplit(url)
    scheme = "https"
    host = (parts.hostname or "").lower()
    for prefix in ("www.", "m.", "amp.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    if host == "twitter.com":
        host = "x.com"
    path = re.sub(r"/amp/?$", "", parts.path or "/")
    path = re.sub(r"\.amp$", "", path)
    if len(path) > 1:
        path = path.rstrip("/")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
                             if not _TRACKING_PARAMS.match(k)))
    if host == "x.com":  # x.com/user/status/123?s=20 -> x.com/i/status/123 is not public; keep user path
        query = ""
    return urlunsplit((scheme, host, path, query, ""))


_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def clean_html(text: str | None, limit: int = 1200) -> str:
    text = html.unescape(_TAG.sub(" ", text or ""))
    text = _WS.sub(" ", text).strip()
    # Drop boilerplate tails feeds append ("The post X appeared first on Y.", "Continue reading...")
    text = re.sub(r"(The post .{0,200} appeared first on .{0,80}\.?$)", "", text, flags=re.I)
    text = re.sub(r"(Continue reading\.*|Read more\.*|\[…\]|\[\.\.\.\])\s*$", "", text, flags=re.I).strip()
    return text[:limit]


_URL = re.compile(r"https?://\S+")


def strip_urls(text: str) -> str:
    return _WS.sub(" ", _URL.sub("", text or "")).strip()


def title_hash(title: str) -> str:
    """Hash of a title with case, punctuation and outlet suffixes removed, so
    syndicated copies of one wire story ("... | Reuters", "... - The Hindu")
    collapse onto the same key."""
    t = (title or "").lower()
    t = re.sub(r"\s[-|–—]\s[^-|–—]{2,40}$", "", t)  # trailing " - Outlet"
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = _WS.sub(" ", t).strip()
    return hashlib.sha1(t.encode()).hexdigest()[:16]


_STOP_CAPS = {
    "The", "A", "An", "In", "On", "At", "For", "And", "But", "Or", "Of", "To", "As", "By", "With",
    "From", "After", "Before", "Over", "Under", "Why", "How", "What", "When", "Who", "Where", "Is",
    "Are", "Was", "Were", "Will", "Would", "Can", "Could", "Should", "It", "Its", "This", "That",
    "These", "Those", "Here", "There", "Watch", "Live", "Breaking", "Opinion", "Analysis", "Video",
    "Photos", "Update", "Updates", "New", "Says", "Said", "Report", "Reports", "Exclusive", "More",
    "First", "Just", "Now", "Today", "Latest", "News", "We", "I", "You", "He", "She", "They", "Our",
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
}


def key_terms(text: str) -> set[str]:
    """Cheap named-entity proxy: capitalised words (not sentence-initial
    stopwords) and numbers with units. Used as a guard against embedding
    false-positives such as two different earthquakes or two different
    rate decisions, which embed close together but share no names or figures."""
    text = strip_urls(text or "")
    terms: set[str] = set()
    for m in re.finditer(r"\b([A-Z][a-zA-Z\-']{1,}|[A-Z]{2,}[0-9]*)\b", text):
        w = m.group(1).strip("'")
        if w in _STOP_CAPS or len(w) < 2:
            continue
        terms.add(w.lower().removesuffix("'s"))
    for m in re.finditer(r"\b\d+(?:[.,]\d+)?\s?(?:%|bn|billion|million|crore|lakh|bps|points?)?", text):
        val = m.group(0).strip().lower()
        if len(val) >= 2:
            terms.add(val)
    return terms


def term_overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))
