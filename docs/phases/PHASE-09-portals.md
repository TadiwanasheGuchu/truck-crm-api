# Phase 9 — Customer Portal & Driver App API

> **Status:** Not started
> **Depends on:** Phases 7 and 8
> **Scope:** Medium–Large (1–2 weeks, API surface only)

## Goal

Self-service for the two audiences outside the office: customers who want to book and
track without calling, and drivers who live on their phones. This phase builds the API
surface; the actual web portal and mobile app are separate frontend projects consuming it.

## Tasks

### Customer portal API
- [ ] New role `client_user`: user accounts linked to a `Client` record
      (`User.client_id` FK, admin invites client users by email)
- [ ] Scoping rule: client users see **only their own client's** trips, invoices, documents —
      a second tenancy layer inside the company scope
- [ ] `GET /portal/shipments` — their trips with current status, latest location
      (city-level, not raw coordinates), and ETA
- [ ] `GET /portal/shipments/{id}/tracking` — public-friendly tracking timeline
      (from TripEvents, filtered to customer-relevant events)
- [ ] Shareable tracking link: signed token URL (no login) for a single trip,
      expiring on delivery + N days
- [ ] `GET /portal/invoices` + PDF download; `GET /portal/documents` (their POD/BOL)
- [ ] `POST /portal/quote-requests` — origin, destination, cargo, date →
      `QuoteRequest` model; dispatcher converts accepted quotes into trips
- [ ] Notification emails to client users: booked, picked up, delivered (Phase 7 pipeline)

### Driver app API
- [ ] `GET /driver/trips` — my assigned segments (today + upcoming) with addresses,
      windows, cargo notes, contact info
- [ ] `POST /driver/segments/{id}/status` — accept → in_transit → completed,
      with geolocation stamp; reuses Phase 4 transition rules
- [ ] `POST /driver/segments/{id}/pod` — camera upload + receiver name/signature image
      (Phase 7 files)
- [ ] `POST /driver/expenses` — receipt photo + amount + category from the road
- [ ] `GET /driver/settlements` — my pay statements (Phase 6)
- [ ] `POST /driver/inspections` — DVIR from the phone (Phase 5)
- [ ] Duty status quick-switch endpoint (driving / on_duty / off_duty)
- [ ] Push notifications: device token registration + FCM (Firebase Cloud Messaging)
      channel in the Phase 7 notification interface — new assignment, trip changes
- [ ] Mobile-friendly auth: long-lived refresh tokens + device revocation list

### API hygiene for external consumers
- [ ] Split OpenAPI docs: internal (`/api/v1`), portal (`/portal`), driver (`/driver`)
      tags so each frontend team sees a clean surface
- [ ] Stricter rate limits on portal/driver endpoints
- [ ] Versioning policy documented (additive changes only within v1)

## Acceptance criteria

- [ ] A client user sees only their client's shipments/invoices — never another client's,
      never internal financials (tested)
- [ ] Tracking link works logged-out, expires as configured, and leaks no other data
- [ ] Driver flow works end-to-end on API: see trip → in transit → upload POD →
      complete → expense → settlement visible
- [ ] Push notification fires on new assignment (FCM sandbox test)
- [ ] Quote request → dispatcher conversion produces a correctly pre-filled trip
