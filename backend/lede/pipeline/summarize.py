"""Grounded, cited story summaries.

The summariser sees only the reports in the cluster, numbered [1]..[n], and
must cite the reports behind every key point. Citations are validated: an
index that is out of range is dropped, and a key point left with no valid
citation is dropped too. The reader can always click from a claim to the
report it came from.

Which stories get an LLM pass each cycle is a budget decision: highest-ranked
first, re-summarised only when coverage grew (a new outlet) and the last
summary is at least 15 minutes old. Anything past the budget, or any story
when the LLM is unavailable, gets an extractive summary (the best outlet's own
standfirst) and is upgraded on a later cycle.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone

import httpx

from .. import db
from ..config import settings
from ..sources import SECTIONS
from . import llm
from .cluster import db_json

log = logging.getLogger(__name__)

# Paywalled or bot-hostile: their RSS standfirst is all we use.
NO_FULLTEXT = {"nytimes.com", "wsj.com", "economist.com", "washingtonpost.com", "ft.com",
               "bloomberg.com", "news.ycombinator.com", "x.com"}

SYSTEM = (
    "You are the wire editor of Lede, a neutral news service that merges many outlets' reports of one "
    "event into a single brief. Use ONLY facts stated in the numbered reports. Never add background "
    "from memory, never speculate, never editorialise. When reports conflict on a figure or claim, say "
    "so rather than picking one. Write in plain, specific, neutral English (British or American spelling "
    "is fine). No clickbait, no questions, no exclamation marks, no outlet names in the headline.")

INSTRUCTIONS = """Write the brief as JSON with exactly these keys:
{
  "headline": "specific, neutral, sentence case, at most 95 characters, states what happened",
  "summary": "2-3 sentences, at most 70 words, most important facts first",
  "key_points": [{"text": "one fact, at most 30 words", "sources": [report numbers supporting it]}],
  "why_it_matters": "one sentence on consequences stated or clearly implied by the reports, or null",
  "divergence": "one sentence if reports disagree on facts or figures, else null",
  "section": "one of: %s",
  "tags": ["2-5 key people, organisations or places"]
}
Give 2-5 key points; every key point must cite at least one report number in "sources".""" % ", ".join(SECTIONS)


def _excerpt(row: dict) -> str:
    text = (row.get("fulltext") or row.get("body") or "").strip()
    return re.sub(r"\s+", " ", text)[:1400]


def build_prompt(reports: list[dict]) -> str:
    lines = []
    for n, r in enumerate(reports, 1):
        when = r["published_at"].strftime("%d %b %H:%M UTC")
        if r["kind"] == "x":
            handle = (r.get("engagement") or {}).get("handle") or r["source_name"]
            lines.append(f"[{n}] X post by @{handle} ({r['source_name']}), {when}:\n{r['body'][:600]}")
        else:
            lines.append(f"[{n}] {r['source_name']}, {when}\nHeadline: {r['title']}\n{_excerpt(r)}")
    return "REPORTS\n\n" + "\n\n".join(lines) + "\n\n" + INSTRUCTIONS


def validate(data: dict, n_reports: int, fallback_section: str) -> dict:
    """Normalise and check an LLM brief; raises ValueError if unusable."""
    headline = re.sub(r"\s+", " ", str(data.get("headline") or "")).strip().rstrip(".")
    summary = re.sub(r"\s+", " ", str(data.get("summary") or "")).strip()
    if len(headline) < 12 or len(summary) < 40:
        raise ValueError("headline or summary missing")
    if len(headline) > 140:
        headline = headline[:137].rsplit(" ", 1)[0] + "…"
    points = []
    for p in data.get("key_points") or []:
        if not isinstance(p, dict):
            continue
        text = re.sub(r"\s+", " ", str(p.get("text") or "")).strip()
        cites = []
        for s in p.get("sources") or []:
            try:
                k = int(str(s).strip("[] "))
            except ValueError:
                continue
            if 1 <= k <= n_reports and k not in cites:
                cites.append(k)
        if text and cites:
            points.append({"text": text, "cites": cites})
    section = str(data.get("section") or "").lower().strip()
    if section not in SECTIONS:
        section = fallback_section
    def _opt(key: str) -> str | None:
        v = data.get(key)
        if not v or str(v).strip().lower() in ("null", "none", "n/a"):
            return None
        return re.sub(r"\s+", " ", str(v)).strip()
    tags = [str(t).strip() for t in (data.get("tags") or []) if str(t).strip()][:5]
    return {"headline": headline, "summary": summary, "key_points": points[:5],
            "why_it_matters": _opt("why_it_matters"), "divergence": _opt("divergence"),
            "section": section, "tags": tags}


def _select_reports(story_id: int) -> list[dict]:
    """Up to 8 articles (one per outlet, highest weight first) plus up to 3 X posts."""
    rows = db.fetch_all(
        """SELECT i.id, i.kind, i.title, i.body, i.fulltext, i.url, i.published_at, i.engagement,
                  s.name AS source_name, s.domain, s.weight
           FROM items i JOIN sources s ON s.id=i.source_id
           WHERE i.story_id=%s ORDER BY s.weight DESC, i.published_at ASC""", (story_id,))
    articles, seen, posts = [], set(), []
    for r in rows:
        if r["kind"] == "article" and r["source_name"] not in seen and len(articles) < 8:
            seen.add(r["source_name"])
            articles.append(r)
        elif r["kind"] == "x" and len(posts) < 3:
            posts.append(r)
    reports = sorted(articles, key=lambda r: r["published_at"]) + posts
    return reports


async def _fetch_fulltexts(rows: list[dict]) -> None:
    """Fill items.fulltext for open-web articles so the summary is built from
    the article, not only its two-line RSS standfirst."""
    import trafilatura

    todo = [r for r in rows if r["kind"] == "article" and not r.get("fulltext")
            and r["domain"] not in NO_FULLTEXT][:4]
    if not todo:
        return
    async with httpx.AsyncClient(headers={"User-Agent": settings.user_agent}, follow_redirects=True,
                                 timeout=12) as client:
        async def one(r):
            try:
                resp = await client.get(r["url"])
                if resp.status_code != 200 or "html" not in resp.headers.get("content-type", ""):
                    return
                text = trafilatura.extract(resp.text, include_comments=False, include_tables=False,
                                           favor_precision=True) or ""
                text = re.sub(r"\s+", " ", text).strip()
                if len(text) > 300:
                    r["fulltext"] = text[:4000]
                    db.execute("UPDATE items SET fulltext=%s WHERE id=%s", (r["fulltext"], r["id"]))
            except Exception as exc:
                log.debug("fulltext %s: %s", r["url"], exc)
        await asyncio.gather(*(one(r) for r in todo))


def _extractive(story: dict, reports: list[dict]) -> dict:
    """No-LLM brief: the highest-weight outlet's headline and standfirst."""
    arts = [r for r in reports if r["kind"] == "article"] or reports
    lead = max(arts, key=lambda r: (r["weight"], len(r.get("body") or "")))
    body = (lead.get("body") or lead.get("fulltext") or "").strip()
    sentences = re.split(r"(?<=[.!?])\s+", body)
    summary = " ".join(sentences[:2])[:420] if body else None
    return {"headline": lead["title"] if lead["kind"] == "article" else story["headline"],
            "summary": summary, "key_points": [], "why_it_matters": None, "divergence": None,
            "section": story["section"], "tags": []}


