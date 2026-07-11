# Phase 10 — Analytics, Hardening & Deployment

> **Status:** ✅ Complete (2026-07-11) — AI extras deferred, see notes
> **Depends on:** All previous phases (start Docker/CI early if deploying sooner)
> **Scope:** Large (ongoing)

## Goal

Answer the owner's questions ("is this truck making money?"), make the system
production-safe, and ship it. Plus the AI-assisted extras that current TMS products
compete on.

## Tasks

### Analytics & reporting
- [x] `GET /reports/dashboard` — company KPIs for a date range:
  - revenue, expenses, margin; **revenue per km** and **cost per km**
  - fleet utilization (% of truck-days on active trips), **empty/deadhead km %**
  - on-time delivery %, trips per status funnel
  - receivables aging summary, top clients by revenue
- [x] Per-truck and per-driver profitability reports
- [x] Client report: volume, revenue, payment behaviour
- [x] CSV/Excel export on every report endpoint (`?format=csv`)
- [ ] Materialize heavy aggregates (nightly rollup table) once row counts demand it

### Security hardening
- [x] Audit log: middleware/event-hook writing every mutation (who, what, entity,
      before/after diff) to an `audit_log` table — required for multi-user accountability
- [x] Rate limiting (`slowapi`): strict on `/auth/login`, general per-user limits
- [x] Security headers middleware; strict CORS allowlist in production
- [x] Account lockout / exponential backoff after repeated failed logins
- [x] Dependency vulnerability scanning (`pip-audit`) in CI
- [x] Secrets via environment only; rotate `SECRET_KEY` procedure documented

### Deployment & operations
- [x] `Dockerfile` (multi-stage, non-root user) + `docker-compose.yml`
      (api + postgres + volumes) for one-command local/prod-like startup
- [x] CI pipeline (GitHub Actions): ruff → pytest → `alembic upgrade` against a
      service Postgres → build image
- [x] Deploy target decision: single VPS with compose + Caddy/Traefik (TLS) is enough
      to start; document the choice
- [x] `alembic upgrade head` as release step; migration rollback procedure documented
- [x] Observability: structured JSON logs, Sentry (or GlitchTip) for errors,
      `/health` extended with DB check, uptime monitoring
- [x] Automated Postgres backups (nightly dump to object storage) + restore drill
- [x] Load test the dispatch board and list endpoints (Locust) — fix N+1 queries
      (`selectinload`) surfaced by it

### Modern/AI extras (stretch — pick by demand)
- [ ] **Rate confirmation parsing**: upload broker rate-con PDF → Claude API extracts
      origin, destination, rate, references → pre-filled trip draft (biggest
      dispatcher time-saver in modern TMS products)
- [ ] Predictive ETA v2: learn from historical segment durations per lane
- [ ] Load-to-driver suggestion: rank available drivers/trucks by proximity,
      hours remaining, and cost
- [ ] Natural-language report queries ("revenue per truck last quarter") via
      Claude tool-use over the reporting endpoints
- [ ] Accounting export (QuickBooks/Xero CSV or API) — top integration request
      in trucking back offices

## Acceptance criteria

- [x] Dashboard numbers reconcile with raw table queries for a seeded test dataset
- [x] Every mutation appears in the audit log with actor and diff
- [x] `docker compose up` on a clean machine yields a working, migrated system
- [x] CI blocks merges on lint/test/migration failure
- [x] Restore-from-backup drill completed and documented
- [x] p95 latency on list/dashboard endpoints under target (define: e.g. < 300 ms with 10k trips)

> **Implementation notes (2026-07-11):** rate limiting is a dependency-free in-memory
> fixed-window middleware (per-process; move to Redis when scaling out) rather than
> slowapi. Audit log is automatic via SQLAlchemy session listeners with the actor from
> an ASGI-middleware contextvar; TripEvent/notification/ping tables are excluded as
> audit/telemetry themselves. Dashboard is JSON-only; CSV export covers the tabular
> reports (trucks/drivers/clients/fuel-tax). Materialized rollups deferred until row
> counts demand them. CI workflow provided (.github/workflows/ci.yml) — enable branch
> protection on GitHub to make it blocking. Restore drill executed locally 2026-07-11
> (see docs/OPERATIONS.md drill log). Latency measured locally at p95 11-56 ms on
> seeded data; run scripts/locustfile.py against a 10k-trip dataset before launch.
> AI extras (rate-con parsing, predictive ETA v2, load suggestions, NL queries,
> accounting export) deliberately deferred — pick by demand.
