# Decision log

Format: decision · options considered · reason · date · status.
Status values: **Proposed** (Claude's recommendation, waiting for Rudra), **Needs Rudra** (product, money, legal or taste: Rudra decides), **Accepted**, **Superseded**.
Evidence for each item is in `docs/research/RESEARCH_NOTES.md`.

---

## D-001 · Follow the brief's stack unless a decision below changes it
- **Status:** Accepted (brief, Section 5) · 2026-12-20

## D-002 · Python 3.14 instead of 3.13 ⚠ changes the brief
- **Options:** 3.13 (brief) · 3.14 · 3.15
- **Recommendation:** **3.14.x** (3.14.11 today).
- **Reasons:**
  - 3.13 went security-only in Oct 2026, and its last Windows installer was 3.13.17.
  - 3.14 is in bugfix support until 2030-10, and every native dependency (psycopg-binary, Pillow, argon2, cffi, greenlet) ships 3.14 wheels.
  - Django 6.1 supports 3.12–3.15.
  - 3.15 is too new: some wheels are missing.
- **Cost:** the brief changes (Section 5 table). Docker uses `python:3.14-slim-trixie`. Rudra already has 3.14 installed as the default `python`.
- **Status:** Accepted (Rudra, 2026-12-20). The brief (Section 5), CLAUDE.md and the doc commands now say 3.14.

## D-003 · Django 6.1.x now, 6.2 LTS after April 2027
- 6.1.4 today. Plan the 6.2 LTS upgrade for May 2027, after its first patch release. Note: Django moves to year-based numbering after 6.2.
- Use built-in CSP (`ContentSecurityPolicyMiddleware`, `SECURE_CSP`, nonces) and built-in template partials (`{% partialdef %}`). This means **no django-csp and no django-template-partials**.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-004 · Pinned versions (checked 2026-12-20)
Phase 1 pins these exactly in `pyproject.toml` + `uv.lock`. Each line notes the risk to re-check.

| Package | Pin | Note |
|---|---|---|
| Django | 6.1.4 | |
| psycopg[binary] | 3.3.10 | psycopg-pool 3.3.4 via `OPTIONS["pool"]` if needed |
| PostgreSQL (server) | 18.x | 19.0 is three weeks old; 18 enables DB-side `UUID7()` |
| WeasyPrint | 70.0 | pip install; Debian's apt version (62.3) is too old |
| htmx | 2.0.11 (vendored, SHA-256 recorded) | stay on 2.x (D-010) |
| argon2-cffi | 25.1.0 | |
| django-axes | 9.1.0 | login lockout (D-008) |
| django-otp | 1.8.1 | TOTP + recovery codes; works on 6.1 (used and tested in Phase 2) |
| segno | 1.6.6 | added in Phase 2: QR codes for two-step sign-in (D-030) |
| django-scopes | 2.2.0 | Django 6.1 not declared; ~80 lines, vendor it if it breaks (D-006). Imports fine on 6.1 (smoke test) |
| django-storages | 1.14.6 | no release since Apr 2025; smoke-test, or use boto3 directly |
| boto3 | 1.45.5 | |
| whitenoise | 6.12.0 | Django 6.1 support is still in "Unreleased"; smoke-test |
| phonenumbers / django-phonenumber-field | 9.0.45 / 9.1.0 | |
| openpyxl | 3.1.5 | no release since 2024; pure Python, stable |
| defusedxml | 0.7.1 | openpyxl uses it automatically to read uploaded `.xlsx` files safely (D-042); pure Python |
| Pillow | 13.0.0 | |
| gunicorn | 27.0.1 | sync workers; no async needed |
| sentry-sdk | 2.78.x | **not** 3.x yet (new major, 4 weeks old) |
| environs[django] | 15.3.0 | env-var config (django-environ lags on 6.1) |
| pytest / pytest-django / factory_boy | 9.2.0 / 4.14.0 / 3.3.3 | the last two lag on 6.1 declarations |
| playwright / pytest-playwright / axe-playwright-python | 1.66.1 / 0.10.0 / 0.1.10 | |
| ruff / pre-commit / pre-commit-hooks / pip-audit | 0.17.8 / 4.7.0 / 6.0.0 / 2.10.1 | pre-commit-hooks added in Phase 1: whitespace, private-key and large-file checks, run as local hooks through uv |
| fonttools / brotli | 4.69.1 / 1.2.1 | dev only, added in Phase 1: `tools/build_fonts.py` |
| polib | 1.2.0 | dev only, added in Phase 1: `export_translation_review` and filling draft `.po` files |
| django-debug-toolbar | 9.0.0 | dev only |
| uv | 0.14.0 | dependency manager with a lock file |
| Lucide | 1.94.0 (lucide-static) | **subset** sprite of only the icons we use (the full sprite is 646 KB) |
| Fonts | Anek Latin + Anek Devanagari + Anek Gujarati (D-022), google/fonts `ofl/` (OFL 1.1) | static weight instances, subset to woff2 per script |

- **Status:** Accepted (Rudra, 2026-12-20)

## D-005 · Project layout: the brief's Section 6.1, with two changes
1. **`apps/platform/` → `apps/operator/`.** `platform` is a Python standard-library module. Django's default app label would be `platform`, and if `apps/` ever lands on `sys.path`, our package would shadow the stdlib module. The bugs that causes are hard to trace, and renaming costs nothing now.
2. **Add `apps/gst/` as a small pure-Python module** (no models except `GstRate`): tax mode, per-line tax, the state-code table and GSTIN validation. The brief requires all GST logic in one well-tested module, and keeping it out of `purchasing` lets suppliers and settings reuse it.

Everything else stays as in the brief.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-006 · Multi-tenancy: shared schema + scoped managers + django-scopes
- **Options:**
  - shared schema with a tenant FK (brief)
  - schema-per-tenant (django-tenants)
  - django-multitenant (Citus)
  - PostgreSQL RLS
- **Recommendation:** shared schema, with every tenant model inheriting a `TenantModel` base:
  - a non-null `business` FK
  - a `for_business()` manager
  - composite indexes and unique constraints that start with `business`
- **Add django-scopes:** any query on a tenant model *outside* an active business scope raises an error instead of quietly returning every business's rows. This turns a forgotten filter from a data leak into a test failure.
- **Rejected:**
  - schema-per-tenant: one migration run per tenant, too much ops for a solo operator
  - django-multitenant: last release 2023, and it doesn't block unscoped queries
- **Status:** Accepted (Rudra, 2026-12-20)

## D-007 · PostgreSQL row-level security: not in v1, but prepared for
- Not "cheap" in v1, because of these pitfalls:
  - `set_config` must run inside the request's transaction
  - an empty setting after the transaction ends needs `NULLIF` in every policy
  - the app must not connect as the table owner or a superuser, and tests usually do, so they pass while RLS does nothing
- **Prepare now:** separate DB roles for migrations (owner) and the app (no `BYPASSRLS`). Middleware will open the transaction and set the tenant. Revisit in v1.x.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-008 · Auth: Django's built-in auth, plus django-axes and django-otp (not allauth)
- **Options:** django-allauth 65.23 · built-in auth views
- allauth *can* do phone + password without SMS, but:
  - it has no invite flow
  - password reset is email-only
  - it can't require 2FA for only some users
  - about half our requirements would be custom anyway, and we'd be fighting its flows
- **Recommendation:** built-in auth, made of:
  - a custom `User` with phone (E.164) as `USERNAME_FIELD`, an optional case-insensitive unique email, and preferred language
  - a phone-or-email authentication backend
  - django-axes for login lockout
  - a small cache-based rate limiter for reset and invite pages
  - a `PasswordResetTokenGenerator` subclass for owner-generated one-time staff setup links (shared on WhatsApp)
  - django-otp TOTP: optional for owners, required for the operator area and the Django admin
  - a 30-day "remember this device" cookie
  - "log out all devices" via a per-user session-version counter
- **Teaching value:** Rudra learns Django's auth system directly instead of a library's abstractions.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-009 · IDs: bigint primary keys + `public_id` UUIDv7 + separate share tokens
- `public_id = UUIDField(default=uuid.uuid7, unique=True)` (Python 3.14 has `uuid.uuid7`, another reason for D-002).
- UUIDv7 reveals the creation time and has only 32 random bits. Unauthenticated links, such as the WhatsApp PDF link, therefore use a separate revocable 128-bit token (`secrets.token_urlsafe(16)`), signed and with an expiry.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-010 · htmx 2.0.11 (not 4.x)
- Matches the brief. CSP-safe config:
  - `htmx.config.allowEval = false`
  - `allowScriptTags = false`
  - `includeIndicatorStyles = false`
  - `selfRequestsOnly = true` (the default)
- Send the CSRF token as `hx-headers` on `<body>`. Revisit 4.x in mid-2027, after npm makes it the default.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-011 · Concurrency patterns
- **Stock postings:**
  - `transaction.atomic`
  - `select_for_update()` on `StockLevel` rows, **locked in sorted (item, location) order** to avoid deadlocks
  - up to 3 retries on deadlock
- **Document numbers:** a `DocumentSequence` row locked in the same transaction, keyed by financial year computed in Asia/Kolkata.
- **Double submit:** a hidden idempotency key per form, stored with a unique constraint and inserted in the same transaction.
- **Tests:** concurrency tests use `TransactionTestCase` with real threads against Postgres.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-012 · Indian number formatting: our own `inr` filter
- Django has no `gu` or `en_IN` locale. `USE_THOUSAND_SEPARATOR` would put commas into years and IDs ("2,026").
- Write one tested function, `format_inr(Decimal, places)`: lakh/crore grouping, round half-up, sign handling. Use it in templates, PDFs, exports and WhatsApp text.
- Keep `USE_THOUSAND_SEPARATOR = False`.
- Gujarati needs a custom `LANG_INFO` entry and our own translation files.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-013 · Amount in words: our own module
- English (Indian system) has a clear algorithm. Gujarati and Hindi numbers 1–99 are irregular, so they need 100-word lookup tables **checked by a native speaker** before the PDF ships in those languages.
- Until then, PDFs print the amount in words in English. Rudra accepted this for the pilot (2026-12-20).
- **Status:** Accepted (Rudra, 2026-12-20)

## D-014 · Search with Gujarati/Hindi text
- pg_trgm splits Indic words at the virama, nukta and (under ICU) matras, so plain trigram similarity is unreliable.
- **Plan:**
  - create the database with the builtin `C.UTF-8` locale
  - keep a `search_text` column per searchable model: NFC-normalised, casefolded, with virama, nukta and ZWJ/ZWNJ removed, covering name, local name and code
  - match with `icontains` (always correct) and rank with `word_similarity`
  - sort with ICU collations (`gu-x-icu`, `hi-x-icu`)
  - verify with `show_trgm()` on the real Render Postgres in Phase 3
- **Status:** Accepted (Rudra, 2026-12-20)

## D-015 · Hosting: Render, Singapore, Hobby workspace
- **Recommended setup ≈ $41.80/month (≈ ₹3,850):**
  - prod: web Starter $7, Postgres `0.5c-1g` + 5 GB $20.50, 1 cron $1
  - staging: web Starter $7, Postgres `0.1c-256mb` + 1 GB $6.30
- **Excludes:** possible 18% GST or forex markup on a USD card.
- **Minimal option:** $15.50, with free staging whose DB expires every 30 days.
- **Not chosen yet:** DigitalOcean Bangalore or Lightsail Mumbai. They're cheaper and closer, but Rudra would have to run the server himself.
- PITR is 3 days on Hobby; Pro ($25/month) gives 7 days. Not needed at launch; the independent nightly encrypted `pg_dump` covers longer history.
- **Status:** Needs Rudra (budget) · 2026-12-20

## D-016 · Supporting services (all free at launch)
- **Cloudflare R2** for uploads and dump copies (10 GB free, no egress fees; presigned GET links of up to 7 days).
- **Sentry** free tier (5,000 errors/month) with PII scrubbing.
- **UptimeRobot** free tier (5-minute checks).
- **Email:** Brevo free (300/day) or Amazon SES Mumbai ($0.10 per 1,000).
- A domain is needed for SPF/DKIM (≈ ₹800–1,200/year for `.in`; **UNVERIFIED**, check the registrar).
- **Status:** Accepted (Rudra, 2026-12-20)

## D-017 · No SMS OTP in v1
- It would need DLT registration (≈ ₹5,900 + GST, plus company/GST documents) and ≈ ₹0.13–0.25 per SMS. Deferring it confirms the brief.
- Phone-only staff reset their password through the owner's one-time link.
- **Status:** Accepted (brief) · 2026-12-20

## D-018 · GST rates are data, seeded from the GST 2.0 structure
- **Seed rates:** 0, 0.1, 0.25, 1.5, 3, 5, 18, 40. The legacy 12 and 28 rows are kept but marked inactive, because old POs may reference them.
- **Tax mode:**
  - CGST + SGST (or UTGST in the 5 UTs) when the supplier's state equals the delivery location's state; otherwise IGST
  - none when GST is disabled for the business, or the supplier is unregistered or composition-scheme
- Tax is per line, rounded to 2 decimals. The optional round-off is per document.
- **A CA must confirm** the seed list and edge cases before the pilot. The CBIC PDFs couldn't be fetched.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-019 · Run the app in Docker Compose; WSL2 is required first
- WeasyPrint needs Pango, and Docker is the sane way to get it on Windows.
- Rudra installed WSL2 on 2026-12-20, and Docker Desktop now runs (29.10.2). It was proven by rendering the PDF test in `python:3.14-slim-trixie`.
- The rest of local development (ruff, unit tests) can also run natively on Windows with uv.
- **Status:** Accepted · 2026-12-20

## D-020 · Design direction
- **Options:** A “Khata” (register look, dense) · B “Counter” (big, clear, GOV.UK-style) · a blend of the two (Claude's suggestion).
- **Decision: Direction B “Counter”**, chosen by Rudra.
- **Follow-ups for Phase 1:**
  - a compact table density option on desktop (brief 11.2)
  - darker borders on small secondary buttons (WCAG 1.4.11)
  - type sizes snapped to a 5-step scale
- Tokens are in `docs/DESIGN.md`.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-021 · Digits and fonts
- Western digits 0–9 in all languages. The fonts' `tnum` only covers Western digits, so Gujarati and Devanagari digits wouldn't line up in tables.
- Use `font-variant-numeric: tabular-nums` for every number column.
- **Status:** Accepted (Rudra, 2026-12-20); still to check with pilot users

## D-022 · Fonts: switch from Mukta / Mukta Vaani to Anek Gujarati + Anek Devanagari ⚠ changes the brief
- **Problem:** **Mukta Vaani breaks Gujarati conjuncts.** શ્રી renders as શ્‌રી, and ક્ષ, જ્ઞ, દ્ર and સ્ટોક break the same way.
  - It fails identically in WeasyPrint on Windows, WeasyPrint on Linux (the production setup) and Chromium, so the fault is the font file (Google Fonts build 2.538).
  - Gujarati is a primary language for the pilots, so this rules it out.
- **Options tested** (`docs/research/RESEARCH_NOTES.md` Part E):
  1. **Anek Gujarati + Anek Devanagari** (Ek Type, the same foundry as Mukta): correct shaping, ₹, `tnum`, Latin included. Variable fonts.
  2. Mukta for Latin and Hindi + Anek Gujarati for Gujarati only: works, but the brief's "one design family" goes away.
  3. Hind Vadodara + Hind (Indian Type Foundry): correct shaping and static files, but **no `tnum`**.
  4. Noto Sans Gujarati + Noto Sans Devanagari: correct and very complete coverage, but **no `tnum`**, and it is the default look of many apps.
- **Decision: option 1, the full Anek family.** It keeps the brief's intent: one Indian-designed family across all three scripts, from the foundry the brief chose, and it has tabular numbers.
  - **Anek Latin** (it exists separately and has ₹ and `tnum`) for Latin text.
  - **Anek Devanagari** for Hindi.
  - **Anek Gujarati** for Gujarati.
  - All three are declared under one CSS family, `"Anek"`, and split by `unicode-range` (Devanagari U+0900–097F, U+A8E0–A8FF; Gujarati U+0A80–0AFF; plus ZWJ/ZWNJ and U+25CC). Each page then downloads only the scripts it uses.
- **Cost:**
  - The variable files are large (Latin 0.4 MB, Gujarati 1.6 MB, Devanagari 2.2 MB). Phase 1 generates static instances with fontTools `varLib.instancer` and subsets them to woff2. **Phase 1 update:** three weights, 400 / 600 / 700, not two, because `docs/DESIGN.md` uses 700 for headings (`tools/build_fonts.py`).
  - Static instances are also needed because WeasyPrint ignores `font-weight` ranges.
  - Phase 1 re-runs `po-test.html` in Docker with the final static files.
- **Phase 1 re-run result (2026-12-20):** `docs/research/weasyprint-test/po-test-anek-families.html` → `po-test-anek-families-linux.pdf`. Correct after two fixes; both matter for the Phase 4 PDFs:
  1. **PDF CSS needs one family name per script** (`"Anek Latin", "Anek Gujarati", "Anek Devanagari"`). With the browser setup (one `"Anek"` family split by `unicode-range`), WeasyPrint 70 embedded the wrong file and printed wrong glyphs for Latin and Hindi (digits shifted by one: 0713 printed as 1824). Browsers are fine with the single family, so `static/css/fonts.css` keeps it.
  2. **The Indic files also hold the space, digits, basic punctuation and ₹** (`INDIC_EXTRAS` in `tools/build_fonts.py`), without adding them to the CSS `unicode-range`. WeasyPrint shapes a whole Gujarati run, spaces included, with one file; without them every space printed as a box. Cost: about +6 KB per Gujarati file and +10 KB per Devanagari file; English pages still download neither.
  - `tests/test_dependencies.py::test_pdf_with_our_fonts_has_no_missing_glyphs` guards both.
- **Brief changed:** Section 5 (Fonts row) and Section 11.2 (Typography), on 2026-12-20, with Rudra's approval.
- **Files:**
  - Fonts and licence: `docs/design/fonts/` (`OFL-anek.txt`).
  - The Mukta files were moved to `docs/research/weasyprint-test/candidate-fonts/` (research only).
  - The mockups use Anek throughout.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-023 · Desktop navigation: a top bar, not a left sidebar ⚠ changes the brief
- **Options:** the brief's left sidebar with text labels · the top bar from mockup Direction B.
- **Decision: top bar** (Rudra, 2026-12-20). Seven sections fit in one row at 1280 px; a sub-nav row under it holds a section's own pages. Mobile keeps the bottom bar (Home, Stock, Orders, Tasks, More).
- **Why:** it is what Rudra approved in the Direction B mockup, and it leaves the full width for tables.
- **Brief changed:** Section 10 (navigation) and the Phase 1 line in Section 16, on 2026-12-20, with Rudra's approval.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-024 · Development workflow: app, database and tests in Docker Compose; tooling native
- **Docker Compose** runs Postgres 18, the one-shot `migrate` service (compiles translations, migrates as the owner role) and `web` (runserver as the app role). All tests, including Playwright, run in the `web` image, the same one CI uses.
- **Native on Windows through uv:** ruff, pre-commit, `uv lock`, pip-audit, the font build. Fast, and nothing there needs Pango or Postgres.
- **CI** (`.github/workflows/ci.yml`) runs the same Compose stack, plus a native lint job and a production image build. Actions are pinned to commit SHAs; Dependabot updates them weekly with uv, Docker and Compose images.
- **Why:** one environment for everything that touches WeasyPrint or Postgres (D-019), without slowing down linting.
- **Status:** Accepted (Claude, inside the approved Phase 1 plan, 2026-12-20)

## D-025 · The language choice is a cookie, not a URL prefix
- **Options:** `/gu/items/` style URL prefixes (`i18n_patterns`) · a cookie set by Django's `set_language` view.
- **Decision: cookie** (one year, `SameSite=Lax`, `HttpOnly`, `Secure` in production). The same link works for everyone, which matters for links shared on WhatsApp between people who read different languages. From Phase 2 the choice is also saved on the User and applied at login.
- **Cost:** search engines see only one language; that doesn't matter for a signed-in business app.
- **Status:** Accepted (Claude, inside the approved Phase 1 plan, 2026-12-20)

## D-026 · Onboarding: the operator creates businesses and owner invites (no public sign-up)
- **Options** (brief 8.1): Rudra creates a business and an owner invite in the operator area · a public "Request access" form that creates a pending business for Rudra to approve.
- **Decision: operator invites only** (Rudra, 2026-12-20, Phase 2 plan). A request-access form can come later if pilots need it; `Business.status` already has `pending` for it.
- **Status:** Accepted (Rudra, 2026-12-20)

## D-027 · First-login setup: "units" and "add items" join in Phase 3 ⚠ changes the brief
- The brief's setup (8.1) has four steps: details + GST, language **and units**, **add items**, invite the team. Units and items don't exist until Phase 3.
- **Phase 2 builds three steps:** details + GST, language, invite the team. The step list lives in one place (`apps/businesses/setup.py`, `STEPS`), so Phase 3 adds "units" to the language step and an "add items" step before the team step. Owners who finished setup before Phase 3 see the new steps on the Home checklist.
- **Brief changed:** Section 8.1 (first-login setup) and the Phase 3 line in Section 16, on 2026-12-21, with Rudra's approval.
- **Status:** Accepted (Rudra, 2026-12-21)

## D-028 · Security numbers
| What | Value | Where |
|---|---|---|
| Wrong passwords before a pause | 5 per (number, IP), then 15 minutes | `AXES_*` in `config/settings/base.py` |
| "Remember this device" | 30 days; otherwise the session ends when the browser closes | `SESSION_COOKIE_AGE` |
| Invite links | 7 days, one use, only for the invited mobile number | `apps/businesses/invites.py` |
| Password links (emailed, or made on the Team page) | 72 hours, one use, dead after "log out other devices" | `PASSWORD_RESET_TIMEOUT`, `apps/accounts/tokens.py` |
| Rate limits (per 15 minutes) | sign-in page 30 per IP; forgot password 5 per IP; password-link and invite pages 30 per IP; two-step code 10 and change password 10 per person | `@ratelimit` in the views |
| "Last active" | updated at most every 5 minutes | `LAST_SEEN_EVERY` |
| Recovery codes | 10, each works once | `apps/accounts/two_factor.py` |
- All are guesses for pilots, easy to change, and each has a test.
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20)

## D-029 · Rate-limit counts live in Django's DatabaseCache
- **Options:** local memory (per process) · Redis · the database.
- **Decision: DatabaseCache** (`django_cache` table; the `migrate` service runs `createcachetable`). Every gunicorn worker sees the same counts, and there is no new service to run or pay for (D-016). Tests use local memory.
- **Revisit** if the cache table becomes a hot spot; Redis would then be one settings change.
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20)

