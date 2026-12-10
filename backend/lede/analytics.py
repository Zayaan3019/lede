"""First-party analytics: event intake and the queries behind the admin dashboard.

Privacy stance: no cookies, no IP storage, no fingerprinting. The browser
keeps a random visitor id in localStorage and a session id that rolls over
after 30 idle minutes; country comes from the CDN edge's geo header and is the
only location data kept.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb

from . import db

EVENT_TYPES = {
    "pageview", "impression", "click_story", "click_source", "click_x", "heartbeat", "page_leave",
    "scroll", "search", "section", "share", "theme", "refresh_click", "copy_link",
}
BOT_UA = re.compile(r"bot|crawl|spider|slurp|headless|lighthouse|preview|facebookexternalhit|"
                    r"embedly|quora link|whatsapp|telegram|discord|curl|wget|python-requests|httpx", re.I)
_ID = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")


def parse_ua(ua: str) -> tuple[str, str, str]:
    ua = ua or ""
    if re.search(r"iPad|Tablet|PlayBook|Silk|(Android(?!.*Mobile))", ua):
        device = "tablet"
    elif re.search(r"Mobi|iPhone|iPod|Android.*Mobile|Windows Phone", ua):
        device = "mobile"
    else:
        device = "desktop"
    if "Edg/" in ua:
        browser = "Edge"
    elif "OPR/" in ua or "Opera" in ua:
        browser = "Opera"
    elif "SamsungBrowser" in ua:
        browser = "Samsung Internet"
    elif "Firefox/" in ua or "FxiOS" in ua:
        browser = "Firefox"
    elif "Chrome/" in ua or "CriOS" in ua:
        browser = "Chrome"
    elif "Safari/" in ua:
        browser = "Safari"
    else:
        browser = "Other"
    if "Windows" in ua:
        os_ = "Windows"
    elif re.search(r"iPhone|iPad|iPod", ua):
        os_ = "iOS"
    elif "Mac OS X" in ua:
        os_ = "macOS"
    elif "Android" in ua:
        os_ = "Android"
    elif "CrOS" in ua:
        os_ = "ChromeOS"
    elif "Linux" in ua:
        os_ = "Linux"
    else:
        os_ = "Other"
    return device, browser, os_


def _domain(url: str | None) -> str | None:
    if not url:
        return None
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return None
    return host.removeprefix("www.") or None


def ingest_batch(payload: dict, ua: str, country: str | None, site_host: str | None) -> int:
    if BOT_UA.search(ua or ""):
        return 0
    visitor, session = str(payload.get("visitor_id", "")), str(payload.get("session_id", ""))
    if not (_ID.match(visitor) and _ID.match(session)):
        return 0
    ctx = payload.get("context") or {}
    ref = _domain(ctx.get("referrer"))
    if ref and site_host and ref == site_host:
        ref = None  # internal navigation is not a referrer
    device, browser, os_ = parse_ua(ua)
    is_new = bool(payload.get("is_new"))
    rows = []
    for e in (payload.get("events") or [])[:60]:
        etype = str(e.get("type", ""))
        if etype not in EVENT_TYPES:
            continue
        story_id = e.get("story_id")
        try:
            story_id = int(story_id) if story_id is not None else None
        except (TypeError, ValueError):
            story_id = None
        value = e.get("value")
        try:
            value = float(value) if value is not None else None
        except (TypeError, ValueError):
            value = None
        if etype == "heartbeat" and value is not None:
            value = max(0.0, min(value, 60.0))  # seconds of engaged time since last beat
        target = str(e.get("target"))[:500] if e.get("target") else None
        props = e.get("props") if isinstance(e.get("props"), dict) else {}
        ts = datetime.now(timezone.utc)
        rows.append((ts, visitor, session, etype, str(e.get("path") or "")[:300] or None, story_id, target,
                     _domain(target), value, Jsonb(props), ref, (ctx.get("utm_source") or None),
                     (ctx.get("utm_medium") or None), (ctx.get("utm_campaign") or None), device, browser, os_,
                     (country or None), is_new))
    if not rows:
        return 0
    with db.conn() as c:
        with c.cursor() as cur:
            cur.executemany(
                """INSERT INTO events (ts, visitor_id, session_id, type, path, story_id, target, target_domain,
                                      value, props, referrer_domain, utm_source, utm_medium, utm_campaign,
                                      device, browser, os, country, is_new_visitor)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", rows)
    return len(rows)


