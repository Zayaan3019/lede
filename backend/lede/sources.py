"""The source registry: which feeds and which X accounts Lede reads.

Each entry carries a trust weight used by ranking (a story reported by several
independent, high-weight newsrooms outranks one carried by a single outlet) and
a default section used when the summariser cannot decide.

Every RSS URL below was checked from the production host's AWS IP; feeds that
block datacenter IPs (The Guardian, Reddit) are deliberately absent.
"""
from __future__ import annotations

from dataclasses import dataclass

SECTIONS = ("world", "india", "business", "tech", "science", "sports", "entertainment")


@dataclass(frozen=True)
class Source:
    id: str
    kind: str  # "rss" | "x"
    name: str
    url: str
    domain: str
    section: str
    weight: float = 1.0
    handle: str | None = None
    # X accounts of newsrooms may seed new stories; newsmaker accounts
    # (officials, CEOs) only attach to stories the newsrooms are covering.
    seeds_stories: bool = True


def rss(slug: str, name: str, url: str, domain: str, section: str, weight: float = 1.0) -> Source:
    return Source(id=f"rss:{slug}", kind="rss", name=name, url=url, domain=domain,
                  section=section, weight=weight)


def x(handle: str, name: str, section: str, weight: float = 1.0, seeds: bool = True) -> Source:
    return Source(id=f"x:{handle.lower()}", kind="x", name=name, url=f"https://x.com/{handle}",
                  domain="x.com", section=section, weight=weight, handle=handle, seeds_stories=seeds)


RSS_SOURCES: list[Source] = [
    # World
    rss("bbc-world", "BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml", "bbc.com", "world", 1.3),
    rss("bbc-top", "BBC News", "https://feeds.bbci.co.uk/news/rss.xml", "bbc.com", "world", 1.3),
    rss("nyt-world", "The New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "nytimes.com", "world", 1.3),
    rss("nyt-home", "The New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml", "nytimes.com", "world", 1.3),
    rss("aljazeera", "Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "aljazeera.com", "world", 1.1),
    rss("npr", "NPR", "https://feeds.npr.org/1001/rss.xml", "npr.org", "world", 1.2),
    rss("wapo-world", "The Washington Post", "https://feeds.washingtonpost.com/rss/world", "washingtonpost.com", "world", 1.2),
    rss("sky-world", "Sky News", "https://feeds.skynews.com/feeds/rss/world.xml", "news.sky.com", "world", 1.0),
    rss("france24", "France 24", "https://www.france24.com/en/rss", "france24.com", "world", 1.0),
    rss("wsj-world", "The Wall Street Journal", "https://feeds.content.dowjones.io/public/rss/RSSWorldNews", "wsj.com", "world", 1.3),
    rss("economist", "The Economist", "https://www.economist.com/the-world-this-week/rss.xml", "economist.com", "world", 1.1),
    # India
    rss("thehindu", "The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss", "thehindu.com", "india", 1.2),
    rss("toi", "The Times of India", "https://timesofindia.indiatimes.com/rssfeedstopstories.cms", "timesofindia.indiatimes.com", "india", 1.0),
    rss("ndtv", "NDTV", "https://feeds.feedburner.com/ndtvnews-top-stories", "ndtv.com", "india", 1.0),
    rss("indianexpress", "The Indian Express", "https://indianexpress.com/feed/", "indianexpress.com", "india", 1.1),
    rss("livemint", "Mint", "https://www.livemint.com/rss/news", "livemint.com", "business", 1.1),
    # Business & markets
    rss("cnbc", "CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html", "cnbc.com", "business", 1.1),
    rss("wsj-markets", "The Wall Street Journal", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain", "wsj.com", "business", 1.3),
    rss("nyt-business", "The New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml", "nytimes.com", "business", 1.3),
    # Technology
    rss("verge", "The Verge", "https://www.theverge.com/rss/index.xml", "theverge.com", "tech", 1.0),
    rss("techcrunch", "TechCrunch", "https://techcrunch.com/feed/", "techcrunch.com", "tech", 1.0),
    rss("arstechnica", "Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "arstechnica.com", "tech", 1.0),
    rss("nyt-tech", "The New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml", "nytimes.com", "tech", 1.3),
    rss("hn", "Hacker News", "https://hnrss.org/frontpage?points=150", "news.ycombinator.com", "tech", 0.7),
    # Science
    rss("sciencedaily", "ScienceDaily", "https://www.sciencedaily.com/rss/top/science.xml", "sciencedaily.com", "science", 0.9),
    rss("nyt-science", "The New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Science.xml", "nytimes.com", "science", 1.3),
    # Sports
    rss("bbc-sport", "BBC Sport", "https://feeds.bbci.co.uk/sport/rss.xml", "bbc.com", "sports", 1.1),
]

X_SOURCES: list[Source] = [
    # Newsrooms: may seed stories.
    x("BBCBreaking", "BBC Breaking News", "world", 1.3),
    x("BBCWorld", "BBC News (World)", "world", 1.2),
    x("AP", "The Associated Press", "world", 1.3),
    x("Reuters", "Reuters", "world", 1.3),
    x("AFP", "AFP News Agency", "world", 1.2),
    x("AJEnglish", "Al Jazeera English", "world", 1.0),
    x("SkyNews", "Sky News", "world", 1.0),
    x("nytimes", "The New York Times", "world", 1.2),
    x("WSJ", "The Wall Street Journal", "business", 1.2),
    x("business", "Bloomberg", "business", 1.2),
    x("FT", "Financial Times", "business", 1.2),
    x("CNBC", "CNBC", "business", 1.0),
    x("ANI", "ANI", "india", 1.0),
    x("PTI_News", "Press Trust of India", "india", 1.1),
    x("ndtv", "NDTV", "india", 1.0),
    x("the_hindu", "The Hindu", "india", 1.1),
    x("verge", "The Verge", "tech", 1.0),
    x("TechCrunch", "TechCrunch", "tech", 1.0),
    x("NASA", "NASA", "science", 1.0),
    # Newsmakers: attach to existing stories only.
    x("WhiteHouse", "The White House", "world", 1.0, seeds=False),
    x("PMOIndia", "PMO India", "india", 1.0, seeds=False),
    x("RBI", "Reserve Bank of India", "business", 1.0, seeds=False),
    x("WHO", "World Health Organization", "science", 1.0, seeds=False),
    x("elonmusk", "Elon Musk", "tech", 0.6, seeds=False),
    x("sundarpichai", "Sundar Pichai", "tech", 0.8, seeds=False),
    x("sama", "Sam Altman", "tech", 0.8, seeds=False),
]

ALL_SOURCES: list[Source] = RSS_SOURCES + X_SOURCES
BY_ID: dict[str, Source] = {s.id: s for s in ALL_SOURCES}
