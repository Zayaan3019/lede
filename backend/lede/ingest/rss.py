"""RSS/Atom ingestion with conditional GET.

Feeds are polled every cycle, but each request carries the ETag and
Last-Modified from the previous poll, so an unchanged feed costs a 304 and no
parsing. That is what makes a 5-minute cadence polite to publishers.
"""
from __future__ import annotations

import calendar
import time
from datetime import datetime, timedelta, timezone

import feedparser
import httpx

from ..sources import Source
from ..textutil import canonical_url, clean_html
from .models import FetchResult, RawItem


def _entry_time(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        t = entry.get(key)
        if t:
            return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc)
    return None


def _entry_image(entry) -> str | None:
    for key in ("media_content", "media_thumbnail"):
        for m in entry.get(key) or []:
            url = m.get("url")
            if url and not url.endswith(".mp4"):
                return url
    for enc in entry.get("enclosures") or []:
        if (enc.get("type") or "").startswith("image/") and enc.get("href"):
            return enc["href"]
    for link in entry.get("links") or []:
        if (link.get("type") or "").startswith("image/") and link.get("href"):
            return link["href"]
    return None


def parse_feed(source: Source, content: bytes, now: datetime, max_age_hours: int) -> list[RawItem]:
    parsed = feedparser.parse(content)
    cutoff = now - timedelta(hours=max_age_hours)
    items: list[RawItem] = []
    for e in parsed.entries:
        link = e.get("link") or ""
        title = clean_html(e.get("title"), 300)
        if not link or not title:
            continue
        published = _entry_time(e) or now
        if published > now + timedelta(minutes=5):
            published = now  # feeds with clocks in the future
        if published < cutoff:
            continue
        body = clean_html(e.get("summary") or e.get("description") or "", 1200)
        if body.lower() == title.lower():
            body = ""
        items.append(RawItem(
            source_id=source.id, kind="article", url=canonical_url(link), title=title, body=body,
            published_at=published, author=clean_html(e.get("author"), 120) or None,
            image_url=_entry_image(e)))
    return items


async def fetch_rss(client: httpx.AsyncClient, source: Source, etag: str | None,
                    last_modified: str | None, now: datetime, max_age_hours: int) -> FetchResult:
    headers = {"Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8"}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    t0 = time.perf_counter()
    try:
        r = await client.get(source.url, headers=headers, timeout=20, follow_redirects=True)
    except httpx.HTTPError as exc:
        return FetchResult(source.id, ok=False, latency_ms=int((time.perf_counter() - t0) * 1000),
                           strategy="rss", error=f"{type(exc).__name__}: {exc}"[:300])
    latency = int((time.perf_counter() - t0) * 1000)
    if r.status_code == 304:
        return FetchResult(source.id, ok=True, http_status=304, latency_ms=latency, strategy="rss",
                           etag=etag, last_modified=last_modified, not_modified=True)
    if r.status_code != 200:
        return FetchResult(source.id, ok=False, http_status=r.status_code, latency_ms=latency,
                           strategy="rss", error=f"HTTP {r.status_code}")
    try:
        items = parse_feed(source, r.content, now, max_age_hours)
    except Exception as exc:  # malformed feed: record, do not crash the cycle
        return FetchResult(source.id, ok=False, http_status=200, latency_ms=latency, strategy="rss",
                           error=f"parse: {exc}"[:300])
    return FetchResult(source.id, ok=True, items=items, http_status=200, latency_ms=latency,
                       strategy="rss", etag=r.headers.get("etag"),
                       last_modified=r.headers.get("last-modified"))
