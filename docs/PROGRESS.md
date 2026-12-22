# Progress

_Last updated: 2026-12-23 (Phase 4 built, waiting for Rudra's review)_

## Current phase

**Phase 4: Suppliers and purchasing. Built; waiting for Rudra's review.** Plan approved by Rudra on 2026-12-22 (D-049: bill photo now, line discounts only, 30-day share links, Undo receipt). One review at the end of the phase; each step is pushed with CI green. Exit (brief Section 16): full PO-lifecycle tests pass; PDFs checked visually in all three languages.

Steps:
1. ✅ Foundations: GST arithmetic in one module (`apps/gst/tax.py`, D-050), amount in words (`apps/core/amount_words.py`), financial year and number format (`apps/businesses/numbering.py`), purchase order settings on the Settings page (D-051), a location's own state.
2. ✅ Suppliers (`apps/suppliers/`): list with search, add, change, archive, restore, a page with call and WhatsApp buttons and the GSTIN-state warning; an item's usual supplier; import from Excel through the shared import engine (D-052). Reached from the More page until orders exist.
3. ✅ Purchase order models and services (`apps/purchasing/orders.py`, D-053): drafts with GST worked out per line, a number when first placed, approval limit, send back, a snapshot of what was sent, revisions, cancel, close short; tested for rules and for approve and cancel at once.
4. ✅ Purchase order pages (D-054): the list with filters and an approval count, a phone-first form (supplier first, line blocks, live totals from the server, sticky total, works without JavaScript, Enter adds the next line), the order's page with approve, send back, send, cancel, close short and delete draft; open orders on the supplier list and page; Orders / Suppliers sub-navigation.
5. ✅ The order PDF (D-055): A4, in the order's language, from the sent snapshot; Draft and Cancelled banners; tax by rate, amount in words, page numbers; fonts only from our own files (no network); Download PDF and Open PDF to print on the order's page. English, Gujarati and Hindi pages looked at as images (conjuncts ક્ષ, શ્રી, क्ष, त्र, श्र shape correctly).
6. ✅ Sharing (`apps/purchasing/sharing.py`, D-056): "Share PDF" through the phone's share menu, a WhatsApp message with a signed 30-day link to the PDF, one working link per order, turned off by hand or when the order is revised, cancelled or closed short; link tokens are cut out of the logs.
7. ✅ Receiving goods (`apps/purchasing/receiving.py`, D-057): from an order (all or a part) or without one, into stock and the average cost in one transaction; the over-receiving rule; the supplier's bill with a photo (private uploads, `apps/core/uploads.py`), also filled in later; Undo receipt; staff see no prices. Tested with two people at once: the last 5 bags, a double tap, receive against cancel, the same items in opposite order, undo twice.
8. ✅ Supplier payments and dues (`apps/purchasing/payments.py`, D-058): record and undo a payment, for an order or on account; what is owed to each supplier in one query; an order's payment status; a supplier's account line by line.
9. ✅ "Order what is low" (`apps/purchasing/reorder.py`, D-059): one draft per supplier with suggested quantities; approvals and deliveries due on Home; "Create order" and "On order" on an item's page. Fixed: saving an item could put back an old average cost.
10. ✅ The journey of one order in a real browser (`tests/e2e/test_purchase_journey.py`), `docs/learning/phase-4-purchasing.md` (concepts, a request trace of receiving goods, the sums, the lock order, common errors, exercises), `docs/learning/phase-4-demo.md`, suppliers and orders in `seed_dev_data`, glossary terms. Fixed: on the order form the cursor could jump back to Quantity while someone was already typing in another box of a new line.

## Phase 4 exit check (brief Section 16: "full PO-lifecycle tests pass; PDFs checked visually in all three languages")
- **The whole life of an order:** the browser journey goes supplier → order by someone who can't approve → approval → sent → a WhatsApp link opened by a stranger → part received by staff in Gujarati, who see no ₹ → the rest received with its bill → paid in two parts → nothing due, and `check_stock` finds no mismatch. Service tests cover every other turn: send back, revise, cancel, close short, over-receiving, undo a receipt, undo a payment.
- **Two people at once** (real parallel transactions): approve against cancel, two receipts for the last 5 bags, a double tap, receive against cancel, the same items in opposite order, undo twice, two taps on "Make a link".
- **PDFs looked at** as images in English, Gujarati and Hindi, by Claude (`test-results/screenshots/po-pdf-{en,gu,hi}.png`). **Rudra: please look at them too**, and read the Gujarati and Hindi.
- **Isolation:** `tests/url_registry.py` lists 121 URLs (7 public, 8 for any signed-in person, 8 operator-only, 43 tenant pages with a permission, 55 tenant object pages), each with the generated tests.
- **Browser tests:** every Phase 4 page in en/gu/hi at 360 and 1280 px, for sideways scrolling, 44 px targets, axe and console/CSP errors.
- **Tests and checks:**
  - 2,066 tests pass in Docker, including 493 browser tests; none skipped;
  - `makemigrations --check` is clean; `check --deploy` with production settings: "no issues (1 silenced)";
  - pre-commit is clean; pip-audit: no known vulnerabilities (1 ignored, D-043).
- **Not checked:** "Share PDF" on a real phone; bill photos in a real storage bucket (both need the first deploy).

## Phase 3 (done)

**Phase 3: Items and stock. Done: reviewed by Rudra on 2026-12-22.** Plan approved by Rudra on 2026-12-22 (decisions D-037 to D-042). One review at the end of the phase, like Phase 2: each step was pushed with CI green. Decisions D-043 to D-048, made during the build, were confirmed in the review.

Steps:
1. ✅ Foundations: GST rates as data (`apps/gst/models.py`, seeded per D-018), HSN check, search text normalising (`apps/core/search.py`), the `qty` filter, document numbers (`apps/businesses/numbering.py`), the double-submit guard (`apps/businesses/idempotency.py`), `Business.allow_negative_stock`.
2. ✅ Inventory models: locations, units, categories, items, stock levels, the movement ledger (protected by a database trigger), default "Main" location and units.
3. ✅ The stock service (`apps/inventory/stock.py`), `check_stock`, unit and threaded concurrency tests.
4. ✅ Units, categories and locations pages (`apps/inventory/catalogue.py`, `catalogue_views.py`); "Allow stock below zero" in Settings. Units and categories need `items.manage`; locations and the stock rule need `settings.manage`.
5. ✅ Items list (`apps/inventory/item_list.py`: search, filters, low stock, sorting, no query per row), add / change / archive / restore with optional opening stock, a first item page (D-044). Browser checks for every stock page so far (`tests/e2e/test_stock_pages.py`).
6. ✅ The item page's stock buttons and entries, the full history, stock in / out / count / move / undo pages with the item picker (`apps/inventory/stock_views.py`), Home's quick actions and low-stock count (D-045).
7. ✅ Download the items list as Excel or CSV, with its filters and the reader's columns (`apps/inventory/export.py`, D-046).
8. ✅ Import items or opening stock from Excel or CSV: template in the reader's language, a preview with each bad row's problem, confirm once, bad rows to download (`apps/inventory/importing.py`, `import_views.py`, D-047). defusedxml protects the Excel reader.
9. ✅ First-login setup has four steps: units join the language step, and a new "Add your items" step takes up to five items or points to the import. The checklist reopens both for owners who finished setup earlier (D-048).
10. ✅ The stock journey in a real browser (`tests/e2e/test_stock_journey.py`), `docs/learning/phase-3-stock.md` (concepts, a request trace of a stock out, the average-cost formula, the lock order, common errors, exercises), `docs/learning/phase-3-demo.md`, the `seed_dev_data` command, and Phase 3 glossary terms.

## Phase 3 exit check (brief Section 16: "stock tests pass, including concurrency; import reports bad rows clearly")
- **Stock tests, including concurrency:** `test_stock.py` (balances, average cost, negative stock, whole-number units, undo, counts) and `test_stock_concurrency.py` (real parallel transactions: two stock outs that together exceed stock, two stock ins, opposite moves, a first-ever movement race, a double submit, a double import confirm, and a random sequence that `check_stock` then finds consistent).
- **The ledger can't be edited:** a PostgreSQL trigger refuses UPDATE and DELETE on stock movements; undo is a new entry.
- **Import reports bad rows clearly:** each bad row is listed with the column and what to do ("Unit: “kgs” isn't one of your units. Use one of: …"), skipped on confirm, and downloadable with a Problem column. Confirm runs once.
- **Isolation:** `tests/url_registry.py` now lists 76 URLs (6 public, 8 for any signed-in person, 8 operator-only, 26 tenant pages with a permission, 28 tenant object pages). Every one gets the generated anonymous / wrong-role / other-business tests.
- **Browser tests:** the Phase 2 journey now goes through the units and items setup steps. The stock journey covers: owner adds an item → stock in → staff in Hindi records stock out and sees no ₹ → count correction → a godown and a move → an import with a bad row. Every stock page is checked in en/gu/hi at 360 and 1280 px for sideways scrolling, 44 px targets, axe and console/CSP errors.
- **Tests and checks:**
  - 1,210 tests pass in Docker, including 243 browser tests; none skipped;
  - `makemigrations --check` is clean; `check --deploy` with production settings: "no issues (1 silenced)";
  - pre-commit is clean; pip-audit: no known vulnerabilities (1 ignored, D-043); CI is green on every Phase 3 push (step 6's run was cancelled by step 7's, which passed with it).
  - `seed_dev_data` builds a demo business that `check_stock` finds consistent (tested).

**Phase 2** (accounts, businesses, team, permissions) is done: reviewed by Rudra on 2026-12-22.

## Phase 2 exit check (brief Section 16: "isolation and permission tests cover every URL")
- **Every URL is in the harness.** `tests/url_registry.py` lists all 41 URLs: 6 public, 8 for any signed-in person, 8 operator-only, 10 tenant pages with a permission, and 9 tenant object pages. `tests/test_url_registry.py` fails if a URL is missing, a tenant URL names no permission, or an object URL can't build its object.
- **Generated tests for each URL** (`tests/test_isolation.py`):
  - anonymous people are sent to sign in;
  - people with no business, or a paused one, are stopped;
  - a role without the permission gets 403, a role with it gets 200;
  - business B asking for business A's object by GET and POST gets 404, and A's row is unchanged;
  - operator pages: 404 for non-staff, two-step sign-in required for staff.
- **A tenant query with no business scope raises** instead of leaking (django-scopes, with a test).
- **Browser tests:** the full journey (operator → owner joins in Gujarati → setup → staff invite → staff joins in Hindi and sees only Home → 403 on Team), a cross-business 404, and every Phase 2 page in en/gu/hi at 360 and 1280 px. Each page is checked for sideways scrolling, 44 px targets, axe and console/CSP errors.
- **Tests and checks:**
  - 589 tests pass in Docker, including 103 browser tests; none skipped;
  - `makemigrations --check` is clean; `check --deploy` with production settings: "no issues (1 silenced)" (HSTS preload, as in Phase 1);
  - pre-commit and pip-audit are clean; CI is green on every Phase 2 push.

## Done in Phase 2
Twelve steps, all on `main` at <https://github.com/rudra1358/karobar>:
1. **GST** (`apps/gst/`): states and UTs with GST codes; GSTIN format, PAN shape, checksum and state checks with plain errors. Tests use synthetic GSTINs only.
2. **Businesses and tenancy:** `Business`, `Role`, `Membership`, `TenantModel` with `for_business()` and django-scopes. A permission catalogue with plain labels, and four default roles. "Always one active Owner" is enforced under a row lock.
3. **Sign-in:** phone (any common format) or email, show/hide password, "Remember this device", lockout after 5 wrong passwords (django-axes), rate limits in DatabaseCache, "log out other devices".
4. **Tenant middleware, decorators and `{% can %}`.** Navigation shows only the sections a role may open; the business switcher appears with two or more businesses; there is a "paused business" page.
5. **The isolation harness** (see the exit check).
6. **Activity log:** every change from services, in plain words, filterable by person, action and date.
7. **Two-step sign-in:** authenticator app + 10 recovery codes; required for operator staff and the admin; `reset_2fa` for lost phones.
8. **Operator area:** businesses, new business + owner invite, pause and resume, member limit, usage counts only. The admin moved to `DJANGO_ADMIN_URL`.
9. **Invites:** one link per person, bound to their number, valid 7 days, shared on WhatsApp or copied. New people choose a name, password and language; existing users sign in and join.
10. **First-login setup:** details + GST, language, invite the team; every step skippable; a Home checklist until it's done or hidden.
11. **Team page:** last active, change role, turn off / on, pending invites; "Make a sign-in link" for staff without email. **Forgot password** by email for people who have one.
12. **Roles page** (default roles read-only, custom roles with grouped checkboxes, archive not delete), **Account page** (details, password, two-step sign-in, recovery codes, log out other devices), **business Settings**.
- **Docs:**
  - `docs/learning/phase-2-accounts.md` (concepts, a request trace, how the harness works, common errors, exercises) and `docs/learning/phase-2-demo.md`;
  - D-026 to D-036, glossary terms for Phase 2, CLAUDE.md commands.

## Setup notes for Rudra
- **uv is installed but not on your PATH.** Run this once in PowerShell, then open a new terminal:

  ```powershell
  [Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "User") + ";$env:APPDATA\Python\Python314\Scripts", "User")
  ```
- Install the git hook once, so checks run before each commit: `uv run pre-commit install`.
- **Operator account:** `docker compose exec web python manage.py createsuperuser --noinput` (from `DJANGO_SUPERUSER_*` in `.env`). Sign in at `/sign-in/`; `/operator/` then asks you to set up two-step sign-in. Keep the recovery codes somewhere safe.
- After pulling changes that add a package, rebuild: `docker compose up --build`. Phase 4 added poppler-utils to the dev image, so rebuild once.
- **Demo data:** put a password (10+ characters) in `DEV_SEED_PASSWORD` in `.env`, then `docker compose run --rm web python manage.py seed_dev_data`.

## Next steps
1. **Rudra reviews Phase 4:** follow `docs/learning/phase-4-demo.md`, look at the PDFs, and confirm decisions D-050 to D-059 (made during the build). Then plan Phase 5 (tasks and schedule) with `/plan`.
2. Optional Phase 4 exercises in `docs/learning/phase-4-purchasing.md`, on `exercise/*` branches.
3. Optional Phase 3 exercises in `docs/learning/phase-3-stock.md`, on `exercise/*` branches.
4. Optional Phase 2 exercises in `docs/learning/phase-2-accounts.md`, on `exercise/*` branches.

## Open questions for Rudra
None block Phase 5. Question 3 (GST registration and composition among pilots) matters for trying purchase orders with them. Most matter before pilots or the first deploy. Question 4 (more than one location) no longer blocks: Phase 3 builds locations either way, hidden until a business adds a second one.

**Product and pilots**
1. Product name, and a domain to buy (`.in`?). The working name "Karobar" sits in the `PRODUCT_NAME` setting.
2. Pilot businesses: how many, what type (shop, wholesaler, workshop…), and which city.
3. Are the pilot clients GST-registered? Any on the composition scheme?
4. Do any pilots need more than one location (shop + godown)? (**Needed for the Phase 3 plan.**)
5. Do staff have their own smartphones? Phase 2 works either way: staff without email get sign-in links from the Team page.
6. Default language per pilot (Gujarati / Hindi / English)?
7. The 3–5 must-have reports for the pilots.
8. Date display: `20/12/2026` or `20 Dec 2026`? (Phase 2 shows `21/12/2026`.)

**Money and operations**
9. Hosting budget (D-015): about ₹3,850/month (recommended, with paid staging) or about ₹1,430/month (minimal, free staging that resets every 30 days)?
10. Support WhatsApp number to show in the app (Rudra's or a separate business number)? The "paused business" page says "contact us" but has no number to show yet.
11. Who is the legal operator for the privacy policy and grievance contact (Rudra as an individual, or a firm)? Is a lawyer and a CA available for review before launch?
12. Who will review the Gujarati and Hindi translations? (`export_translation_review` makes the CSV for them.)
13. Email provider for password emails (D-016, D-031), needed before the first deploy.

**Design**
14. For a CA: should GST be left out of the average cost of stock for every business (D-057)? A business that can't claim input credit may want it in.
15. Any brand colour preference beyond ink blue `#1D4E89`?

## Known issues
- "Share PDF" is tested with a stand-in for the phone's share menu. Try it once on a real Android phone (it needs HTTPS or localhost, so after the first deploy).
- Production needs a private bucket for bill photos (`UPLOADS_*` in `.env.example`) before the first deploy; without it, photos are lost at the next deploy (D-057). The bucket settings haven't been tried against a real bucket yet.
- Gujarati and Hindi UI text is an unreviewed draft (header comment in each `.po` file). Reviewers should check names joined with a suffix, such as "Ramesh Solankiને".
- The only Owner sees a "Turn off" button on their own page; pressing it is refused with a message. Hiding it is exercise 3.
- Copying Hindi conjunct text out of a PDF gives garbled characters (the PDF's text layer). The printed page is correct. To check with pilots in Phase 4.
- The styleguide's own explanatory headings are English-only on purpose (developer page).
- HSTS preload is off until the product domain exists (Phase 8).
- Email isn't configured for production yet (D-031): "Forgot your password?" can't deliver until a provider is chosen.
