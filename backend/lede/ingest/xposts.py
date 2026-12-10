"""X (Twitter) ingestion without the paid API.

Two independent public routes, tried in an adaptive order per account
(the route that last worked for the account goes first):

* ``syndication``: the JSON that X itself embeds in its timeline widget
  (``syndication.twitter.com/srv/timeline-profile/screen-name/<handle>``),
  parsed out of the page's ``__NEXT_DATA__`` block. Reliable when requests are
  paced (measured from the production host: 8/8 at 3 s spacing; bursts get
  HTTP 429). For some accounts it serves "top" posts rather than the latest,
  so results are age-filtered and an empty fresh set triggers the fallback.
* ``fxtwitter``: the open FxTwitter API's profile timeline
  (``api.fxtwitter.com/2/profile/<handle>/statuses``): latest posts in order
  with engagement counts and expanded links, but it intermittently 404s valid
  accounts, so it is retried with short back-off.

If the preferred route fails, or succeeds but yields nothing fresh, the other
is tried. Every attempt is written to ``source_fetches`` so the admin
dashboard shows which route is carrying each account.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx

from ..sources import Source
from ..textutil import canonical_url, strip_urls
from .models import FetchResult, RawItem

STRATEGIES = ("syndication", "fxtwitter")
_NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)
_BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/131.0 Safari/537.36")


def _twitter_time(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _title_from_text(text: str) -> str:
    t = strip_urls(text).replace("\n", " ").strip()
    t = re.sub(r"\s+", " ", t)
    if len(t) <= 160:
        return t
    cut = t[:160].rsplit(" ", 1)[0]
    return cut + "…"


def _first_external(urls: list[str]) -> str | None:
    for u in urls:
        if u and "x.com/" not in u and "twitter.com/" not in u:
            return u
    return None


def parse_fxtwitter(source: Source, payload: dict, now: datetime, max_age_hours: int) -> list[RawItem]:
    cutoff = now - timedelta(hours=max_age_hours)
    out: list[RawItem] = []
    for t in payload.get("results") or []:
        if t.get("type") != "status" or t.get("replying_to") or t.get("reposted_by"):
            continue
        author = t.get("author") or {}
        if (author.get("screen_name") or "").lower() != (source.handle or "").lower():
            continue  # reposts of other accounts
        created = _twitter_time(t.get("created_at"))
        if not created and t.get("created_timestamp"):
            created = datetime.fromtimestamp(int(t["created_timestamp"]), tz=timezone.utc)
        if not created or created < cutoff:
            continue
        text = (t.get("text") or "").strip()
        if not text or text.startswith("RT @"):
            continue
        facets = ((t.get("raw_text") or {}).get("facets")) or []
        links = [f.get("replacement") for f in facets if f.get("type") == "url"]
        media = t.get("media") or {}
        photo = None
        for key in ("photos", "all"):
            for m in media.get(key) or []:
                if m.get("type", "photo") == "photo" and m.get("url"):
                    photo = m["url"]
                    break
            if photo:
                break
        if not photo and (media.get("videos") or []):
            photo = media["videos"][0].get("thumbnail_url")
        out.append(RawItem(
            source_id=source.id, kind="x",
            url=canonical_url(t.get("url") or f"https://x.com/{source.handle}/status/{t['id']}"),
            external_id=str(t.get("id")), title=_title_from_text(text), body=text,
            published_at=created, author=author.get("name"), image_url=photo,
            linked_url=_first_external(links),
            engagement={"likes": t.get("likes") or 0, "reposts": t.get("reposts") or 0,
                        "replies": t.get("replies") or 0, "quotes": t.get("quotes") or 0,
                        "views": t.get("views") or 0, "handle": author.get("screen_name"),
                        "name": author.get("name"), "avatar": author.get("avatar_url"),
                        "via": "fxtwitter"}))
    return out


def parse_syndication(source: Source, html: str, now: datetime, max_age_hours: int) -> list[RawItem]:
    m = _NEXT_DATA.search(html)
    if not m:
        raise ValueError("no __NEXT_DATA__ block (layout changed or rate-limited)")
    data = json.loads(m.group(1))
    entries = (((data.get("props") or {}).get("pageProps") or {}).get("timeline") or {}).get("entries") or []
    cutoff = now - timedelta(hours=max_age_hours)
    out: list[RawItem] = []
    for e in entries:
        t = (e.get("content") or {}).get("tweet") or {}
        if not t or t.get("retweeted_status") or t.get("in_reply_to_status_id_str"):
            continue
        user = t.get("user") or {}
        if (user.get("screen_name") or "").lower() != (source.handle or "").lower():
            continue
        created = _twitter_time(t.get("created_at"))
        if not created or created < cutoff:
            continue
        text = (t.get("full_text") or t.get("text") or "").strip()
        if not text or text.startswith("RT @") or text.startswith("@"):
            continue
        urls = [u.get("expanded_url") for u in (t.get("entities") or {}).get("urls") or []]
        for u in (t.get("entities") or {}).get("urls") or []:
            if u.get("url") and u.get("expanded_url"):
                text = text.replace(u["url"], u["expanded_url"])
        media = ((t.get("extended_entities") or t.get("entities") or {}).get("media")) or []
        photo = media[0].get("media_url_https") if media else None
        for mu in media:  # t.co link to the media itself is noise in the text
            if mu.get("url"):
                text = text.replace(mu["url"], "").strip()
        tid = t.get("id_str") or str(t.get("id"))
        out.append(RawItem(
            source_id=source.id, kind="x",
            url=canonical_url(f"https://x.com/{user.get('screen_name')}/status/{tid}"),
            external_id=tid, title=_title_from_text(text), body=text, published_at=created,
            author=user.get("name"), image_url=photo, linked_url=_first_external(urls),
            engagement={"likes": t.get("favorite_count") or 0, "reposts": t.get("retweet_count") or 0,
                        "replies": t.get("reply_count") or 0, "quotes": t.get("quote_count") or 0,
                        "views": 0, "handle": user.get("screen_name"), "name": user.get("name"),
                        "avatar": user.get("profile_image_url_https"), "via": "syndication"}))
    return out


# Route-level circuit breaker: after a 429 a route rests for a few minutes
# instead of being hammered by the rest of the cycle's accounts.
_route_rest_until: dict[str, float] = {}
ROUTE_REST_SECONDS = 90


def route_resting(strategy: str) -> bool:
    return _route_rest_until.get(strategy, 0) > time.monotonic()


async def _try(client: httpx.AsyncClient, strategy: str, source: Source, now: datetime,
               max_age_hours: int) -> FetchResult:
    t0 = time.perf_counter()
    if route_resting(strategy):
        return FetchResult(source.id, ok=False, latency_ms=0, strategy=strategy,
                           error="route resting after HTTP 429")
    try:
        if strategy == "fxtwitter":
            url = f"https://api.fxtwitter.com/2/profile/{source.handle}/statuses"
            r = await client.get(url, timeout=20, headers={"User-Agent": _BROWSER_UA})
            for delay in (1.5, 4.0):
                if r.status_code != 404 and r.status_code < 500:
                    break
                # FxTwitter intermittently 404s a valid profile when its upstream
                # call fails; short retries recover most of those.
                await asyncio.sleep(delay)
                r = await client.get(url, timeout=20, headers={"User-Agent": _BROWSER_UA})
            if r.status_code == 429:
                _route_rest_until[strategy] = time.monotonic() + ROUTE_REST_SECONDS
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            items = parse_fxtwitter(source, r.json(), now, max_age_hours)
        else:
            r = await client.get(
                f"https://syndication.twitter.com/srv/timeline-profile/screen-name/{source.handle}",
                timeout=20, headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en"})
            if r.status_code == 429:
                _route_rest_until[strategy] = time.monotonic() + ROUTE_REST_SECONDS
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            items = parse_syndication(source, r.text, now, max_age_hours)
        return FetchResult(source.id, ok=True, items=items, http_status=r.status_code,
                           latency_ms=int((time.perf_counter() - t0) * 1000), strategy=strategy)
    except Exception as exc:
        return FetchResult(source.id, ok=False, latency_ms=int((time.perf_counter() - t0) * 1000),
                           strategy=strategy, error=f"{type(exc).__name__}: {exc}"[:300])


async def fetch_x(client: httpx.AsyncClient, source: Source, preferred: str | None, now: datetime,
                  max_age_hours: int) -> list[FetchResult]:
    """Returns every attempt made (one or two), the last one being the result used."""
    order = list(STRATEGIES)
    if preferred in order:
        order.remove(preferred)
        order.insert(0, preferred)
    attempts: list[FetchResult] = []
    for strategy in order:
        res = await _try(client, strategy, source, now, max_age_hours)
        attempts.append(res)
        if res.ok and res.items:
            break
    # Prefer a successful-but-empty attempt over a failure as the reported result.
    best = next((a for a in reversed(attempts) if a.ok and a.items), None) \
        or next((a for a in attempts if a.ok), None) or attempts[-1]
    attempts.remove(best)
    attempts.append(best)
    return attempts
