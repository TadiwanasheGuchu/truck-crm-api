# Phase 8 — Tracking & Real-Time Visibility

> **Status:** Not started
> **Depends on:** Phase 4 (can run in parallel with Phases 5–7)
> **Scope:** Large (1–2 weeks)

## Goal

Real-time visibility is the #1 expectation of modern TMS platforms: where is every
truck now, when will it arrive, and alert me when something slips — without phone calls.

## Tasks

### Location ingestion
- [ ] `LocationPing` model: `truck_id`, `driver_id?`, `trip_segment_id?`, `lat`, `lng`,
      `speed?`, `heading?`, `recorded_at`, `source` (driver_app / telematics)
- [ ] `POST /tracking/pings` — batch endpoint (driver phones send bursts when signal
      returns); idempotent on `(truck_id, recorded_at)`
- [ ] `GET /trucks/{id}/location` — latest position; `GET /trips/{id}/route` — ping history
      for the trip
- [ ] Retention policy: keep raw pings ~90 days, then thin to one per 15 min (table bloat)

### Distance & geocoding
- [ ] Geocode segment origin/destination to coordinates (Nominatim/Mapbox/Google —
      config-driven provider behind one interface)
- [ ] Route distance calculation (OSRM public instance or provider API) → fills
      `TripSegment.distance_km` automatically; manual override stays possible
- [ ] Distance-per-jurisdiction from route geometry → upgrades the Phase 6 fuel-tax
      report from estimates to route-accurate numbers

### Real-time updates
- [ ] WebSocket endpoint `/ws/dispatch` (authenticated, company-scoped): pushes segment
      status changes, new check calls, and latest positions to connected dispatch boards
- [ ] Fallback polling endpoint with `?since=` cursor for clients that can't hold sockets

### ETA & exception alerts
- [ ] ETA per active segment: remaining route distance ÷ average speed (simple v1;
      provider traffic-aware ETA as upgrade)
- [ ] Late detection: ETA past the delivery window → notification to dispatcher
      (uses Phase 7 notification pipeline) + `TripEvent`
- [ ] Geofencing v1: within X km of origin/destination → auto check-call events
      ("arrived at pickup", "departed delivery") instead of manual entries

### Telematics / ELD integration (the modern differentiator)
- [ ] Integration layer `app/integrations/` with a provider interface; first target
      **Samsara or Motive REST API** (both are API-first): sync vehicle locations,
      odometer, and HOS duty logs
- [ ] Synced HOS replaces manual `DutyLog` entries from Phase 5 (source-flagged)
- [ ] Synced odometer feeds maintenance schedules automatically
- [ ] Store provider credentials per company (encrypted at rest); nightly + on-demand sync

## Acceptance criteria

- [ ] A batch of out-of-order, partially duplicate pings ingests cleanly (idempotency tested)
- [ ] Dispatch board WebSocket receives a segment status change within ~1 s of the API call
- [ ] Segment distances auto-populate on creation and feed rate & fuel-tax math
- [ ] A trip whose ETA slips past its delivery window generates exactly one late alert
- [ ] Telematics sync updates truck odometer and driver duty hours without manual input
