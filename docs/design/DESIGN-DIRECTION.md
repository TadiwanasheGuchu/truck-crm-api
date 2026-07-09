# Design Direction — Truck CRM

> The aesthetic north star for every screen. Read this before opening Figma or writing CSS.
> Companion files: [DESIGN-SYSTEM.md](./DESIGN-SYSTEM.md) (tokens & components),
> [SCREENS.md](./SCREENS.md) (screen-by-screen specs).

## The one-line brief

**An operations control room, not a marketing site.** Dispatchers stare at this for
8-hour shifts. Every pixel earns its place by helping someone move a truck, chase an
invoice, or catch a problem early.

## What we are NOT building (the anti-generic rules)

These are the tells of template/AI-generated UI. All of them are banned:

- ❌ **Purple/indigo gradients** and violet-on-white SaaS hero styling — the #1 generic tell
- ❌ **Glassmorphism / frosted blur cards** scattered over blurry blob backgrounds
- ❌ **Emoji as icons** (🚚 📦 ✅) anywhere in the product UI
- ❌ **Donut-chart soup** — dashboards stuffed with decorative charts nobody reads
- ❌ **Oversized rounded everything** (24px radius cards, pill buttons everywhere)
- ❌ **Generic stock illustrations** of people high-fiving next to floating UI panels
- ❌ **Inter + default Tailwind palette untouched** — instantly recognizable as a template
- ❌ **Bouncy spring animations, shimmer effects, confetti**
- ❌ Centered single-column "landing page" layouts for what is a working tool

## What we ARE building

Inspiration anchors (study these, don't copy them):

| Source | What to take from it |
|---|---|
| [Ronas IT — Logistics & Fleet Dashboard](https://dribbble.com/shots/26849863-Logistics-Fleet-Management-Dashboard-UI) (Dribbble) | Map-as-workspace, dark ops theme, KPI restraint |
| [Truck&Co TMS](https://dribbble.com/shots/26619200-Truck-Co-TMS-Logistics-Management-Dashboard) (Dribbble) | Trip cards with route origin→destination rendering |
| [Dribbble: fleet-management tag](https://dribbble.com/tags/fleet-management) | Ongoing reference pool — check before designing any new screen |
| **Linear** (Awwwards-tier product) | Progressive disclosure: show the minimum needed for the next decision; keyboard-first; what it *leaves out* |
| **Attio** | Data tables as a first-class craft object — density without noise |
| Flight-ops / rail control screens | Status legibility at a glance, semantic color discipline |

### The personality in five words

**Industrial. Precise. Calm. Fast. Trustworthy.**

Think: well-organized freight terminal at night — high visibility markings where it
matters, everything else quiet asphalt and steel.

## Core principles

1. **The map and the table are the heroes.** Dispatch lives on a split view: live map +
   dense trip table. Everything else supports those two surfaces.
2. **Data density with hierarchy, not clutter.** 40px table rows, tabular figures,
   generous *page* margins but *tight* internal spacing. Density ≠ noise.
3. **Color = meaning, never decoration.** The UI is near-monochrome. Color appears only
   as: brand accent (one), status semantics (fixed set), and alerts. If a color doesn't
   *mean* something, it's gray.
4. **Progressive disclosure.** List → row click → side drawer with detail → full page
   only when necessary. No wall-of-widgets landing dashboards.
5. **Status is legible from 2 meters.** A dispatcher glancing at a wall monitor must
   read trip states instantly — badge shape + color + label, never color alone.
6. **Keyboard-first for the office, thumb-first for the road.** Command palette (Ctrl+K),
   row-level shortcuts in back office; huge touch targets and one-hand reach in the
   driver app views.
7. **Numbers are the product.** Rates, miles, hours, weights — always tabular-aligned,
   monospaced where scanned in columns, right-aligned, with units.

## Two surfaces, one system

| | Back office (admin, billing, fleet) | Ops board & driver app (dispatch, tracking) |
|---|---|---|
| Theme default | Light ("paper") | Dark ("night shift") |
| Density | Dense tables | Large glanceable cards + map |
| Primary input | Mouse + keyboard | Touch / glance |

Both are built from the same tokens (see [DESIGN-SYSTEM.md](./DESIGN-SYSTEM.md)) — the
dark ops theme is not a separate design, it's the same system with inverted neutrals.

## Icons

**[Lucide](https://lucide.dev) only.** One library, one stroke weight (1.5px), one size
scale. No mixing with Heroicons/Font Awesome/Material, no emoji, no custom one-off icons
until the system demands it. The full icon-to-concept mapping lives in
[DESIGN-SYSTEM.md → Iconography](./DESIGN-SYSTEM.md#iconography--lucide).

## How to use inspiration correctly

When designing a new screen: search Dribbble/Awwwards for the *pattern*
(e.g. "dispatch board", "invoice detail", "driver app trip"), collect 3–5 references,
extract the **layout and information hierarchy** — then rebuild it with **our** tokens,
type, and icons. Never lift a color scheme or visual style wholesale; that's how
products end up generic.

## Sources / further reading

- [Muzli — 50 Best Dashboard Designs 2026](https://muz.li/blog/best-dashboard-design-examples-inspirations-for-2026/)
- [SaaSFrame — High-Performance Dashboard Patterns 2026](https://www.saasframe.io/blog/the-anatomy-of-high-performance-saas-dashboard-design-2026-trends-patterns)
- [Think Design — Dashboard Do's and Don'ts 2026](https://think.design/blog/dashboard-design-in-2026-dos-and-donts/)
- [Hicron — Fleet Management Dashboard Design Guide](https://hicronsoftware.com/blog/fleet-management-dashboard-design/)
- [Awwwards](https://www.awwwards.com/) — browse "dashboard" and "web app" categories quarterly
