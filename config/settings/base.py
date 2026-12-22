"""Settings shared by every environment.

Values that differ between machines (secrets, database address, hosts) come from
environment variables, read with `environs`. In Docker they come from `.env`
through compose.yaml; `.env` is git-ignored, `.env.example` shows the names.
"""

from datetime import timedelta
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
    "axes",
    "django_otp",
    "django_otp.plugins.otp_totp",  # authenticator apps
    "django_otp.plugins.otp_static",  # recovery codes
    "apps.core",
    "apps.accounts",
    "apps.gst",
    "apps.businesses",
    "apps.suppliers",
    "apps.inventory",
    "apps.purchasing",
    "apps.operator",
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
    # Adds request.user.is_verified(): has a 2FA code been typed in this session?
    "django_otp.middleware.OTPMiddleware",
    # With 2FA on and no code typed yet, every page sends you to the code page.
    "apps.accounts.middleware.TwoFactorMiddleware",
    # Sets request.business and request.membership, and limits every tenant query in
    # the view to that business (apps/businesses/middleware.py).
    "apps.businesses.middleware.TenantMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Last: turns a sign-in that django-axes refused into the "too many attempts" page.
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"
# Where the Django admin lives. Production sets an unguessable path (prod.py); bots that
# try /admin/ find nothing.
ADMIN_URL = env.str("DJANGO_ADMIN_URL", default="admin/")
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

# --- Signing in -------------------------------------------------------------------
# Asked in order by django.contrib.auth.authenticate() (see apps/accounts/backends.py).
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",  # refuses while locked out
    "apps.accounts.backends.PhoneOrEmailBackend",  # mobile number or email + password
]
LOGIN_URL = "accounts:login"  # where @login_required sends people who aren't signed in
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "accounts:login"

# Sessions live in the database. "Remember this device" keeps one for 30 days;
# otherwise it ends when the browser closes (apps/accounts/views.py).
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

# Links to choose a new password (apps/accounts/tokens.py): emailed to owners, or made
# by an owner on the Team page for staff. They work once, for 72 hours.
PASSWORD_RESET_TIMEOUT = 60 * 60 * 72

# --- Email -----------------------------------------------------------------------------
# MAILERS is Django 6.1's email setting (EMAIL_BACKEND, EMAIL_HOST... are deprecated).
# Development prints emails in the terminal (`docker compose logs web`); the test runner
# swaps every mailer for one that keeps emails in memory (django.core.mail.outbox);
# production sends them over SMTP (settings/prod.py).
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}}
DEFAULT_FROM_EMAIL = env.str(
    "DJANGO_DEFAULT_FROM_EMAIL", default=f"{PRODUCT_NAME} <no-reply@localhost>"
)
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# django-axes: 5 wrong passwords for the same number from the same IP -> that pair is
# locked for 15 minutes. A right password resets the count. (D-008)
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
# Trying again while locked doesn't restart the 15 minutes, so the page's promise holds.
AXES_RESET_COOL_OFF_ON_FAILURE_DURING_LOCKOUT = False
AXES_USERNAME_CALLABLE = "apps.accounts.axes.username"  # "98765 43210" == "+919876543210"
AXES_CLIENT_IP_CALLABLE = "apps.core.ratelimit.client_ip"
AXES_LOCKOUT_CALLABLE = "apps.accounts.views.locked_out"
# Privacy: no table of every sign-in with IP and browser, and no numbers or IPs in logs.
AXES_DISABLE_ACCESS_LOG = True
AXES_VERBOSE = False
AXES_CLIENT_STR_CALLABLE = "apps.accounts.axes.client_str"

# Two-factor sign-in (apps/accounts/two_factor.py): the name the authenticator app shows.
OTP_TOTP_ISSUER = PRODUCT_NAME

# --- Cache (used by the rate limiter) ---------------------------------------------------
# The database, so every gunicorn worker shares the same counts. The table is made by
# `manage.py createcachetable` (the migrate service runs it).
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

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
# Django spells Hindi "हिंदी"; we use "हिन्दी" everywhere (LANGUAGES, the User choices).
LANG_INFO["hi"] = {**LANG_INFO["hi"], "name_local": "हिन्दी"}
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
    # Bills and photos (apps/core/uploads.py). A plain folder here, a private bucket in
    # production (prod.py). There is no MEDIA_URL on purpose: nothing serves this folder.
    "private": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": BASE_DIR / "media"},
    },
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
    "filters": {
        "request_id": {"()": "apps.core.request_id.RequestIDFilter"},
        "hide_tokens": {"()": "apps.core.request_id.HideLinkTokensFilter"},
    },
    "formatters": {
        "line": {
            "format": "{asctime} {levelname} [{request_id}] {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["request_id", "hide_tokens"],
            "formatter": "line",
        },
    },
    "root": {"handlers": ["console"], "level": env.str("LOG_LEVEL", default="INFO")},
    "loggers": {
        # Replaces Django's default handlers, which would also e-mail errors to ADMINS.
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.db.backends": {"level": "WARNING"},
        # django-axes would log numbers and IP addresses; keep only its real errors.
        "axes": {"level": "ERROR"},
        # WeasyPrint logs each step of every PDF at INFO; keep its warnings (missing glyphs).
        "weasyprint.progress": {"level": "WARNING"},
    },
}
