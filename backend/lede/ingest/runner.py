"""One ingestion cycle: fetch every RSS feed and this cycle's share of X
accounts concurrently, store new items, and record per-source health."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import httpx
from psycopg.types.json import Jsonb

from .. import db
from ..config import settings
from ..sources import RSS_SOURCES, X_SOURCES, Source
from ..textutil import canonical_url, title_hash
from .models import FetchResult, RawItem
from .rss import fetch_rss
from .xposts import fetch_x

log = logging.getLogger(__name__)
SHORTENER_HOSTS = ("bbc.in", "reut.rs", "nyti.ms", "on.wsj.com", "bit.ly", "trib.al", "ow.ly", "cnb.cx",
                   "aje.io", "wapo.st", "bloom.bg", "ift.tt", "buff.ly", "dlvr.it", "f24.my", "t.co",
                   "ndtv.com/s", "zpr.io", "lnkd.in", "go.nasa.gov", "on.ft.com", "tcrn.ch", "vrge.co",
                   "apne.ws", "hindu.com/s")


def _x_group(cycle_index: int) -> list[Source]:
    groups = max(settings.x_rotation_groups, 1)
    return [s for k, s in enumerate(X_SOURCES) if k % groups == cycle_index % groups]


async def _resolve_short_links(client: httpx.AsyncClient, items: list[RawItem]) -> None:
    """X posts link through shorteners (reut.rs, bbc.in...). Resolving them lets
    a post attach to the exact article it promotes."""
    sem = asyncio.Semaphore(8)

    async def one(it: RawItem):
        if not it.linked_url:
            return
        host = it.linked_url.split("/")[2] if "//" in it.linked_url else ""
        if any(host.endswith(h) or (h in it.linked_url) for h in SHORTENER_HOSTS):
            async with sem:
                try:
                    r = await client.head(it.linked_url, follow_redirects=True, timeout=8)
                    it.linked_url = canonical_url(str(r.url))
                    return
                except httpx.HTTPError:
                    pass
        it.linked_url = canonical_url(it.linked_url)

    await asyncio.gather(*(one(i) for i in items if i.kind == "x"))


def _store(run_id: int, source: Source, attempts: list[FetchResult]) -> int:
    final = attempts[-1]
    new = 0
    with db.conn() as c:
        with c.transaction():
            for it in final.items:
                row = c.execute(
                    """INSERT INTO items (source_id, kind, url, external_id, title, body, author, image_url,
                                          linked_url, published_at, title_hash, engagement)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (url) DO UPDATE SET engagement = EXCLUDED.engagement
                       RETURNING (xmax = 0) AS inserted""",
                    (it.source_id, it.kind, it.url, it.external_id, it.title, it.body, it.author,
                     it.image_url, it.linked_url, it.published_at, title_hash(it.title),
                     Jsonb(it.engagement))).fetchone()
                new += int(bool(row and row["inserted"]))
            for a in attempts:
                c.execute(
                    """INSERT INTO source_fetches (run_id, source_id, ok, http_status, items, new_items,
                                                   latency_ms, strategy, error)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (run_id, source.id, a.ok, a.http_status, len(a.items),
                     new if a is final else 0, a.latency_ms, a.strategy, a.error))
            c.execute(
                """UPDATE sources SET last_fetch_at=now(),
                       last_ok_at = CASE WHEN %(ok)s THEN now() ELSE last_ok_at END,
                       last_error = CASE WHEN %(ok)s THEN NULL ELSE %(err)s END,
                       consecutive_failures = CASE WHEN %(ok)s THEN 0 ELSE consecutive_failures + 1 END,
                       last_items=%(items)s, last_new=%(new)s, last_latency_ms=%(lat)s,
                       last_strategy = CASE WHEN %(ok)s THEN %(strategy)s ELSE last_strategy END,
                       etag = CASE WHEN %(ok)s THEN coalesce(%(etag)s, etag) ELSE etag END,
                       last_modified = CASE WHEN %(ok)s THEN coalesce(%(lm)s, last_modified) ELSE last_modified END
                   WHERE id=%(id)s""",
                {"ok": final.ok, "err": final.error, "items": len(final.items), "new": new,
                 "lat": final.latency_ms, "strategy": final.strategy, "etag": final.etag,
                 "lm": final.last_modified, "id": source.id})
    return new


async def ingest(run_id: int, cycle_index: int) -> dict:
    now = datetime.now(timezone.utc)
    state = {r["id"]: r for r in db.fetch_all("SELECT id, etag, last_modified, last_strategy FROM sources")}
    x_sources = _x_group(cycle_index)
    limits = httpx.Limits(max_connections=16, max_keepalive_connections=8)
    async with httpx.AsyncClient(headers={"User-Agent": settings.user_agent}, limits=limits) as client:
        rss_tasks = [fetch_rss(client, s, state.get(s.id, {}).get("etag"), state.get(s.id, {}).get("last_modified"),
                               now, settings.max_item_age_hours) for s in RSS_SOURCES]
        rss_results = await asyncio.gather(*rss_tasks)

        # X: one account at a time with a 2.5 s gap. Bursts are what trigger
        # HTTP 429 on the syndication route; paced, it answers reliably.
        x_results: list[list[FetchResult]] = []
        sem = asyncio.Semaphore(1)

        async def one_x(s: Source):
            async with sem:
                res = await fetch_x(client, s, state.get(s.id, {}).get("last_strategy"), now,
                                    settings.max_item_age_hours)
                await asyncio.sleep(2.5)
                return res
        x_results = await asyncio.gather(*(one_x(s) for s in x_sources))
        await _resolve_short_links(client, [it for att in x_results for it in att[-1].items])

    stats = {"rss_ok": 0, "rss_failed": 0, "rss_not_modified": 0, "x_ok": 0, "x_failed": 0,
             "x_fallbacks": 0, "fetched": 0, "new_items": 0, "new_articles": 0, "new_x": 0,
             "x_accounts": len(x_sources), "x_strategy": {}}
    for s, res in zip(RSS_SOURCES, rss_results):
        new = _store(run_id, s, [res])
        stats["rss_ok" if res.ok else "rss_failed"] += 1
        stats["rss_not_modified"] += int(res.not_modified)
        stats["fetched"] += len(res.items)
        stats["new_items"] += new
        stats["new_articles"] += new
        if not res.ok:
            log.warning("rss %s failed: %s", s.id, res.error)
    for s, attempts in zip(x_sources, x_results):
        new = _store(run_id, s, attempts)
        final = attempts[-1]
        stats["x_ok" if final.ok else "x_failed"] += 1
        stats["x_fallbacks"] += int(len(attempts) > 1)
        if final.ok:
            stats["x_strategy"][final.strategy] = stats["x_strategy"].get(final.strategy, 0) + 1
        stats["fetched"] += len(final.items)
        stats["new_items"] += new
        stats["new_x"] += new
        if not final.ok:
            log.warning("x %s failed: %s", s.id, "; ".join(a.error or "" for a in attempts))
    return stats
