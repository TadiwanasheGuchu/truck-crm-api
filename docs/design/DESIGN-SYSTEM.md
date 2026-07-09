# Design System — Tokens & Components

> Concrete values implementing [DESIGN-DIRECTION.md](./DESIGN-DIRECTION.md).
> These become CSS variables / Tailwind config when the frontend starts.

## Typography

Deliberately **not** Inter-and-nothing-else. The pairing gives an engineered,
industrial character while staying free (Google Fonts / self-hosted):

| Role | Font | Notes |
|---|---|---|
| UI & body | **IBM Plex Sans** | Engineering heritage, excellent at small sizes, distinctive without being loud |
| Numbers, IDs, plates, coordinates | **IBM Plex Mono** | Trip refs (`TRP-2026-0041`), rates, odometer, timestamps in tables |
| Display (login, empty states, portal hero) | IBM Plex Sans, weight 600, tight tracking | No separate display font — restraint |

Rules:
- Always enable **tabular numerals** (`font-variant-numeric: tabular-nums`) in tables and KPIs
- Type scale (px): 12 / 13 / 14 (body default) / 16 / 20 / 24 / 32 — nothing bigger in-app
- Weights: 400, 500 (labels, table headers), 600 (page titles, KPI values). Never 300 or 800.
- Table headers: 12px, weight 500, uppercase, letter-spacing 0.04em, muted color

## Color

### Neutrals — "Asphalt" (warm gray, never blue-gray)

| Token | Light theme | Dark (ops) theme | Use |
|---|---|---|---|
| `bg` | `#F7F6F3` (paper) | `#141412` | App background |
| `surface` | `#FFFFFF` | `#1D1D1A` | Cards, tables, drawers |
| `surface-2` | `#EFEDE8` | `#26261F`* | Hovers, wells, table header |
| `border` | `#E3E1DA` | `#33332C` | 1px hairlines everywhere |
| `text` | `#1A1915` | `#EDEBE6` | Primary text |
| `text-muted` | `#6E6B62` | `#9B988D` | Labels, secondary |

### Accent — one, and it's not purple

| Token | Value | Use |
|---|---|---|
| `accent` | **Safety orange `#E8590C`** | Primary buttons, active nav, focus rings, links |
| `accent-hover` | `#D14E0A` | |
| `accent-subtle` | `#FDEEE3` light / `#3A2417` dark | Selected rows, active filters |

Safety orange is the visual language of the trucking industry (hi-vis, road works,
hazard) — it makes the product feel native to its domain and instantly not-a-template.
Used **sparingly**: if a screen is >5% orange, something is wrong.

### Status semantics (fixed — same meaning on every screen)

| Status | Color | Token |
|---|---|---|
| planned / pending / draft | Gray `#8B887D` | `status-neutral` |
| assigned / sent | Blue `#2563EB` | `status-info` |
| in_progress / in_transit | Amber `#D97706` | `status-active` |
| completed / paid / available | Green `#15803D` | `status-success` |
| cancelled / void / out_of_service | Gray strikethrough | `status-dead` |
| overdue / expired / violation / late | Red `#DC2626` | `status-danger` |
| in_maintenance / warning / expiring-soon | Yellow `#CA8A04` | `status-warning` |

Rule: **never color alone** — every status renders as *badge = dot/icon + label*.

## Spacing, radius, elevation

- Spacing scale: 4 / 8 / 12 / 16 / 24 / 32 / 48 (4px base grid)
- Radius: **6px** cards & inputs, **4px** badges & buttons, **0** on the map panel.
  Nothing above 8px — no pill cards, no blob shapes
- Elevation: prefer **1px borders over shadows**. Only two shadows exist:
  `shadow-drawer` (side panels) and `shadow-popover` (menus). No decorative shadows
- Table rows: 40px default (dense), 48px comfortable (user setting)

## Iconography — Lucide

**[lucide.dev](https://lucide.dev)** exclusively. Config: `size 20` (16 inline in text,
24 in nav rail), `strokeWidth 1.5`, `currentColor`. Verify names against lucide.dev
(they occasionally rename).

### Domain mapping (use consistently — one concept, one icon, everywhere)

| Concept | Lucide icon | Concept | Lucide icon |
|---|---|---|---|
| Dashboard | `gauge` | Invoice | `receipt-text` |
| Trips / loads | `route` | Payments | `banknote` |
| Trucks | `truck` | Expenses | `wallet` |
| Drivers | `contact-round` | Fuel | `fuel` |
| Clients | `building-2` | Settlements | `hand-coins` |
| Users/team | `users` | Maintenance | `wrench` |
| Dispatch board | `layout-dashboard` | Compliance | `shield-check` |
| Live map | `map` | Inspections (DVIR) | `clipboard-check` |
| Stop / waypoint | `map-pin` | Document expiry | `calendar-clock` |
| Segment / leg | `milestone` | Files / BOL / POD | `file-text` |
| Check call | `radio` | Upload POD | `camera` |
| ETA / time | `clock` | Notifications | `bell` |
| Origin→destination | `arrow-right` between labels | Reports | `chart-column` |
| Cargo | `package` | Settings | `settings-2` |
| Weight | `weight` | Search / cmd-K | `search` |
| Alert / late | `triangle-alert` | Success | `circle-check` |

Do **not** improvise new metaphors per screen (e.g. trips must never appear as
`truck` in one menu and `route` in another).

## Core components

### Status badge
`[● dot 6px] Label` — 12px/500, 4px radius, subtle tinted background of its status
color (10% opacity), colored text. The single most important component in the app.

### Route cell (signature component)
How a trip renders everywhere (tables, cards, driver app):
```
Harare ─────●───── Bulawayo        ← plain text + progress dot on a 1px line
TRP-2026-0041 · 2 segments · 439 km   ← mono ref, muted meta
```
Origin/destination always in this visual form — it becomes the product's fingerprint.

### Data table
Sticky header, 40px rows, hairline row dividers (no zebra stripes), right-aligned
numeric columns in Plex Mono, row hover = `surface-2`, row click opens **side drawer**
(not navigation) with the entity detail. Column visibility user-configurable.
Filters as compact chips above the table, never a sidebar of dropdowns.

### KPI stat
Label (12px muted, uppercase) over value (24px, 600, tabular). Optional delta with
`trending-up`/`trending-down` icon. **No sparkline unless the trend is the point.**
Max 4–5 KPIs per screen.

### Side drawer
480px right panel for all entity details and forms; full-page edit only for complex
flows (trip builder). Keeps the user's table context.

### Timeline (trip events)
Vertical line, Lucide icon per event type, timestamp in Plex Mono, actor name.
This renders `GET /trips/{id}/events` from Phase 4.

### Empty states
One Lucide icon (24px, muted), one sentence, one action button.
No illustrations, no jokes.

### Forms
Labels above fields (never floating), 13px; inputs 36px tall, 6px radius; inline
validation on blur; destructive actions require typed confirmation for cascades.

## Motion

- 120–180ms, `ease-out`, on opacity/transform only
- Drawers slide 16px + fade; status changes cross-fade the badge
- Live map markers ease to new positions (no teleporting, no bouncing)
- `prefers-reduced-motion` honored everywhere

## Accessibility baseline

- Text contrast ≥ 4.5:1 in both themes (status tints included — test them)
- Visible focus ring (2px `accent`) on all interactive elements
- Full keyboard path through dispatch board: arrow through trips, Enter opens drawer
- Touch targets ≥ 44px on driver-app screens
- All icons paired with labels or `aria-label` — icon-only buttons need tooltips
