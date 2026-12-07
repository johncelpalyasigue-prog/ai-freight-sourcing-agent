# Design System: FreightAgent PH — China → Baesa QC Procurement Desk

## 0. Dials
VARIANCE: 6 | MOTION: 4 | DENSITY: 8

- **VARIANCE (6):** Asymmetric operational layout — weighted 2-column command grids and segmented manifest strips; zero generic 3-identical-card rows or centered marketing heroes.
- **MOTION (4):** Lightest CSS-only tier (`transform` and `opacity` only, tactile `:active` `scale-[0.98]`, subtle staggered row reveals wrapped in `prefers-reduced-motion: no-preference`). Zero heavy JS animation libraries.
- **DENSITY (8):** High-density freight manifest & procurement cockpit — hairline `1px` rules (`border-t`, `divide-y`), flat structured ledgers instead of floating card soup, and strict monospace (`JetBrains Mono` + `tabular-nums`) on every rate, score, CBM, kg, count, port, and timestamp.

## 1. Atmosphere
A quiet, disciplined maritime waybill & procurement control desk inspired by physical bills of lading and port dispatch consoles. Calm architectural paper surfaces (`#F7F7F5`), crisp hull charcoal typography (`#14171A`), hairline ledger dividers (`#E4E4E0`), and a single restrained Harbor Teal accent (`#0F6B6B`). Zero decorative glow, zero SaaS hype, zero AI-purple chrome.

## 1b. Signature element (mandatory, exactly one)
**The CN → MNL Waybill Manifest Strip** — a structural freight-corridor header and tabular manifest ledger (`GZ · SZ · YW ───▶ MNL · BAESA 1106`) pairing hairline ledger rules, indexed manifest codes (`01`, `02`, `03`), and squared container-seal stamps (`DDP`, `COD`, `STEP 4`, `LIVE`) across the product. It lives in the **data/materiality layer** and comes directly from China-to-Philippines DDP freight documentation rather than a generic SaaS component catalog.
Sustained in: Sidebar corridor header, Command Center waybill telemetry strip & pipeline ledger, Comparison Matrix manifest table, Bilingual Inbox extracted quote rail, Live Browser CDP deck, and Forwarder Drawer manifest sheet.

## 2. Palette and roles
- **Manifest Paper** (`#F7F7F5`) — primary application canvas
- **Ledger White** (`#FFFFFF`) — flat data surfaces, tables, input fields, drawers
- **Subtle Surface** (`#EFEFEC`) — recessed filter rails, table headers, secondary strips
- **Hairline Rule** (`#E2E2DC`) — structural `1px` borders and `divide-y` ledger dividers
- **Hull Charcoal** (`#14171A`) — sidebar shell, primary headings, high-contrast actions (never `#000000`)
- **Deck Slate** (`#1D2227`) — Live Browser viewport bezel and live terminal stream
- **Ink Muted** (`#555C65`) — secondary copy, column labels, timestamps
- **Harbor Teal** (`#0F6B6B`, hover `#0B5555`, tint `#EAF4F4`) — singular brand accent (`hsl(180, 75%, 24%)`, saturation < 80%): active rail indicator, primary CTAs, focus rings, corridor route connector
- **Semantic Status Only** (strictly for freight quote flags & channel state, never decorative):
  - Verified / Live (`#157347`, tint `#ECF7F1`, border `#B7DFC9`)
  - Caution / Dry-Run (`#9A5B13`, tint `#FEF8E8`, border `#F0D48A`)
  - Risk / Paused / Disqualified (`#B42318`, tint `#FEF2F2`, border `#F5B8B4`)

## 3. Typography
- **Display & UI Sans:** `Geist` (`400`, `500`, `600`, `700`) — tight tracking (`tracking-tight`) on page titles (`clamp(1.25rem, 2vw, 1.5rem)`), hierarchy via weight and ink tone rather than oversized headers
- **Body:** `Geist` (`0.875rem`–`1rem`), relaxed leading, max `65ch` on explanatory paragraphs
- **Data & Manifest Mono:** `JetBrains Mono` (`400`, `500`, `600`) with `tabular-nums` — mandatory on all numbers, rates (`USD/CBM`, `PHP/kg`), compliance scores, pipeline counts, CDP ports, phone/WhatsApp numbers, and timestamps
- **Banned:** `Inter`, any serif font in dashboard UI

## 4. Components
- **Buttons:** Tactile `:active` press (`active:scale-[0.98]`), crisp `rounded-md` corners (`6px`), minimum `36px` desktop / `44px` mobile touch height, zero outer glow, focus ring in Harbor Teal (`focus-visible:ring-2 focus-visible:ring-[#0F6B6B]/40`).
- **Containers / Ledgers:** Flat `1px solid #E2E2DC` framed sections and `border-t`/`divide-y` rows instead of heavy drop-shadow card stacks. Subtle tinted elevation only on slide-over drawers and modals.
- **Inputs & Forms:** Label strictly ABOVE input (`gap-1.5`), optional helper text below, inline error state below. Harbor Teal focus border + subtle ring. Zero floating labels.
- **Icons:** Single consistent set (`lucide-react`) with uniform `strokeWidth={1.75}`. Zero emojis in UI chrome (`📍`, `⚠`, `✅`, `❌`, `📎`, `★` replaced by Lucide icons).
- **Loaders:** Dimension-matched skeleton bars (`animate-pulse` neutral `#E6E6E0`) mirroring the real layout rows/cells. Never spinner-only page states.
- **Empty & Error States:** Explicit inline error banners with retry actions; empty states explain the exact next operational step with a direct CTA.

## 5. Layout
- CSS Grid (`grid-cols-12`, asymmetric `7/5` and `8/4` splits) over flex-math hacks.
- Container constrained to `max-w-[1400px] mx-auto` with responsive horizontal padding (`px-4 sm:px-6`).
- Full-height shell uses `min-h-[100dvh]` (never `h-screen` or `min-h-screen`).
- Clean mobile collapse `< 768px` (single column, horizontal-scroll-free shell; wide data tables contained cleanly inside `overflow-x-auto` table wrappers).

## 6. Motion
- Tier 1: CSS-only transitions (`150ms cubic-bezier(0.22, 1, 0.36, 1)`).
- Animates ONLY `transform` and `opacity` (never layout properties).
- Subtle staggered section entrance wrapped strictly inside `@media (prefers-reduced-motion: no-preference)` so content is always visible by default.

## 7. Anti-patterns (BANNED)
- NEVER use `indigo-*`, `purple-*`, `violet-*`, neon gradients, or outer button glows.
- NEVER use pure `#000000`.
- NEVER use `Inter` or serif fonts.
- NEVER render 3 or 4 identical cookie-cutter KPI/feature cards in a symmetric row.
- NEVER use emojis in interface chrome or status labels.
- NEVER use AI copy cliches ("Elevate", "Seamless", "Unleash", "Next-Gen") or the `Sparkles` icon.
- NEVER mention `"HC Warehouse"` in visible UI labels (always **`Baesa, Quezon City`**).
- NEVER use `h-screen` / `min-h-screen` or generic `"No data"` empty strings.
