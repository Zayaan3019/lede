"""Incremental story clustering: deduplicate overlapping coverage.

Each new item (article or X post) goes through a cascade, cheapest and most
certain signals first:

1. **Link match**: an X post that links to an article already in a story
   joins that story (``link``). This is exact.
2. **Wire-copy match**: same normalised headline as an item already in a live
   story (syndicated AP/PTI copy, "... - Outlet" suffixes) (``title``).
3. **Embedding match**: nearest live stories by centroid (pgvector), scored
   by max(centroid similarity, best single-member similarity) and guarded by
   key-term overlap (names, figures). High score + shared terms joins
   (``embed``); a score in the grey band is deferred.
4. **LLM adjudication** for the deferred grey-band items, batched: an LLM
   is shown the item and the candidate story's headlines and says whether they
   report the same specific event (``llm``). Without an LLM, or past the
   per-cycle budget, grey items start their own story: under-merging is
   recoverable (the merge pass below), while a wrong merge is the error
   readers notice.

Afterwards a **merge pass** folds together live stories that converged
(two clusters seeded in parallel by the first reports of one event).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

from .. import db
from ..config import settings
from ..textutil import key_terms, term_overlap
from . import embed, llm

log = logging.getLogger(__name__)
MAX_TERMS = 80


@dataclass
class ClusterStats:
    processed: int = 0
    new_stories: int = 0
    by_method: dict = field(default_factory=lambda: {"seed": 0, "link": 0, "title": 0, "embed": 0, "llm": 0})
    adjudicated: int = 0
    adjudicated_same: int = 0
    merges: int = 0
    waiting: int = 0
    touched: set = field(default_factory=set)


def _vec_literal(v: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v.tolist()) + "]"


def _new_story(c, item: dict, vec: np.ndarray, terms: set[str], seeded: bool) -> int:
    row = c.execute(
        """INSERT INTO stories (headline, summary, section, entities, centroid, image_url, n_items,
                                first_seen_at, first_published_at, last_item_at, seeded)
           VALUES (%s, %s, %s, %s, %s::vector, %s, 1, now(), %s, %s, %s) RETURNING id""",
        (item["title"], item["body"][:400] or None, item["section"], sorted(terms)[:MAX_TERMS],
         _vec_literal(vec), item["image_url"], item["published_at"], item["published_at"], seeded)).fetchone()
    sid = row["id"]
    # Timeline entries carry the outlet's publish time, not the moment we processed it.
    c.execute("INSERT INTO story_events (story_id, ts, kind, detail) VALUES (%s, least(%s, now()), 'created', %s)",
              (sid, item["published_at"], db_json({"source": item["source_name"], "title": item["title"],
                                                   "kind": item["kind"]})))
    return sid


def db_json(d: dict):
    from psycopg.types.json import Jsonb
    return Jsonb(d)


def _attach(c, item: dict, vec: np.ndarray, terms: set[str], story_id: int, sim: float | None,
            method: str, seeding: bool) -> None:
    st = c.execute("SELECT centroid, n_items, entities FROM stories WHERE id=%s FOR UPDATE",
                   (story_id,)).fetchone()
    n = st["n_items"]
    c0 = st["centroid"]
    centroid = np.asarray(c0.to_numpy() if hasattr(c0, "to_numpy") else c0, dtype=np.float32)
    new_c = centroid * n + vec
    new_c /= max(np.linalg.norm(new_c), 1e-9)
    merged_terms = sorted(set(st["entities"] or []) | terms)[:MAX_TERMS]
    c.execute(
        """UPDATE stories SET centroid=%s::vector, n_items=n_items+1, entities=%s,
                  last_item_at=greatest(last_item_at, %s), seeded = seeded OR %s
           WHERE id=%s""",
        (_vec_literal(new_c), merged_terms, item["published_at"], seeding, story_id))
    c.execute("UPDATE items SET story_id=%s, cluster_sim=%s, cluster_method=%s WHERE id=%s",
              (story_id, sim, method, item["id"]))
    known = c.execute("SELECT 1 FROM items i JOIN sources s ON s.id=i.source_id WHERE i.story_id=%s "
                      "AND s.name=%s AND i.id<>%s LIMIT 1", (story_id, item["source_name"], item["id"])).fetchone()
    if not known:
        c.execute("INSERT INTO story_events (story_id, ts, kind, detail) VALUES (%s, least(%s, now()), 'source_added', %s)",
                  (story_id, item["published_at"], db_json({"source": item["source_name"], "title": item["title"],
                                      "kind": item["kind"], "method": method,
                                      "sim": round(sim, 3) if sim is not None else None})))


def _candidates(c, vec: np.ndarray, k: int = 5) -> list[dict]:
    lit = _vec_literal(vec)
    rows = c.execute(
        f"""SELECT id, headline, entities, 1 - (centroid <=> %s::vector) AS csim
            FROM stories
            WHERE status='active' AND last_item_at > now() - interval '{int(settings.story_window_hours)} hours'
            ORDER BY centroid <=> %s::vector LIMIT %s""", (lit, lit, k)).fetchall()
    if not rows:
        return []
    ids = [r["id"] for r in rows]
    msims = {r["story_id"]: r["msim"] for r in c.execute(
        """SELECT story_id, max(1 - (embedding <=> %s::vector)) AS msim FROM items
           WHERE story_id = ANY(%s) AND embedding IS NOT NULL GROUP BY story_id""", (lit, ids)).fetchall()}
    for r in rows:
        r["msim"] = msims.get(r["id"], 0.0) or 0.0
        r["sim"] = max(float(r["csim"]), float(r["msim"]))
    return sorted(rows, key=lambda r: r["sim"], reverse=True)


def decide(sim: float, overlap: float, has_terms: bool) -> str:
    """Pure decision rule (unit-tested): 'join' | 'gray' | 'new'."""
    j, g = settings.join_threshold, settings.gray_threshold
    if sim >= j + 0.05:
        return "join"
    if sim >= j:
        return "join" if (overlap >= 0.2 or not has_terms) else "gray"
    if sim >= g:
        return "gray"
    return "new"


ADJUDICATE_SYSTEM = (
    "You are a news desk editor deduplicating a feed. For each pair, decide whether the NEW item "
    "reports the same specific news event as the STORY (same incident, announcement, decision, "
    "match or release), not merely the same topic, person or country. Follow-ups that add new "
    "facts about the same event count as the same event. A different incident of the same kind "
    "(another earthquake, another earnings report, another match) is NOT the same event.")


ADJUDICATE_SCHEMA = {
    "type": "object",
    "properties": {"decisions": {"type": "array", "items": {
        "type": "object",
        "properties": {"pair": {"type": "integer"}, "same": {"type": "boolean"}},
        "required": ["pair", "same"]}}},
    "required": ["decisions"]}


def _adjudicate(pairs: list[dict]) -> dict[int, bool]:
    """pairs: [{key, item_title, item_body, story_headline, story_titles}] -> {key: same?}"""
    out: dict[int, bool] = {}
    for start in range(0, len(pairs), 12):
        chunk = pairs[start:start + 12]
        lines = []
        for p in chunk:
            titles = "; ".join(p["story_titles"][:3])
            lines.append(f'PAIR {p["key"]}\nSTORY: {p["story_headline"]} (reports: {titles})\n'
                         f'NEW: {p["item_title"]} {p["item_body"][:200]}')
        prompt = ("\n\n".join(lines) + '\n\nReturn JSON {"decisions": [{"pair": <number>, "same": true|false}]} '
                  "with one entry per pair.")
        try:
            res = llm.complete_json(ADJUDICATE_SYSTEM, prompt, "adjudicate", ADJUDICATE_SCHEMA)
        except llm.LLMUnavailable as exc:
            log.warning("adjudication unavailable: %s", exc)
            break
        for d in res.data.get("decisions") or res.data.get("items") or []:
            try:
                out[int(d["pair"])] = bool(d["same"])
            except (KeyError, TypeError, ValueError):
                continue
    return out


def cluster_pending(limit: int = 2000) -> ClusterStats:
    stats = ClusterStats()
    with db.conn() as c:
        items = c.execute(
            """SELECT i.id, i.kind, i.url, i.title, i.body, i.image_url, i.linked_url, i.title_hash,
                      i.published_at, i.fetched_at > now() - interval '15 minutes' AS can_wait,
                      s.name AS source_name, s.section, s.seeds_stories
               FROM items i JOIN sources s ON s.id = i.source_id
               WHERE i.story_id IS NULL
               ORDER BY i.published_at ASC LIMIT %s""", (limit,)).fetchall()
        if not items:
            return stats
        vecs = embed.embed([embed.item_text(i["title"], i["body"]) for i in items])
        with c.transaction():
            for it, v in zip(items, vecs):
                c.execute("UPDATE items SET embedding=%s::vector WHERE id=%s", (_vec_literal(v), it["id"]))

        deferred: list[tuple[dict, np.ndarray, set[str], dict]] = []
        for it, v in zip(items, vecs):
            terms = key_terms(f'{it["title"]} {it["body"][:300]}')
            seeding = bool(it["seeds_stories"])
            with c.transaction():
                stats.processed += 1
                # 1. exact link match (X post -> article it links to)
                if it["linked_url"]:
                    hit = c.execute("SELECT story_id FROM items WHERE url=%s AND story_id IS NOT NULL",
                                    (it["linked_url"],)).fetchone()
                    if hit:
                        _attach(c, it, v, terms, hit["story_id"], None, "link", seeding)
                        stats.by_method["link"] += 1
                        stats.touched.add(hit["story_id"])
                        continue
                # 2. syndicated copy with the same normalised headline
                hit = c.execute(
                    f"""SELECT i.story_id FROM items i JOIN stories st ON st.id=i.story_id
                        WHERE i.title_hash=%s AND i.id<>%s AND st.status='active'
                          AND st.last_item_at > now() - interval '{int(settings.story_window_hours)} hours'
                        LIMIT 1""", (it["title_hash"], it["id"])).fetchone()
                if hit:
                    _attach(c, it, v, terms, hit["story_id"], 1.0, "title", seeding)
                    stats.by_method["title"] += 1
                    stats.touched.add(hit["story_id"])
                    continue
                # 3. embedding match with key-term guard
                cands = _candidates(c, v)
                best = cands[0] if cands else None
                if best:
                    overlap = term_overlap(terms, set(best["entities"] or []))
                    verdict = decide(best["sim"], overlap, bool(terms))
                    if verdict == "join":
                        _attach(c, it, v, terms, best["id"], best["sim"], "embed", seeding)
                        stats.by_method["embed"] += 1
                        stats.touched.add(best["id"])
                        continue
                    if verdict == "gray":
                        deferred.append((it, v, terms, best))
                        continue
                sid = _new_story(c, it, v, terms, seeding)
                c.execute("UPDATE items SET story_id=%s, cluster_sim=%s, cluster_method='seed' WHERE id=%s",
                          (sid, best["sim"] if best else None, it["id"]))
                stats.new_stories += 1
                stats.by_method["seed"] += 1
                stats.touched.add(sid)

        # 4. LLM adjudication for the grey band
        budget = settings.adjudications_per_cycle if llm.available() else 0
        to_judge = deferred[:budget]
        pairs = []
        for k, (it, _v, _t, best) in enumerate(to_judge):
            titles = [r["title"] for r in c.execute(
                "SELECT title FROM items WHERE story_id=%s ORDER BY published_at LIMIT 3", (best["id"],)).fetchall()]
            pairs.append({"key": k, "item_title": it["title"], "item_body": it["body"] or "",
                          "story_headline": best["headline"], "story_titles": titles})
        verdicts = _adjudicate(pairs) if pairs else {}
        stats.adjudicated = len(verdicts)
        for k, (it, v, terms, best) in enumerate(deferred):
            seeding = bool(it["seeds_stories"])
            if k not in verdicts and it["can_wait"]:
                # LLM unavailable or over budget: leave the item pending so the next
                # cycle can ask again, rather than splitting it off on a guess.
                stats.waiting += 1
                continue
            with c.transaction():
                if verdicts.get(k):
                    _attach(c, it, v, terms, best["id"], best["sim"], "llm", seeding)
                    stats.by_method["llm"] += 1
                    stats.adjudicated_same += 1
                    stats.touched.add(best["id"])
                else:
                    sid = _new_story(c, it, v, terms, seeding)
                    c.execute("UPDATE items SET story_id=%s, cluster_sim=%s, cluster_method='seed' WHERE id=%s",
                              (sid, best["sim"], it["id"]))
                    stats.new_stories += 1
                    stats.by_method["seed"] += 1
                    stats.touched.add(sid)
    return stats


def merge_pass(stats: ClusterStats, max_pairs: int = 20) -> None:
    """Fold together live stories whose centroids converged."""
    with db.conn() as c:
        pairs = c.execute(
            """SELECT a.id AS a, b.id AS b, a.headline AS ha, b.headline AS hb,
                      a.entities AS ea, b.entities AS eb, a.n_items AS na, b.n_items AS nb,
                      1 - (a.centroid <=> b.centroid) AS sim
               FROM stories a JOIN stories b ON a.id < b.id
               WHERE a.status='active' AND b.status='active'
                 AND a.last_item_at > now() - interval '24 hours'
                 AND b.last_item_at > now() - interval '24 hours'
                 AND 1 - (a.centroid <=> b.centroid) >= %s
               ORDER BY sim DESC LIMIT %s""", (settings.merge_threshold - 0.04, max_pairs)).fetchall()
        if not pairs:
            return
        confident, unsure = [], []
        for p in pairs:
            ov = term_overlap(set(p["ea"] or []), set(p["eb"] or []))
            if p["sim"] >= settings.merge_threshold + 0.04 and ov >= 0.3:
                confident.append(p)
            elif p["sim"] >= settings.merge_threshold - 0.04:
                unsure.append(p)
        if unsure and llm.available():
            verdicts = _adjudicate([{"key": k, "item_title": p["hb"], "item_body": "",
                                     "story_headline": p["ha"], "story_titles": [p["ha"]]}
                                    for k, p in enumerate(unsure)])
            confident += [p for k, p in enumerate(unsure) if verdicts.get(k)]
        gone: set[int] = set()
        for p in confident:
            if p["a"] in gone or p["b"] in gone:
                continue
            keep, drop = (p["a"], p["b"]) if p["na"] >= p["nb"] else (p["b"], p["a"])
            with c.transaction():
                c.execute("UPDATE items SET story_id=%s WHERE story_id=%s", (keep, drop))
                c.execute("UPDATE stories SET status='merged', merged_into=%s WHERE id=%s", (keep, drop))
                c.execute(
                    """UPDATE stories k SET centroid = sub.c, seeded = k.seeded OR d.seeded,
                              entities = (SELECT array(SELECT DISTINCT unnest(k.entities || d.entities) LIMIT 80)),
                              summarized_n_sources = 0
                       FROM stories d,
                            (SELECT l2_normalize(avg(embedding)) AS c FROM items WHERE story_id=%s) sub
                       WHERE k.id=%s AND d.id=%s""", (keep, keep, drop))
                c.execute("INSERT INTO story_events (story_id, kind, detail) VALUES (%s,'merged',%s)",
                          (keep, db_json({"from": drop, "sim": round(float(p["sim"]), 3)})))
            gone.add(drop)
            stats.merges += 1
            stats.touched.add(keep)
            stats.touched.discard(drop)


def refresh_aggregates(story_ids: set[int] | None = None) -> None:
    """Recompute per-story counters from their items (idempotent)."""
    where = "WHERE st.id = ANY(%s)" if story_ids else \
        "WHERE st.status='active' AND st.last_item_at > now() - interval '72 hours'"
    params = (list(story_ids),) if story_ids else None
    db.execute(
        f"""UPDATE stories st SET
              n_items = agg.n_items, n_articles = agg.n_articles, n_sources = agg.n_sources,
              n_x = agg.n_x, x_engagement = agg.x_eng, source_weight = agg.w,
              first_published_at = agg.first_pub, last_item_at = agg.last_pub,
              image_url = coalesce(agg.img, st.image_url)
            FROM (
              SELECT i.story_id,
                     count(*) AS n_items,
                     count(*) FILTER (WHERE i.kind='article') AS n_articles,
                     count(DISTINCT s.name) FILTER (WHERE i.kind='article') AS n_sources,
                     count(*) FILTER (WHERE i.kind='x') AS n_x,
                     coalesce(sum(((i.engagement->>'likes')::bigint + 3*(i.engagement->>'reposts')::bigint))
                              FILTER (WHERE i.kind='x'), 0) AS x_eng,
                     (SELECT coalesce(sum(w), 0) FROM (
                         SELECT max(s2.weight) AS w FROM items i2 JOIN sources s2 ON s2.id=i2.source_id
                         WHERE i2.story_id=i.story_id GROUP BY coalesce(nullif(s2.domain,'x.com'), s2.name)) q) AS w,
                     min(i.published_at) AS first_pub, max(i.published_at) AS last_pub,
                     (array_agg(i.image_url ORDER BY (i.kind='article') DESC, s.weight DESC, i.published_at)
                        FILTER (WHERE i.image_url IS NOT NULL))[1] AS img
              FROM items i JOIN sources s ON s.id=i.source_id
              GROUP BY i.story_id
            ) agg
            WHERE agg.story_id = st.id AND st.id IN (SELECT st.id FROM stories st {where})""", params)
