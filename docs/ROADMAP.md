# Truck CRM API — Development Roadmap

A FastAPI + SQLAlchemy + PostgreSQL system for trucking companies: fleet, drivers, clients,
dispatch, billing, and compliance. This roadmap breaks the remaining work into 10 phases,
each with its own file in [`docs/phases/`](./phases/).

## Current state (as of 2026-07-11)

**All 10 phases are complete** (see status headers in each phase file):
- Git repo with per-phase commits; Alembic migrations (6 revisions, up/down verified);
  pydantic-settings config
- JWT auth (register/login/refresh), bcrypt hashing, admin/dispatcher/driver roles,
  full company-scoped multi-tenancy
- Full CRUD on trucks/drivers/clients/trips/segments: pagination, filtering, search,
  sorting, partial updates, guarded soft deletes, per-company unique constraints
- **Dispatch (Phase 4):** trip reference numbers, cargo/rate load data, enforced
  status lifecycles with auto-derivation, double-booking prevention, append-only
  TripEvent timeline, dispatch board, availability search, schedules, trip cloning
- **Fleet compliance (Phase 5):** maintenance records/schedules with due-by-date/
  odometer, compliance documents with expiry blocking (admin override), DVIR
  inspections that flag trucks and open maintenance items, manual HOS duty logs with
  per-company thresholds, incident log; odometer in km, monotonic, advanced by trips
- **Financials (Phase 6):** accessorial charges, client default/lane rates that
  auto-price trips, invoices from completed trips (INV numbering, partial payments,
  aging, void), expenses & fuel purchases (litres, per-jurisdiction), quarterly
  fuel-tax report, driver settlements for all four pay types (idempotent generation),
  trip profitability
- **Documents & notifications (Phase 7):** file uploads behind a storage abstraction
  (local disk now, S3 slot-in), trip documents with a POD flow that can gate invoicing,
  ReportLab PDFs (invoice/settlement/BOL), in-app notification feed with per-user
  channel preferences, SMTP email (dev outbox fallback), APScheduler jobs with a
  JobRun audit log and idempotent dedupe (expiry, overdue, maintenance scans)
- **Tracking & real-time (Phase 8):** idempotent GPS ping ingest with retention
  thinning, config-driven geocoding/routing (auto segment distances), geofence auto
  check-calls, per-segment ETA with one-shot late alerts, company-scoped dispatch
  WebSocket + polling fallback, Samsara telematics integration (encrypted tokens,
  odometer/HOS sync, mock provider for tests). Known gap: fuel-tax distance still uses
  per-segment jurisdictions, not route-geometry splitting.
- **Portals (Phase 9):** client_user role walled off from the internal API, customer
  portal (shipments with city-level positions/ETA, sanitized tracking timelines,
  invoices+PDF, documents), login-free shareable tracking links, quote request →
  trip conversion, driver mobile API (trips, status with GPS stamps, POD, expenses,
  settlements, DVIR, duty quick-switch), FCM push (config-gated), refresh-token
  revocation, API versioning policy (docs/API-VERSIONING.md)
- **Analytics & hardening (Phase 10):** KPI dashboard (reconciles with raw data —
  tested), per-truck/driver/client reports with CSV export, automatic audit log with
  actor + before/after diffs, login rate limiting + exponential account lockout,
  security headers, extended /health with DB check, JSON logs + optional Sentry,
  Dockerfile + docker-compose (migrate-then-serve), GitHub Actions CI (ruff, pytest,
  migrations, pip-audit, image build), backup/restore scripts with an executed drill,
  locustfile + N+1 fixes (docs/OPERATIONS.md is the runbook). AI extras deferred.
- 97 passing tests; ruff clean; every phase smoke-tested live against PostgreSQL 17

**Business rules locked in (2026-07-09):** metric units everywhere (km/litres, generic
per-jurisdiction fuel-tax report — no US IFTA formatting), status flows exactly as the
Phase 4 spec, all four driver pay types (per_km, percentage_of_revenue, hourly, fixed).

**The 10-phase roadmap is done.** Remaining backlog, by demand: frontend apps
(dispatch board / customer portal / driver app consuming this API per docs/design/),
the deferred AI extras in Phase 10, route-geometry fuel-tax splitting (Phase 8 note),
and materialized report rollups once data volume demands them.

## Phases

