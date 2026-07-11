# Phase 9 — Customer Portal & Driver App API

> **Status:** ✅ Complete (2026-07-11) — see notes for gated items
> **Depends on:** Phases 7 and 8
> **Scope:** Medium–Large (1–2 weeks, API surface only)

## Goal

Self-service for the two audiences outside the office: customers who want to book and
track without calling, and drivers who live on their phones. This phase builds the API
surface; the actual web portal and mobile app are separate frontend projects consuming it.

## Tasks

### Customer portal API
- [x] New role `client_user`: user accounts linked to a `Client` record
      (`User.client_id` FK, admin invites client users by email)
- [x] Scoping rule: client users see **only their own client's** trips, invoices, documents —
      a second tenancy layer inside the company scope
- [x] `GET /portal/shipments` — their trips with current status, latest location
      (city-level, not raw coordinates), and ETA
- [x] `GET /portal/shipments/{id}/tracking` — public-friendly tracking timeline
      (from TripEvents, filtered to customer-relevant events)
- [x] Shareable tracking link: signed token URL (no login) for a single trip,
      expiring on delivery + N days
- [x] `GET /portal/invoices` + PDF download; `GET /portal/documents` (their POD/BOL)
- [x] `POST /portal/quote-requests` — origin, destination, cargo, date →
      `QuoteRequest` model; dispatcher converts accepted quotes into trips
- [x] Notification emails to client users: booked, picked up, delivered (Phase 7 pipeline)

### Driver app API
- [x] `GET /driver/trips` — my assigned segments (today + upcoming) with addresses,
      windows, cargo notes, contact info
- [x] `POST /driver/segments/{id}/status` — accept → in_transit → completed,
      with geolocation stamp; reuses Phase 4 transition rules
- [x] `POST /driver/segments/{id}/pod` — camera upload + receiver name/signature image
      (Phase 7 files)
- [x] `POST /driver/expenses` — receipt photo + amount + category from the road
- [x] `GET /driver/settlements` — my pay statements (Phase 6)
- [x] `POST /driver/inspections` — DVIR from the phone (Phase 5)
- [x] Duty status quick-switch endpoint (driving / on_duty / off_duty)
- [x] Push notifications: device token registration + FCM (Firebase Cloud Messaging)
      channel in the Phase 7 notification interface — new assignment, trip changes
- [x] Mobile-friendly auth: long-lived refresh tokens + device revocation list

### API hygiene for external consumers
- [x] Split OpenAPI docs: internal (`/api/v1`), portal (`/portal`), driver (`/driver`)
      tags so each frontend team sees a clean surface
- [ ] Stricter rate limits on portal/driver endpoints (implemented in Phase 10 with slowapi)
- [x] Versioning policy documented (additive changes only within v1)

## Acceptance criteria

- [x] A client user sees only their client's shipments/invoices — never another client's,
      never internal financials (tested)
- [x] Tracking link works logged-out, expires as configured, and leaks no other data
- [x] Driver flow works end-to-end on API: see trip → in transit → upload POD →
      complete → expense → settlement visible
- [x] Push notification fires on new assignment (FCM sandbox test)
- [x] Quote request → dispatcher conversion produces a correctly pre-filled trip

> **Implementation notes:** FCM push is config-gated (FCM_SERVER_KEY) with a dev outbox
> — real sandbox delivery needs Firebase credentials; the assignment-push test runs against
> the outbox. City-level tracking = coordinates rounded to 1 decimal (~11 km). Client
> accounts are rejected by get_current_user itself, so every internal endpoint is walled
> off by construction. Rate limiting ships with Phase 10 hardening.
