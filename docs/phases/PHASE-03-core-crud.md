# Phase 3 — Complete Core CRUD

> **Status:** Not started
> **Depends on:** Phase 2
> **Scope:** Medium (3–5 days)

## Goal

Every entity currently supports only *create* and *get-by-id*. Bring trucks, drivers,
clients, users, and trips up to full, production-quality CRUD with pagination,
filtering, validation, and safe deletes.

## Tasks

### Model upgrades (one Alembic migration per group)
- [ ] `created_at` / `updated_at` (server defaults + `onupdate`) on **all** tables
- [ ] Soft delete: `deleted_at` nullable timestamp; all list/get queries exclude soft-deleted rows
- [ ] SQLAlchemy `relationship()` between models (Company→Trucks/Drivers/Clients/Trips,
      Trip→Segments with `cascade`, Segment→Truck/Driver) so responses can nest data
- [ ] Status enums: `Truck.status` (active / in_maintenance / out_of_service),
      `Driver.status` (available / on_trip / off_duty / inactive)
- [ ] Unique constraints scoped per company: truck plate number, driver license number,
      client name — as composite uniques `(company_id, field)`
- [ ] Useful indexes: every `company_id` FK, `trip_segments.trip_id`, status columns

### Endpoints (repeat per entity: trucks, drivers, clients, trips)
- [ ] `GET /` list with:
  - pagination (`limit`/`offset`, default 20, max 100) and total count in response
  - filtering by status and common fields (e.g. `?status=available`)
  - text search where sensible (`?q=` on name/plate/license)
  - sorting (`?sort=created_at&order=desc`)
- [ ] `PATCH /{id}` partial update (Pydantic schema with all-optional fields,
      `model_dump(exclude_unset=True)`)
- [ ] `DELETE /{id}` soft delete; block deletion when entity is referenced by an
      active trip (409 with a clear message)

### Validation & schemas
- [ ] Field validation in Pydantic schemas: phone/email formats, positive capacities,
      year ranges on trucks, non-empty strings
- [ ] Shared pagination response schema: `{"items": [...], "total": n, "limit": n, "offset": n}`
- [ ] Response schemas use `model_config = ConfigDict(from_attributes=True)` consistently
- [ ] Reject unknown fields on input schemas (`extra="forbid"`) to catch client typos

### Service layer (recommended)
- [ ] Extract query logic from routers into `app/services/` (or `app/crud/`) so
      dispatch/billing phases can reuse it without HTTP

## Acceptance criteria

- [ ] Every entity supports list (paginated + filtered), get, create, patch, soft delete
- [ ] Deleting a truck assigned to an in-progress trip returns 409, not a broken trip
- [ ] Duplicate plate/license within a company returns 409 with a clear message
- [ ] All endpoints remain company-scoped and role-guarded (regression tests from Phase 2 still pass)
- [ ] CRUD test coverage for at least trucks and trips end-to-end
