"""The ingestion worker: one long-running process, one cycle every
CYCLE_SECONDS (default 5 minutes; the brief's ceiling is 15).

A cycle = ingest -> cluster -> merge -> aggregate -> rank -> summarise ->
rank again -> prune. A Postgres advisory lock guarantees a single active
worker even if a second container is started by mistake, and every cycle is
recorded in ``ingest_runs`` (status, timings, counts) for the admin dashboard.

Run:  python -m lede.worker            (forever)
      python -m lede.worker --once     (one cycle, e.g. for a smoke test)
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import time
import traceback

import psycopg
from psycopg.types.json import Jsonb

from . import db
from .config import settings
from .ingest.runner import ingest
from .pipeline import cluster, rank, summarize

log = logging.getLogger("lede.worker")
LOCK_KEY = 777001


def _prune() -> None:
    db.execute("DELETE FROM source_fetches WHERE ts < now() - interval '7 days'")
    db.execute("DELETE FROM llm_calls WHERE ts < now() - interval '14 days'")
    db.execute("DELETE FROM ingest_runs WHERE started_at < now() - interval '14 days'")
    db.execute("UPDATE items SET fulltext=NULL WHERE fulltext IS NOT NULL AND fetched_at < now() - interval '3 days'")


def run_cycle(cycle_index: int, trigger: str = "schedule") -> dict:
    run = db.fetch_one("INSERT INTO ingest_runs (trigger) VALUES (%s) RETURNING id", (trigger,))
    run_id = run["id"]
    timings: dict[str, int] = {}
    stats: dict = {}
    status, error = "ok", None

    def timed(name, fn, *a, **kw):
        t0 = time.perf_counter()
        try:
            return fn(*a, **kw)
        finally:
            timings[name] = int((time.perf_counter() - t0) * 1000)

    try:
        stats["ingest"] = timed("ingest", lambda: asyncio.run(ingest(run_id, cycle_index)))
        cs = timed("cluster", cluster.cluster_pending)
        timed("merge", cluster.merge_pass, cs)
        timed("aggregate", cluster.refresh_aggregates, cs.touched or None)
        timed("rank", rank.rescore)
        stats["cluster"] = {"processed": cs.processed, "new_stories": cs.new_stories,
                            "by_method": cs.by_method, "adjudicated": cs.adjudicated,
                            "adjudicated_same": cs.adjudicated_same, "merges": cs.merges, "waiting": cs.waiting,
                            "touched": len(cs.touched)}
        stats["summaries"] = timed("summarize", summarize.summarize_due)
        timed("rank2", rank.rescore)
        if cycle_index % 12 == 0:
            timed("prune", _prune)
        ing = stats["ingest"]
        if ing["rss_failed"] + ing["x_failed"] > 0:
            status = "partial"
    except Exception as exc:
        status, error = "failed", "".join(traceback.format_exception_only(type(exc), exc)).strip()[:1000]
        log.exception("cycle failed")
    stats["timings_ms"] = timings
    db.execute("UPDATE ingest_runs SET finished_at=now(), status=%s, stats=%s, error=%s WHERE id=%s",
               (status, Jsonb(stats), error, run_id))
    log.info("cycle %s %s in %.1fs: %s", run_id, status, sum(timings.values()) / 1000,
             {k: v for k, v in stats.items() if k != "timings_ms"})
    return stats


def _refresh_requested() -> bool:
    row = db.fetch_one("UPDATE control SET requested_at=NULL WHERE id=1 AND requested_at IS NOT NULL "
                       "RETURNING requested_at")
    return row is not None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    db.init_pool()

    # Session-level advisory lock on a dedicated connection held for life.
    lock_conn = psycopg.connect(settings.database_url, autocommit=True)
    while not lock_conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
        log.warning("another worker holds the lock; waiting")
        time.sleep(30)

    # A cycle cut short by a restart or deploy would otherwise show as running forever.
    db.execute("UPDATE ingest_runs SET status='failed', finished_at=now(), "
               "error='interrupted: worker restarted' WHERE status='running'")

    # Warm the embedding model before the first cycle so its load time is not
    # charged to the first cycle's latency.
    from .pipeline import embed
    embed.embed(["warm-up"])

    cycle = 0
    if args.once:
        run_cycle(cycle, "manual")
        return
    while True:
        started = time.monotonic()
        run_cycle(cycle, "schedule")
        cycle += 1
        # Sleep until the next slot, waking early if an admin asked for a refresh.
        while time.monotonic() - started < settings.cycle_seconds:
            time.sleep(10)
            try:
                if _refresh_requested():
                    log.info("refresh requested from admin")
                    break
            except Exception:
                log.exception("control poll failed")


if __name__ == "__main__":
    main()
