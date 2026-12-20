"""Settings shared by every environment.

Values that differ between machines (secrets, database address, hosts) come from
environment variables, read with `environs`. In Docker they come from `.env`
through compose.yaml; `.env` is git-ignored, `.env.example` shows the names.
"""

from pathlib import Path

from django.conf.locale import LANG_INFO
from django.utils.csp import CSP
from environs import Env

env = Env()
env.read_env()  # load .env if it exists; real environment variables win

# karobar/ (the folder that holds manage.py)
BASE_DIR = Path(__file__).resolve().parent.parent.parent

PRODUCT_NAME = "Karobar"  # working name until the product name is decided

DEBUG = False
ALLOWED_HOSTS: list[str] = env.list("DJANGO_ALLOWED_HOSTS", default=[])

# --- Apps --------------------------------------------------------------------
# An "app" is a Python package with models, views and templates for one area.
# Django's own apps come first, then libraries, then ours (apps/...).
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "phonenumber_field",
    "django_scopes",
    "apps.core",
    "apps.accounts",
    "apps.gst",
    "apps.businesses",
]

# Our own User model (apps/accounts/models.py). Must be set before the first migration.
AUTH_USER_MODEL = "accounts.User"

# --- Middleware ----------------------------------------------------------------
# Each request passes through these top to bottom; the response goes back up.
MIDDLEWARE = [
    # First, so every request, log line and error page has a reference code.
    "apps.core.request_id.RequestIDMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Adds the Content-Security-Policy header (see SECURE_CSP below).
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # Picks the language for each request: the language cookie, then the browser's
    # Accept-Language header, then LANGUAGE_CODE. Must come after sessions.
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
# Our page for a failed CSRF check (a form left open too long), instead of Django's.
CSRF_FAILURE_VIEW = "apps.core.errors.csrf_failure"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.csp",  # {{ csp_nonce }}
                "apps.core.context_processors.app",
            ],
        },
    },
]

# Django's message levels mapped to our toast kinds (components/toast.html).
MESSAGE_TAGS = {
    10: "info",  # DEBUG
    20: "info",  # INFO
    25: "ok",  # SUCCESS
    30: "warn",  # WARNING
    40: "danger",  # ERROR
}

# --- Database ----------------------------------------------------------------
# DATABASE_URL looks like postgres://user:password@host:5432/name
# At runtime the app connects as `karobar_app`, a role that can read and write
# rows but cannot change tables. Migrations run as `karobar_owner` (D-007).
DATABASES = {"default": env.dj_db_url("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = 60
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Passwords -----------------------------------------------------------------
# Argon2 first: new passwords are hashed with it. The others only verify old hashes.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Language, time and numbers ------------------------------------------------------
LANGUAGE_CODE = "en"
USE_I18N = True
# Language names in their own script: people look for the name they can read.
# Keep in step with apps.accounts.models.Language (a test checks).
LANGUAGES = [
    ("en", "English"),
    ("gu", "ગુજરાતી"),
    ("hi", "हिन्दी"),
]
# Django ships no Gujarati locale, so it doesn't know the name of "gu" (D-012).
LANG_INFO.setdefault(
    "gu", {"bidi": False, "code": "gu", "name": "Gujarati", "name_local": "ગુજરાતી"}
)
LOCALE_PATHS = [BASE_DIR / "locale"]  # our .po/.mo files: locale/gu/, locale/hi/
# The language choice is kept in a cookie for a year (no /gu/ prefixes in URLs, so the
# same link works for everyone). From Phase 2 it is also saved on the User.
LANGUAGE_COOKIE_AGE = 60 * 60 * 24 * 365
LANGUAGE_COOKIE_SAMESITE = "Lax"
LANGUAGE_COOKIE_HTTPONLY = True
TIME_ZONE = "Asia/Kolkata"  # display zone; the database stores UTC
USE_TZ = True
# Off on purpose: it would also put commas in years and IDs ("2,026"). Money uses
# our own `inr` filter with Indian grouping instead (D-012).
USE_THOUSAND_SEPARATOR = False

PHONENUMBER_DEFAULT_REGION = "IN"  # "98765 43210" is read as +91 98765 43210

# --- Static files (CSS, JS, fonts, icons) -----------------------------------------
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"  # `collectstatic` copies everything here
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# --- Content Security Policy ------------------------------------------------------
# Tells the browser where this site may load scripts, styles, fonts and images from:
# only from itself. If someone manages to inject a <script> into a page, the browser
# refuses to run it. So: no inline scripts, no onclick="", no style="" attributes,
# no CDNs. The rare inline <script> that is truly needed must carry
# nonce="{{ csp_nonce }}", a random value that changes on every response.
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF, CSP.NONCE],
    "style-src": [CSP.SELF],
    "img-src": [CSP.SELF],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],  # no other site may show our pages in a frame
    "base-uri": [CSP.NONE],
    "object-src": [CSP.NONE],
}

# --- Logging -----------------------------------------------------------------------
# One line per event on standard output (Docker and the host collect it), each
# starting with the request's reference code. Rules (brief Section 19):
# never log passwords, tokens, phone numbers, emails or form contents. Django's own
# loggers print the path only ("Not Found: /items/x"), never the query string or
# the request body. SQL is never logged (it would contain customer data).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "apps.core.request_id.RequestIDFilter"}},
    "formatters": {
        "line": {
            "format": "{asctime} {levelname} [{request_id}] {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["request_id"],
            "formatter": "line",
        },
    },
    "root": {"handlers": ["console"], "level": env.str("LOG_LEVEL", default="INFO")},
    "loggers": {
        # Replaces Django's default handlers, which would also e-mail errors to ADMINS.
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.db.backends": {"level": "WARNING"},
    },
}