# ---------------------------------------------------------------- dashboard

def _bucket(hours: int) -> str:
    return "hour" if hours <= 72 else "day"


def overview(hours: int) -> dict:
    p = {"h": hours}
    win = "ts > now() - make_interval(hours => %(h)s)"
    kpi = db.fetch_one(f"""
        WITH s AS (
          SELECT session_id, min(visitor_id) AS visitor_id, min(ts) AS start, max(ts) AS finish,
                 count(*) FILTER (WHERE type='pageview') AS pvs,
                 count(*) FILTER (WHERE type IN ('click_story','click_source','click_x','search','section','share')) AS actions,
                 coalesce(sum(value) FILTER (WHERE type='heartbeat'), 0) AS engaged,
                 bool_or(type='pageview' AND story_id IS NOT NULL) AS read_story,
                 bool_or(type='click_source') AS clicked_source
          FROM events WHERE {win} GROUP BY session_id)
        SELECT count(*) AS sessions, count(DISTINCT visitor_id) AS visitors,
               coalesce(sum(pvs), 0) AS pageviews,
               coalesce(avg(engaged), 0) AS avg_engaged_s,
               coalesce(percentile_cont(0.5) WITHIN GROUP (ORDER BY engaged), 0) AS median_engaged_s,
               coalesce(avg(extract(epoch FROM finish - start)), 0) AS avg_session_s,
               coalesce(percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM finish - start)), 0) AS median_session_s,
               coalesce(avg((pvs <= 1 AND actions = 0)::int), 0) AS bounce_rate,
               coalesce(avg(pvs), 0) AS pages_per_session,
               count(*) FILTER (WHERE read_story) AS sessions_reading,
               count(*) FILTER (WHERE clicked_source) AS sessions_clicking_out
        FROM s""", p)
    visitors = db.fetch_one(f"""
        WITH v AS (SELECT visitor_id, bool_or(is_new_visitor) AS is_new, count(DISTINCT session_id) AS sessions
                   FROM events WHERE {win} GROUP BY visitor_id)
        SELECT count(*) FILTER (WHERE is_new) AS new, count(*) FILTER (WHERE NOT is_new) AS returning,
               coalesce(avg(sessions), 0) AS sessions_per_visitor,
               count(*) FILTER (WHERE sessions > 1) AS multi_session FROM v""", p)
    clicks = db.fetch_one(f"""
        SELECT count(*) FILTER (WHERE type='click_story') AS story_clicks,
               count(*) FILTER (WHERE type='click_source') AS source_clicks,
               count(*) FILTER (WHERE type='click_x') AS x_clicks,
               count(*) FILTER (WHERE type='search') AS searches,
               coalesce(sum(jsonb_array_length(props->'ids')) FILTER (WHERE type='impression'), 0) AS impressions
        FROM events WHERE {win}""", p)
    b = _bucket(hours)
    series = db.fetch_all(f"""
        SELECT date_trunc('{b}', ts) AS t, count(DISTINCT visitor_id) AS visitors,
               count(DISTINCT session_id) AS sessions, count(*) FILTER (WHERE type='pageview') AS pageviews,
               count(*) FILTER (WHERE type IN ('click_source','click_x')) AS outbound
        FROM events WHERE {win} GROUP BY 1 ORDER BY 1""", p)
    imp = clicks["impressions"] or 0
    return {"hours": hours, "kpi": kpi, "visitors": visitors, "clicks": clicks,
            "ctr": (clicks["story_clicks"] / imp) if imp else None, "bucket": b, "series": series}


