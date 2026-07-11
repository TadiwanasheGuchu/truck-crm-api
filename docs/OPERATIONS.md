# Operations runbook

## Deploy target (decision)

**Single VPS with Docker Compose behind Caddy.** At this stage one box is
enough: `docker compose up -d` brings up Postgres 17 + the API (the `migrate`
one-shot service applies `alembic upgrade head` before the API starts). Put
Caddy (or Traefik) in front for TLS:

```
truckcrm.example.com {
    reverse_proxy localhost:8000
}
```

Scale path when needed: move Postgres to a managed instance, run several API
containers behind the proxy, move the rate limiter and scheduler to
Redis-backed equivalents (both are per-process today — documented in code).

## Release procedure

1. `git pull` the tagged release on the server.
2. `docker compose build api migrate`
3. `docker compose up -d` — the `migrate` service runs `alembic upgrade head`
   as the release step; the API only starts after it succeeds.

### Migration rollback

Every migration in `alembic/versions/` has a tested `downgrade()`:

```
docker compose run --rm migrate alembic downgrade -1
```

Postgres cannot drop enum **values**; downgrades that added enum members leave
them behind harmlessly (noted inside those migration files). Roll the code
back to the matching commit after downgrading the schema.

## Secrets

- All secrets come from environment variables (`.env` next to
  `docker-compose.yml`; never committed).
- **`SECRET_KEY` rotation:** changing it invalidates every JWT (all users
  re-login) and telematics provider tokens (Fernet-encrypted with a key
  derived from `SECRET_KEY`). Procedure: schedule a maintenance window →
  re-enter telematics tokens via `PUT /integrations/telematics` after the
  restart → users simply log in again. Rotate immediately if the key ever
  leaks; otherwise yearly.

## Observability

- **Logs:** JSON lines on stdout when `ENV=production` — ship with the
  platform's collector (`docker logs`, Loki, etc.).
- **Errors:** set `SENTRY_DSN` and `pip install sentry-sdk` to enable Sentry
  (GlitchTip speaks the same protocol).
- **Health:** `GET /health` returns `{status, database, version}` and 503 when
  the DB is unreachable — point uptime monitoring (UptimeRobot/Gatus) at it.
- **Job failures:** `GET /api/v1/jobs/runs?job_name=...` (admin) — every
  scheduled job logs success/failure rows.

## Backups & restore drill

- `scripts/backup.sh` — nightly `pg_dump --format=custom` via cron, optional
  rclone push to object storage (`BACKUP_REMOTE`), 14-day local retention.
- `scripts/restore.sh <dump> <target-url>` — restore into any database.

**Drill (repeat quarterly):** restore the latest dump into a scratch database
and compare row counts:

```
createdb truck_crm_restore_test
./scripts/restore.sh /var/backups/truck-crm/<latest>.dump \
    postgresql://truck_crm:pw@localhost:5432/truck_crm_restore_test
psql truck_crm_restore_test -c "select count(*) from trips"
dropdb truck_crm_restore_test
```

Drill log:

| Date       | Dump               | Result |
|------------|--------------------|--------|
| 2026-07-11 | local dev database | ✅ restored to scratch DB; table counts matched source (see Phase 10 smoke) |

## Load testing

`scripts/locustfile.py` targets the dispatch board and list endpoints.
Target: **p95 < 300 ms** on list endpoints with 10k trips. Known fixes already
applied: `selectinload` on invoice line items/payments and settlement lines,
batched client lookups on the driver API. The portal shipment list does
per-trip position/ETA lookups and is capped at 100 rows — revisit if client
fleets outgrow that.

## Security posture (Phase 10)

- Audit log on every mutation (actor + before/after diff) — `GET /api/v1/reports/audit-log`.
- Login: 5/min/IP rate limit + exponential account lockout after 5 failures.
- General API rate limit per IP (in-memory, per-process).
- Security headers on every response; HSTS in production.
- CORS allowlist via `CORS_ORIGINS` — never `*` in production.
- `pip-audit` runs in CI and blocks merges alongside lint/tests/migrations.
