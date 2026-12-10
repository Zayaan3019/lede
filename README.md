# Lede

**Every story once. Summarised, sourced, live.**

Lede reads 27 newsroom RSS feeds and 26 X accounts every five minutes, works out which reports describe the same event, merges them into one story, and writes a short brief from those reports only. Every key point in a brief links to the reports that support it.

- Site: https://lede-news.vercel.app
- Operator dashboard: https://lede-news.vercel.app/admin (password in the submission note)
- API health: https://44-219-251-119.sslip.io/api/health

## Architecture

```
                        every 5 min                                      Vercel (Next.js 15)
 27 RSS feeds ──┐   ┌──────────────────────────── lede-host (EC2 t3.small) ─┐   ┌───────────────────────────┐
                ├──►│ worker: ingest → cluster → merge → rank → summarise   │   │ reader site (ISR, 30 s)   │
 26 X accounts ─┘   │            │                                           │   │ /api/e  analytics proxy   │
 (FxTwitter API,    │            ▼                                           │◄──┤ /admin  dashboard + auth  │
  X embed JSON)     │ Postgres 16 + pgvector ◄── api (FastAPI) ◄── Caddy TLS ─┼──►│                           │
                    └────────────────────────────────────────────────────────┘   └───────────────────────────┘
                         bge-small embeddings (local ONNX)   Gemini (chain of models) → extractive fallback
```

| Piece | Where | Notes |
|---|---|---|
| Worker | `backend/lede/worker.py` | One cycle every 5 min, Postgres advisory lock so only one worker ever runs, every cycle recorded in `ingest_runs` |
| RSS | `backend/lede/ingest/rss.py` | Conditional GET (ETag / Last-Modified): an unchanged feed costs a 304 |
| X | `backend/lede/ingest/xposts.py` | No paid API. FxTwitter's open profile timeline first, X's own embed-timeline JSON (`__NEXT_DATA__`) as fallback, adaptive per account, retry on FxTwitter's intermittent 404s, per-route circuit breaker on 429 |
| Clustering | `backend/lede/pipeline/cluster.py` | Cascade described below |
| Summaries | `backend/lede/pipeline/summarize.py` | Cited, validated, extractive fallback |
| Ranking | `backend/lede/pipeline/rank.py` | Outlet trust weight, X engagement, velocity, 10 h half-life |
| API | `backend/lede/api.py` | Feed, story, search (tsvector + trigram), X rail, analytics intake, admin metrics |
| Web | `web/` | Next.js App Router, server components, no client data fetching on reader pages |
| Infra | `infra/`, `deploy/` | Terraform (EC2, EIP, ECR, IAM), SSM Run Command deploys, secrets in SSM Parameter Store |

## Deduplication

Each new item runs through a cascade, cheapest and most certain signal first:

1. **Link match.** An X post whose (resolved) link points at an article already in a story joins that story.
2. **Wire copy.** Same normalised headline as an item in a live story (syndicated AP/PTI copy, "– Outlet" suffixes).
3. **Embedding match.** bge-small-en-v1.5, computed locally, compared by pgvector against live story centroids and their members. Clear matches join; clear misses start a new story.
4. **LLM adjudication** for the grey band, batched: "same specific event, or just the same topic?"

A merge pass then folds together stories that formed in parallel from the first reports of one event.

The thresholds are measured, not guessed. `backend/scripts/calibrate.py` samples cross-outlet pairs from live data, stratified by cosine similarity, and has a stronger model label them. Results from 210 pairs (`backend/scripts/calibration.json`):

| cosine | ≥0.90 | 0.86–0.90 | 0.82–0.86 | 0.78–0.82 | 0.74–0.78 | 0.70–0.74 | <0.70 |
|---|---|---|---|---|---|---|---|
| same event | 100% | 87% | 83% | 50% | 33% | 17% | 3% |

So items above 0.91 (or 0.86 with shared names and figures) join automatically. Items between 0.72 and 0.86, where similarity alone is a coin flip, go to the LLM. Without an LLM, grey-band items start their own story: a missed merge can be fixed by the merge pass, and a wrong merge is the error readers notice.

## Summaries

The model sees only the cluster's reports, numbered, plus the full text of up to four open-web articles (fetched with trafilatura; paywalled outlets contribute their RSS standfirst). It returns a headline, a 2–3 sentence summary, key points with the report numbers behind each, "why it matters" and "where reports differ". Any citation that points at a non-existent report is dropped, and so is any key point left with no valid citation. The model chain is several Gemini models, each with its own quota (a 429 benches a model for two minutes), then Groq if configured, then an extractive brief, so a story always has a summary. A brief is rewritten when a new outlet joins, at most every 15 minutes. LLM budget goes to stories with two or more outlets and to the top 40 by rank.

## Analytics

First-party and cookie-less. A random visitor id lives in localStorage, and a session rolls over after 30 idle minutes. Country comes from Vercel's edge header, and IPs are never stored. Events: page views, story-card impressions (IntersectionObserver), story clicks with card position, outbound clicks to sources and X posts (sent with `sendBeacon`), engaged-time heartbeats (only while the tab is visible and the reader was active in the last 30 s), scroll depth on stories, searches with result counts, and section views.

The dashboard has five tabs:

- **Overview:** realtime visitors, unique visitors, sessions, engaged time, session length, bounce rate, feed CTR, outbound clicks and the reader funnel.
- **Content:** per-story views, readers, CTR, engaged time, scroll depth and clicks out; plus clicks by card position, outbound clicks by publisher, searches with zero-result queries, and the latest clicks.
- **Audience:** referrers, campaigns, countries, devices, browsers, OS and time of day.
- **Sessions:** each visit's click path.
- **Pipeline:** cycles, per-source health, X route success rates, LLM latency, errors and tokens, the dedup method mix, outlets-per-story, freshness, and a "run a cycle now" button.

## Running locally

```bash
docker run -d --name lede-pg -e POSTGRES_USER=lede -e POSTGRES_PASSWORD=lede -e POSTGRES_DB=lede -p 5432:5432 pgvector/pgvector:pg16
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
export GEMINI_API_KEY=...  EVENTS_KEY=dev  ADMIN_TOKEN=dev
python -m lede.worker --once          # one full cycle against live sources
uvicorn lede.api:app --port 8000
pytest -q tests
cd ../web && npm ci
printf 'BACKEND_URL=http://127.0.0.1:8000\nEVENTS_KEY=dev\nADMIN_TOKEN=dev\nADMIN_PASSWORD=dev\n' > .env.local
npm run dev
```

## Deploying

```bash
cd infra && terraform init && terraform apply      # EC2 host, Elastic IP, ECR, IAM
python deploy/setup_secrets.py                     # SSM /lede/* + Vercel env (values never printed)
bash deploy/publish-ec2.sh                         # build → ECR → SSM Run Command → health-checked rollout
cd web && vercel deploy --prod
```

## Known limits

- The X routes are unofficial and can change without notice. Failover between the two routes and per-account health tracking contain the damage, but a simultaneous break of both would stop X ingestion (RSS would carry on).
- One EC2 host runs everything: there is no replica and no automated database backup. Fine for this scope; the next step would be managed Postgres and two API instances.
- Clustering is English-only and tuned on one day of feeds.
