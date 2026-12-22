# CLAUDE.md

At the start of every session, read `docs/PROGRESS.md`; consult sections of `docs/PROJECT_BRIEF.md` as needed.

## What this is

A production web app for small Indian businesses: stock, purchase orders to suppliers, and team tasks. It runs in English, Gujarati and Hindi, on 360 px Android phones and desktop. Real owners will run their business on it, so correct numbers, tenant isolation and plain language come before feature count.

Rudra (CSE student, strong in Python, **new to Django and Docker**) builds it with you. Teach each Django concept the first time it's used, work in small tested steps, and explain the data flow. See brief Section 2.

## Stack (fixed; changes need Rudra's approval and a `docs/DECISIONS.md` entry)

Python 3.14 (D-002) · Django 6.1.x · PostgreSQL (`pg_trgm`) · Django templates + htmx 2.x (vendored) + vanilla JS modules + hand-written CSS · Anek Latin / Anek Devanagari / Anek Gujarati fonts, self-hosted (one CSS family "Anek", split by `unicode-range`; D-022) · Lucide SVG sprite · WeasyPrint (runs in Docker) · openpyxl · Argon2 · django-storages + S3-compatible storage · WhiteNoise · phonenumbers · pytest / pytest-django / factory_boy / Playwright · ruff · pre-commit · pip-audit · uv. Pinned versions: `docs/DECISIONS.md`.

## Commands

Everything that touches Postgres or WeasyPrint runs in Docker Compose (D-024). Tooling runs natively through uv.

```powershell
docker compose up --build                       # db + migrate + web on http://localhost:8000
docker compose run --rm web pytest              # all tests (unit + Playwright browser tests)
docker compose run --rm web pytest -m "not e2e" # skip the browser tests
docker compose run --rm migrate                 # compile translations + migrate (owner role)
docker compose run --rm web python manage.py makemigrations
docker compose run --rm web python manage.py makemessages -l gu -l hi   # our override skips .venv/docs/tools and fuzzy guesses (D-035)
docker compose run --rm web python manage.py export_translation_review   # CSV for native reviewers
docker compose run --rm web python manage.py seed_dev_data   # a made-up demo business with items, stock, suppliers and orders (DEBUG only; DEV_SEED_PASSWORD in .env)
docker compose run --rm web python manage.py check_stock     # stock balances vs. the ledger; --fix repairs
docker compose run --rm web python tools/build_fonts.py                  # rebuild static/fonts/
docker compose exec web python manage.py createsuperuser --noinput       # the operator account, from DJANGO_SUPERUSER_* in .env; /operator/ asks them to set up two-step sign-in
docker compose exec web python manage.py reset_2fa "+91 98765 43210"     # someone lost their phone and recovery codes: check who is asking first
docker compose exec web python manage.py axes_reset                      # clear every sign-in lockout
uv run --frozen pre-commit run --all-files      # ruff, format, uv.lock, whitespace, secrets
uv run --frozen pip-audit --ignore-vuln CVE-2026-137940   # known vulnerabilities (D-043)
```

Check production settings: `docker compose run --rm -e DJANGO_SETTINGS_MODULE=config.settings.prod -e DJANGO_ALLOWED_HOSTS=karobar.example -e DJANGO_ADMIN_URL=ops-check/ web python manage.py check --deploy --fail-level WARNING`.
Browser-test screenshots land in `test-results/screenshots/` (git-ignored). Operator pages (`/operator/`, `/styleguide/`) need a staff account with two-step sign-in.

Design mockups (static): `py -3.14 -m http.server 8765 --bind 127.0.0.1 --directory docs`, then <http://127.0.0.1:8765/design/mockups/>.

## Folder map

```
docs/PROJECT_BRIEF.md     source of truth (change only with Rudra's approval)
docs/PROGRESS.md          where we are; update at every checkpoint
docs/DECISIONS.md         decision log
docs/DESIGN.md            design decisions and tokens
docs/research/            Phase 0 research notes and the WeasyPrint test
docs/design/              fonts and mockups
docs/learning/            what each phase taught, with a request trace and common errors
config/settings/          base / dev / test / prod settings
apps/core/                layout, navigation, components, formatting, errors, request codes
apps/accounts/            User, sign-in, lockout, two-step sign-in, password links, Account page
apps/businesses/          Business, Role, Membership, Invite, audit; tenancy, permissions, Team, Roles, setup
apps/gst/                 states with GST codes, GSTIN checks
apps/inventory/           items, units, categories, locations, the stock service and its ledger, imports
apps/suppliers/           suppliers and their import
apps/purchasing/          purchase orders, PDF, share links, receiving goods, payments, reordering
apps/operator/            Rudra's area: businesses, owner invites, pause, member limit
templates/ static/ locale/  pages, CSS/JS/fonts/icons, gu + hi translations
tests/                    URL registry (isolation harness), dependency smoke tests, e2e/
tools/                    font build, vendored-asset download with hash checks
```

Apps still to come (`tasks`, `reports`) follow brief Section 6.1 and D-005 (the brief's `platform` is `apps/operator/`).

## Conventions

- Thin views → `services.py` holds business rules, owns transactions and writes audit events. Templates only display. No signals for business logic.
- Every tenant model has a non-null `business` FK. Query through `Model.objects.for_business(b)`. A wrong-tenant ID returns **404**. URLs use public IDs.
- Every new URL must be registered in the tenant-isolation test harness; the harness fails otherwise.
- Money: `Decimal(14,2)`. Quantity: `Decimal(14,3)`. Tax is computed per line, rounded to 2 decimals, then summed. All GST logic lives in one module.
- Orders, goods received and payments change only through `apps/purchasing/` services (`orders.py`, `receiving.py`, `payments.py`). A wrong receipt or payment is undone, never edited.
- Photos and files people add go through `apps/core/uploads.py` (checked, re-saved, private) and are served only by a view that checks who asks.
- Stock changes only through the stock service: an immutable `StockMovement` plus a `StockLevel` update in one transaction with `select_for_update()`.
- Wrap every user-facing string for translation. Gujarati and Hindi text is a draft until Rudra confirms native review. Use `docs/i18n-glossary.md`.
- UI copy is plain and specific. Buttons say what happens. Status uses text + icon + color. Touch targets are 44 px or larger.
- Small commits with meaningful messages. Exercises for Rudra go on separate branches.

## Never do these (brief Section 19)

- Never query tenant data without the business filter, or trust a browser ID without scoping it.
- Never use `float` for money or quantity. Never edit or delete stock movements.
- Never hard-delete business records (archive instead). Only drafts may be deleted.
- Never add TypeScript, React/Vue/Svelte, Tailwind/Bootstrap or any CSS framework, jQuery, Alpine.js, or a JS bundler without Rudra's written approval.
- Never load fonts, scripts or styles from third-party CDNs in production.
- Never put secrets in code or git. Never log passwords, tokens or personal data.
- Never ship lorem ipsum, fake testimonials, fake statistics, placeholder people or emoji icons. Sample data lives only in dev/test seeds and never contains a real GSTIN.
- Never show stack traces or raw errors to users.
- Never edit an applied migration. Never squash migrations without asking.
- Never mark a phase done with failing or skipped tests, or without updating the docs.
- Never silently invent requirements: ask, or record the assumption in `docs/DECISIONS.md` and tell Rudra.

## Working rhythm

One phase at a time. Start each phase with `/plan` and wait for approval. When the brief and reality disagree, stop, tell Rudra, propose a fix, and log it in `docs/DECISIONS.md`.
