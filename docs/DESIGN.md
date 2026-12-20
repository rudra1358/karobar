# Design

Status: **Direction B “Counter” chosen by Rudra on 2026-12-20** (D-020). This file records design decisions and tokens. Every rule gives a reason specific to this project. Phase 1 turns the tokens below into CSS custom properties and a `/styleguide` page.

Mockups: `docs/design/mockups/` (B is the chosen one; A is kept for reference). To view them with fonts, serve the `docs` folder (browsers block font files on `file://`):

```powershell
py -3.14 -m http.server 8765 --bind 127.0.0.1 --directory docs
```

Then open <http://127.0.0.1:8765/design/mockups/b-counter/>. To regenerate them, run `py -3.14 docs/design/mockups/build_mockups.py docs/design/mockups`.

## Direction B: “Counter” (big, clear, one question at a time)

- **Feel:** white surfaces on cool grey, an ink-blue header bar, 17 px base type, 48 px controls, and a strong yellow focus ring in the GOV.UK style. It reads as a calm, trustworthy counter, not an admin dashboard.
- **Why it fits:**
  - Owners aged 35–60 and staff on cheap phones get big type, big targets and one obvious action.
  - The GOV.UK patterns are proven with non-technical users.
  - Plain language and step-by-step forms protect the "productive in 10 minutes" goal.
- **Navigation:**
  - Desktop: top bar (Home, Stock, Purchases, Tasks, Reports, Team, Settings) with a sub-navigation row.
  - Mobile: bottom bar (Home, Stock, Orders, Tasks, More), with the current item underlined, not shown by colour alone.
- **Home:**
  - Each attention item is a large tappable row (count, label, “See list”).
  - Big quick-action buttons: Stock in, Stock out, Receive goods.
  - Expected deliveries and today's tasks per person sit in plain panels.
- **Lists:**
  - A filter panel on the left on desktop (GOV.UK “filter a list” pattern). Filter chips show what's applied, with a “Clear filters” link.
  - An action link on each row where useful (“Order more”).
  - A download link under the table.
- **Forms (e.g. New purchase order):**
  - Numbered sections on one scrolling page (Supplier ✓ → Items → Delivery → Check the total).
  - Each line is a bordered block with labelled inputs.
  - A sticky bar shows the total plus “Save draft” and “Send to supplier”.
- **Watch-outs and how we handle them:**
  - **Desktop density for munims:**
    - Brief 11.2 asks for a compact option on desktop. Phase 1 adds a “Compact rows” density setting for tables (about 40 px rows instead of 50 px).
    - Keyboard flow stays: `/` for search, Enter adds the next PO line (brief 8.5).
  - **Small secondary buttons:** they use the light `--border` (1.64:1), which is below the 3:1 that WCAG 1.4.11 asks of control boundaries. In Phase 1 they get a 1 px `--ink-2` border.
  - **Primary button shadow** (`0 2px 0` darker blue): the only non-overlay shadow. It is a GOV.UK-style "pressable" cue, not decoration. Remove it if it looks off in the screenshot test.

## Shared rules (from the brief, checked in Phase 0)

| Decision | Reason |
|---|---|
| Fonts: **the Anek family** (Anek Latin, Anek Devanagari, Anek Gujarati; Ek Type, SIL OFL; D-022). All three sit under one CSS family, `"Anek"`, split by `unicode-range`. | One Indian-designed family across all three scripts, so mixed lines like `PVC પાઇપ 1 ઇંચ` don't look patched together. Each has ₹ and `tnum`. It replaced Mukta Vaani, which breaks Gujarati conjuncts (શ્રી → શ્‌રી) in every renderer tested. |
| Numbers in tables and totals: `font-variant-numeric: tabular-nums` | Default digits are proportional, so amount columns would not line up without `tnum`. Anek's `tnum` covers Western digits only. |
| Gujarati/Hindi line-height 1.7; no `text-transform` or `letter-spacing` on Indic text | Matras and conjuncts need vertical room. Letter-spacing breaks joined letters in every browser. |
| `lang` attribute on the page and on mixed-script fragments | Correct font selection and screen-reader voice. |
| Status = text + icon + colour | For example `⚠ Low` and `✕ Out of stock`. Never colour alone (WCAG 1.4.1; cheap screens wash colours out). |
| Indian grouping `₹1,25,000.00`, Western digits | From the brief; digits to be confirmed with pilot users. |
| Icons: Lucide, always with a text label | The mockups use hand-drawn approximations; Phase 1 vendors a real Lucide subset. |
| No cards except clickable or interactive groups, no gradients, no shadows except overlays (plus the primary button cue above) | Brief Section 11. |