## D-030 · QR codes for two-step sign-in: segno 1.6.6
- The setup page shows the authenticator QR code as inline SVG, made on the server. segno is pure Python with no dependencies and no network access. Added to the D-004 table.
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20)

## D-031 · Email: Django 6.1's `MAILERS` setting, configured from `EMAIL_*` variables
- Django 6.1 deprecates `EMAIL_BACKEND` and `EMAIL_HOST`-style settings in favour of `MAILERS`. Development prints emails to the console (`docker compose logs web`); tests keep them in memory; production uses SMTP with `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` and `DJANGO_DEFAULT_FROM_EMAIL` from the environment (not a single `EMAIL_URL`, which the plan named: Django 6.1's per-mailer `OPTIONS` read more clearly as separate values).
- Until a provider is chosen (Phase 8, D-016), sending fails. "Forgot your password?" still shows its usual "if an account uses this email, we have sent a link" page, so it never reveals which emails have accounts, and the log records only the error type. The page also tells people without email to ask their owner for a sign-in link from the Team page, which needs no email.
- Emailed links and Team page links are the same kind of link (72 hours, D-028).
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20)

## D-032 · Invites belong to one mobile number
- An invite can only be accepted by the number it was sent to: a new person signs up with that number, and someone signed in with a different number is asked to sign out first. A forwarded link is useless to anyone else.
- Inviting a number that is already an active member is refused with a message ("already in your team"). Inviting a number that has a pending invite cancels the old link and makes a new one, so there is only ever one live link per person.
- Pending invites count toward the business's member limit.
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20)

