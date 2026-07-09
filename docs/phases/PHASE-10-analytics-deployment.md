# Phase 10 — Analytics, Hardening & Deployment

> **Status:** Not started
> **Depends on:** All previous phases (start Docker/CI early if deploying sooner)
> **Scope:** Large (ongoing)

## Goal

Answer the owner's questions ("is this truck making money?"), make the system
production-safe, and ship it. Plus the AI-assisted extras that current TMS products
compete on.

## Tasks

### Analytics & reporting
- [ ] `GET /reports/dashboard` — company KPIs for a date range:
  - revenue, expenses, margin; **revenue per km** and **cost per km**
  - fleet utilization (% of truck-days on active trips), **empty/deadhead km %**
  - on-time delivery %, trips per status funnel
  - receivables aging summary, top clients by revenue
- [ ] Per-truck and per-driver profitability reports
- [ ] Client report: volume, revenue, payment behaviour
- [ ] CSV/Excel export on every report endpoint (`?format=csv`)
- [ ] Materialize heavy aggregates (nightly rollup table) once row counts demand it

### Security hardening
- [ ] Audit log: middleware/event-hook writing every mutation (who, what, entity,
      before/after diff) to an `audit_log` table — required for multi-user accountability
- [ ] Rate limiting (`slowapi`): strict on `/auth/login`, general per-user limits
- [ ] Security headers middleware; strict CORS allowlist in production
- [ ] Account lockout / exponential backoff after repeated failed logins
- [ ] Dependency vulnerability scanning (`pip-audit`) in CI
- [ ] Secrets via environment only; rotate `SECRET_KEY` procedure documented

### Deployment & operations
- [ ] `Dockerfile` (multi-stage, non-root user) + `docker-compose.yml`
      (api + postgres + volumes) for one-command local/prod-like startup
- [ ] CI pipeline (GitHub Actions): ruff → pytest → `alembic upgrade` against a
      service Postgres → build image
- [ ] Deploy target decision: single VPS with compose + Caddy/Traefik (TLS) is enough
      to start; document the choice
- [ ] `alembic upgrade head` as release step; migration rollback procedure documented
- [ ] Observability: structured JSON logs, Sentry (or GlitchTip) for errors,
      `/health` extended with DB check, uptime monitoring
- [ ] Automated Postgres backups (nightly dump to object storage) + restore drill
- [ ] Load test the dispatch board and list endpoints (Locust) — fix N+1 queries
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

- [ ] Dashboard numbers reconcile with raw table queries for a seeded test dataset
- [ ] Every mutation appears in the audit log with actor and diff
- [ ] `docker compose up` on a clean machine yields a working, migrated system
- [ ] CI blocks merges on lint/test/migration failure
- [ ] Restore-from-backup drill completed and documented
- [ ] p95 latency on list/dashboard endpoints under target (define: e.g. < 300 ms with 10k trips)
