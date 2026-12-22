# syntax=docker/dockerfile:1
#
# One Dockerfile, three stages ("targets"):
#   base -> what every stage needs: Python 3.14, WeasyPrint's system libraries, the app's packages
#   dev  -> base + test/lint tools + Chromium for Playwright. Source code is bind-mounted, not copied.
#   prod -> base + a copy of the source, static files collected, translations compiled, gunicorn.
#
# Build one with:  docker build --target prod -t karobar:prod .

# The official uv image, pinned. We copy one binary out of it.
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.14-slim-trixie AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

# Pango + HarfBuzz: WeasyPrint uses them to lay out Gujarati and Hindi text in PDFs.
# gettext: makemessages / compilemessages for translations.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 gettext \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /usr/local/bin/uv

# The app never runs as root inside the container.
RUN useradd --create-home --uid 1000 app

WORKDIR /app

# Install packages before copying the code: this layer is cached until uv.lock changes,
# so editing a .py file doesn't reinstall everything.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project


FROM base AS dev

ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright

# poppler-utils (pdftotext, pdftoppm): tests read the order PDFs and turn them into PNGs
# to look at. Dev and CI only; production doesn't need it (D-055).
RUN uv sync --frozen --no-install-project \
    && playwright install --with-deps chromium \
    && chmod -R a+rX /opt/ms-playwright \
    && apt-get update \
    && apt-get install -y --no-install-recommends poppler-utils \
    && rm -rf /var/lib/apt/lists/*

USER app
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]


FROM base AS prod

COPY . .

# Build-time only values: collectstatic needs settings to import, not a real database.
RUN DJANGO_SETTINGS_MODULE=config.settings.prod \
    DJANGO_SECRET_KEY=build-only-not-secret \
    DJANGO_ALLOWED_HOSTS=localhost \
    DJANGO_ADMIN_URL=build-only/ \
    DATABASE_URL=postgres://build@localhost/build \
    sh -c "python manage.py collectstatic --noinput && python manage.py compilemessages --ignore=.venv" \
    && chown -R app:app /app

USER app
EXPOSE 8000
ENV DJANGO_SETTINGS_MODULE=config.settings.prod
# Render sets $PORT. Sync workers: the app has no long-lived connections.
# Access log: request code, method, path WITHOUT the query string, status, bytes, time.
# No IP address and no query string (they can hold personal data; brief Section 19).
# The logger class cuts the secret part out of links (/p/<token>/).
ENV GUNICORN_CMD_ARGS="--workers 3 --logger-class config.gunicorn_logger.Logger --access-logfile - --access-logformat '[%({x-request-id}o)s] %(m)s %(U)s %(s)s %(B)s %(M)sms'"
CMD ["sh", "-c", "gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000}"]
