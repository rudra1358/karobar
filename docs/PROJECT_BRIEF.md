# Build Brief: Business Operations Web App (Stock · Purchases · Team Tasks)

> **For Claude Code.** Save this file as `docs/PROJECT_BRIEF.md` in an empty project folder. It is the source of truth for what to build and how to work. Read all of it before doing anything.

---

## 0. Start here (instructions for Claude Code)

1. Read this whole brief once. **Do not write application code yet.**
2. Do **Phase 0** (Section 16): research first, then ask me all your questions in **one batch**, then propose decisions and two design directions. Wait for my answers.
3. Work **one phase at a time**. Start every phase with `/plan` and wait for me to approve the plan.
4. Keep `CLAUDE.md` (short, under 200 lines), `docs/PROGRESS.md` and `docs/DECISIONS.md` up to date (Section 20), so a brand-new session can continue exactly where we stopped.
5. If this brief and reality disagree (a library changed, a rule here is wrong, a better approach exists), **stop, tell me, propose a fix**, and record the outcome in `docs/DECISIONS.md`. Do not silently work around it.

---

## 1. Mission

Build a **production web app** that small Indian businesses of any type (shops, wholesalers, workshops, small manufacturers, restaurants, service businesses) use every day to:

1. **Know their stock**: what they have, where it is, and what is running low.
2. **Buy from suppliers properly**: purchase orders, receiving goods, and tracking what they owe.
3. **Run their team**: assign work, schedule recurring work, and see what actually got done.

This is **not a demo or a portfolio toy.** Real owners will run their business on it, and their staff will use it on cheap Android phones. Correct stock and money numbers, strict privacy between businesses, and ease of use for non-technical people matter more than the number of features.

### 1.1 Who uses it

| User | Typical profile | What they need |
|---|---|---|
| **Owner** | 35–60 years old, uses WhatsApp and UPI daily, may not be comfortable with English or software words, mostly on phone, sometimes at a shop-counter desktop | See problems at a glance, approve, control who can do what |
| **Manager / munim / accountant** | Comfortable with Tally or Excel, uses desktop, wants speed and keyboard entry | Fast data entry, reports, exports |
| **Staff** (godown worker, helper, delivery person) | Phone only, may read little English | See today's tasks, record stock in/out, receive goods, mark work done |
| **Rudra (developer/operator)** | Onboards and supports businesses | Approve businesses, help users safely, keep the system healthy |

### 1.2 Why a business would choose this over Vyapar, Zoho or Excel

- **Gujarati and Hindi are first-class**, not an afterthought.
- **Purchases + stock + team tasks in one simple place.** Most simple tools focus on billing; task management usually lives in WhatsApp chats.
- **Fewer features, each one obvious.** A new staff member should be productive within 10 minutes.
- **Local setup and support** by Rudra, in person or on WhatsApp.

Design every screen to protect these four advantages.

---

## 2. About me and how to work with me

- I'm **Rudra**, a CSE student. Python is my strongest language. I know HTML, CSS, JavaScript, SQL, Git, Flask and basic FastAPI. **I have never used Django.** Teach each Django concept when you first use it: models, migrations, the ORM, views, URLconf, templates, forms, middleware, auth, admin, i18n, transactions, management commands.
- **I want to understand, not just receive code.** For each phase, explain the architecture, the data flow, which function calls which, why you chose a library or pattern, the trade-offs, and how to debug the common errors. Use plain English.
- **Small steps.** Build in small, runnable, tested increments, each with a meaningful commit message. Don't dump hundreds of lines at once.
- **Exercises.** Where it fits, give me a small exercise (for example, "add a `notes` field to Supplier and show it on the detail page") and let me try before you show the solution. Exercises must never block the phase; do them on a separate branch.
- **Questions.** Ask when something is unclear or the decision is mine (product, money, legal, design taste). Batch your questions. For engineering choices with a clear best practice, decide, explain briefly, and log the decision.
- **Honesty.** If one of my ideas, or something in this brief, is a bad idea, say so and propose something better.
- **My machine:** Windows, PowerShell, VS Code, 16 GB RAM. Docker Desktop is installed, but I'm new to Docker. Give exact commands for Windows/PowerShell. WeasyPrint needs Pango/GTK system libraries, which are painful on Windows, so prefer running the app with Docker Compose (or WSL2) and explain why.
- **Costs.** I prefer free tools. When something costs money, tell me the cost and why it's worth it.

---

## 3. Non-negotiables

1. **Tenant isolation.** One business must never see or change another business's data. This is enforced in code and proven by automated tests that cover every URL.
2. **Correct numbers.** Money and quantities use `Decimal`. Stock changes are recorded as immutable movements inside database transactions with row locking. Totals always reconcile.
3. **Usable by non-technical people** in English, Gujarati and Hindi, on a 360 px-wide Android phone and on desktop.
4. **Looks like a real, considered product**, not a generic AI-generated dashboard (Section 11).
5. **Production-grade security, backups and monitoring** are in place before the first real client (Sections 13–14).
6. **Frontend stack is fixed:** Django templates + hand-written CSS + vanilla JavaScript + htmx. **No TypeScript. No React/Vue/Svelte. No Tailwind, Bootstrap or any CSS framework. No JavaScript build step.**

---

## 4. Scope

### 4.1 Version 1 (build this)

