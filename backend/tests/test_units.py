"""Unit tests for the pure parts of the pipeline (no database, no network)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from lede.analytics import parse_ua
from lede.ingest.rss import parse_feed
from lede.ingest.xposts import parse_fxtwitter, parse_syndication
from lede.pipeline.cluster import decide
from lede.pipeline.summarize import validate
from lede.sources import BY_ID
from lede.textutil import canonical_url, clean_html, key_terms, term_overlap, title_hash

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------ text utilities

@pytest.mark.parametrize("a,b", [
    ("https://www.bbc.com/news/world-123?at_medium=RSS&at_campaign=rss", "https://bbc.com/news/world-123"),
    ("http://m.ndtv.com/india-news/x-123/amp/", "https://ndtv.com/india-news/x-123"),
    ("https://www.nytimes.com/2026/12/09/world/a.html?smid=tw-share&utm_source=x", "https://nytimes.com/2026/12/09/world/a.html"),
    ("https://twitter.com/AP/status/1?s=20", "https://x.com/AP/status/1"),
])
def test_canonical_url_collapses_variants(a, b):
    assert canonical_url(a) == b


def test_canonical_url_keeps_meaningful_query():
    assert canonical_url("https://example.com/a?id=7&utm_source=z") == "https://example.com/a?id=7"


def test_title_hash_ignores_outlet_suffix_and_punctuation():
    assert title_hash("Fed raises rates again - Reuters") == title_hash("Fed raises rates again!")
    assert title_hash("Fed raises rates again") != title_hash("Fed cuts rates again")


def test_clean_html_strips_tags_and_feed_boilerplate():
    raw = "<p>Markets fell &amp; bonds rose.</p> The post Markets fell appeared first on Example."
    assert clean_html(raw) == "Markets fell & bonds rose."


def test_key_terms_pick_names_and_figures_not_stopwords():
    t = key_terms("The Reserve Bank of India raised the repo rate by 25 bps to 6.75% on Friday")
    assert {"reserve", "bank", "india"} <= t
    assert "25 bps" in t and "6.75%" in t
    assert "the" not in t and "friday" not in t


def test_term_overlap_is_relative_to_smaller_set():
    assert term_overlap({"a", "b"}, {"a", "b", "c", "d"}) == 1.0
    assert term_overlap(set(), {"a"}) == 0.0


# ------------------------------------------------------------ clustering rule

def test_decide_bands():
    assert decide(0.95, 0.0, True) == "join"      # very high similarity joins even without shared terms
    assert decide(0.87, 0.5, True) == "join"      # high + shared names joins
    assert decide(0.87, 0.0, True) == "gray"      # high but no shared names -> ask the LLM
    assert decide(0.80, 0.9, True) == "gray"
    assert decide(0.60, 1.0, True) == "new"


# ------------------------------------------------------------ X parsing

def _fx_status(**kw):
    base = {"type": "status", "id": "2130741725685498036",
            "url": "https://x.com/BBCBreaking/status/2130741725685498036",
            "text": "US central bank raises interest rates\n\nFollow live: https://bbc.in/4jAcz2U",
            "raw_text": {"facets": [{"type": "url", "replacement": "https://bbc.in/4jAcz2U"}]},
            "created_at": "Thu Dec 10 09:09:49 +0000 2026", "likes": 120, "reposts": 30, "replies": 4,
            "quotes": 1, "views": 9000, "replying_to": None, "reposted_by": None,
            "author": {"screen_name": "BBCBreaking", "name": "BBC Breaking News", "avatar_url": "https://a/b.jpg"},
            "media": {}}
    base.update(kw)
    return base


def test_parse_fxtwitter_keeps_fresh_original_posts():
    src = BY_ID["x:bbcbreaking"]
    payload = {"results": [
        _fx_status(),
        _fx_status(id="2", replying_to={"screen_name": "someone"}),                 # reply: dropped
        _fx_status(id="3", created_at="Mon Dec 01 09:00:00 +0000 2026"),            # too old: dropped
        _fx_status(id="4", author={"screen_name": "OtherAccount"}),                 # repost: dropped
    ]}
    items = parse_fxtwitter(src, payload, NOW, 36)
    assert len(items) == 1
    it = items[0]
    assert it.kind == "x" and it.external_id == "2130741725685498036"
    assert it.title == "US central bank raises interest rates Follow live:"
    assert it.linked_url == "https://bbc.in/4jAcz2U"
    assert it.engagement["likes"] == 120 and it.engagement["handle"] == "BBCBreaking"


def test_parse_syndication_reads_next_data_and_expands_links():
    src = BY_ID["x:ap"]
    tweet = {"id_str": "99", "created_at": "Thu Dec 10 08:00:00 +0000 2026",
             "full_text": "Breaking: something happened https://t.co/abc",
             "entities": {"urls": [{"url": "https://t.co/abc", "expanded_url": "https://apnews.com/article/x"}]},
             "favorite_count": 10, "retweet_count": 2, "reply_count": 1, "quote_count": 0,
             "user": {"screen_name": "AP", "name": "The Associated Press"}}
    old = dict(tweet, id_str="98", created_at="Mon Nov 09 12:04:53 +0000 2020")
    data = {"props": {"pageProps": {"timeline": {"entries": [{"content": {"tweet": tweet}},
                                                             {"content": {"tweet": old}}]}}}}
    html = f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'
    items = parse_syndication(src, html, NOW, 36)
    assert [i.external_id for i in items] == ["99"]
    assert items[0].linked_url == "https://apnews.com/article/x"
    assert "apnews.com/article/x" in items[0].body
    assert items[0].url == "https://x.com/AP/status/99"


def test_parse_syndication_raises_on_layout_change():
    with pytest.raises(ValueError):
        parse_syndication(BY_ID["x:ap"], "<html>nothing here</html>", NOW, 36)


# ------------------------------------------------------------ RSS parsing

def test_parse_feed_filters_old_and_cleans():
    rss = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
      <item><title>Fresh &amp; relevant</title><link>https://www.bbc.com/news/a?at_medium=RSS</link>
        <description>&lt;p&gt;Lede text.&lt;/p&gt;</description><pubDate>Thu, 10 Dec 2026 10:00:00 GMT</pubDate></item>
      <item><title>Old</title><link>https://bbc.com/news/b</link><pubDate>Mon, 01 Dec 2026 10:00:00 GMT</pubDate></item>
      <item><title></title><link>https://bbc.com/news/c</link></item>
    </channel></rss>"""
    items = parse_feed(BY_ID["rss:bbc-world"], rss, NOW, 36)
    assert len(items) == 1
    assert items[0].title == "Fresh & relevant"
    assert items[0].body == "Lede text."
    assert items[0].url == "https://bbc.com/news/a"


