# Phase 2: Accounts, businesses and the team — what we built and how it works

Phase 2 is the security core that every later phase stands on: who you are (sign-in),
which business you are working in (tenancy), and what you may do there (roles and
permissions). Read it once top to bottom, then use it as a reference. New Django ideas
are explained where they first appear, with the file to look at.

## 1. What exists now

| Where | What it is |
|---|---|
| `apps/gst/` | Indian states with GST codes (`states.py`), GSTIN checks with plain-language errors (`gstin.py`) |
| `apps/businesses/models.py` | `Business`, `Role`, `Membership`, `Invite`, `AuditEvent` |
| `apps/businesses/tenancy.py` | `TenantModel`, the base for every model that belongs to one business |
| `apps/businesses/permissions.py` | every permission code with its plain label, and the four default roles |
| `apps/businesses/middleware.py` | sets `request.business` and the django-scopes scope for each request |
| `apps/businesses/decorators.py` | `@member_required`, `@permission_required("team.manage")` |
| `apps/businesses/services.py`, `roles.py`, `invites.py`, `setup.py` | the business rules (all writes go through these) |
| `apps/businesses/audit.py` | `audit.record()` and the Activity page's wording |
| `apps/accounts/` | sign-in (phone or email), lockout, two-step sign-in, password links, Account page |
| `apps/operator/` | Rudra's area: businesses, owner invites, pause, member limit |
| `tests/url_registry.py` | the isolation harness: every URL with who may open it |
| `tests/e2e/test_journey.py` | the whole journey in a real browser |

## 2. The data model

```mermaid
erDiagram
    User ||--o{ Membership : "has"
    Business ||--o{ Membership : "has"
    Business ||--o{ Role : "has"
    Role ||--o{ Membership : "given to"
    Business ||--o{ Invite : "sends"
    Role ||--o{ Invite : "for"
    Business ||--o{ AuditEvent : "records"
```

- **One User, many businesses.** A person signs in once. A `Membership` joins them to a
  business with one `Role`. The unique constraint `(business, user)` stops duplicates.
- **Roles hold permission codes** in a Postgres `ArrayField`: `["items.view",
  "team.manage", ...]`. Four default roles come with every business (Owner, Manager,
  Staff, Accountant; `system_key` set). Owners can add custom roles.
- **Foreign keys** (`models.ForeignKey`) are links between tables. `on_delete=PROTECT`
  means "refuse to delete the row while something points at it". We never hard-delete
  business records (CLAUDE.md), so PROTECT is a second guard.
- **Constraints** (`Meta.constraints`) are rules Postgres itself enforces, even if our
  Python code has a bug: unique pairs, "a Business with GST must have a GSTIN".
- **`public_id`** (UUIDv7) is what URLs show (D-009). The number `id` never leaves the server.

## 3. Django ideas, in the order you meet them

- **Custom managers and QuerySets** (`tenancy.py`): `Model.objects` is a *manager*. We give
  tenant models a QuerySet with `for_business(b)`, so `Membership.objects.for_business(b)`
  reads like what it does.
- **django-scopes**: the safety net. Inside a request the middleware opens
  `scope(business=b)`; any tenant query outside a scope raises `ScopeError` instead of
  quietly returning every business's rows. Tests and the operator area use
  `scopes_disabled()` on purpose, and you can grep for it.
- **Transactions and `select_for_update()`** (`services.py`): `transaction.atomic()` makes
  several writes succeed or fail together. `select_for_update()` locks the rows it reads
  until the transaction ends, so two owners clicking at once can't both remove the last
  Owner, or both pass the member limit.
- **Authentication backends** (`apps/accounts/backends.py`): Django asks each backend in
  `AUTHENTICATION_BACKENDS` "who is this?". Ours accepts `98765 43210`, `+91 98765 43210`
  or an email, normalises it, and checks the password.
- **Sessions**: after sign-in Django stores the user's id in the session (a row in the
  database; the browser only holds a random `sessionid` cookie). "Remember this device"
  sets the session to 30 days; otherwise it ends when the browser closes.
- **Session hash and "log out other devices"**: each session also stores a fingerprint of
  the password hash. Change the password and every other session stops matching. We add
  `session_version` to that fingerprint (`User.get_session_auth_hash`), so adding 1 to it
  signs out everywhere else without a password change.
- **django-axes**: counts wrong passwords per (number, IP). Five in a row lock that pair
  for 15 minutes, with a plain page saying so.
- **Decorators** (`decorators.py`): a function that wraps a view.
  `@permission_required("team.manage")` checks `request.membership.role` before the view
  runs and raises `PermissionDenied` (our friendly 403 page) if the role lacks the code.
- **Middleware with state** (`middleware.py`): `TenantMiddleware` reads the chosen business
  from the session, checks the membership and that the business isn't paused, sets
  `request.business`, and wraps the view in the django-scopes scope.
- **Template tags with logic**: `{% can "team.manage" %}...{% endcan %}` shows a button only
  to roles that may use it. Hiding a button is a courtesy, not security: the decorator is
  the real check.
- **Forms and ModelForms** (`forms.py`): a `Form` declares fields and their checks; a
  `ModelForm` builds the fields from a model. `form.is_valid()` runs the checks;
  `form.cleaned_data` holds the tidy values. `Business.clean()` adds model-level rules
  (GSTIN against the chosen state), and errors are attached to the field that caused them.
