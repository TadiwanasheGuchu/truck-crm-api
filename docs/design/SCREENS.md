# Screen Inventory & Layout Specs

> Every screen the frontend needs, mapped to the API phases in
> [docs/phases/](../phases/). Layouts follow [DESIGN-DIRECTION.md](./DESIGN-DIRECTION.md)
> and use only tokens/components from [DESIGN-SYSTEM.md](./DESIGN-SYSTEM.md).
> Before building any screen, pull 3–5 pattern references from
> [Dribbble](https://dribbble.com/tags/fleet-management) / [Awwwards](https://www.awwwards.com/)
> — layout ideas only, our tokens always.

## App shell (all back-office screens)

```
┌──────┬──────────────────────────────────────────────┐
│ nav  │  page header: title · filters · [+ action]   │
│ rail │──────────────────────────────────────────────│
│ 56px │                                              │
│ icons│              content area                    │
│ +lbl │   (table / split view / detail drawer →)     │
│  exp.│                                              │
└──────┴──────────────────────────────────────────────┘
```
- Left rail: `gauge` Dashboard · `layout-dashboard` Dispatch · `route` Trips ·
  `truck` Fleet · `contact-round` Drivers · `building-2` Clients · `receipt-text` Billing ·
  `shield-check` Compliance · `chart-column` Reports · `settings-2` Settings
- Rail collapses to icons-only; active item = accent left bar + accent icon
- Global: Ctrl+K command palette (`search`), `bell` notification popover, company/user menu

---

## 1. Auth screens *(Phase 2)*

**Login / Company signup / Password reset.** Centered 400px card on `bg`, logo,
Plex Sans 600 title. No split-screen stock photo of trucks at sunset, no gradient.
One accent button. Errors inline under fields.

## 2. Dashboard (landing) *(Phases 3–6 data)*

Restraint — this is a *briefing*, not a chart gallery:
- 4 KPI stats: Active trips · Trucks available · Revenue MTD · Overdue invoices
- "Needs attention" list (the core of the screen): late trips, expiring documents,
  unassigned segments, maintenance due — each row deep-links to the fix
- Today's trips mini-table (5 rows, route cells)
- **No decorative charts here.** Trends live in Reports.

## 3. Dispatch board *(Phase 4 + live via Phase 8)* — THE screen

Dark ops theme default. Split view:
```
┌───────────────────────────┬─────────────────────────┐
│ trips (kanban by status   │      live map           │
│ OR dense table — toggle)  │  truck markers + routes │
│ planned/assigned/         │  cluster on zoom-out    │
│ in_transit/completed      │  click marker→trip card │
├───────────────────────────┴─────────────────────────┤
│ bottom tray: unassigned segments · available drivers │
└──────────────────────────────────────────────────────┘
```
- Trip card: route cell + status badge + driver avatar + truck plate (mono) + ETA
- Drag segment card onto driver/truck in tray to assign (calls `/assign`, 409 conflicts
  surface as inline toast naming the conflicting trip)
- WebSocket updates: badge cross-fades on status change; marker eases to new position
- Late trips: `triangle-alert` + `status-danger` border — visible from across the room

## 4. Trips list & trip detail *(Phases 3–4)*

- List: data table (route cell · client · driver · truck · status · rate · dates),
  filter chips (status, client, driver, date range), saved filter views
- Row click → drawer: header (route + status + reference), tabs:
  **Overview · Segments · Timeline** (Phase 4 events) **· Documents** (Phase 7)
  **· Billing** (Phase 6)
- "New trip" = full-page builder: client → cargo → segments (origin/destination with
  geocode autocomplete) → assign → review. Stepper, not a mega-form.

## 5. Fleet (trucks) & truck detail *(Phases 3, 5)*

- Table: plate (mono) · model/year · status badge · odometer · assigned driver ·
  next maintenance due · insurance expiry (warning tint when <30 days)
- Detail drawer tabs: **Overview · Maintenance** (records + schedules) **· Documents ·
  Inspections · Costs** (Phase 6 expenses per truck)

## 6. Drivers & driver detail *(Phases 3, 5, 6)*

- Table: name · status badge · licence class + expiry · phone · current trip (route cell)
- Detail tabs: **Overview · Schedule · Compliance** (licence/medical with expiry
  badges) **· Hours** (duty log bars per day vs. limit) **· Settlements**

## 7. Clients & client detail *(Phases 3, 6)*

- Table: name · contact · open trips · balance · overdue amount (red if >0)
- Detail tabs: **Overview · Trips · Invoices · Rates** (lane rates, terms, credit limit)

## 8. Billing *(Phase 6)*

- **Invoices** table: number (mono) · client · trips · total · status badge · due date ·
  aging. Bulk actions: send, mark paid. Aging buckets as clickable chips
  (0–30 / 31–60 / 61–90 / 90+)
- Invoice detail: paper-like preview panel (matches the Phase 7 PDF) + payments sidebar
- **Expenses / Fuel / Settlements** tabs — tables with the same grammar; settlement
  detail mirrors the driver's own statement view

## 9. Compliance center *(Phase 5)*

- "Expiring soon" master list (docs across trucks+drivers, sorted by days left,
  warning/danger tints at 30/7 days) — this screen exists to be checked every morning
- DVIR inspections list; defect rows link to the auto-created maintenance item

## 10. Reports *(Phase 10)*

The only chart-heavy area. Line: revenue & cost per week. Bars: revenue by client,
by truck. Utilization heat strip per truck. Every chart exports CSV. Chart colors:
neutrals + one accent — status colors are reserved for statuses.

## 11. Customer portal *(Phase 9)* — separate lighter shell

Client-facing, light theme only, client's logo slot. Screens: **Shipments** (route cell +
status + ETA, no internal data) · **Shipment tracking** (timeline + map, also the
logged-out share link) · **Invoices** (list + PDF download) · **Request quote** (single
tidy form). Same tokens, more whitespace, zero density.

## 12. Driver app *(Phase 9)* — mobile-first flows

Dark theme default, one-hand reach, 44px+ targets, works in a truck cab at night:
- **My trips**: card stack, today first — route cell, windows, cargo notes
- **Active trip**: full-screen current segment; giant status button
  (Start → In transit → Arrived → Complete), each press = one API call
- **POD capture**: camera-first, receiver name, signature scribble
- **Expense**: photo → amount → category, 3 taps
- **Hours**: duty-status switch + week bar vs. limit
- **Settlements**: read-only statements

---

## Build order (mirrors API phases)

| Frontend milestone | Screens | Needs API phase |
|---|---|---|
| F1 | Shell, auth, dashboard skeleton | 2 |
| F2 | Trips/Fleet/Drivers/Clients tables + drawers | 3 |
| F3 | Dispatch board (no live map yet), trip builder, timeline | 4 |
| F4 | Compliance center, maintenance tabs | 5 |
| F5 | Billing suite | 6 |
| F6 | Documents/uploads in drawers, notification popover | 7 |
| F7 | Live map + WebSocket on dispatch board | 8 |
| F8 | Customer portal, driver app | 9 |
| F9 | Reports | 10 |