def _store(story_id: int, brief: dict, reports: list[dict], status: str, model: str | None,
           n_sources: int) -> None:
    item_ids = [r["id"] for r in reports]
    points = [{"text": p["text"], "items": [item_ids[k - 1] for k in p["cites"]]}
              for p in brief["key_points"]]
    db.execute(
        """UPDATE stories SET headline=%s, summary=%s, key_points=%s, why_it_matters=%s, divergence=%s,
                  section=%s, tags=%s, summary_status=%s, summary_model=%s, summarized_at=now(),
                  summarized_n_sources=%s, summary_version=summary_version+1
           WHERE id=%s""",
        (brief["headline"], brief["summary"], db_json(points), brief["why_it_matters"], brief["divergence"],
         brief["section"], brief["tags"], status, model, n_sources, story_id))
    if status == "llm":
        db.execute("INSERT INTO story_events (story_id, kind, detail) VALUES (%s,'summary_updated',%s)",
                   (story_id, db_json({"model": model, "n_reports": len(reports), "headline": brief["headline"]})))


def summarize_story(story: dict, use_llm: bool) -> str:
    reports = _select_reports(story["id"])
    if not reports:
        return "empty"
    n_outlets = len({r["source_name"] for r in reports})
    if use_llm and llm.available():
        try:
            asyncio.run(_fetch_fulltexts(reports))
        except Exception:
            log.exception("fulltext fetch failed")
        try:
            res = llm.complete_json(SYSTEM, build_prompt(reports), "summarize")
            brief = validate(res.data, len(reports), story["section"])
            _store(story["id"], brief, reports, "llm", res.model, n_outlets)
            return "llm"
        except (llm.LLMUnavailable, ValueError) as exc:
            log.warning("story %s: LLM brief failed (%s); extractive", story["id"], str(exc)[:160])
    if story["summary_status"] != "llm":  # never downgrade an existing LLM brief
        _store(story["id"], _extractive(story, reports), reports, "extractive", None, 0)
        return "extractive"
    return "kept"


def summarize_due(budget: int | None = None) -> dict:
    budget = settings.summaries_per_cycle if budget is None else budget
    due = db.fetch_all(
        """SELECT id, headline, section, summary_status, n_sources, summarized_n_sources, score
           FROM stories
           WHERE status='active' AND seeded
             AND last_item_at > now() - interval '48 hours'
             AND (summary_status='pending'
                  OR (summary_status='extractive')
                  OR (n_sources > summarized_n_sources AND summarized_at < now() - interval '15 minutes'))
           ORDER BY (summary_status='pending') DESC, score DESC, n_sources DESC
           LIMIT 400""")
    # LLM briefs go where readers look: any story with 2+ outlets, plus the top
    # 40 by rank. A single-outlet story further down already has its
    # publisher's own standfirst, so it stays extractive until it grows.
    front = {r["id"] for r in db.fetch_all(
        """SELECT id FROM stories WHERE status='active' AND seeded
             AND last_item_at > now() - interval '48 hours' ORDER BY score DESC LIMIT 40""")}
    out = {"llm": 0, "extractive": 0, "kept": 0, "empty": 0, "due": len(due)}
    used = 0
    for st in due:
        worth_llm = st["n_sources"] >= 2 or st["id"] in front
        if st["summary_status"] == "extractive" and not worth_llm:
            continue
        use_llm = used < budget and worth_llm
        result = summarize_story(st, use_llm)
        out[result] += 1
        if use_llm and result in ("llm", "extractive"):
            used += 1
    out["at"] = datetime.now(timezone.utc).isoformat()
    return out
