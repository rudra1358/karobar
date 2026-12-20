"""Local development (inside Docker Compose)."""

from .base import *

DEBUG = True

# Only for this machine. Production reads its key from the environment (prod.py),
# and `check --deploy` rejects any key that starts with "django-insecure".
SECRET_KEY = env.str("DJANGO_SECRET_KEY", default="django-insecure-dev-only-not-for-production")

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

# WhiteNoise serves files straight from static/ and picks up edits; no collectstatic needed.
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = True