## D-033 · Team page sign-in links: not for owners, operator staff, or people in another business
- An owner can make a one-time link for a staff member to choose a new password (brief 8.1, D-017). Whoever holds that link can take over the account.
- **Refused when the person:** is an Owner (they use email reset); is operator staff or a superuser; or **is also a member of another business**. Without the last rule, the owner of business A could take over an account that also opens business B. Those people reset their own password by email, or ask Rudra.
- Every link made is recorded in Activity.
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20). Tell Rudra.

## D-034 · The Django admin moves to a secret address
- `DJANGO_ADMIN_URL` (required in production, must end with `/`, must not be `admin/`; startup fails otherwise). Development keeps `admin/`. Only active operator staff who have passed two-step sign-in can use it, through our own sign-in page. Day-to-day operator work happens in `/operator/`, not the admin.
- The production image build sets a throwaway value, because `collectstatic` loads the settings.
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20)

## D-035 · Our own `makemessages`: no fuzzy guesses
- `apps/core/management/commands/makemessages.py` wraps Django's command. It turns off gettext's fuzzy matching (which guessed "legal name" from "full name" and "address" from "email address") and always skips `.venv`, `docs`, `staticfiles`, `tools` and `test-results`. New strings arrive empty, which is easy to find; a wrong guess isn't.
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20)

