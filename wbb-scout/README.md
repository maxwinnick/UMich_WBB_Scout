# WBB Scout

Finds where women's basketball recruiting rankings, and transfer-portal comps,
get players wrong. Built around ESPN recruiting data, the Synergy External
Basketball API, and ESPN/wehoop box scores.

**Install as a Claude Code plugin (MCP tools + AI Assistant): [INSTALL.md](INSTALL.md)** · **Start here: [GUIDE.md](GUIDE.md)** covers every page and metric, how to run and refresh it, and its limitations.

```
wbb-scout/
├── backend/            FastAPI + DuckDB + pipeline CLI (`wbb`)
│   └── app/
│       ├── sources/    synergy.py (OAuth client) · espn.py (recruiting API) · transfers.py (wehoop)
│       ├── etl/        ingest_synergy.py · ingest_public.py · matching.py (entity resolution)
│       ├── features/   success.py (CIS outcome metric) · geography.py
│       ├── analytics.py   builds the views the API serves
│       ├── api/main.py    REST endpoints
│       └── demo.py        synthetic dataset (fake names) so the UI works pre-ingest
├── frontend/           Vite + React + TypeScript + Tailwind + Recharts
└── data/               wbb.duckdb (git-ignored) · manual/portal_rankings.csv
```

## Quick start

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
```

```bash
cp .env.example .env   # then add SYNERGY_CLIENT_ID / SYNERGY_CLIENT_SECRET
```

```bash
cd backend && .venv/bin/wbb seed-demo && .venv/bin/wbb serve
```

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173
```

## Real data pipeline

Run these in order (all from `backend/`). The total is about 25 minutes, most of it the Synergy season pulls.

```bash
.venv/bin/wbb ingest-espn --years 2019-2026          # ESPN HS rankings (no key)
```
```bash
.venv/bin/wbb ingest-transfers --years 2020-2026     # ESPN/wehoop team changes (no key)
```
```bash
.venv/bin/wbb synergy-check                          # verify .env creds; College Women = 54457dce300969b132fcfb38
```
```bash
.venv/bin/wbb ingest-synergy --from-year 2020 --to-year 2026 --no-roles   # ~8 min/season; seasons can run in parallel
```
```bash
.venv/bin/wbb ingest-roles && .venv/bin/wbb ingest-careers   # roles (~1 min) + stitch per-school ids, AAU, WNBA (~10 min)
```
```bash
.venv/bin/wbb ingest-team-style                      # team offense/defense play types per season (~5 min; one process per --season to parallelize)
```
```bash
.venv/bin/wbb ingest-events --season-year 2026     # every D1 possession w/ court x/y (~2.5 min/season, 12 threads); repeat per season
```
```bash
.venv/bin/wbb ingest-deep --years 2020-2026          # full box, defensive play types, adjusted four factors, Synergy comps + projections
```
```bash
.venv/bin/wbb link && .venv/bin/wbb reset-demo
```

After an ingest, the API picks up the new data within 10 minutes. To pick it up now: `curl -X POST localhost:8000/api/refresh`.

The UI shows **Demo data** until Synergy player seasons are ingested. After that it switches to live data automatically.

The app's own **How it works** page explains every metric; the top-level [README](../README.md) covers installing and using it.

**Data use:** the ESPN endpoints are undocumented, so this is internal research only. Synergy data is licensed to the program, so don't deploy this publicly.