| # | Phase | Focus | Depends on |
|---|-------|-------|------------|
| 1 | [Foundation & Tooling](./phases/PHASE-01-foundation.md) | Git, Alembic, config, tests, error handling | — |
| 2 | [Auth & Multi-Tenancy](./phases/PHASE-02-auth-multitenancy.md) | JWT login, roles, company scoping | 1 |
| 3 | [Complete Core CRUD](./phases/PHASE-03-core-crud.md) | List/update/delete, pagination, validation | 2 |
| 4 | [Dispatch & Trip Lifecycle](./phases/PHASE-04-dispatch-trips.md) | Load details, status flow, conflict checks, dispatch board | 3 |
| 5 | [Fleet Maintenance & Compliance](./phases/PHASE-05-fleet-compliance.md) | Maintenance, document expiry, DVIR, HOS basics | 3 |
| 6 | [Billing & Financials](./phases/PHASE-06-financials.md) | Rates, invoices, expenses, fuel/IFTA, driver settlements | 4 |
| 7 | [Documents & Notifications](./phases/PHASE-07-documents-notifications.md) | BOL/POD uploads, PDF invoices, email/SMS, background jobs | 6 |
| 8 | [Tracking & Real-Time](./phases/PHASE-08-tracking-realtime.md) | GPS, WebSockets, mileage, ETA, ELD/telematics integration | 4 |
| 9 | [Customer Portal & Driver App API](./phases/PHASE-09-portals.md) | Client self-service, driver mobile endpoints | 7, 8 |
| 10 | [Analytics, Hardening & Deployment](./phases/PHASE-10-analytics-deployment.md) | KPIs, audit log, Docker, CI/CD, AI extras | all |

Phases 4 and 5 can proceed in parallel after Phase 3. Phase 8 can start any time after Phase 4.

## What "modern" means for this project

Research on 2026-era TMS/trucking software (Toro TMS, TruckLogics, Motive, Samsara,
Neurored, TMSCloud, Transflo, FleetRabbit and others) shows the features users now expect:

- **Real-time visibility** — live GPS tracking, proactive exception alerts, predictive ETAs
- **Digital documents** — e-signed BOL/POD captured from a phone, auto-attached to the load
- **Automated back office** — invoices generated from completed trips, freight audit,
  driver settlements calculated automatically, IFTA fuel-tax reports from mileage data
- **Compliance built in** — ELD/HOS hours tracking, DVIR inspections, license/insurance
  expiry alerts before they become violations
- **Self-service portals** — customers create orders, track shipments, and download
  invoices/POD themselves; drivers get a mobile app for trips, documents, and settlements
- **API-first & integrations** — telematics (Samsara/Motive/Geotab), fuel cards,
  accounting (QuickBooks), load boards
- **AI assistance** — parsing rate confirmations into loads, load matching,
  dispatch exception recommendations (stretch goals, Phase 10)

## Design

UI/UX direction lives in [`docs/design/`](./design/): [DESIGN-DIRECTION.md](./design/DESIGN-DIRECTION.md)
(aesthetic north star, anti-generic rules, Dribbble/Awwwards inspiration anchors),
[DESIGN-SYSTEM.md](./design/DESIGN-SYSTEM.md) (color/type/spacing tokens, Lucide icon map,
components), and [SCREENS.md](./design/SCREENS.md) (screen-by-screen specs mapped to API phases).

## Conventions

- Every phase file uses checkboxes — tick them off as tasks complete.
- Each phase ends with **acceptance criteria**: the phase is done when all of them pass.
- New tables always ship with an Alembic migration (after Phase 1).
- Every endpoint added after Phase 2 must be company-scoped and role-guarded.

## Sources

- [43 Essential Features of a Modern TMS (2026) — Neurored](https://www.neurored.com/blog/essential-tms-features/)
- [TMS 2026: 9 trends — Logistics Management](https://www.logisticsmgmt.com/article/tms_2026_9_trends_that_define_the_next_phase_of_transportation_tech)
- [Best TMS for Trucking Companies — Toro TMS](https://www.torotms.com/blog/best-tms-software-for-trucking-company)
- [TruckLogics driver mobility & dispatch features](https://www.trucklogics.com/solutions/trucking-dispatch-software)
- [Transflo Mobile+ driver app](https://www.transflo.com/products/mobile/)
- [Geotab fleet compliance (ELD, HOS, DVIR)](https://www.geotab.com/fleet-management-solutions/compliance/)
- [FleetRabbit IFTA & compliance features](https://fleetrabbit.com/blogs/post/fleet-compliance-management-software)
- [TMSCloud load dispatch](https://tmscloud.com/load-dispatch/)