## D-036 · Wording and form choices for sign-in
- **"Two-step sign-in"**, not "2FA" or "TOTP", everywhere a person reads it (glossary row `two_step`).
- **One password field with Show**, not "type it twice": the Show button lets people check what they typed, and a second field doubles the typing on a phone.
- **Status:** Accepted (Claude, inside the approved Phase 2 plan, 2026-12-20)

## D-037 · Phase 3 scope: item photos in Phase 5; preferred supplier and supplier import in Phase 4
- **Item photos** need a private upload path: resize, strip EXIF/GPS, and serve only to members of that business. Phase 5 needs exactly that for task photos, so it's built once, there, and the item photo field arrives with it.
- **Preferred supplier** (an Item field) and **supplier import** need the Supplier model, which arrives in Phase 4.
- **Status:** Accepted (Rudra, 2026-12-22, Phase 3 plan)

## D-038 · Who manages units, categories and locations
- **Units and categories:** `items.manage` (Owner and Manager by default). Managers add items, and they need a new category or unit while doing it. The brief lists them under Settings (8.9); the Settings area links to them.
- **Locations** and **"Allow stock below zero"**: `settings.manage` (Owner only), as in the brief.
- **Status:** Accepted (Rudra, 2026-12-22, Phase 3 plan)

## D-039 · Average cost: formula, precision, and reversals
- **Weighted average per item, across all locations.** For stock coming in with a cost: `new = (Q × A + q × c) ÷ (Q + q)`, where Q and A are the quantity and average before, and q and c are what came in. If Q ≤ 0 (nothing in stock, or below zero), `new = c`: the old average describes stock that isn't there.
- Stock in **without** a cost leaves the average unchanged. Stock **out** records the current average as its unit cost, so wastage and stock value can be reported later.
- **Undoing an "in"** takes it back out at its own cost (`(Q × A − q × c) ÷ (Q − q)`) when stock stays above zero; otherwise the average stays as it is. **Undoing a stock out** puts it back at the cost it left with (the formula above, as an "in"). Undoing a transfer or a count correction leaves the average alone, like the original did.
- Stored as Decimal(14,2), rounded half-up, like all money (CLAUDE.md).
- **Status:** Accepted (Rudra, 2026-12-22, Phase 3 plan)

