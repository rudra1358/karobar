# Progress

_Last updated: 2026-12-20 (end of Phase 1)_

## Current phase

**Phase 1: Foundation. Done.** Next is **Phase 2**: sign-in (phone or email), businesses and memberships, tenant scoping, django-axes and OTP, and the real cross-tenant isolation checks. It starts with `/plan` and Rudra's approval.

## Phase 1 exit check (brief Section 16)
- **Styleguide works in English, Gujarati and Hindi at 360 px and on desktop.** Browser tests (`tests/e2e/`) cover each language at 360×800 and 1280×800:
  - no sideways scrolling, and tap targets of 44 px (40 px small buttons on desktop only, per DESIGN.md);
  - no axe accessibility violations, and no console or CSP errors;
  - language switcher, Compact rows, htmx partial refresh and toast, and the keyboard dialog all work.
  - The pages were also checked by hand in the browser pane.
- **Tests and CI green:** 117 tests pass in Docker, none skipped. GitHub Actions runs lint, the Compose test stack and the production image build on every push.
- **`check --deploy` passes with production settings:** "no issues (1 silenced)". The silenced check is HSTS preload, off on purpose until the domain is chosen (`config/settings/prod.py`).

## Done in Phase 1
Commits on `main` at <https://github.com/rudra1358/karobar>:
- **Tooling:**
  - uv 0.14.0, exact pins in `pyproject.toml` + `uv.lock`;
  - ruff and pre-commit;
  - `.gitattributes` forces LF line endings.
- **Docker Compose:**
  - Postgres 18 with two roles: the owner runs migrations, the app role only reads and writes rows (D-007);
  - a one-shot `migrate` service and the `web` dev server;
  - a multi-stage Dockerfile (dev with Chromium, prod with gunicorn).
- **Custom User:** signs in with phone (E.164); case-insensitive unique email; `public_id` is UUIDv7. Login pages come in Phase 2.
- **Test setup and URL registry:** every URL must be registered with an access category, or the tests fail.
- **Design system:**
  - tokens, self-hosted Anek fonts (static 400/600/700, split by script);
  - a 27-icon Lucide sprite and vendored htmx 2.0.11, both hash-checked;
  - layout per D-023: desktop top bar, mobile bottom bar.
- **i18n:**
  - English, Gujarati and Hindi, with the choice kept in a cookie (D-025);
  - a language switcher in the header and on the More page;
  - draft `.po` files, and `export_translation_review` (CSV for reviewers).
- **Components and `/styleguide/`** (staff only):
  - buttons, fields with an error summary, ruled tables with Compact rows, list rows, status tags;
  - dialog, htmx toasts, empty state, chips;
  - `inr` / `indian` formatting (lakh/crore, Decimal only).
- **Errors and security:**
  - plain-language 400/403/404/500 and CSRF pages in three languages;
  - request reference codes on the page, in the header and in every log line;
  - strict CSP (self only, no inline);
  - logs carry no query strings, SQL or IPs.
- **WeasyPrint re-check with the app's font files:**
  - found and fixed two PDF font problems (D-022): one family name per script in PDF CSS, and spaces added to the Indic font files;
  - a test guards both.
- **Docs:**
  - `docs/learning/phase-1-foundation.md` (concepts, a request trace, common errors, exercises) and `docs/learning/phase-1-demo.md`;
  - CLAUDE.md commands;
  - D-023 to D-025.

## Setup notes for Rudra
- **uv is installed but not on your PATH.** Run this once in PowerShell, then open a new terminal:

  ```powershell
  [Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";$env:APPDATA\Python\Python314\Scripts", "User")
  ```
- Install the git hook once, so checks run before each commit: `uv run pre-commit install`.
- A dev operator account is created from `DJANGO_SUPERUSER_*` in your `.env`: `docker compose exec web python manage.py createsuperuser --noinput`.

## Next steps
1. Rudra reviews Phase 1 (try `docs/learning/phase-1-demo.md`) and the optional exercises in `docs/learning/phase-1-foundation.md`.
2. Look at the Dependabot pull requests it opens (CI must pass; read changelogs for major versions).
3. Start Phase 2 with `/plan`.

## Open questions for Rudra
None block Phase 2. Most matter before pilots or the first deploy.

**Product and pilots**
1. Product name, and a domain to buy (`.in`?). The working name "Karobar" sits in the `PRODUCT_NAME` setting.
2. Pilot businesses: how many, what type (shop, wholesaler, workshop…), and which city.
3. Onboarding: Rudra creates businesses + owner invites from the operator area, or a public “Request access” form that Rudra approves? (**Needed for the Phase 2 plan.**)
4. Are the pilot clients GST-registered? Any on the composition scheme?
5. Do any pilots need more than one location (shop + godown)?
6. Do staff have their own smartphones? Do they have email addresses (or only phone numbers)? (**Needed for the Phase 2 plan.**)
7. Default language per pilot (Gujarati / Hindi / English)?
8. The 3–5 must-have reports for the pilots.
9. Date display: `20/12/2026` or `20 Dec 2026`?

**Money and operations**
10. Hosting budget (D-015): about ₹3,850/month (recommended, with paid staging) or about ₹1,430/month (minimal, free staging that resets every 30 days)?
11. Support WhatsApp number to show in the app (Rudra's or a separate business number)?
12. Who is the legal operator for the privacy policy and grievance contact (Rudra as an individual, or a firm)? Is a lawyer and a CA available for review before launch?
13. Who will review the Gujarati and Hindi translations? (`export_translation_review` makes the CSV for them.)

**Design**
14. Any brand colour preference beyond ink blue `#1D4E89`?

## Known issues
- Gujarati and Hindi UI text is an unreviewed draft (header comment in each `.po` file).
- Copying Hindi conjunct text out of a PDF gives garbled characters (the PDF's text layer). The printed page is correct. To check with pilots in Phase 4.
- The styleguide's own explanatory headings are English-only on purpose (developer page).
- HSTS preload is off until the product domain exists (Phase 8).