## Tokens (draft, from the B mockup; finalised in the Phase 1 styleguide)

### Colour

| Token | Value | Use |
|---|---|---|
| `--page` | `#F1F3F5` | page background |
| `--surface` | `#FFFFFF` | panels, tables, inputs |
| `--ink` | `#0F1B27` | body text, input borders (2 px), strong rules |
| `--ink-2` | `#3C4855` | secondary text, small-button borders |
| `--muted` | `#56626E` | hints, meta text |
| `--border` | `#C3CBD3` | decorative dividers and panel outlines only |
| `--primary` | `#1D4E89` | primary buttons, links, header bar, current nav |
| `--primary-hover` | `#163D6C` | hover/active |
| `--focus` | `#FFBF47` | focus ring (3 px yellow + 6 px ink outer ring) |
| `--danger` / `--danger-bg` | `#B0261C` / `#FCE9E7` | out of stock, late, errors |
| `--warn` / `--warn-bg` | `#6E4A00` / `#FFF1C7` | low stock, warnings |
| `--ok` / `--ok-bg` | `#1E6B34` / `#E2F2E5` | done, received |

**Contrast** (WCAG 2.x, computed 2026-12-20). All text pairs pass AA:

| Pair | Ratio |
|---|---|
| ink on page | 15.65 |
| ink-2 on surface | 9.33 |
| white on primary | 8.39 |
| primary on page | 7.54 |
| warn on warn-bg | 7.06 |
| muted on surface | 6.24 |
| danger on danger-bg | 5.72 |
| ok on ok-bg | 5.63 |
| muted on page | 5.61 |
| `--border` on white | 1.64 (decorative only; see the watch-outs) |

### Type (Anek; at most 5 sizes, per the brief)

| Token | Size | Use |
|---|---|---|
| `--fs-xl` | 32 px | page title (desktop) |
| `--fs-l` | 26 px | page title (mobile), big counts |
| `--fs-m` | 20 px | section headings |
| `--fs-base` | 17 px | body, inputs, buttons |
| `--fs-s` | 15 px | hints, meta, table secondary lines |

- Weights: 400 body, 600 labels and buttons, 700 headings.
- Line-height: 1.55 for Latin, 1.7 under `:lang(gu)` and `:lang(hi)`.
- The mockup uses a few in-between sizes (13.5, 14, 16, 18, 19, 22). Phase 1 snaps them to this scale.

### Shape and spacing

- Radius `--r: 6px`; tags 4 px.
- Borders: 1 px dividers, 2 px for inputs and the secondary button.
- Controls: 48 px tall on mobile (40 px small buttons on desktop only); touch targets of 44 px or more everywhere.
- Spacing steps: 4, 8, 12, 16, 24, 32 px.
- Tables: comfortable rows ≈ 50 px (cell padding 11/14 px); compact ≈ 40 px.
- Motion: 150 ms or less; respects `prefers-reduced-motion`.

## Direction A “Khata” (not chosen, kept for reference)

Warm paper, ruled register rows, double-ruled totals, a dense desktop with keyboard hints, and a left sidebar. Ideas worth borrowing later, if the screenshot test or pilot munims ask for them:

- a totals row under list tables
- keyboard hints next to primary actions
