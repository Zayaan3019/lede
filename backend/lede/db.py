"""Postgres access: one pooled connection pool shared by the API and worker."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings
from .sources import ALL_SOURCES

log = logging.getLogger(__name__)
_pool: ConnectionPool | None = None


def _configure(conn: psycopg.Connection) -> None:
    register_vector(conn)


def init_pool(min_size: int = 1, max_size: int = 8) -> ConnectionPool:
    global _pool
    if _pool is None:
        ensure_schema()
        _pool = ConnectionPool(settings.database_url, min_size=min_size, max_size=max_size,
                               kwargs={"row_factory": dict_row, "autocommit": True},
                               configure=_configure, open=True)
    return _pool


@contextmanager
def conn() -> Iterator[psycopg.Connection]:
    pool = init_pool()
    with pool.connection() as c:
        yield c


def fetch_all(sql: str, params: Any = None) -> list[dict]:
    with conn() as c:
        return c.execute(sql, params).fetchall()


def fetch_one(sql: str, params: Any = None) -> dict | None:
    with conn() as c:
        return c.execute(sql, params).fetchone()


def execute(sql: str, params: Any = None) -> None:
    with conn() as c:
        c.execute(sql, params)


def ensure_schema() -> None:
    """Apply schema.sql and upsert the source registry. Safe to run concurrently:
    a transaction-scoped advisory lock serialises the API and worker."""
    ddl = (Path(__file__).with_name("schema.sql")).read_text(encoding="utf-8")
    with psycopg.connect(settings.database_url, autocommit=False) as c:
        c.execute("SELECT pg_advisory_xact_lock(4242)")
        c.execute(ddl)
        for s in ALL_SOURCES:
            c.execute(
                """INSERT INTO sources (id, kind, name, handle, url, domain, section, weight, seeds_stories)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, handle=EXCLUDED.handle,
                     url=EXCLUDED.url, domain=EXCLUDED.domain, section=EXCLUDED.section,
                     weight=EXCLUDED.weight, seeds_stories=EXCLUDED.seeds_stories""",
                (s.id, s.kind, s.name, s.handle, s.url, s.domain, s.section, s.weight, s.seeds_stories))
        c.commit()
    log.info("schema ready, %d sources registered", len(ALL_SOURCES))
