# Phase 1: Foundation — what we built and how it works

This is your guide to the code that exists after Phase 1. Read it top to bottom once, then
use it as a reference. Each Django and Docker idea is explained the first time it appears,
with the file where you can see it in use.

## 1. What exists now

| Where | What it is |
|---|---|
| `compose.yaml`, `Dockerfile`, `docker/postgres/init/` | the local stack: Postgres 18, a one-shot `migrate` service, the `web` dev server |
| `config/settings/` | settings: `base.py` (shared), `dev.py`, `test.py`, `prod.py` |
| `config/urls.py` | the root URL list |
| `apps/accounts/` | the custom `User` model (signs in with a phone number) |
| `apps/core/` | layout, navigation, formatting (`inr`), components, `/styleguide/`, error pages, request codes |
| `templates/` | `base.html`, components, error pages |
| `static/` | CSS (tokens, layout, components), JS modules, fonts, icons, vendored htmx |
| `locale/gu/`, `locale/hi/` | draft Gujarati and Hindi translations (not native-reviewed) |
| `tests/` | URL registry (the isolation harness), dependency smoke tests, `e2e/` browser tests |
| `tools/` | font build, vendored-asset download with hash checks |
| `.github/` | CI workflow and Dependabot |

## 2. Docker, in the order you meet it

- **Image:** a frozen filesystem with everything installed (Python, Pango, our packages). Built
  from the `Dockerfile`. `karobar-dev` is ours.
- **Container:** a running copy of an image. Stop it and anything written inside it is gone,
  unless it was in a volume or bind mount.