## D-040 · Stock movements are protected by the database, and each posting is one Activity entry
- `StockMovement.save()` and `delete()` refuse changes, and a PostgreSQL trigger blocks `UPDATE` and `DELETE` on the table for every role. Mistakes are fixed with a reversing movement ("Undo this entry"), which can happen only once per movement.
- One action (a stock in, a transfer with its two rows, an import) writes **one** Activity log entry. The movements themselves are the detailed ledger.
- **Status:** Accepted (Rudra, 2026-12-22, Phase 3 plan)

## D-041 · Smaller Phase 3 choices
- **Categories are one level deep:** a category can have a parent, but a parent can't have one. Shops rarely need more, and deep trees are hard on a phone.
- **System units** keep a `system_key` and show a translated name (like system roles); owners can add their own units and archive the ones they don't use.
- **Low stock** means the item's total quantity is at or below its reorder level, and the reorder level is above zero. **Out of stock** means zero or less.
- **Double submit:** the guard table is called `SubmittedForm` (D-011's "idempotency key"); `apps/businesses/idempotency.py`.
- **D-014's `show_trgm()` check** on Render's PostgreSQL moves to Phase 8, when Render exists. Phase 3 checks it on the local PostgreSQL 18.
- **Status:** Accepted (Rudra, 2026-12-22, Phase 3 plan)

## D-042 · Import: good rows in, bad rows skipped, file not kept
- Accepts `.xlsx` and `.csv`, up to 5 MB and 2,000 rows. The template has English, Gujarati or Hindi column headers; any of the three is recognised on upload.
- The preview lists every bad row with a plain reason. Confirming adds the good rows and skips the bad ones; the button says how many of each, and the bad rows can be downloaded to fix and upload again. An item whose name or code already exists is a bad row (no updating through import in v1).
- The uploaded file isn't stored: the parsed rows and errors are kept on the `ImportJob` as JSON until it's confirmed or cancelled. No file storage is needed before Phase 5.
- **defusedxml** becomes a runtime dependency, so openpyxl reads `.xlsx` files (zipped XML) with protection against XML attacks.
- **Status:** Accepted (Rudra, 2026-12-22, Phase 3 plan)

## D-043 · pip-audit ignores CVE-2026-137940 (Pillow ImageMath) until a fix ships
- Pillow 13.0.0, the newest release on 2026-12-22, has no fixed version yet. The flaw crashes the process when `ImageMath` divides or takes the modulo of a crafted 32-bit TIFF image by −1.
- We never call `ImageMath` (Pillow is used by WeasyPrint for PDFs, and since Phase 4 step 7 to clean uploaded photos, where it opens only JPEG, PNG and WebP). So CI and the local command ignore this one ID: `pip-audit --ignore-vuln CVE-2026-137940`.
- **Remove the flag** as soon as Pillow publishes a fix (Dependabot will open the update), and before the first deploy at the latest.
- **Status:** Accepted (Claude, 2026-12-22); confirmed by Rudra in the Phase 3 review, 2026-12-22.

## D-044 · When an item counts as "Low" or "Out of stock"; adding an item with its stock
- **Out of stock:** the item's total across all locations is 0 or less. This includes an item that has never had stock, so a newly added item without opening stock shows in the "Low or out of stock" filter.
- **Low:** a reorder level is set (more than 0) and the total is at or below it. With no reorder level, an item is never "Low".
- The reorder level is for the whole business, so Low and Out of stock always use the total. When the list is filtered to one location, the In stock column shows that location's quantity, but the tag still reflects the total.
- **Adding an item** can record how many are in stock today ("In stock now"). It's saved as opening stock at the main location, valued at the usual purchase price if one is given, in the same transaction as the item. The box is shown only to people who may record stock (`stock.adjust`).
- **Archiving an item that still has stock** is allowed: it leaves the list and the forms, its stock stays in the ledger, and restoring brings it back as it was. Reports (Phase 7) decide whether to count archived stock.
- Number boxes accept "1,25,000", "₹ 395.50" and Gujarati or Devanagari digits (`apps/core/forms.NumberField`).
- **Status:** Accepted (Claude, 2026-12-22, Phase 3 step 5); confirmed by Rudra in the Phase 3 review, 2026-12-22.

## D-045 · How the stock pages work
- Stock in, Stock out, Correct count and Move stock each need an item. From the item's page the item comes with the link; from Home's quick actions the page first asks "Which item?" (a search whose results update as you type with htmx, and that still works as a plain form without JavaScript).
- With one location, no page asks where (D-041); the form fills in the only location.
- **Correct count** asks for the location first (with several), then shows "The app shows 14 pcs" and takes the counted figure. If stock changed in the meantime, the page shows the new figure and keeps what was typed, instead of saving a difference worked out from the old one.
- **Undo** (people with `stock.count`) asks for confirmation and an optional reason, then adds cancelling entries (D-040). An undo can't be undone, an entry is undone once, and a transfer is undone whole.
- After each entry the message says what was recorded and what is in stock now ("Recorded 10 pcs in. In stock now: 24 pcs.").
- A stock call made inside another transaction (Phase 4's receiving) gets its own savepoint, so a refused entry leaves nothing behind, not even its form key.
- **Status:** Accepted (Claude, 2026-12-22, Phase 3 step 6); confirmed by Rudra in the Phase 3 review, 2026-12-22.

## D-046 · Downloading the items list
- **Excel (.xlsx) and CSV**, from links under the items list. The file has the list's filters and search, all pages, and the same columns the person may see on the page: no quantities without `stock.view`, no prices or values without `prices.purchase.view`.
- Column headers are in the reader's language; the import (step 8) recognises headers in all three languages.
- Numbers are plain numbers (no ₹, no commas) so they can be added up; Excel cells get number formats.
- **Formula safety:** text starting with `=`, `+`, `-`, `@`, a tab or a line break gets a leading apostrophe in CSV, and is stored as text (never a formula) in Excel.
- CSV is UTF-8 with a byte-order mark, so Excel shows Gujarati and Hindi correctly.
- **Status:** Accepted (Claude, 2026-12-22, Phase 3 step 7); confirmed by Rudra in the Phase 3 review, 2026-12-22.

## D-047 · Importing items and opening stock
- **Two kinds of import**, each with its own Excel template: *new items* (with an optional "In stock now" column that becomes opening stock at the main location, at the purchase price), and *opening stock* for items already in the list (by code or name, at any location, with an optional cost per unit). Importing needs `items.manage`; opening stock also needs `stock.adjust`.
- **Upload, check, then add.** The file is read and every row checked; nothing is saved but an `ImportJob` holding each row's text, checked values and problems (the file itself isn't kept). The preview lists rows with problems in plain words ("Unit: “kgs” isn't one of your units. Use one of: …") and the rows to add. Confirm adds the good rows and skips the bad ones; the bad rows download as Excel with a Problem column, to fix and upload again.
- **Limits:** .xlsx or .csv only, up to 5 MB and 2,000 rows. CSV must be UTF-8 (a byte-order mark is fine; comma, semicolon or tab). Excel is read in read-only mode with defusedxml installed, so XML entity tricks are refused.
- **Column names** are recognised in English, Gujarati and Hindi, ignoring case and a trailing `*`; unknown columns are ignored and listed. Units match by name or short name in any of the three languages.
- **New categories:** a category name that doesn't exist yet is added as a new top-level category (the preview lists them first). An archived category is refused, so it isn't silently brought back.
- **Duplicates:** an item name or code already in use (also by an archived item), or repeated in the file, is a problem on that row. Opening stock refuses the same item and location twice in one file.
- **Runs once:** the job row is locked, so a second tap on Confirm adds nothing. Each row is added in its own savepoint: a row that fails at that moment (someone added the same item after the preview) is skipped with "Not added: …", without undoing the others.
- **Language of row problems:** they are written in the uploader's language when the file is checked, and saved with the job; someone reading the preview in another language sees them in the uploader's language. Column names, buttons and counts follow the reader.
- **Audit:** one "Imported items from items.xlsx" event with rows added and skipped, plus the usual event for each item and each opening stock entry.
- **Status:** Accepted (Claude, 2026-12-22, Phase 3 step 8); confirmed by Rudra in the Phase 3 review, 2026-12-22.

## D-048 · Units and items in first-login setup
- The wizard now has four steps: business details → **language and units** → **add your items** → invite your team. Every step can still be skipped or left for later (D-027).
- **Units:** all standard units start ticked. Unticked ones are archived, not deleted, and can be brought back from this step or the Units page. At least one must stay ticked. An item that already uses an unticked unit keeps it.
- **Add your items:** up to five rows of name, unit and "In stock now", all added together or none (a row with a problem shows it and nothing is saved). A double tap adds them once. A link offers the Excel import instead; once the business has any item, the step counts as done and the wizard moves on.
- **Checklist:** "Choose the language and the units you use" counts as done only after units were chosen, so owners who finished setup before Phase 3, and owners who set the language on the Settings page, still see it. "Add the items you keep in stock" is done as soon as the business has an item, however it was added.
- **Status:** Accepted (Claude, 2026-12-22, Phase 3 step 9); confirmed by Rudra in the Phase 3 review, 2026-12-22.

## D-049 · Phase 4 scope choices
- **Bill or challan photo** on goods receipts is built in Phase 4, with one private upload path (size and type checked, images re-saved without location data, served only to signed-in members with permission). Phase 5 task photos reuse it.
- **Discounts** are per line only (a percentage). There is no whole-order discount, so tax stays exact per line.
- **Shared PDF links** work for 30 days. The owner can turn a link off sooner, and sending a new revision turns off the old revision's links.
- **A wrong goods receipt** is fixed with **Undo receipt**: cancelling stock entries (D-040), the order's received quantities go back, and the Activity log keeps both. Nothing is edited or deleted.
- **Status:** Accepted (Rudra, 2026-12-22, Phase 4 plan).

## D-050 · How GST is worked out on purchase orders
- All GST arithmetic is in `apps/gst/tax.py`: plain functions on `Decimal`, rounded half-up.
- **No GST** when the business isn't GST registered, or the supplier is unregistered or under the composition scheme.
- **Which GST** compares the supplier's state with the delivery state (the delivery location's own state, or the business's): same state → CGST + SGST; same union territory without a legislature (Chandigarh, Ladakh, Lakshadweep, Andaman and Nicobar, Dadra and Nagar Haveli and Daman and Diu) → CGST + UTGST; different states → IGST.
- **Assumption, to check with a CA:** "Other Territory" (code 97) on either side is treated as IGST. If a supplier's state is unknown, the whole rate is shown as IGST (the total is the same either way).
- **Per line:** gross = quantity × rate, rounded to paise; discount = gross × discount %, rounded; taxable = gross − discount. CGST and SGST are each rounded on the line, so they are always equal; IGST is rounded on the line. The order totals are sums of the rounded lines (brief 6.6).
- **Round off** (on by default, a Settings choice) rounds the grand total to the nearest rupee, half-up, shown as its own line between −₹0.50 and +₹0.50.
- **Tax by rate:** the PDF lists taxable value and tax per GST rate.
- **Amount in words** uses the Indian system (thousand, lakh, crore; "Two Thousand Crore" above 99 crore): "Rupees One Lakh Twenty Five Thousand and Fifty Paise Only". English in every language until native review of number words (D-013).
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 1); the code-97 rule needs Rudra's or a CA's check.

