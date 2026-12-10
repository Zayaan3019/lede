"""Lede HTTP API (FastAPI).

Public, read-only endpoints feed the Next.js site; /api/events accepts
analytics beacons forwarded by the site's edge proxy; /api/admin/* is
protected by a bearer token held only by the admin dashboard's server side.
"""
from __future__ import annotations

import hmac
import logging
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import ORJSONResponse

from . import analytics, db
from .config import settings
from .sources import SECTIONS

log = logging.getLogger("lede.api")
app = FastAPI(title="Lede API", version="1.0", default_response_class=ORJSONResponse,
              docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=800)


@app.on_event("startup")
def _startup() -> None:
    db.init_pool(max_size=10)


def _check(secret: str, supplied: str | None) -> bool:
    return bool(secret) and bool(supplied) and hmac.compare_digest(secret, supplied)


def require_admin(authorization: str | None = Header(default=None)) -> None:
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not _check(settings.admin_token, token):
        raise HTTPException(401, "admin token required")


CARD_COLS = """s.id, s.headline, s.summary, s.section, s.n_sources, s.n_articles, s.n_x, s.x_engagement,
    s.image_url, s.first_published_at, s.last_item_at, s.summary_status, s.tags, s.score,
    (s.first_seen_at > now() - interval '12 hours' AND EXISTS (
        SELECT 1 FROM story_events e WHERE e.story_id=s.id AND e.kind='source_added'
        AND e.ts > now() - interval '90 minutes')) AS developing,
    (SELECT coalesce(json_agg(o ORDER BY o.weight DESC), '[]') FROM (
        SELECT DISTINCT ON (src.name) src.name, src.domain, src.weight
        FROM items i JOIN sources src ON src.id=i.source_id
        WHERE i.story_id=s.id AND i.kind='article' ORDER BY src.name, src.weight DESC) o) AS outlets"""

LIVE = "s.status='active' AND s.seeded AND s.last_item_at > now() - interval '48 hours'"


@app.get("/api/health")
def health() -> dict:
    row = db.fetch_one("SELECT max(finished_at) AS last FROM ingest_runs WHERE status IN ('ok','partial')")
    last = row["last"] if row else None
    age = (datetime.now(timezone.utc) - last).total_seconds() if last else None
    return {"ok": True, "last_cycle_age_s": age, "stale": age is None or age > 20 * 60}


@app.get("/api/status")
def status() -> dict:
    run = db.fetch_one("""SELECT started_at, finished_at, status, stats FROM ingest_runs
                          WHERE finished_at IS NOT NULL ORDER BY started_at DESC LIMIT 1""")
    counts = db.fetch_one(f"""SELECT count(*) AS stories,
                                     coalesce(sum(n_items), 0) AS reports,
                                     count(*) FILTER (WHERE n_sources >= 2) AS multi
                              FROM stories s WHERE {LIVE}""")
    src = db.fetch_one("""SELECT count(*) FILTER (WHERE kind='rss') AS feeds,
                                 count(*) FILTER (WHERE kind='x') AS x_accounts,
                                 count(*) FILTER (WHERE last_ok_at > now() - interval '30 minutes') AS healthy
                          FROM sources""")
    return {"last_run": run, "cycle_seconds": settings.cycle_seconds, "counts": counts, "sources": src,
            "now": datetime.now(timezone.utc)}


@app.get("/api/feed")
def feed(section: str = "top", limit: int = Query(30, ge=1, le=60), offset: int = Query(0, ge=0, le=500)) -> dict:
    if section == "top":
        where, order = LIVE, "s.score DESC"
    elif section == "latest":
        where, order = LIVE, "s.last_item_at DESC"
    elif section in SECTIONS:
        where, order = LIVE + " AND s.section = %(section)s", "s.score DESC"
    else:
        raise HTTPException(404, "unknown section")
    rows = db.fetch_all(f"SELECT {CARD_COLS} FROM stories s WHERE {where} ORDER BY {order} "
                        f"LIMIT %(limit)s OFFSET %(offset)s",
                        {"section": section, "limit": limit, "offset": offset})
    return {"section": section, "stories": rows}


@app.get("/api/stories/{story_id}")
def story(story_id: int) -> dict:
    st = db.fetch_one(f"""SELECT {CARD_COLS}, s.key_points, s.why_it_matters, s.divergence, s.status,
                                 s.merged_into, s.summary_model, s.summarized_at, s.n_items, s.first_seen_at
                          FROM stories s WHERE s.id=%s""", (story_id,))
    if not st:
        raise HTTPException(404, "story not found")
    if st["status"] == "merged" and st["merged_into"]:
        return {"redirect": st["merged_into"]}
    items = db.fetch_all("""
        SELECT i.id, i.kind, i.url, i.title, i.body, i.image_url, i.published_at, i.engagement,
               i.cluster_method, i.cluster_sim, s.name AS source_name, s.domain, s.weight
        FROM items i JOIN sources s ON s.id=i.source_id WHERE i.story_id=%s
        ORDER BY i.published_at ASC""", (story_id,))
    articles = [{k: it[k] for k in ("id", "url", "title", "published_at", "source_name", "domain",
                                    "cluster_method")} | {"excerpt": (it["body"] or "")[:280]}
                for it in items if it["kind"] == "article"]
    posts = [{"id": it["id"], "url": it["url"], "text": it["body"], "published_at": it["published_at"],
              "source_name": it["source_name"], "image_url": it["image_url"], **(it["engagement"] or {})}
             for it in items if it["kind"] == "x"]
    timeline = db.fetch_all("SELECT ts, kind, detail FROM story_events WHERE story_id=%s ORDER BY ts LIMIT 60",
                            (story_id,))
    related = db.fetch_all(f"""
        SELECT s.id, s.headline, s.section, s.n_sources, s.last_item_at,
               1 - (s.centroid <=> (SELECT centroid FROM stories WHERE id=%(id)s)) AS sim
        FROM stories s WHERE {LIVE} AND s.id <> %(id)s
        ORDER BY s.centroid <=> (SELECT centroid FROM stories WHERE id=%(id)s) LIMIT 4""", {"id": story_id})
    methods: dict[str, int] = {}
    for it in items:
        methods[it["cluster_method"] or "seed"] = methods.get(it["cluster_method"] or "seed", 0) + 1
    return {"story": st, "articles": articles, "posts": posts, "timeline": timeline,
            "related": [r for r in related if r["sim"] and r["sim"] > 0.55], "dedup": methods}


