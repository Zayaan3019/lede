"""Story ranking.

score = (importance + velocity) * recency

* importance: summed trust weight of the distinct outlets carrying the story
  (sub-linear, so 12 outlets is not 12x one outlet), plus X engagement on a log
  scale and a small bonus for being discussed on X at all;
* velocity: outlets that joined in the last 3 hours, which surfaces developing
  stories before they are widely covered;
* recency: exponential decay with a 10-hour half-life from first publication.

Kept in SQL so the whole live set is re-scored in one statement each cycle.
"""
from __future__ import annotations

from .. import db

HALF_LIFE_HOURS = 10.0


def rescore() -> int:
    with db.conn() as c:
        cur = c.execute(
            f"""
            WITH vel AS (
              SELECT story_id, count(DISTINCT detail->>'source') AS fresh
              FROM story_events
              WHERE kind IN ('source_added', 'created') AND ts > now() - interval '3 hours'
              GROUP BY story_id)
            UPDATE stories st SET score = CASE WHEN NOT st.seeded THEN 0 ELSE
              (power(greatest(st.source_weight, 0.5), 0.85)
               + 0.35 * ln(1 + st.x_engagement / 500.0)
               + 0.25 * least(st.n_x, 4)
               + 0.30 * least(coalesce(vel.fresh, 0), 5))
              * exp(-ln(2) * extract(epoch FROM now() - coalesce(st.first_published_at, st.first_seen_at))
                    / 3600.0 / {HALF_LIFE_HOURS})
              END
            FROM stories s2 LEFT JOIN vel ON vel.story_id = s2.id
            WHERE st.id = s2.id AND st.status='active' AND st.last_item_at > now() - interval '96 hours'
            """)
        return cur.rowcount