- Accounts, businesses, onboarding, team, roles and permissions
- Items and stock (multi-location capable), stock in / stock out / count correction / transfer, low-stock alerts, Excel/CSV import and export
- Suppliers
- Purchase orders with GST, optional approval, PDF, sharing to WhatsApp, receiving (including partial), supplier bill details, payments, supplier dues
- Tasks: assign, due dates, priority, comments, photo proof, recurring tasks, calendar views
- Home "Today" screen tailored per role
- Reports with CSV/Excel export and print view
- Global search, in-app notifications, help pages, audit log
- English, Gujarati, Hindi
- Platform admin for Rudra (approve or suspend businesses, plan limits, support access with the owner's consent)

### 4.2 Explicitly out of scope for v1 (design so these can be added later)

Sales invoicing/billing to customers, GST return filing, full accounting (ledgers, P&L, balance sheet), payroll and attendance, e-way bills, batch/expiry tracking, barcode scanning, manufacturing/BOM, multi-currency, offline data entry, native mobile apps, automated WhatsApp/SMS messages, online payments and subscription billing.

If I ask for one of these mid-build, remind me it's out of scope and estimate what adding it would cost in time and complexity.

---

## 5. Tech stack (decided; don't change without asking me)

| Layer | Choice | Notes |
|---|---|---|
| Language | Python 3.14 | Changed from 3.13 by D-002 (2026-12-20): 3.13 is security-only; every dependency ships 3.14 wheels |
| Framework | **Django 6.1.x** | 6.1 is the current stable series. Plan the upgrade to **6.2 LTS** after its April 2027 release. Use Django's **built-in Content Security Policy support** (added in 6.0) |
| Database | PostgreSQL (latest version the host supports) | Use `pg_trgm` for fuzzy search |
| Templates | Django templates, with partial templates for htmx swaps | |
| Interactivity | **htmx 2.x** (pinned, vendored), vanilla JS ES modules, native HTML (`<dialog>`, `<details>`, the `popover` attribute) | htmx 4 exists, but 2.x remains the default release, is supported indefinitely and is better known. Revisit in 2027. **No Alpine.js** (its standard build needs `unsafe-eval`, which conflicts with a strict CSP) |
| CSS | Hand-written, design tokens as CSS custom properties | No framework |
| Icons | Lucide icons as an SVG sprite, vendored | Always paired with text labels |
| Fonts | **Anek Latin**, **Anek Devanagari** and **Anek Gujarati** by Ek Type, self-hosted | SIL Open Font License. One design family across all three languages. Changed from Mukta / Mukta Vaani on 2026-12-20, because Mukta Vaani breaks Gujarati conjuncts (see `docs/DECISIONS.md` D-022) |
| PDF | WeasyPrint | Uses Pango/HarfBuzz, so Gujarati and Hindi letters join correctly. Needs system libraries, so run it in Docker |
| Excel | openpyxl | Import and export |
| Auth | Evaluate **django-allauth** (includes MFA/TOTP and rate limits) vs Django's built-in auth views in Phase 0 | Constraint: staff log in with phone number + password, without SMS |
| Passwords | Argon2 | |
| File storage | django-storages + S3-compatible object storage (e.g. Cloudflare R2) | Never the web server's local disk in production |
| Static files | WhiteNoise (compressed, hashed filenames) | |
| Phone numbers | `phonenumbers` library | Store in E.164 format |
| Tests | pytest, pytest-django, factory_boy, Playwright for Python (end-to-end) | |
| Code quality | ruff (lint + format), pre-commit, pip-audit | |
| Dependencies | uv (or pip-tools) with a lock file | |
| Hosting | Render: Docker web service, managed Postgres on a **paid** plan, cron job | Verify current pricing and regions in Phase 0 |
| Error tracking | Sentry, with PII scrubbing | |

**Version policy:** in Phase 0, look up the current stable version of every dependency, pin exact versions, and record them in `docs/DECISIONS.md` with the date you checked.

---

## 6. Architecture

### 6.1 Project layout (a proposal; adjust in Phase 0 and explain your changes)

```
config/                settings/{base,dev,prod,test}.py, urls.py, wsgi.py
apps/
  core/                base layout, middleware, design system, numbering, audit log, help, utilities
  accounts/            custom User, login, invites, profile, language preference
  businesses/          Business (tenant), Membership, Role, permissions, settings, onboarding
  inventory/           Unit, Category, Location, Item, StockLevel, StockMovement, counts, import/export
  suppliers/           Supplier
  purchasing/          PurchaseOrder + lines, GoodsReceipt + lines, SupplierPayment, PDF, sharing
  tasks/               Task, TaskComment, TaskRecurrence, calendar
  reports/             report queries, views, exports
  platform/            Rudra's operator tools (approvals, plans, support access)
static/                css/ js/ fonts/ icons/ vendor/
templates/
locale/                gu/ hi/
docs/
```

### 6.2 Layers and request flow

`URL → view → service function → models/ORM → PostgreSQL`, then `view → template`.

- **Views are thin:** check permission, parse input, call a service, render a response.
- **Business rules live in `services.py`** in each app (for example `inventory.services.record_movement()`, `purchasing.services.receive_goods()`). Services own transactions and audit events.
- **Templates only display.** No business logic in templates.
- **Avoid Django signals for business logic.** Explicit service calls keep the data flow easy to follow and test.

### 6.3 Multi-tenancy: one shared database, shared schema

- `Business` is the tenant. Every tenant-owned model has a non-null `business` foreign key, and composite indexes start with `business`.
- A user can belong to more than one business through `Membership` (role per business). The active business is stored in the session. Middleware sets `request.business` and `request.membership` after confirming the membership is active.
- **All queries go through a tenant-scoped manager** (e.g. `Item.objects.for_business(request.business)`). Fetch single objects with `get_object_or_404(Model.objects.for_business(b), public_id=...)`. A wrong-tenant ID returns **404, never 403**, so the app never reveals that the object exists.
- **URLs use public IDs** (UUIDs or short random IDs), never sequential integers.
- **Isolation test harness:** create businesses A and B, log in as a user of B, and for every URL pattern that takes an object ID, request A's objects with GET and POST. Assert 404 and no data change. Make the test **fail when a new URL isn't registered in the harness**, so new views can't skip it.
- Management commands and scheduled jobs set the business explicitly; they never rely on request state.
- Optional later hardening: PostgreSQL row-level security. Research it in Phase 0, document it in `DECISIONS.md`, and don't build it in v1 unless it's cheap.

### 6.4 Permissions

- Default roles per business: **Owner, Manager, Staff, Accountant** (read-mostly). Owners can create custom roles with a checkbox matrix: module × action (view, add, edit, archive, approve, export), plus special permissions such as "Can see purchase prices".
- **Enforce on the server in every view** (decorator or mixin) **and** hide unavailable actions in templates. Hiding is not security.
- Only Owners manage team, roles, business settings and business closure. There must always be at least one active Owner.
- Staff see only what they need: their tasks; items without purchase prices (unless allowed); stock in/out and receive goods if allowed.

### 6.5 Document numbering

Number documents per business and per Indian financial year (April–March), e.g. `PO/2026-27/0001`, `GRN/2026-27/0001`. Prefixes are configurable. Use a `DocumentSequence` row locked with `select_for_update()` so two users can never get the same number.

### 6.6 Money, quantities and time

- Money: `DecimalField(max_digits=14, decimal_places=2)`. Quantities: `DecimalField(max_digits=14, decimal_places=3)` (for kg and litres). **Never float.**
- Calculate tax per line, round to 2 decimals, then sum. An optional "Round off" line rounds the grand total to the nearest rupee (business setting).
- Store timestamps in UTC and display them in the business's timezone (default Asia/Kolkata). Date display format (DD/MM/YYYY or "20 Dec 2026") is confirmed with pilot users.

---

## 7. Data model (draft; refine in Phase 0 and explain every table to me)

Common fields on tenant models: internal `id` (bigint), `public_id` (UUID), `business`, `created_at`, `created_by`, `updated_at`, `updated_by`, and `is_archived` where relevant.

- **User**: custom user model **from day one**. Phone (E.164, unique), email (optional, unique if set), full name, preferred language, is_active. Login with phone or email + password.
- **Business**: name, legal name, phone, email, address, city, state (Indian state list with GST state codes), PIN code, GSTIN (optional, validated), GST enabled flag, logo, timezone, default language, financial-year start month, document prefixes, settings (allow negative stock, allow over-receiving, PO approval threshold, round-off), plan and limits, status (pending approval / active / suspended / closing).
- **Membership**: user, business, role, is_active, invited_by, joined_at.
- **Role**: business, name, is_system, permission codes (e.g. `purchasing.po.approve`).
- **Invite**: business, role, name, phone/email, hashed token, expires_at, accepted_at, created_by.
- **Location**: business, name (default "Main"), address, is_default. Hide location UI until the business has more than one location, but record the location on every movement from day one.
- **Unit**: business, name, symbol, allows_decimal. Seed common Indian units: pcs, kg, g, litre, ml, metre, box, packet, dozen, bag, bundle, roll, set, pair, quintal, ton (editable).
- **Category**: business, name, optional parent.
- **Item**: business, name, **local_name** (Gujarati/Hindi name, optional; searchable), code/SKU (auto-generated if blank), category, unit, HSN code (optional, 4/6/8 digits), GST rate, default purchase price, average cost (system-maintained), reorder level, reorder quantity, preferred supplier, image, notes, is_archived.
- **GstRate** (data, not code): the rate list comes from a table, not hard-coded constants. **GST 2.0 (from 22 September 2025) uses 0%, 5%, 18% and 40% as the main slabs; the old 12% and 28% slabs were largely removed.** Special rates such as 3% and 0.25% exist for specific goods. Verify the current list in Phase 0 and seed it.
- **StockLevel**: business, item, location, quantity. A cached balance, unique per item + location, updated **only** by the stock service in the same transaction as the movement.
- **StockMovement** (immutable ledger): business, item, location, quantity (positive = in, negative = out), type (`OPENING`, `PURCHASE_RECEIPT`, `STOCK_IN_OTHER`, `STOCK_OUT_USED`, `STOCK_OUT_SOLD`, `DAMAGE_WASTAGE`, `COUNT_CORRECTION`, `TRANSFER_IN`, `TRANSFER_OUT`, `RETURN_TO_SUPPLIER`, `REVERSAL`), unit cost, reason/note, reference (receipt line, transfer, etc.), balance_after, created_by, created_at. **Corrections are new reversing movements. Movements are never edited or deleted.** Provide a management command that recomputes `StockLevel` from movements and reports any mismatch.
- **Supplier**: business, name, contact person, phone, WhatsApp number, email, address, state, GSTIN (optional; format + checksum validated; state code must match the selected state or show a warning), registered/unregistered flag, PAN (optional), payment terms (days), opening balance, notes, is_archived.
- **PurchaseOrder**: business, number, supplier, order date, expected delivery date, delivery location, status (`DRAFT`, `PENDING_APPROVAL`, `SENT`, `PARTIALLY_RECEIVED`, `RECEIVED`, `CLOSED`, `CANCELLED`), tax mode (CGST+SGST / IGST / no GST: derived, overridable), subtotal, discount, tax totals per type, round-off, grand total, notes to supplier, terms, revision number, approved_by/at, sent_at, cancel reason, close reason.
- **PurchaseOrderLine**: purchase order, item, description, quantity ordered, quantity received (system-maintained), unit, rate, discount %, GST rate, taxable amount, CGST/SGST/IGST amounts, line total, sort order.
- **GoodsReceipt**: business, number, purchase order (optional; walk-in purchases have none), supplier, received date, location, received_by, supplier bill number, bill date, bill amount (defaults to the computed value; editable), notes, attachment (photo of bill/challan).
- **GoodsReceiptLine**: receipt, PO line (optional), item, quantity received, unit cost.
- **SupplierPayment**: business, supplier, purchase order (optional), amount, date, mode (cash, UPI, bank transfer, cheque, other), reference, note. **Supplier due = opening balance + sum(bill amounts) − sum(payments).**
- **Task**: business, title, description, assignee (membership), created_by, due date, optional due time, priority (normal/urgent), status (`TODO`, `IN_PROGRESS`, `DONE`, `CANCELLED`), completed_at, completed_by, optional links to a PO or item, optional recurrence, checklist items.
- **TaskRecurrence**: business, template fields, rule (every day / weekly on chosen days / monthly on a date / every N days), starts_on, ends_on, assignee, is_active. A daily job creates instances 14 days ahead, idempotently.
- **TaskComment**: task, author, text, optional photo, created_at.
- **Notification**: business, recipient, type, text, link, read_at.
- **AuditEvent**: business, actor, action, object type, object public_id, summary, changes (JSON diff, never secrets), IP, user agent, created_at.
- **DocumentSequence**: business, document type, financial year, next number.
- **ImportJob**: business, type (items / suppliers / opening stock), file, status, row errors, created_by.

---

## 8. Module specifications

Every module has a list page, a detail page and create/edit pages, all using the same page anatomy (Section 10).

### 8.1 Sign-up, login, onboarding

- **Pilot phase is invite-only.** Either Rudra creates a business and an owner invite from the platform admin, or a public "Request access" form creates a pending business that Rudra approves. (Confirm in Phase 0.)
- Login with phone number or email + password. Show/hide password toggle. "Remember this device" (30 days). Language can be chosen on the login page itself.
- Password reset by email for owners. For staff, the owner resets the password from the Team page, which generates a one-time setup link to share on WhatsApp. **No SMS OTP in v1:** commercial SMS in India needs DLT registration and costs money. Note it as a later option.
- Optional TOTP two-factor authentication for owners; **required** for Rudra's platform admin.
- **First-login setup**, with every step skippable and progress saved: (1) business details and "Are you GST registered?"; (2) language and units; (3) add items: import Excel/CSV, add a few by hand, or skip; (4) invite the team with a link shared on WhatsApp. Afterwards, Home shows a setup checklist until it's completed or dismissed.
  - Built in two parts (D-027): Phase 2 has steps 1, 2 (language only) and 4. Phase 3 adds units to step 2 and the "add items" step, because units and items arrive then. Owners who finished setup before Phase 3 see the new steps on the Home checklist.

### 8.2 Team and roles

- Team list: name, role, phone, last active, status. Actions: invite, change role, deactivate (history is kept), send password-reset link.
- Invite: name, phone, role → creates an invite link (expires in 7 days) with "Share on WhatsApp" and "Copy link" buttons.
- Roles page: default roles plus custom roles, with a permission matrix written in plain language ("Can see purchase prices", "Can approve orders above ₹ limit").

### 8.3 Items and stock

- **Items list:** search by name, local name and code; filters for category, location, low stock and archived; sorting. Columns: item, category, in stock (with unit), reorder level, stock value (if permitted). Low-stock rows show the text "Low" with an icon, never color alone. On mobile, show list rows; tapping opens the detail page.
- **Item detail:** summary, stock per location, recent movements (ledger), open POs containing this item. Actions: Stock in, Stock out, Correct count, Create PO.
- **Stock in (not from a PO):** item, quantity, location, optional unit cost, reason.
- **Stock out:** item, quantity, location, reason (used, sold, damaged/wasted, returned to supplier, other), note.
- **Correct count:** the user enters the counted quantity; the app shows the system quantity and the difference, and records a `COUNT_CORRECTION` movement with a reason. (Owner approval for large differences can wait until v1.1.)
- **Transfer** between locations (only shown when there is more than one location).
- **Negative stock** is blocked by default with a helpful message ("Only 3 kg in stock. Record a Stock In first, or ask the owner to allow negative stock in Settings."). A setting allows it.
- **Average cost:** weighted average, updated on each receipt. Document the formula in code and in the learning doc, and handle zero or negative existing quantity.
- **Import from Excel/CSV:** downloadable template (with an option for Gujarati/Hindi column headers), upload, preview with row-level errors, then confirm. Same flow for suppliers and opening stock. Export lists to CSV/XLSX.

### 8.4 Suppliers

- List: name, phone, city, GSTIN, amount due, open POs.
- Detail: contact (tap to call, open WhatsApp), POs, receipts, payments, amount due, and a ledger-style history.
- GSTIN: validate format and checksum; derive the state from the first two digits and warn if it doesn't match the selected state.

### 8.5 Purchase orders, receiving and payments

**Lifecycle:** `DRAFT` → (`PENDING_APPROVAL` if the total is at or above the business's threshold and the creator can't approve) → `SENT` → `PARTIALLY_RECEIVED` → `RECEIVED`. `CLOSED` means short-closed with a reason when the rest will never arrive. `CANCELLED` is allowed only if nothing has been received. Payment status (Unpaid / Partly paid / Paid) is shown separately.

- **Create/edit PO, designed for phones first:** pick the supplier (search); add lines via item search (type two or more letters; show current stock and last purchase rate); quantity with a numeric keypad (`inputmode="decimal"`); rate pre-filled from the last purchase; discount; GST rate from the item. A sticky bar shows live totals with "Save draft" and "Send". On desktop, line entry is keyboard-friendly (Enter adds the next line).
- **GST:** CGST + SGST when the supplier's state equals the business/delivery state, otherwise IGST. No tax when the business has GST disabled or the supplier is unregistered. Show a tax summary by rate. The PDF notes: "Tax shown is an estimate; the supplier's tax invoice is final." Verify current GST rules in Phase 0 and keep all GST logic in **one well-tested module**.
- **Revisions:** after `SENT`, editing creates a new revision (revision number printed on the PDF) and is logged. A line can't be reduced below its received quantity.
- **PDF (A4, print-ready):** business logo, name, address, GSTIN and phone; supplier details and GSTIN; PO number, date, expected date, delivery address; lines (S.No, item, HSN, qty, unit, rate, discount, taxable value, GST %, tax, total); tax summary; total in figures **and in words using the Indian system (lakh/crore)**; notes/terms; authorised signatory. Item and business names in Gujarati/Hindi must render correctly. Test with: `શ્રી ગણેશ ટ્રેડર્સ`, `ક્ષ`, `શ્રી`, `श्री गणेश ट्रेडर्स`, `क्ष`, `त्र`, `श्र`.
- **Sharing:** a "Share" button uses the Web Share API with the PDF file where supported (Android Chrome), so it can go straight to WhatsApp. Fallback: a WhatsApp click-to-chat link (`https://wa.me/<number>?text=<message>`) with a PO summary and a **signed, expiring** link to the PDF. Also Download and Print.
- **Receive goods (from a PO):** show ordered / received / pending per line; the user enters the quantity received now (defaults to pending), location, supplier bill number, date and amount, and a photo of the bill or challan. On confirm, **in one transaction**: create the GoodsReceipt and lines, create StockMovements, update StockLevels and average cost, update PO received quantities and status, write an audit event. Prevent double submission (disable the button and use a server-side idempotency key). Over-receiving is blocked by default; a setting allows it with a reason.
- **Receive without a PO** (walk-in purchase) is allowed and creates a receipt with stock movements.
- **Payments:** record a payment against a supplier, optionally linked to a PO. Show the amount due per supplier and per PO.
- **Reorder shortcut:** from the low-stock list, select items → create draft POs grouped by preferred supplier, with suggested quantities (reorder quantity, or enough to reach a target level).

### 8.6 Tasks and schedule

- **My tasks** (the default for staff): tabs for Today, Upcoming, Overdue and Done; big tap targets; mark done with an optional comment or photo.
- **All tasks** (owner/manager): filter by person, status, due date and priority. Create a task with title, assignee, due date and optional time, priority, note, checklist, and an optional link to a PO or item.
- **Recurring tasks:** "Repeat" options in plain words (every day; every week on…; every month on day…; every N days), with an optional end date. Generated by a daily scheduled command. Editing the rule changes future instances only.
- **Calendar:** day agenda (mobile default), week view, month view. Shows tasks and expected PO deliveries.
- **Comments with photos:** resize photos on the server and strip EXIF data (including GPS location).

### 8.7 Home ("Today")

- **Owner/manager:** "Needs attention" (low-stock count, overdue tasks, overdue deliveries, POs waiting for approval), deliveries expected today, today's tasks by person, recent activity. Every number links to the matching filtered list.
- **Staff:** their tasks for today and overdue ones, plus the quick actions they're allowed (Stock in, Stock out, Receive goods).
- No vanity charts. Plain lists and numbers that lead somewhere.

### 8.8 Reports

Each report has filters, CSV/XLSX export and a print view: stock summary (quantity and value by category/location), low stock / reorder list, item movement history, wastage and damage, purchases by supplier and by month, pending and overdue deliveries, supplier dues, payments made, tasks completed/overdue by person.

### 8.9 Settings (owner only)

Business profile and logo, GST settings, document prefixes and numbering, units, categories, locations, stock rules (negative stock, over-receiving), PO approval threshold, default PO terms, default language, **full data export** (ZIP of CSV/XLSX files), close business (export + 30-day grace period + deletion).

### 8.10 Cross-cutting features

- **Global search** (press `/` on desktop; search bar on mobile) across items, suppliers, POs and tasks; grouped results; fuzzy matching with `pg_trgm`; works with Gujarati and Hindi text.
- **"+ New" menu** with the five most common actions.
- **In-app notifications** (bell icon): task assigned to you, task overdue, PO needs approval, goods received. Optional daily email digest for owners. No automatic WhatsApp/SMS in v1.
- **Help:** a one-line "What is this page for?" on each page; help pages per module in all three languages; a "Contact support on WhatsApp" link to Rudra's number; slots for short video links.
- **Audit log page** for owners: who did what and when, with filters.

### 8.11 Platform admin (Rudra only)

A separate area (don't use the Django admin for daily work): approve or suspend businesses; set plan limits (users, items); view usage counts (never business contents); broadcast a notice banner. **Support access:** an owner can grant Rudra time-limited access (e.g. 24 hours) from Settings; every access is logged and visible to the owner. The Django admin stays restricted to the superuser, behind 2FA, at a non-default URL, for emergencies only.

---

## 9. Usability rules for non-technical users

Use patterns from the GOV.UK Design System and India's UX4G design system.

1. **Use the words owners actually say.** Many Gujarati and Hindi speakers use English loanwords for business terms (stock, order, bill, supplier). Build `docs/i18n-glossary.md` with pilot users; avoid formal, Sanskritised terms nobody uses at a shop.
2. **One main action per page**, visually obvious and in the same place on every page. Secondary actions go in a "More" menu.
3. **Buttons say what happens:** "Save order", "Send to supplier", "Mark goods received". Never "Submit" or "OK".
4. **Every icon has a text label** in navigation and on buttons. Icon-only is allowed only for universal actions (close, search) and must have an `aria-label`.
5. **Forms:** labels above fields; hints in plain words; smart defaults (today's date, last rate, default location); numeric keypad for numbers; no required field without a reason; errors shown next to the field and summarised at the top; **typed data is never lost on an error**.
6. **Irreversible actions** get a confirmation that states the consequence in one line. Reversible ones prefer undo (archive + "Undo" toast) over a dialog.
7. **Empty states** explain what the page is for and offer the first action (plus import where it applies).
8. **Status uses text + icon + color**, never color alone.
9. **Touch targets** at least 44×44 px. Base font size at least 16 px (consider 17 px). Line height at least 1.6 for Gujarati and Hindi text.
10. **Fast feedback:** every action shows a result (toast or inline message) within a second; long operations show progress.
11. **Don't make people remember:** show stock and last rate while ordering; show pending quantity while receiving.
12. **Consistency:** the same filter bar, table, list row and page header pattern everywhere.
13. **Test with real people** (Phase 7): watch an owner and a staff member do five tasks without help, and note where they hesitate.

---

## 10. Navigation and page anatomy

**Top-level sections (maximum 7).** Desktop: top bar with text labels and a sub-nav row for a section's pages (D-023). Mobile: bottom bar with **Home, Stock, Orders, Tasks, More**.

1. **Home**
2. **Stock**: Items, Stock in/out, Count, Transfers
3. **Purchases**: Orders, Receive goods, Suppliers, Payments
4. **Tasks**: My tasks, All tasks, Calendar, Repeating tasks
5. **Reports**
6. **Team**
7. **Settings**

On mobile, "More" holds Reports, Team, Settings, Help, language and logout.

**Every page uses the same anatomy:** breadcrumb (desktop) or back button (mobile) → page title + one primary action → filter/search row (state kept in the URL query string so Back and sharing work) → content (table on desktop, list rows on mobile) → pagination.

The header shows the business name and logo, with a business switcher if the user belongs to more than one business. **Every page is reachable within two taps/clicks from Home or through search, and every record has its own URL.**

---

## 11. Visual design: genuine, not AI-generated

### 11.1 What makes a UI look AI-generated (avoid all of it)

- Inter/Roboto/system font everywhere with no decision behind it.
- Indigo/violet accents (`#6366f1`, `#8b5cf6`, `#7c3aed`), purple-blue gradients, gradient text, glassmorphism, glowing shadows.
- An unmodified Tailwind/shadcn/admin-template look: everything in soft-shadow rounded cards, the same card grid on every page, very large corner radius, pill buttons everywhere.
- Emoji used as icons, sparkles ✨ and rockets 🚀, decorative left stripes on cards with no meaning, abstract blobs, meaningless charts.
- Fake statistics, fake testimonials, lorem ipsum, placeholder names like "John Doe" or "Acme Corp".
- Marketing copy inside a work tool ("Supercharge your workflow!"), exclamation marks, vague labels.
- Perfect symmetry with no hierarchy, or airy landing-page spacing in a tool people use all day.

### 11.2 Our direction: "the shop's register, made calm"

A tool that feels like a well-kept *khata* (account register): clear, dense where it needs to be, trustworthy and quiet. Every choice must have a project-specific reason written in `docs/DESIGN.md`.

- **Typography:** the Anek family: Anek Latin, Anek Devanagari and Anek Gujarati (designed by an Indian type foundry so Latin, Devanagari and Gujarati sit well together; see D-022). A type scale of 4–5 sizes at most; weight and spacing do the hierarchy work. **Tabular numerals in every table.** Check that the font supports them; if not, choose a solution for numeric cells and explain it.
- **Color:** light theme. Paper-white surfaces, ink-dark text (not pure black), and **one primary color: a deep ink blue** (start near `#1F4A7A` and tune for contrast), used only for primary actions and links. Semantic colors (success, warning, danger, info) appear only where they carry that meaning. No gradients.
- **Shape:** small radius (4–6 px), 1 px borders, almost no shadows (only for overlays such as dialogs and menus).
- **Tables:** ruled rows like a register, right-aligned amounts, `₹` with Indian digit grouping, sticky header, clear hover/focus. Comfortable density on mobile, with a compact option on desktop.
- **Cards** only for clickable or interactive groups. Otherwise prefer sections, dividers and lists.
- **Imagery:** no stock photos or decorative illustrations inside the app. The business logo and item photos are the only images, unless Rudra approves a few simple empty-state illustrations.
- **Motion:** minimal, 150 ms or less, and respects `prefers-reduced-motion`.
- **Copy:** plain, short, specific and calm. No emojis. Numbers formatted the Indian way (`₹1,25,000.00`).

### 11.3 References (study them; don't copy them)

- **Primary direction:** Tally Prime (density, keyboard flow, familiar to Indian accountants) combined with the **GOV.UK Design System** (plain language, form and error patterns).
- **India context:** **UX4G**, the Government of India's design system.
- **Secondary details only:** Zoho Inventory (purchase flows and statuses), Stripe Dashboard (tables), Basecamp (plain, warm wording).
- **Don't adopt** the look of AdminLTE, Tabler, CoreUI or Material dashboards. Studying their component structure is fine.

### 11.4 Design process

1. **Phase 0:** create **two distinct directions** as static HTML mockups of three screens (Home on mobile, Items list on desktop, New PO on mobile) with realistic Indian small-business content, including at least one screen in all three languages. Rudra picks one.
2. **Phase 1:** build an internal, staff-only `/styleguide` page showing tokens, type, buttons, form fields, errors, tables, list rows, badges, dialogs, toasts and empty states in English, Gujarati and Hindi.
3. **Before closing each phase, run the "screenshot test":** put our screens next to screenshots of Zoho, Tally and Stripe. If ours looks like a template, fix it.

---

## 12. Languages, numbers and dates

- **Django i18n:** wrap every user-facing string (templates and Python) for translation. Languages: `en`, `gu`, `hi`. Use `LocaleMiddleware`, store the preference on the User, and put a language switcher in the header and on the login page.
- **Translation workflow:** you may draft Gujarati and Hindi translations, but mark them as drafts. Produce a review sheet (CSV: key, English, draft, context) for native speakers. Translations are never "final" until Rudra confirms they were reviewed. Use the glossary consistently.
- **Indian number grouping** (`1,23,45,678.00`): verify whether Django's locale formatting does this for `en-IN`, `gu` and `hi`. If not, implement and test a formatting filter.
- **Digits:** Western digits (0–9) by default in all languages; confirm with pilot users.
- **Amount in words** in the Indian system (lakh, crore) on PDFs.
- **User data in any script:** item names and notes can be Gujarati, Hindi or English (or a mix). Search and sorting must handle it.
- **Fonts:** load only the script fonts needed (`unicode-range` / per language), as subset woff2 files; preload the primary font.

---

## 13. Security and privacy

Map controls to the **OWASP Top 10:2025**. Broken Access Control is #1, so the tenant and role checks are the most important code in this app.

- **Access control:** tenant scoping + role checks in every view; the isolation and permission harness (6.3); public IDs in URLs; object-level checks on downloads (PDFs, photos) served through **signed, expiring URLs**.
- **Authentication:** Argon2 hashing; lockout/rate limits on login, password reset and invites; session cookies `Secure`, `HttpOnly`, `SameSite=Lax`; session rotation on login; "Log out all devices"; TOTP 2FA optional for owners and required for platform admin.
- **CSRF** on every form, including htmx requests (send the token in a header).
- **XSS:** autoescaping; never `|safe` on user data; strict CSP with nonces via Django's built-in CSP; no inline event handlers; configure htmx so it needs no `eval` and injects no inline styles (check the htmx config options).
- **Headers:** HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'`; HTTPS only.
- **Uploads:** validate type and size; re-encode images with Pillow; strip metadata; store in private object storage; serve through signed URLs.
- **Secrets** live in environment variables only; `.env` is git-ignored; `DEBUG=False` in production; `python manage.py check --deploy` is clean.
- **Supply chain:** pinned dependencies with a lock file; pip-audit in CI; Dependabot; vendored JS libraries with version and checksum recorded; **no third-party CDNs at runtime**.
- **Logging:** structured logs; never log passwords, tokens or full phone numbers; Sentry with PII scrubbing; an audit trail for business actions.
- **Exceptional conditions** (OWASP 2025 A10): handle errors explicitly; transactions roll back completely; users see a friendly message with a reference ID; never a stack trace.
- **Privacy, India's DPDP Act 2023 and DPDP Rules 2025:** collect the minimum data; show a privacy notice at sign-up; provide privacy policy and terms pages (**clearly marked as drafts for a lawyer to review**); data export for owners; a business deletion workflow with a retention policy; a breach-response runbook; a grievance contact. Rudra will confirm the legal obligations with a lawyer. **Never claim legal compliance in the UI.**

---

## 14. Reliability, performance and operations

- **Hosting** (verify in Phase 0 and present the monthly cost to Rudra): Docker web service on a **paid** Render plan (free web services sleep when idle); Render managed Postgres on a **paid** plan with automated backups and point-in-time recovery (**free Render databases expire after 30 days, so never use one for clients**); a Render cron job for scheduled commands (recurring tasks, notification digests, backup export); object storage for uploads plus an independent nightly encrypted `pg_dump` copy. Choose the region closest to users in India.
- A pre-deploy command runs migrations; a health-check endpoint; zero-downtime deploys.
- **Staging** environment separate from production, with its own database and no real client data.
- **Backups:** a monthly restore drill into staging, documented in `docs/runbooks/backup-restore.md`.
- **Monitoring:** Sentry for errors; an uptime check that alerts Rudra by phone/email.
- **Email:** a transactional email provider for owner password resets, invites and digests, with SPF/DKIM configured on the domain.
- **Performance budgets:** typical server time under 300 ms per page for a business with 10,000 items and 50,000 movements (seed that volume in development to test); usable on throttled "Slow 4G" with low/mid-range Android emulation; small total JavaScript (htmx + our modules); no N+1 queries (use `select_related`/`prefetch_related`; check with django-debug-toolbar in dev); an index for every list filter.
- **PWA:** web app manifest, icons, and a service worker that caches static assets and shows an offline page ("You are offline. Nothing was saved."). No offline data entry.
- **Browsers:** current Chrome on Android (top priority), Chrome/Edge on desktop, Safari on iOS (last two major versions), Firefox.

---

## 15. Testing and quality gates

- **Unit tests for services:** stock movements and balances; average cost; negative-stock rules; PO totals and GST (intra-state vs inter-state, rounding); numbering per financial year; partial receipt, over-receipt and double submission; recurrence generation; the permission matrix.
- **Concurrency tests:** two simultaneous receipts for the same item and location produce the correct final stock; two POs created at the same moment get different numbers.
- **Tenant isolation harness** covering every URL (6.3), plus permission tests per role.
- **End-to-end tests (Playwright, Python):** owner onboarding; create item → create PO → send → receive part → receive the rest → record payment; staff completes a task with a photo; switching to Gujarati and Hindi on key pages; a 360×800 mobile viewport.
- **Accessibility:** automated checks (axe through Playwright) plus a manual keyboard pass; target WCAG 2.2 AA.
- **CI (GitHub Actions) must pass before merging:** ruff, tests against Postgres, `makemigrations --check`, `check --deploy` with production settings, pip-audit, `compilemessages`.
- **A phase is not done while any test is failing or skipped.**

---

## 16. Phased plan

One phase at a time. **Wait for my go-ahead between phases.** For each phase: start with `/plan`; get my approval; build in small commits; finish with tests passing, docs updated, a learning doc (Section 20), and a short demo script I can follow myself.

### Phase 0: Research, questions, decisions (no app code)

- **Research** and write `docs/research/RESEARCH_NOTES.md` with links and the date checked:
  - current stable versions and compatibility (Python, Django 6.1, psycopg, WeasyPrint, htmx 2, the auth library, storage and testing libraries);
  - Django multi-tenancy patterns (shared schema with tenant foreign key vs schema-per-tenant vs row-level security);
  - django-allauth vs built-in auth for phone-number login without SMS;
  - Render's current pricing, regions, backups and Docker deploys;
  - WeasyPrint with Gujarati/Hindi fonts (do a real test render);
  - Indian number formatting in Django;
  - current GST rates after GST 2.0, CGST/SGST/IGST rules for POs, and the GSTIN checksum algorithm;
  - WCAG 2.2 AA key criteria;
  - the DPDP Rules timeline;
  - how Zoho Inventory and Vyapar handle POs, receiving and stock adjustments;
  - GOV.UK and UX4G patterns for forms and errors.
- **Ask me, in one batch:** product name and domain; the pilot businesses and their types; invite-only vs a public request form; whether pilot clients are GST-registered; whether they need multiple locations; whether staff have smartphones and email; default language per pilot; must-have reports; hosting budget; support WhatsApp number; any brand color preferences.
- Write `docs/DECISIONS.md` (decision, options considered, reason, date).
- Produce the **two design directions** (Section 11.4). I pick one.
- Create `CLAUDE.md` (Section 20).
- **Exit:** questions answered, decisions approved, design direction chosen.

### Phase 1: Foundation

Repository setup, settings split, Docker Compose (Postgres + app with WeasyPrint's system libraries), custom User, core layout (top bar + bottom bar, D-023), design tokens and components, `/styleguide`, i18n scaffolding with a language switcher, error pages (404/403/500), CI, pre-commit.
**Exit:** the styleguide works in English, Gujarati and Hindi at 360 px and on desktop; tests and CI are green; `check --deploy` passes with production settings.

### Phase 2: Accounts, businesses, team, permissions

Login/logout/password reset, invites, Business/Membership/Role, tenant middleware and scoped managers, the isolation harness, permission decorators, the onboarding wizard, Team and Roles pages, the audit log, platform-admin approval.
**Exit:** isolation and permission tests cover every URL.

### Phase 3: Items and stock

Units, categories, locations, items, stock in/out/correct/transfer, the ledger, low stock, import/export. First-login setup gains units (in the language step) and "add items" (D-027).
**Exit:** stock tests pass, including concurrency; import reports bad rows clearly.

### Phase 4: Suppliers and purchasing

Suppliers, POs (approval, revisions), GST, PDF, sharing, receiving, payments, dues, reorder-from-low-stock.
**Exit:** full PO-lifecycle tests pass; PDFs checked visually in all three languages.

### Phase 5: Tasks and schedule

Tasks, comments and photos, the recurrence command, calendar, notifications.
**Exit:** recurrence tests pass; staff permissions verified.

### Phase 6: Home, reports, search, help

"Today" screens, reports and exports, global search, help pages, notification digests.
**Exit:** performance budget met with the seeded data volume.

### Phase 7: Language, accessibility, usability, polish

Translation drafts and the review sheet, accessibility audit and fixes, performance pass, PWA, a usability test script that Rudra runs with 2–3 real people, and the resulting fix list.
**Exit:** every high-priority issue fixed.

### Phase 8: Production and pilot

Dockerfile, Render setup (staging + production), object storage, backups and a restore drill, Sentry, uptime alerts, email, domain and HTTPS, the security checklist, legal page drafts, runbooks (deploy, rollback, restore, incident), and the finished platform admin.
**Exit:** the launch checklist (Section 18) is complete and the first pilot business is onboarded.

---

## 17. Definition of done (every feature)

- Works for each role that should have it and is blocked for the others (with tests).
- Tenant-isolated (the harness covers it).
- Works at 360 px and on desktop; usable by keyboard; labels and errors are accessible.
- Every string is translatable, and layout is checked in Gujarati and Hindi for overflow.
- Empty, loading, error and success states are designed.
- Audit events are recorded for business actions.
- No N+1 queries on list pages.
- The learning doc explains what was built, where it lives, how data flows and how to debug it.

---

## 18. Launch checklist (before the first real client)

- [ ] Paid database with automated backups; restore tested in staging
- [ ] `check --deploy` clean; HTTPS and HSTS on; CSP active with no console violations
- [ ] Sentry and uptime alerts reach Rudra
- [ ] Isolation and permission tests green; a manual cross-tenant test done
- [ ] Privacy policy and terms reviewed by a lawyer; support contact visible
- [ ] Data export works; the business deletion process is documented
- [ ] Translations of key screens reviewed by native speakers
- [ ] Usability test done with at least 2 owners and 1 staff member
- [ ] Runbooks written; Rudra can deploy, roll back and restore alone
- [ ] No sample or fake data in production

---

## 19. Never do these

- Never query tenant data without the business filter, or trust an ID from the browser without scoping it.
- Never use `float` for money or quantity. Never edit or delete stock movements.
- Never hard-delete business records (archive instead). Only drafts may be deleted.
- Never add TypeScript, React/Vue/Svelte, Tailwind/Bootstrap or any CSS framework, jQuery, Alpine.js, or a JS bundler without Rudra's written approval.
- Never load fonts, scripts or styles from third-party CDNs in production.
- Never put secrets in code or git. Never log passwords, tokens or personal data.
- Never ship lorem ipsum, fake testimonials, fake statistics, placeholder people or emoji icons. Realistic sample data belongs only in development/test seeds. It must never contain a real business's GSTIN.
- Never show stack traces or raw errors to users.
- Never edit a migration that has already been applied. Never squash migrations without asking.
- Never mark a phase done with failing or skipped tests, or without updating the docs.
- Never silently invent requirements. Ask, or record the assumption in `DECISIONS.md` and tell Rudra.

---

## 20. Files to maintain

- **`CLAUDE.md`** (project root), **under 200 lines:** stack; commands (run, test, lint, migrate, compile translations) for both Windows/PowerShell and Docker; folder map; conventions; the "Never do these" list; and the line "At the start of every session, read `docs/PROGRESS.md`; consult sections of `docs/PROJECT_BRIEF.md` as needed." **Don't `@`-import this whole brief into `CLAUDE.md`:** it would load into every session and dilute the instructions.
- **`docs/PROJECT_BRIEF.md`:** this file. Change it only with Rudra's approval and note every change in `DECISIONS.md`.
- **`docs/PROGRESS.md`:** current phase, done, in progress, next steps, open questions, known issues. Update it at every checkpoint and before a session ends.
- **`docs/DECISIONS.md`:** the decision log.
- **`docs/DESIGN.md`:** design decisions with reasons, and the design tokens.
- **`docs/i18n-glossary.md`:** business terms in English, Gujarati and Hindi.
- **`docs/research/RESEARCH_NOTES.md`:** Phase 0 research with sources and dates.
- **`docs/learning/phase-N-<name>.md`:** teaching notes for Rudra: folder map; an end-to-end request trace for one feature (URL → view → service → model → template); key functions and who calls them; a data-flow diagram (Mermaid or text); common errors and how to debug them; exercises.
- **`docs/runbooks/`:** deploy, rollback, backup-restore, incident/breach response, onboarding a new business.
