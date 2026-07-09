# Phase 5 — Fleet Maintenance & Compliance

> **Status:** Not started
> **Depends on:** Phase 3 (can run in parallel with Phase 4)
> **Scope:** Medium–Large (1 week)

## Goal

Keep trucks legal and roadworthy and drivers qualified. Modern fleet software
(Geotab, FleetRabbit, Motive) treats compliance as a first-class feature: expiry
alerts *before* violations, inspection records (DVIR), maintenance history, and
duty-hours awareness.

## Tasks

### Vehicle maintenance
- [ ] `MaintenanceRecord` model: `truck_id`, `type` (service / repair / tire / inspection),
      `description`, `odometer`, `cost`, `vendor`, `performed_at`, documents link
- [ ] `MaintenanceSchedule` model: recurring rules per truck — every N km/miles or N days
      (e.g. oil change every 10,000 km), `next_due_odometer` / `next_due_date`
- [ ] Odometer tracking: `Truck.current_odometer`, updated on trip completion and
      maintenance entries (reject values lower than current)
- [ ] `GET /maintenance/due` — schedules due or overdue (by date or odometer delta)
- [ ] Setting a truck to `in_maintenance` blocks new assignments (integrates with Phase 4 rules)

### Compliance documents & expiry tracking
- [ ] `ComplianceDocument` model (polymorphic owner: truck or driver): `type`, `number`,
      `issued_at`, `expires_at`, `file_id?` (file upload lands in Phase 7)
  - Truck types: registration, insurance, annual inspection, permits
  - Driver types: driving licence (with class), medical certificate, training certificates
- [ ] `GET /compliance/expiring?days=30` — everything expiring soon, sorted by date
- [ ] Expired critical documents (licence, insurance) automatically block assignment of
      that driver/truck (override flag for admins, logged as a TripEvent)

### Driver vehicle inspection reports (DVIR)
- [ ] `InspectionReport` model: `truck_id`, `driver_id`, `trip_segment_id?`,
      `type` (pre_trip / post_trip / roadside), checklist results (JSON), `defects_found`,
      `safe_to_operate`, `signed_at`
- [ ] Defect found → optionally auto-create a `MaintenanceRecord` in "open" state
- [ ] `POST /inspections` (driver role allowed), `GET /trucks/{id}/inspections`

### Hours of service (basic, pre-ELD)
- [ ] `DutyLog` model: `driver_id`, `status` (driving / on_duty / off_duty / sleeper),
      `started_at`, `ended_at` — manual entry for now; ELD sync replaces this in Phase 8
- [ ] `GET /drivers/{id}/hours?period=week` — total driving/duty hours
- [ ] Configurable warning thresholds per company (jurisdictions differ — e.g. US FMCSA
      11-hour driving limit); warn on assignment if the driver is near a limit

### Incidents
- [ ] `Incident` model: accidents/violations/breakdowns — `truck_id`, `driver_id?`,
      `occurred_at`, `description`, `cost_estimate`, `severity`, documents

## Acceptance criteria

- [ ] `GET /compliance/expiring` correctly surfaces documents inside the window and hides renewed ones
- [ ] A driver with an expired licence cannot be assigned to a segment (tested)
- [ ] Maintenance-due list responds to both odometer growth and elapsed time
- [ ] DVIR with a critical defect flags the truck and creates an open maintenance item
- [ ] Duty-hours summary matches inserted logs to the minute