def content(hours: int) -> dict:
    p = {"h": hours}
    win = "e.ts > now() - make_interval(hours => %(h)s)"
    top_stories = db.fetch_all(f"""
        WITH imp AS (
          SELECT (jsonb_array_elements_text(props->'ids'))::bigint AS story_id, count(*) AS n
          FROM events e WHERE {win} AND type='impression' GROUP BY 1),
        ev AS (
          SELECT story_id,
                 count(*) FILTER (WHERE type='pageview') AS views,
                 count(DISTINCT visitor_id) FILTER (WHERE type='pageview') AS readers,
                 count(*) FILTER (WHERE type='click_story') AS card_clicks,
                 count(*) FILTER (WHERE type='click_source') AS source_clicks,
                 count(*) FILTER (WHERE type='click_x') AS x_clicks,
                 coalesce(sum(value) FILTER (WHERE type='heartbeat'), 0) AS engaged_s,
                 max(value) FILTER (WHERE type='scroll') AS max_scroll
          FROM events e WHERE {win} AND story_id IS NOT NULL GROUP BY story_id),
        sc AS (
          SELECT story_id, avg((props->>'scroll')::float) AS avg_scroll
          FROM events e WHERE {win} AND type='page_leave' AND story_id IS NOT NULL AND props ? 'scroll'
          GROUP BY story_id)
        SELECT st.id, st.headline, st.section, st.n_sources, ev.views, ev.readers, ev.card_clicks,
               ev.source_clicks, ev.x_clicks, coalesce(imp.n, 0) AS impressions,
               CASE WHEN coalesce(imp.n, 0) > 0 THEN ev.card_clicks::float / imp.n END AS ctr,
               CASE WHEN ev.readers > 0 THEN ev.engaged_s / ev.readers END AS engaged_per_reader_s,
               sc.avg_scroll
        FROM ev JOIN stories st ON st.id = ev.story_id
        LEFT JOIN imp ON imp.story_id = ev.story_id LEFT JOIN sc ON sc.story_id = ev.story_id
        ORDER BY ev.views + ev.card_clicks DESC, ev.source_clicks DESC LIMIT 25""", p)
    outbound = db.fetch_all(f"""
        SELECT coalesce(target_domain, '?') AS domain, count(*) AS clicks,
               count(*) FILTER (WHERE type='click_x') AS x_clicks, count(DISTINCT visitor_id) AS visitors
        FROM events e WHERE {win} AND type IN ('click_source','click_x')
        GROUP BY 1 ORDER BY clicks DESC LIMIT 20""", p)
    recent_clicks = db.fetch_all(f"""
        SELECT e.ts, e.type, e.target, e.target_domain, e.story_id, st.headline, e.country, e.device
        FROM events e LEFT JOIN stories st ON st.id = e.story_id
        WHERE {win} AND e.type IN ('click_source','click_x','click_story')
        ORDER BY e.ts DESC LIMIT 40""", p)
    sections = db.fetch_all(f"""
        SELECT coalesce(props->>'section', 'top') AS section, count(*) AS views,
               count(DISTINCT visitor_id) AS visitors
        FROM events e WHERE {win} AND type IN ('section')
        GROUP BY 1 ORDER BY views DESC""", p)
    positions = db.fetch_all(f"""
        SELECT least((props->>'position')::int, 20) AS position, count(*) AS clicks
        FROM events e WHERE {win} AND type='click_story' AND props ? 'position'
        GROUP BY 1 ORDER BY 1""", p)
    searches = db.fetch_all(f"""
        SELECT lower(props->>'q') AS q, count(*) AS n, min((props->>'results')::int) AS min_results
        FROM events e WHERE {win} AND type='search' AND props ? 'q'
        GROUP BY 1 ORDER BY n DESC LIMIT 20""", p)
    scroll = db.fetch_all(f"""
        SELECT width_bucket(least((props->>'scroll')::float, 100), 0, 100.0001, 4) AS bucket, count(*) AS n
        FROM events e WHERE {win} AND type='page_leave' AND story_id IS NOT NULL AND props ? 'scroll'
        GROUP BY 1 ORDER BY 1""", p)
    return {"top_stories": top_stories, "outbound": outbound, "recent_clicks": recent_clicks,
            "sections": sections, "positions": positions, "searches": searches, "scroll": scroll}


