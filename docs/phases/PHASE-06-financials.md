# Phase 6 — Billing & Financials

> **Status:** Not started
> **Depends on:** Phase 4
> **Scope:** Large (1–2 weeks)

## Goal

Money in, money out. Generate invoices from completed trips, track every expense,
log fuel by jurisdiction (IFTA-ready), and calculate driver settlements automatically —
the back-office automation that defines modern trucking software.

## Tasks

### Rates & charges
- [ ] Extend trip billing: base rate (flat / per-mile / per-hour), `fuel_surcharge`,
      `AccessorialCharge` line items (detention, lumper, tolls, extra stops) per trip
- [ ] `ClientRate` model (optional): default rates per client or per lane
      (origin/destination pair) so new trips price themselves
- [ ] Client credit fields: `payment_terms_days` (e.g. NET 30), `credit_limit`;
      warn when a client with overdue balance books a new trip

### Invoicing
- [ ] `Invoice` model: auto number (`INV-2026-0001` per company), `client_id`, linked trips,
      line items, subtotal/tax/total, `status` (draft / sent / partially_paid / paid /
      overdue / void), `issued_at`, `due_at`
- [ ] `POST /invoices/from-trips` — build a draft invoice from one or more **completed**
      trips of the same client (trip rate + accessorials become line items)
- [ ] `Payment` model: record payments against invoices (supports partial payments);
      invoice status derived from balance
- [ ] `GET /invoices?status=overdue`, aging buckets endpoint (0–30 / 31–60 / 61–90 / 90+)
- [ ] Overdue detection: invoices past `due_at` flip to `overdue`
      (scheduled job arrives in Phase 7 — until then compute on read)
- [ ] PDF rendering of invoices lands in Phase 7

### Expenses & fuel
- [ ] `Expense` model: `category` (fuel / tolls / repairs / permits / insurance / parking /
      other), `amount`, `truck_id?`, `driver_id?`, `trip_id?`, `incurred_at`, receipt file link
- [ ] `FuelPurchase` model: `truck_id`, `driver_id`, `litres_or_gallons`, `amount`,
      `odometer`, `jurisdiction` (state/province/country), `purchased_at`, vendor —
      the jurisdiction field is what makes IFTA reporting possible
- [ ] `GET /reports/fuel-tax?quarter=2026-Q3` — litres purchased and km travelled per
      jurisdiction (distance-per-jurisdiction becomes accurate with Phase 8 mileage;
      until then use segment distances). US-market IFTA format if applicable.
- [ ] Fuel efficiency per truck: cost/km and consumption trend

### Driver settlements (pay)
- [ ] Driver pay config on `Driver`: `pay_type` (per_mile / percentage_of_revenue / hourly /
      fixed), `pay_rate`
- [ ] `Settlement` model: period, driver, earned lines (per completed segment),
      reimbursements (driver-paid expenses), deductions (advances, damages),
      `status` (draft / approved / paid)
- [ ] `POST /settlements/generate?driver_id&period` — compute from completed segments
      in the period; idempotent (segments can't be settled twice)
- [ ] Driver-role users can view **their own** settlements only

### Profitability
- [ ] `GET /trips/{id}/profitability` — revenue vs. allocated expenses (fuel, driver pay,
      tolls) → margin and revenue-per-km
- [ ] Money handling rule: store amounts as `Numeric(12, 2)` (never float);
      single `currency` per company for now

## Acceptance criteria

- [ ] Invoice totals always equal the sum of line items; partial payments update status correctly
- [ ] A trip cannot be invoiced twice; only completed trips are invoiceable
- [ ] Settlement generation is idempotent and matches hand-calculated pay for all pay types
- [ ] Fuel-tax report groups litres and distance by jurisdiction for the requested quarter
- [ ] Drivers can see their own settlements and nothing financial beyond that
