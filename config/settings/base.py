"""Settings shared by every environment.

Values that differ between machines (secrets, database address, hosts) come from
environment variables, read with `environs`. In Docker they come from `.env`
through compose.yaml; `.env` is git-ignored, `.env.example` shows the names.
"""

from pathlib import Path

from django.conf.locale import LANG_INFO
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
    "phonenumber_field",
    "apps.core",
    "apps.accounts",
]

# Our own User model (apps/accounts/models.py). Must be set before the first migration.
AUTH_USER_MODEL = "accounts.User"

# --- Middleware ----------------------------------------------------------------
# Each request passes through these top to bottom; the response goes back up.
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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