## D-051 · Purchase order settings and numbers
- On the Settings page (owner, `settings.manage`): start of PO numbers (default `PO`), start of goods receipt numbers (default `GRN`), approval limit (empty = no approval), allow receiving more than ordered (off), round totals to the rupee (on), and terms printed on every PO.
- Prefixes are up to 10 letters, digits or dashes, saved in capitals. No `/`, which separates the parts of a number.
- Numbers are `PO/2026-27/0001`: prefix, financial year, at least four digits, counted per business, per kind and per financial year. The year follows `Business.financial_year_start_month` (April); a business whose year starts in January gets `PO/2027/0001`. Changing the prefix affects only numbers given out afterwards.
- A location can have its own state (blank = the business's state); it decides the GST on orders delivered there.
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 1).

## D-052 · Suppliers
- **Who:** `suppliers.view` sees the list and pages; `suppliers.manage` adds, changes, archives, restores and imports. The amount due is shown only with `payments.view`. Staff see no suppliers.
- **GST:** "GST registered", "Composition scheme (charges no GST)" or "Not GST registered". The first two need a valid GSTIN (format and check character). If no state is chosen, the GSTIN's state is used. A state that differs from the GSTIN's is saved, with a warning after saving and on the supplier's page (brief 8.4): GST on orders follows the state chosen. The PAN is filled in from the GSTIN; a typed PAN that doesn't match it is refused.
- **Names** are unique per business, ignoring case and extra spaces, archived suppliers included ("Restore it, or choose another name").
- **Opening balance:** "Amount you owed them when you started", from the old books. It may be negative (they owed you). It is the start of the amount due; goods received and payments come in steps 7 and 8.
- **Usual supplier** on an item (`Item.preferred_supplier`), for reordering from low stock. The box is shown only to people who may see suppliers.
- **Import:** the items import engine now has a list of kinds (`apps/inventory/importing.kinds()`); suppliers are a third kind with their own pages under `/suppliers/import/` and `suppliers.manage`. A job from one place is 404 in the other. Columns: name (needed), contact, phone, WhatsApp, email, GSTIN, state (its name in any of the three languages, or its code), city, address, PIN, payment days, amount owed at the start, notes. A GSTIN makes the supplier "GST registered"; a composition supplier is changed on their page afterwards.
- **Until purchase orders exist** (step 4), the Suppliers list is reached from the More page; then it joins the Purchases section.
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 2).