- **Dockerfile stages:** `base` (Python + WeasyPrint's system libraries + runtime packages),
  `dev` (adds test tools and Chromium), `prod` (copies the code, collects static files, runs
  gunicorn). `--target prod` picks a stage.
- **Layer cache:** each `RUN`/`COPY` line is a layer. We copy `pyproject.toml` and `uv.lock`
  *before* the code, so editing a `.py` file doesn't reinstall packages.
- **Compose services:** `db`, `migrate`, `web` in `compose.yaml`. `depends_on` with
  `service_healthy` / `service_completed_successfully` sets the start order.
- **Named volume** (`pgdata`): Docker-managed storage that survives `docker compose down`.
  `docker compose down -v` deletes it, and with it your local database.
- **Bind mount** (`.:/app`): your project folder appears inside the container, so edits show
  up at once without a rebuild.
- **`.env`:** secrets for your machine only. Compose reads it and fills `${DB_APP_PASSWORD}`.
  `.env.example` shows the names; `.env` is git-ignored.
- **Two database roles** (D-007): `karobar_owner` owns the tables and runs migrations;
  `karobar_app` (what the running app uses) can only read and write rows. If the app is ever
  tricked into running SQL, it can't drop a table.

## 3. Django, in the order you meet it

- **Project vs app:** the *project* is `config/` (settings and root URLs). An *app* is one area
  of the product (`apps/accounts`, `apps/core`) with its own models, views and templates.
- **Settings:** plain Python. `base.py` holds everything shared; the others import it and
  change a few values. Secrets come from environment variables via `environs`
  (`env.str("DJANGO_SECRET_KEY")`), so they never sit in git.
- **`manage.py`:** the command-line entry point: `migrate`, `makemigrations`,
  `createsuperuser`, `makemessages`, and our own `export_translation_review`.
- **Models → migrations → tables:** `apps/accounts/models.py` describes `User` in Python.
  `makemigrations` writes `migrations/0001_initial.py` (the recipe); `migrate` runs the recipe
  against Postgres. Never edit a migration that has been applied; make a new one.
- **Why the custom User came first:** changing `AUTH_USER_MODEL` after the first migration is
  one of the most painful changes in Django. Ours logs in with `phone`, stores E.164
  (`+919876543210`), and keeps emails unique regardless of case.
- **The ORM:** `User.objects.filter(is_staff=True)` becomes SQL for you. From Phase 2, tenant
  data is always fetched with `Model.objects.for_business(b)`.
- **The admin:** `/admin/`, generated from models (`apps/accounts/admin.py`). Operator staff use
  it until Phase 2 builds real sign-in pages.
- **URLconf:** `config/urls.py` matches the path, then hands off to `apps/core/urls.py`. Each
  URL has a name (`core:styleguide`), and templates link with `{% url 'core:styleguide' %}`.
  **Every new URL must be listed in `tests/url_registry.py`**, or `test_url_registry.py` fails.
- **Views:** functions that take a request and return a response (`apps/core/views.py`). Ours
  stay thin: check permission, read input, call a service, render a template.
- **Templates and inheritance:** `templates/base.html` defines blocks (`heading`, `content`);
  pages `{% extends "base.html" %}` and fill them. `{% include %}` reuses a component with
  arguments (`components/field.html`). `{% partialdef %}` marks a piece htmx can ask for alone
  (`core/styleguide.html#stock-table`).
- **Static files:** CSS, JS, fonts, icons in `static/`. `{% static 'css/tokens.css' %}` gives the
  URL. In production `collectstatic` copies them with content-hashed names
  (`tokens.979b047d5284.css`) and WhiteNoise serves them with long cache headers.
- **Context processors:** functions that add values to every template
  (`apps/core/context_processors.py` adds `PRODUCT_NAME` and the nav).
- **Template tags and filters:** `apps/core/templatetags/core.py`: `{% icon "package" %}`,
  `{{ amount|inr }}`, `{% field_widget %}`.
- **Middleware:** layers every request passes through on the way in and the response on the
  way out, like an onion. Our order (`config/settings/base.py`):

  ```
  RequestIDMiddleware          gives the request its code (outermost: sees everything)
  SecurityMiddleware           HTTPS redirect, HSTS, nosniff
  ContentSecurityPolicyMiddleware   adds the CSP header on the way out
  WhiteNoiseMiddleware         answers /static/ requests early
  SessionMiddleware            loads the session (needed by the next two)
  LocaleMiddleware             picks the language: cookie → browser → English
  CommonMiddleware, CsrfViewMiddleware, AuthenticationMiddleware, MessageMiddleware, XFrameOptions
  ```
- **i18n:** strings are wrapped with `{% translate %}` / `gettext`. `makemessages` collects them
  into `locale/<lang>/LC_MESSAGES/django.po`; we write the translation; `compilemessages`
  turns it into the `.mo` file Django reads (the `migrate` service does this on every
  `docker compose up`). The language choice lives in a cookie (D-025).
- **Management commands:** `apps/core/management/commands/export_translation_review.py`
  writes a CSV for a native reviewer.
- **Content Security Policy:** the `Content-Security-Policy` header tells the browser to run
  scripts and load styles only from our own site. An injected `<script>` or `onclick="..."`
  won't run. That is why there are no inline scripts or `style=""` attributes anywhere. If one
  is ever truly needed, it carries `nonce="{{ csp_nonce }}"`, a random value that changes on
  every response, so an attacker can't guess it.
- **Request codes:** every response has an `X-Request-ID` like `7F3K-9QX2`. The 500 page shows
  it, and every log line starts with it. When an owner sends a screenshot of an error, search
  the logs for that code.

## 4. Trace: what happens on `GET /styleguide/`

```mermaid
sequenceDiagram
    participant B as Browser
    participant M as Middleware (in order)
    participant U as URLconf
    participant V as styleguide view
    participant T as Template engine
    B->>M: GET /styleguide/ (cookies: sessionid, django_language=gu)
    M->>M: RequestID → code 7F3K-9QX2
    M->>M: Session + Locale → language "gu" · Auth → request.user
    M->>U: config/urls.py → apps/core/urls.py → name core:styleguide
    U->>V: styleguide(request)
    V->>V: @staff_member_required: not staff? → redirect to /admin/login/
    V->>T: render("core/styleguide.html", data from styleguide_data.py)
    T->>T: extends base.html · context processors add nav + PRODUCT_NAME · {% translate %} picks Gujarati
    T-->>V: HTML
    V-->>M: HttpResponse 200
    M-->>B: + Content-Security-Policy, X-Request-ID, Content-Language: gu
    B->>B: loads CSS, fonts (only the Gujarati + Latin files), htmx, app.js
```

When you click **Refresh** on the table, htmx sends `GET /styleguide/?partial=stock-table` with
an `HX-Request` header. The same view sees it and renders only the `stock-table` partial, and
htmx swaps it into the page.

## 5. Common errors and what they mean

| You see | Usually means | Do this |
|---|---|---|
| `relation "accounts_user" does not exist` | migrations haven't run on this database | `docker compose run --rm migrate` |
| `permission denied for schema public` | a migration ran as the app role | migrations run as the owner: use the `migrate` service, not `web` |
| `Bind for 127.0.0.1:5432 failed: port is already allocated` | another Postgres is running on Windows | stop it, or change the left port in `compose.yaml` |
| `/bin/sh^M: bad interpreter` | a script has Windows line endings (CRLF) | `.gitattributes` forces LF; re-checkout the file |
| A page looks unstyled or a button does nothing; the console says *Refused to execute / apply* | CSP blocked an inline script or style | move it to a file in `static/` |
| Gujarati or Hindi text shows in English | the `.mo` files are old | `docker compose run --rm migrate` (it compiles them) |
| Template text like `{# ... #}` appears on the page | a `{# #}` comment spans lines; Django only supports one line | use `{% comment %}...{% endcomment %}` (a test checks) |
| `permission denied to create database` in pytest | something set `DJANGO_SETTINGS_MODULE=config.settings.dev` | pytest must use `config.settings.test` (from `pyproject.toml`) |
| `uv: command not found` in PowerShell | uv's Scripts folder isn't on PATH | see `docs/PROGRESS.md`, "Setup notes" |
| `Could not resolve 'deb.debian.org'` during `docker compose build` | Docker's network blipped | run the build again |
| WeasyPrint log: `.notdef glyph rendered` | a font file lacks a character | see D-022; PDFs need one family per script |

## 6. Exercises (optional, each on its own `exercise/*` branch)

1. Add an `--info` colour pair to `static/css/tokens.css` and an "Info" tag to the styleguide.
   Check that the text has at least 4.5:1 contrast on its background.
2. Write `format_inr` tests for ₹0.005 (rounds to ₹0.01) and −₹1,00,000.50, in
   `apps/core/tests/test_formatting.py`, then make them pass if they don't.
3. Add a `display_name` property to `User`: the first word of `full_name`, else the last four
   digits of the phone. Write the test first.

Create a branch with `git switch -c exercise/info-colour`, commit there, and open a pull
request so we can review it together.