def audience(hours: int) -> dict:
    p = {"h": hours}
    win = "ts > now() - make_interval(hours => %(h)s)"

    def dim(col: str, limit: int = 10) -> list[dict]:
        return db.fetch_all(f"""
            SELECT coalesce({col}, '(none)') AS key, count(DISTINCT visitor_id) AS visitors,
                   count(DISTINCT session_id) AS sessions
            FROM events WHERE {win} GROUP BY 1 ORDER BY visitors DESC LIMIT {limit}""", p)
    hours_of_day = db.fetch_all(f"""
        SELECT extract(hour FROM ts AT TIME ZONE 'Asia/Kolkata')::int AS hour, count(DISTINCT session_id) AS sessions
        FROM events WHERE {win} GROUP BY 1 ORDER BY 1""", p)
    funnel = db.fetch_one(f"""
        WITH s AS (SELECT session_id,
                          bool_or(type='pageview') AS landed,
                          bool_or(type='click_story' OR (type='pageview' AND story_id IS NOT NULL)) AS opened,
                          bool_or(type='scroll' AND value >= 75) AS read_deep,
                          bool_or(type IN ('click_source','click_x')) AS clicked_out
                   FROM events WHERE {win} GROUP BY session_id)
        SELECT count(*) FILTER (WHERE landed) AS landed, count(*) FILTER (WHERE opened) AS opened_story,
               count(*) FILTER (WHERE read_deep) AS read_75, count(*) FILTER (WHERE clicked_out) AS clicked_source
        FROM s""", p)
    return {"referrers": dim("referrer_domain"), "utm": dim("utm_source"), "devices": dim("device"),
            "browsers": dim("browser"), "os": dim("os"), "countries": dim("country", 15),
            "hours_ist": hours_of_day, "funnel": funnel}


def realtime() -> dict:
    active = db.fetch_one("""
        SELECT count(DISTINCT visitor_id) AS visitors, count(DISTINCT session_id) AS sessions
        FROM events WHERE ts > now() - interval '5 minutes'""")
    pages = db.fetch_all("""
        SELECT DISTINCT ON (session_id) session_id, path, story_id, ts FROM events
        WHERE ts > now() - interval '5 minutes' AND type IN ('pageview','heartbeat')
        ORDER BY session_id, ts DESC""")
    by_path: dict[str, int] = {}
    for r in pages:
        by_path[r["path"] or "/"] = by_path.get(r["path"] or "/", 0) + 1
    feed = db.fetch_all("""
        SELECT e.ts, e.type, e.path, e.target_domain, e.country, e.device, st.headline
        FROM events e LEFT JOIN stories st ON st.id = e.story_id
        WHERE e.type NOT IN ('heartbeat','impression')
        ORDER BY e.ts DESC LIMIT 30""")
    per_min = db.fetch_all("""
        SELECT date_trunc('minute', ts) AS t, count(DISTINCT visitor_id) AS visitors
        FROM events WHERE ts > now() - interval '30 minutes' GROUP BY 1 ORDER BY 1""")
    return {"active": active, "pages": sorted(by_path.items(), key=lambda kv: -kv[1])[:10],
            "feed": feed, "per_minute": per_min}


def sessions(limit: int = 30) -> list[dict]:
    rows = db.fetch_all("""
        WITH recent AS (
          SELECT session_id, min(ts) AS start, max(ts) AS finish FROM events
          WHERE ts > now() - interval '7 days' GROUP BY session_id ORDER BY max(ts) DESC LIMIT %s)
        SELECT r.session_id, r.start, r.finish,
               (SELECT row_to_json(x) FROM (SELECT visitor_id, country, device, browser, os, referrer_domain,
                       utm_source, is_new_visitor FROM events e2 WHERE e2.session_id=r.session_id
                       ORDER BY ts LIMIT 1) x) AS meta,
               (SELECT coalesce(sum(value), 0) FROM events e3 WHERE e3.session_id=r.session_id
                       AND e3.type='heartbeat') AS engaged_s,
               (SELECT json_agg(json_build_object('ts', e.ts, 'type', e.type, 'path', e.path,
                        'target', e.target_domain, 'headline', st.headline, 'value', e.value,
                        'q', e.props->>'q') ORDER BY e.ts)
                FROM events e LEFT JOIN stories st ON st.id=e.story_id
                WHERE e.session_id=r.session_id AND e.type NOT IN ('heartbeat','impression')) AS journey
        FROM recent r ORDER BY r.finish DESC""", (limit,))
    return rows