## D-053 · Purchase order life and numbers
- **Statuses:** Draft → (Waiting for approval → Approved) → Sent → Partly received → Received; or Cancelled, or Closed short. Shown as text + icon + colour.
- **Number when first placed:** a draft has no number ("Draft order"). The number is taken when the order is first sent for approval or sent to the supplier, so drafts that are thrown away leave no gaps. A numbered order that is sent back keeps its number; numbers are never given back.
- **Only an unnumbered draft can be deleted** (lines go with it; audited). Anything numbered is cancelled instead.
- **Approval:** with a limit set, an order whose grand total is at or above it needs someone with `purchasing.po.approve` before it goes out. The approver sends their own orders straight out. "Send back" needs a reason and returns the order to Draft. Changing an order that is waiting or approved returns it to Draft, and the approval is cleared.
- **What was sent is kept:** at sending, the order stores a snapshot (business, supplier, delivery address, lines, totals, terms). The PDF and share link use it, so editing the supplier later doesn't change a sent order.
- **Revisions:** changing a sent or partly received order keeps the old snapshot as a revision (number, reason, who and when), adds 1 to the revision number, and takes a new snapshot; old share links are turned off (step 6). The supplier can't change on a sent order (cancel and make a new one). A line can't go below what already came, and a line with goods received can't be removed or change its item. Someone who can't approve can't raise a sent order to the limit or above.
- **Cancel** needs a reason and only works if nothing was received. **Close short** ("the rest won't come") needs a reason and only works on a partly received order.
- **Lines:** at most 200. Quantities in whole-number units (pieces, bags, boxes) must be whole. The GST rate defaults to the item's; a line may use any rate in use now, or keep the rate it already had. The rate filled in for a new line is the last rate the item was ordered at on a placed order, else its usual purchase price.
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 3).

## D-054 · Purchase order pages
- **Pages** (`/orders/`, Purchases section with an Orders / Suppliers sub-navigation): the list, a new order, change, the order's page, and pages for send back, cancel and close short (each asks for a reason). Every URL is in the isolation harness.
- **The list** shows open orders by default (waiting for approval, approved, sent, partly received), with Drafts, Finished and All as filters, search by order number or supplier, and `?supplier=` from a supplier's page. Someone who can approve sees "N orders are waiting for your approval" at the top.
- **A new order starts with the supplier** (search, brief 8.5), then one page with numbered steps: Supplier ✓, items, delivery, check the total (the "Counter" mockup). Each line is a bordered block showing stock in hand and the last rate; the rate is filled in from it. Discount and GST sit under "Discount and GST". A sticky bar shows the total with "Save draft" and "Send to supplier" (or "Send for approval" when the total needs it).
- **Live totals** come from the server (htmx posts the form; `editor.work_out` uses the one GST module), so what is shown is what is saved. The form also works without JavaScript: Find, Add, Remove and Enter are ordinary buttons that send the page back.
- **Keyboard (desktop):** Enter in a line's box moves to "Add an item"; Enter there adds the first item found.
- **"Send to supplier" marks the order as sent** and gives it its number. Sharing the PDF (Web Share, WhatsApp link) comes on the order's page in step 6.
- **Changing the supplier of a draft** goes back to the supplier search; changes to the lines that weren't saved yet are lost (the page says "Change" next to the supplier, not next to the lines). A sent order can't change supplier (D-053).
- **Prices on orders:** anyone who can see purchase orders (`purchasing.po.view`) sees their rates and totals; an order is a priced document. To keep prices from someone, don't give them purchase orders. Staff receive goods without prices (step 7). Confirmed by Rudra, 2026-12-22.
- **A draft that was never sent** can only be deleted, not cancelled.
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 4); prices on orders confirmed by Rudra the same day.

## D-055 · The purchase order PDF
- **Made by WeasyPrint** from `templates/purchasing/po_pdf.html` (`apps/purchasing/pdf.py`), A4, in the order's own language whatever the reader's language is. A sent order prints its snapshot (D-053); an unsent one prints as it is now with a "DRAFT: not sent to the supplier" banner on every page; a cancelled one has "CANCELLED: do not supply".
- **Contents (brief 8.5):** business name, address, state, GSTIN, phone and email; supplier and its GSTIN; delivery address; number, date, expected date, revision; lines (S.No., item with its local name under it, HSN, quantity, unit, rate, discount when any line has one, taxable value, GST %, tax, total; no tax columns when no GST applies); tax by rate (CGST + SGST or UTGST, or IGST); totals with round off; amount in words (English only until native review, D-013); notes and terms; "Tax shown is an estimate…"; "For {business}" and "Authorised signatory"; "Page X of Y" and the order number in the footer. Column headings repeat on each page.
- **No logo yet:** the template has a logo slot, filled when uploads exist (step 7 builds private uploads; the logo setting joins them).
- **Fonts and network:** one family name per script, as D-022's PDF test found. A URL fetcher hands WeasyPrint only our nine Anek font files; any other address (typed into a note, say) is refused, so making a PDF never touches the network. Typed text is escaped like any page.
- **Getting it:** "Download PDF" and "Open PDF to print" (the browser's PDF viewer prints) on the order's page, for anyone with `purchasing.po.view`. The response is never cached (it holds prices). File name: the order number with `/` as `-` (`PO-2026-27-0001.pdf`), or `draft-order.pdf`.
- **Checked as images:** `poppler-utils` is installed in the dev image only (CI uses it; production doesn't). Tests read the PDF's text with `pdftotext` and save the first page of each language as `test-results/screenshots/po-pdf-{en,gu,hi}.png` to look at.
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 5).

## D-056 · Sharing a purchase order
- **Two ways, on a sent (or partly received) order's page:** "Share PDF" hands the file to the phone's share menu (Web Share API; shown only where the browser can share files), and "Make a link for WhatsApp" makes a link to the PDF with a ready message (wa.me), or to copy. Without a saved number, WhatsApp asks who to send it to. Download and print stay as they were (D-055).
- **Mark as sent first, then share:** the PDF needs its number, so the send panel now says that marking comes first. Drafts and finished orders can't be shared.
- **The link** is `/p/<token>/`. The token is the link's public ID plus a signature made with `SECRET_KEY`. Unlike invites, nothing is hashed in the database: the row only holds the expiry and whether it was turned off, so the page can show the same link again, and a copy of the database gives no working links. Changing `SECRET_KEY` without listing the old one in `SECRET_KEY_FALLBACKS` breaks every link already sent.
- **One working link per order** (a database constraint), for 30 days (D-049). The page and the message give the last whole day it works. It stops at once when someone turns it off, or when the order is revised, cancelled or closed short. While a business is paused its links don't open. A received order keeps its link until it expires, and it can still be turned off.
- **Who:** anyone with `purchasing.po.view` can make a link or turn it off (they can already download the PDF). Both are in the activity log; opening a link isn't recorded.
- **Opening it** needs no sign-in and shows the PDF with its prices. A made-up, expired or turned-off link gives the same 404 page, which names no business. Search engines are told not to index it, it is never cached, and one IP address may open 60 in 15 minutes.
- **Logs:** Django logs the path of a failed page, which would have put link tokens in the log. `HideLinkTokensFilter` cuts them out for PDF links, and for the invite and new-password links from Phase 2. The production web server's access log prints paths too, so it got the same treatment in step 7 (`config/gunicorn_logger.py`, set in the Dockerfile).
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 6).

