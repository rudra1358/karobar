"""Settings for pytest."""

from .base import *

SECRET_KEY = "test-only-secret-key-not-used-anywhere-else"  # noqa: S105
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]

# The test runner creates and drops its own database (test_<name>), so it
# connects as the owner role, which may create databases. The app role may not.
DATABASES = {"default": env.dj_db_url("DATABASE_OWNER_URL")}

# In memory: tests leave no files behind.
STORAGES = {**STORAGES, "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"}}

# Argon2 is slow on purpose; tests create many users. Never use MD5 outside tests.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# WhiteNoise serves files straight from static/ and picks up edits; no collectstatic needed.
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = True

# In memory: fast, and emptied before each test (conftest.py). Production and dev use
# the database cache; the code doesn't care which.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
