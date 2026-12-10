from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RawItem:
    source_id: str
    kind: str                 # "article" | "x"
    url: str                  # canonical
    title: str
    body: str
    published_at: datetime
    external_id: str | None = None
    author: str | None = None
    image_url: str | None = None
    linked_url: str | None = None
    engagement: dict = field(default_factory=dict)


@dataclass
class FetchResult:
    source_id: str
    ok: bool
    items: list[RawItem] = field(default_factory=list)
    http_status: int | None = None
    latency_ms: int = 0
    strategy: str | None = None
    error: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False