def pipeline() -> dict:
    runs = db.fetch_all("""
        SELECT id, started_at, finished_at, trigger, status, error,
               extract(epoch FROM finished_at - started_at) AS duration_s,
               stats->'ingest'->'new_items' AS new_items, stats->'ingest'->'new_x' AS new_x,
               stats->'cluster'->'new_stories' AS new_stories, stats->'cluster'->'by_method' AS by_method,
               stats->'summaries'->'llm' AS llm_summaries, stats->'ingest'->'x_fallbacks' AS x_fallbacks,
               stats->'ingest'->'rss_not_modified' AS not_modified, stats->'timings_ms' AS timings
        FROM ingest_runs ORDER BY started_at DESC LIMIT 40""")
    sources = db.fetch_all("""
        SELECT s.id, s.kind, s.name, s.handle, s.section, s.weight, s.last_fetch_at, s.last_ok_at,
               s.last_error, s.consecutive_failures, s.last_items, s.last_new, s.last_latency_ms, s.last_strategy,
               (SELECT count(*) FROM items i WHERE i.source_id=s.id AND i.fetched_at > now() - interval '24 hours') AS items_24h,
               (SELECT avg(ok::int) FROM source_fetches f WHERE f.source_id=s.id AND f.ts > now() - interval '24 hours') AS success_24h
        FROM sources s ORDER BY s.kind, s.name""")
    x_routes = db.fetch_all("""
        SELECT strategy, count(*) AS attempts, avg(ok::int) AS success_rate,
               sum(items) AS items, percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_ms
        FROM source_fetches WHERE source_id LIKE 'x:%%' AND ts > now() - interval '24 hours'
        GROUP BY strategy ORDER BY strategy""")
    llm = db.fetch_all("""
        SELECT model, purpose, count(*) AS calls, avg(ok::int) AS success_rate,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_ms,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms,
               sum(in_tokens) AS in_tokens, sum(out_tokens) AS out_tokens
        FROM llm_calls WHERE ts > now() - interval '24 hours' GROUP BY model, purpose ORDER BY calls DESC""")
    llm_errors = db.fetch_all("""
        SELECT ts, model, purpose, error FROM llm_calls WHERE NOT ok ORDER BY ts DESC LIMIT 8""")
    dedup = db.fetch_one("""
        SELECT count(*) AS items_24h,
               count(DISTINCT story_id) AS stories_24h,
               count(*) FILTER (WHERE cluster_method='embed') AS by_embed,
               count(*) FILTER (WHERE cluster_method='llm') AS by_llm,
               count(*) FILTER (WHERE cluster_method='title') AS by_title,
               count(*) FILTER (WHERE cluster_method='link') AS by_link,
               count(*) FILTER (WHERE cluster_method='seed') AS seeds,
               -- Freshness counts only items published after the first cycle: the
               -- initial backfill of up to 36 hours would otherwise dominate.
               percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM fetched_at - published_at))
                   FILTER (WHERE kind='article' AND fetched_at >= published_at AND published_at > f.first_run)
                   AS median_ingest_lag_s,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM fetched_at - published_at))
                   FILTER (WHERE kind='x' AND fetched_at >= published_at AND published_at > f.first_run)
                   AS median_x_lag_s
        FROM items, (SELECT coalesce(min(started_at), now()) AS first_run FROM ingest_runs) f
        WHERE fetched_at > now() - interval '24 hours' AND story_id IS NOT NULL""")
    stories = db.fetch_one("""
        SELECT count(*) FILTER (WHERE status='active' AND seeded AND last_item_at > now() - interval '24 hours') AS live,
               count(*) FILTER (WHERE status='active' AND seeded AND n_sources >= 2
                                AND last_item_at > now() - interval '24 hours') AS multi_source,
               count(*) FILTER (WHERE status='merged') AS merged_total,
               count(*) FILTER (WHERE summary_status='llm' AND last_item_at > now() - interval '24 hours') AS llm_summaries,
               count(*) FILTER (WHERE summary_status='extractive' AND last_item_at > now() - interval '24 hours') AS extractive,
               max(n_sources) AS max_sources
        FROM stories""")
    size_hist = db.fetch_all("""
        SELECT least(n_sources, 8) AS n, count(*) AS stories FROM stories
        WHERE status='active' AND seeded AND last_item_at > now() - interval '24 hours'
        GROUP BY 1 ORDER BY 1""")
    sections = db.fetch_all("""
        SELECT section, count(*) AS stories FROM stories
        WHERE status='active' AND seeded AND last_item_at > now() - interval '24 hours'
        GROUP BY 1 ORDER BY 2 DESC""")
    return {"runs": runs, "sources": sources, "x_routes": x_routes, "llm": llm, "llm_errors": llm_errors,
            "dedup": dedup, "stories": stories, "size_hist": size_hist, "sections": sections}
