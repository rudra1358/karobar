"""Production. Every secret comes from the environment; a missing one stops startup."""

from .base import *

DEBUG = False

SECRET_KEY = env.str("DJANGO_SECRET_KEY")  # required: no default on purpose
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")  # required
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])
# Required, and never the default "admin/": something like "ops-7f3k9qx2/".
ADMIN_URL = env.str("DJANGO_ADMIN_URL")
if ADMIN_URL.strip("/") == "admin" or not ADMIN_URL.endswith("/"):
    raise ValueError('DJANGO_ADMIN_URL must end with "/" and must not be "admin/".')

# --- Email ----------------------------------------------------------------------
# The provider is chosen at deploy (Phase 8, D-016). Until EMAIL_HOST is set, sending
# fails and "Forgot your password?" says the email couldn't be sent; the sign-in links
# owners make on the Team page don't need email.
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {
            "host": env.str("EMAIL_HOST", default=""),
            "port": env.int("EMAIL_PORT", default=587),
            "username": env.str("EMAIL_HOST_USER", default=""),
            "password": env.str("EMAIL_HOST_PASSWORD", default=""),
            "use_tls": env.bool("EMAIL_USE_TLS", default=True),
            "timeout": 10,
        },
    }
}

# --- HTTPS ---------------------------------------------------------------------
# The host (Render) ends HTTPS at its proxy and passes this header on.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365  # one year
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# Preload puts the domain on a list built into browsers, and leaving it takes months.
# The product domain isn't chosen yet, so preload stays off until launch (Phase 8).
SECURE_HSTS_PRELOAD = False
SILENCED_SYSTEM_CHECKS = ["security.W021"]  # "HSTS preload not set": deliberate, see above

# --- Cookies --------------------------------------------------------------------
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "Lax"
LANGUAGE_COOKIE_SECURE = True
LANGUAGE_COOKIE_SAMESITE = "Lax"

# --- Other headers -----------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# --- Static files: compressed, with content-hashed names so browsers can cache forever
STORAGES = {
    **STORAGES,
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# --- Bills and photos: a private S3-compatible bucket (D-016, D-057) ---------------------
# Must be set before the first deploy: without it files go to the container's own disk,
# which is emptied on every deploy.
UPLOADS_BUCKET = env.str("UPLOADS_BUCKET", default="")
if UPLOADS_BUCKET:
    STORAGES["private"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": UPLOADS_BUCKET,
            "endpoint_url": env.str("UPLOADS_ENDPOINT_URL", default=None),
            "region_name": env.str("UPLOADS_REGION", default=None),
            "access_key": env.str("UPLOADS_ACCESS_KEY"),
            "secret_key": env.str("UPLOADS_SECRET_KEY"),
            "default_acl": None,  # the bucket's own setting: private
            "querystring_auth": True,
            "file_overwrite": False,
        },
    }
