# Phase 4 — Dispatch & Trip Lifecycle

> **Status:** Not started
> **Depends on:** Phase 3
> **Scope:** Large (1–2 weeks)

## Goal

Turn the bare `Trip`/`TripSegment` tables into a real dispatch workflow: loads with
cargo and rate details, enforced status transitions, double-booking prevention, an
activity log, and a dispatch-board view. This is the operational heart of the product.

## Tasks

### Richer load data (migrations)
- [ ] Extend `Trip` with load/order fields:
  - `reference_number` (auto-generated, e.g. `TRP-2026-0001`, unique per company)
  - `cargo_description`, `cargo_weight`, `cargo_type` (enum: general / refrigerated /
    hazmat / oversized / liquid), `special_instructions`
  - customer references: `bol_number`, `po_number`, broker `rate_confirmation_number`
  - `rate_amount`, `rate_type` (flat / per_mile), `currency` (billing details expand in Phase 6)
- [ ] Extend `TripSegment` with `distance_km` (or miles), `pickup_window_start/end`,
      `delivery_window_start/end`, `notes`
- [ ] `TripEvent` table — append-only activity log: `trip_id`, `segment_id?`, `user_id`,
      `event_type` (created / assigned / status_changed / check_call / note / document_added),
      `old_value`, `new_value`, `note`, `created_at`

### Status lifecycle (enforced, not free-form)
- [ ] Allowed trip transitions only:
      `planned → in_progress → completed`, `planned/in_progress → cancelled`
- [ ] Allowed segment transitions only:
      `pending → assigned → in_transit → completed`
- [ ] `PATCH /trips/{id}/status` and `PATCH /trips/segments/{id}/status` endpoints that
      validate the transition (409 on illegal jumps) and write a `TripEvent`
- [ ] Auto-derive trip status from segments: first segment in transit → trip `in_progress`;
      all segments completed → trip `completed`
- [ ] Cancelling a trip releases its truck/driver assignments

### Assignment rules
- [ ] Double-booking check: a truck or driver cannot be on two segments with overlapping
      time windows unless the previous one is completed (409 with the conflicting trip's reference)
- [ ] Assignment eligibility: truck must be `active`, driver must be `available`/not `inactive`
- [ ] Assigning a segment flips driver status to `on_trip`; completion flips it back
- [ ] `POST /trips/segments/{id}/assign` and `/unassign` endpoints (dispatcher/admin)
- [ ] Driver-role users can update status **only on their own segments**

### Dispatch views
- [ ] `GET /dispatch/board` — active trips grouped by status, unassigned segments,
      trips missing documents (one call to power a dispatch screen)
- [ ] `GET /dispatch/available` — trucks and drivers free in a given time window
- [ ] `GET /drivers/{id}/schedule` and `GET /trucks/{id}/schedule` — upcoming segments
- [ ] `POST /trips/{id}/check-call` — dated location/status note from dispatcher or driver
      (stored as `TripEvent`; becomes GPS-automated in Phase 8)
- [ ] `GET /trips/{id}/events` — full trip history/timeline

### Quality of life
- [ ] `GET /trips?date_from&date_to&client_id&driver_id&truck_id&status` combined filters
- [ ] Duplicate/clone trip endpoint for recurring lanes (same route, new dates)

## Acceptance criteria

- [ ] Illegal status transitions are rejected with 409 and a message naming the allowed next states
- [ ] Overlapping assignment of the same driver or truck is impossible (tested)
- [ ] Every state change appears in `GET /trips/{id}/events` with who/when/what
- [ ] Trip status is always consistent with its segments (derivation tested)
- [ ] A driver token can move only their own segments through the lifecycle
