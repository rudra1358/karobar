# CLAUDE.md

At the start of every session, read `docs/PROGRESS.md`; consult sections of `docs/PROJECT_BRIEF.md` as needed.

## What this is

A production web app for small Indian businesses: stock, purchase orders to suppliers, and team tasks. It runs in English, Gujarati and Hindi, on 360 px Android phones and desktop. Real owners will run their business on it, so correct numbers, tenant isolation and plain language come before feature count.

Rudra (CSE student, strong in Python, **new to Django and Docker**) builds it with you. Teach each Django concept the first time it's used, work in small tested steps, and explain the data flow. See brief Section 2.

## Stack (fixed; changes need Rudra's approval and a `docs/DECISIONS.md` entry)

Python 3.14 (D-002) · Django 6.1.x · PostgreSQL (`pg_trgm`) · Django templates + htmx 2.x (vendored) + vanilla JS modules + hand-written CSS · Anek Latin / Anek Devanagari / Anek Gujarati fonts, self-hosted (one CSS family "Anek", split by `unicode-range`; D-022) · Lucide SVG sprite · WeasyPrint (runs in Docker) · openpyxl · Argon2 · django-storages + S3-compatible storage · WhiteNoise · phonenumbers · pytest / pytest-django / factory_boy / Playwright · ruff · pre-commit · pip-audit · uv. Pinned versions: `docs/DECISIONS.md`.

## Commands

Not set up yet: Phase 1 creates the Docker Compose stack. Until then, view the design mockups with:

```powershell
py -3.14 -m http.server 8765 --bind 127.0.0.1 --directory docs
```

Then open <http://127.0.0.1:8765/design/mockups/>.

<!-- Phase 1: add run, test, lint, migrate, makemessages/compilemessages for PowerShell and Docker. -->

## Folder map

```
docs/PROJECT_BRIEF.md     source of truth (change only with Rudra's approval)
docs/PROGRESS.md          where we are; update at every checkpoint
docs/DECISIONS.md         decision log
docs/DESIGN.md            design decisions and tokens
docs/research/            Phase 0 research notes and the WeasyPrint test
docs/design/              fonts and mockups
```

The planned app layout (`config/`, `apps/<core|accounts|businesses|inventory|suppliers|purchasing|tasks|reports|platform>/`, `static/`, `templates/`, `locale/`) is in brief Section 6.1 and the Phase 0 decisions.

## Conventions

- Thin views → `services.py` holds business rules, owns transactions and writes audit events. Templates only display. No signals for business logic.
- Every tenant model has a non-null `business` FK. Query through `Model.objects.for_business(b)`. A wrong-tenant ID returns **404**. URLs use public IDs.
- Every new URL must be registered in the tenant-isolation test harness; the harness fails otherwise.
- Money: `Decimal(14,2)`. Quantity: `Decimal(14,3)`. Tax is computed per line, rounded to 2 decimals, then summed. All GST logic lives in one module.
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