@app.get("/api/search")
def search(q: str = Query(..., min_length=2, max_length=120), limit: int = Query(25, le=50)) -> dict:
    rows = db.fetch_all(f"""
        WITH hits AS (
          SELECT s.id, (ts_rank(s.tsv, websearch_to_tsquery('english', %(q)s)) + similarity(s.headline, %(q)s))
                       * (1 + 0.15 * least(s.n_sources, 6)) AS rel
          FROM stories s
          WHERE s.status='active' AND s.seeded AND s.last_item_at > now() - interval '14 days'
            AND (s.tsv @@ websearch_to_tsquery('english', %(q)s) OR s.headline %% %(q)s)
          ORDER BY rel DESC, s.last_item_at DESC LIMIT %(limit)s)
        SELECT {CARD_COLS}, hits.rel FROM hits JOIN stories s ON s.id = hits.id
        ORDER BY hits.rel DESC, s.last_item_at DESC""", {"q": q, "limit": limit})
    return {"q": q, "stories": rows}


@app.get("/api/x/live")
def x_live(limit: int = Query(10, le=30)) -> dict:
    rows = db.fetch_all("""
        SELECT i.id, i.url, i.body AS text, i.published_at, i.image_url, i.engagement, s.name AS source_name,
               st.id AS story_id, st.headline AS story_headline
        FROM items i JOIN sources s ON s.id=i.source_id JOIN stories st ON st.id=i.story_id
        WHERE i.kind='x' AND i.published_at > now() - interval '8 hours' AND st.seeded AND st.status='active'
        ORDER BY ((i.engagement->>'likes')::bigint + 3 * (i.engagement->>'reposts')::bigint)
                 * exp(-extract(epoch FROM now() - i.published_at) / 3600.0 / 4) DESC
        LIMIT %s""", (limit,))
    return {"posts": [{**{k: r[k] for k in r if k != "engagement"}, **(r["engagement"] or {})} for r in rows]}


@app.get("/api/sources")
def sources() -> dict:
    return {"sources": db.fetch_all("""SELECT id, kind, name, handle, url, domain, section, weight, last_ok_at,
                                              last_strategy FROM sources ORDER BY kind, name""")}


@app.post("/api/events")
async def events(request: Request, x_events_key: str | None = Header(default=None),
                 x_client_ua: str | None = Header(default=None), x_client_country: str | None = Header(default=None),
                 x_site_host: str | None = Header(default=None)) -> dict:
    if not _check(settings.events_key, x_events_key):
        raise HTTPException(401, "bad events key")
    body = await request.body()
    if len(body) > 64_000:
        raise HTTPException(413, "too large")
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "bad json")
    n = analytics.ingest_batch(payload, x_client_ua or "", x_client_country, x_site_host)
    return {"accepted": n}


# ------------------------------------------------------------------- admin

@app.get("/api/admin/overview", dependencies=[Depends(require_admin)])
def admin_overview(hours: int = Query(24, ge=1, le=24 * 90)) -> dict:
    return analytics.overview(hours)


@app.get("/api/admin/content", dependencies=[Depends(require_admin)])
def admin_content(hours: int = Query(24, ge=1, le=24 * 90)) -> dict:
    return analytics.content(hours)


@app.get("/api/admin/audience", dependencies=[Depends(require_admin)])
def admin_audience(hours: int = Query(24, ge=1, le=24 * 90)) -> dict:
    return analytics.audience(hours)


@app.get("/api/admin/realtime", dependencies=[Depends(require_admin)])
def admin_realtime() -> dict:
    return analytics.realtime()


@app.get("/api/admin/sessions", dependencies=[Depends(require_admin)])
def admin_sessions(limit: int = Query(30, ge=1, le=100)) -> dict:
    return {"sessions": analytics.sessions(limit)}


@app.get("/api/admin/pipeline", dependencies=[Depends(require_admin)])
def admin_pipeline() -> dict:
    return analytics.pipeline() | {"config": {
        "cycle_seconds": settings.cycle_seconds, "x_rotation_groups": settings.x_rotation_groups,
        "join_threshold": settings.join_threshold, "gray_threshold": settings.gray_threshold,
        "merge_threshold": settings.merge_threshold, "summaries_per_cycle": settings.summaries_per_cycle,
        "llm_models": list(settings.gemini_models) + ([settings.groq_model] if settings.groq_api_key else []),
        "llm_rpm": settings.llm_rpm}}


@app.post("/api/admin/refresh", dependencies=[Depends(require_admin)])
def admin_refresh() -> dict:
    db.execute("UPDATE control SET requested_at=now() WHERE id=1")
    return {"requested": True}