## D-057 · Receiving goods, the supplier's bill, and private uploads
- **Pages** (`/receive/`, `/receipts/`): orders waiting for goods (expected first at the top, late ones marked), receive an order, goods without an order, the list of receipts, a receipt, its bill, Undo receipt. "Receive goods" is also on Home and on a sent order's page.
- **Receiving an order:** one box per line, filled in with what is still due. Empty or 0 means nothing came. The order becomes Partly received or Received by itself. Numbers are `GRN/2026-27/0001`, by the financial year of the date the goods came (not in the future, at most 12 months back).
- **More than ordered** is refused ("Only 4 bag still due on this order."). With the setting on (D-051) it is allowed with a reason, which is kept on the receipt.
- **Goods without an order** need a supplier (for the dues) and at least one item. The rate may be left empty.
- **What goods cost:** the rate less the line's discount, before GST, goes into the average cost (D-039). GST isn't part of the cost: a registered business normally gets it back as input credit. **To check with a CA:** businesses that can't claim it would want it included.
- **Bill amount** is what will be owed (step 8). It is worked out with GST by the same arithmetic as the order, unless someone types what the bill says; the receipt shows both when they differ. Rounding to the rupee happens on each receipt, so the parts of an order can differ from its total by a rupee.
- **Staff see no prices:** no rates, no amounts, and no bill photo, not even one they took themselves (the bill shows prices). Goods they receive without an order have no known cost, so the average cost stays as it is and the receipt shows "No amount" until someone who sees prices fills it in.
- **The bill can come later:** number, date, amount, photo and note can be changed afterwards ("Change bill details", logged). What came can't be changed, only undone. The same bill number twice from one supplier gives a warning, not a refusal, because one bill can cover two deliveries.
- **Undo receipt** (`purchasing.po.manage`) needs a reason, cancels the stock entries, and makes the order wait for the goods again. It also opens an order again that was closed short. It is refused when some of the goods are already used and stock may not go below zero. The receipt stays in the list, marked "Undone". An entry from a receipt can't be undone alone from the item's page.
- **Who sees receipts:** anyone who can receive goods or see purchase orders. `permission_required` now accepts several codes ("any of these"), and the isolation harness checks each one alone.
- **Private uploads** (`apps/core/uploads.py`, reused by task photos in Phase 5): JPG, PNG, WebP or PDF, up to **10 MB** (the plan said 5; photos from today's phones are often bigger). The content decides the type, not the file's name. Photos are turned upright, made at most 2,000 pixels, and written again without location or phone details. PDFs are kept as they are, so their own details stay in them. File names are random; a file whose receipt wasn't saved is removed, and a replaced photo is deleted.
- **Serving them:** through a page that checks the business and `prices.purchase.view`, never cached. The brief asks for signed, expiring URLs; a page that checks the person each time is stricter, and the bucket stays completely private.
- **Storage:** `media/` in development (git-ignored, no public address), memory in tests, a private S3-compatible bucket in production (`UPLOADS_*` variables). **The bucket must be set before the first deploy.**
- **Locking an order** now locks only its own row. Before, it also locked the business and supplier rows, which could have made two people saving at once wait for each other for ever.
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 7).

## D-058 · Supplier payments and what is owed
- **The formula** (brief 7): amount due = opening balance + bill amounts of goods received − payments. It is added up from the rows each time (`apps/purchasing/payments.py`), never stored, so it can't drift. One query gives the dues of a whole page of suppliers.
- **The app writes payments down; it never moves money.** The form says so.
- **A payment** has an amount, date (not in the future, at most 12 months back), how it was paid (cash, UPI, bank transfer, cheque, other), and optionally an order, a reference and a note. A post-dated cheque is recorded on the day it is paid.
- **A wrong payment is undone,** with a reason; it stops counting and stays in the list, like receipts (D-057). The plan had a `reverses` link to a second payment row; a mark on the row itself gives the same result with less to explain.
- **Paying more than is owed is allowed** and shows as "₹500 in advance". Totals keep what is owed and what is in advance apart: an advance to one supplier doesn't pay another.
- **An order's payment status** compares the bills of its receipts with the payments recorded for it: Nothing to pay yet, Unpaid, Partly paid, Paid, Paid in advance (text, icon and colour). A payment "Not for one order" lowers what the supplier is owed, but not an order's own figure.
- **Receipts without a bill amount** (staff can't see prices) aren't in the due; every page with a due says how many there are.
- **Pages:** Payments (dues, largest first; advances; latest payments), all payments with a search, record, one payment, undo, and a supplier's account line by line with a running balance. `payments.view` to look, `payments.manage` to record and undo.
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 8).

## D-059 · Reordering, Home and "On order"
- **"Order what is low"** (from Home, the low-stock list and the Orders page) lists items that are low or out of stock (D-044), the emptiest first, up to 100. Tick items, check the quantities, and get **one draft order per supplier**, all or none. Nothing is sent: the owner opens each draft and sends it.
- **Suggested quantity:** the item's "Usual order quantity"; without one, enough to reach **twice the reorder level**, counting stock and what is on order (the brief says "a target level"; there is no separate field for it). With no reorder level the box is empty.
- **Already on order** counts drafts and orders waiting for approval too, so pressing the button twice doesn't order twice. An item is ticked beforehand only if it has a usual supplier and a suggestion, and what is coming doesn't already lift it above its level.
- **Supplier:** the item's usual supplier; without one (or if archived) a list to choose from. It can still be changed on the draft.
- **Rate:** the last rate ordered at, else the usual price, else ₹0. A draft or approved order with ₹0 rates says so on its page; sending it isn't blocked, because free samples are real.
- **Home** gains "N orders are waiting for your approval" (for people who approve), "N deliveries are due today or late" (expected today or before, and not all here), "Order what is low" and "Receive goods". Each opens the list it counts; the Orders list has a "Deliveries due" filter.
- **An item's page** gains "Create order" (with its usual supplier, or after choosing one) and "On order" with the orders that will bring more.
- **Fixed on the way:** saving an item's details wrote back every column, so an edit at the same moment as a receipt could restore an old average cost. Only the changed columns are written now.
- **Hindi text** ends its sentences with "।" everywhere now; the Phase 4 drafts had used ".".
- **Status:** Accepted (Claude, 2026-12-22, Phase 4 step 9).