# ------------------------------------------------------------ summary validation

def test_validate_drops_bad_citations_and_uncited_points():
    data = {"headline": "Fed raises rates by a quarter point to 5.75%.",
            "summary": "The US Federal Reserve raised its benchmark rate for the second time this year, citing inflation.",
            "key_points": [{"text": "Rate rose 25 bps", "sources": [1, "2", 9]},
                           {"text": "Uncited claim", "sources": []},
                           {"text": "Out of range only", "sources": [7]}],
            "why_it_matters": "null", "divergence": None, "section": "Business", "tags": ["Fed", "Powell"]}
    out = validate(data, 3, "world")
    assert out["headline"].endswith("5.75%")
    assert out["key_points"] == [{"text": "Rate rose 25 bps", "cites": [1, 2]}]
    assert out["why_it_matters"] is None
    assert out["section"] == "business"


def test_validate_rejects_empty_brief():
    with pytest.raises(ValueError):
        validate({"headline": "", "summary": ""}, 2, "world")


# ------------------------------------------------------------ analytics

@pytest.mark.parametrize("ua,expected", [
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1",
     ("mobile", "Safari", "iOS")),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0",
     ("desktop", "Edge", "Windows")),
    ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36",
     ("mobile", "Chrome", "Android")),
])
def test_parse_ua(ua, expected):
    assert parse_ua(ua) == expected