- **Token generators** (`apps/accounts/tokens.py`): a link to set a new password carries a
  signed token built from the user's id, password hash, last login and `session_version`.
  When any of those change, the link stops working: so it works once, and never after
  "log out other devices". It also expires after 72 hours.
- **Invite tokens are different** (`invites.py`): a random secret goes in the link, and
  only its SHA-256 hash is stored. Someone who reads the database still can't use an invite.
- **Email with `MAILERS`**: Django 6.1's email setting. The console in development (look in
  `docker compose logs web`), memory in tests (`mail.outbox`), SMTP in production.
- **django-otp**: two-step sign-in with an authenticator app (TOTP) plus ten one-time
  recovery codes. `OTPMiddleware` adds `request.user.is_verified()`.
- **Messages framework**: `messages.success(request, "...")` stores a message in the session;
  the next page shows it as a toast. It is translated when it is created, so we create it in
  the language the next page will use (see "Common errors").

## 4. Trace: an owner opens a team member's page

`GET /team/0193f.../` with cookies `sessionid` and `django_language=gu`.

```mermaid
sequenceDiagram
    participant B as Browser
    participant M as Middleware
    participant D as Decorator
    participant V as team_member view
    participant DB as Postgres
    B->>M: GET /team/<public_id>/
    M->>M: Session → Locale (gu) → Auth: request.user
    M->>M: OTP: verified? · TwoFactor: 2FA on but no code → redirect to /sign-in/code/
    M->>DB: TenantMiddleware: active memberships of this user
    M->>M: business from session · not paused · scope(business=b) opened
    M->>D: @permission_required("team.manage")
    D->>D: role has team.manage? no → 403 page
    D->>V: yes → team_member(request, public_id)
    V->>DB: get_object_or_404(Membership.objects.for_business(b), public_id=...)
    DB-->>V: not in this business → 404 (never 403: nobody learns it exists)
    V-->>B: 200 with the member's page (in Gujarati)
```

On `POST /team/<id>/role/` the view does no rule-checking itself. It calls
`services.change_role(...)`, which locks the business's memberships, refuses to remove the
last Owner, saves, and writes an `AuditEvent`, all in one transaction.

## 5. How the harness proves isolation

`tests/url_registry.py` lists **every** URL with a spec. 41 URLs today:

| Spec | Meaning | Count |
|---|---|---|
| `Public()` | anyone | 6 |
| `SignedIn()` | any signed-in person | 8 |
| `Operator()` | Rudra only, with two-step sign-in | 8 |
| `Tenant(perm)` | a member whose role has `perm` | 10 |
| `TenantObject(perm, make)` | as above, for one object; `make` builds it | 9 |

`tests/test_isolation.py` generates tests from that table: anonymous people are sent to
sign in; people with no business, or a paused one, are stopped; a role without the
permission gets 403; and for each `TenantObject`, someone in business B asks for business
A's object by GET **and** POST, gets 404, and A's row is unchanged afterwards. A URL that
isn't registered makes the suite fail, so a new page can't skip the checks.

## 6. Common errors and what they mean

| You see | Usually means | Do this |
|---|---|---|
| `ScopeError: A scope on dimension(s) business needs to be active` | a tenant query ran outside a request (shell, test, command) | wrap it in `with scope(business=b):`, or `scopes_disabled()` if it truly spans businesses |
| `test_every_url_is_registered` fails | a new URL isn't in `tests/url_registry.py` | add a spec for it |
| A form error shows at the top, not under the field | `clean()` raised a plain `ValidationError` | raise `ValidationError({"field": "message"})` |
| In a template, `{{ groups.items }}` shows nothing | Django looks up the key `"items"` before the `.items()` method | build the list in the view |
| A toast is in English on a Gujarati page | the message was translated before the language changed | create it inside `translation.override(new_language)` |
| `NoReverseMatch: password_reset_done` | Django's reset view wants its default "done" URL | set `success_url` on the view |
| Can't sign in after 5 tries, even with the right password | django-axes lockout | wait 15 minutes, or `docker compose exec web python manage.py axes_reset` |
| Lost phone with two-step sign-in | no code and no recovery codes | `docker compose exec web python manage.py reset_2fa "+91 98765 43210"` after checking who is asking |
| `ModuleNotFoundError: segno` in the running app | the `web` container predates a new package | `docker compose up -d --build web` |
| Production start fails: `DJANGO_ADMIN_URL must end with "/"` | the admin address isn't set, or is `admin/` | set it to something unguessable like `ops-7f3k9qx2/` |
| `uv not found` in the git hook | uv isn't on PATH for git | see `docs/PROGRESS.md`, "Setup notes" |

## 7. Exercises (optional, each on its own `exercise/*` branch)

1. Add the permission "Can export reports" (`reports.export`) to the catalogue in
   `permissions.py` and to the Accountant role, with a test that the Accountant has it and
   Staff doesn't. Then look at the Roles page: the new checkbox appears by itself.
2. Add a URL `team/<uuid:public_id>/history/` that does nothing yet. Run
   `pytest tests/test_url_registry.py` and watch it fail; then write its `TenantObject`
   spec and watch the generated isolation tests run for it.
3. On a member's page, the only Owner can press "Turn off" for themselves and is refused
   with a message. Hide that button when they are the last active Owner. Write the test
   first (`apps/businesses/tests/test_team.py`).
