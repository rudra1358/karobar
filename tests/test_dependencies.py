"""Smoke tests for pinned libraries that don't yet declare Django 6.1 / Python 3.14 support
(D-004). If one breaks after an upgrade, this file says which.
"""

import importlib

import pytest


@pytest.mark.parametrize(
    "module",
    [
        "axes",
        "django_otp",
        "django_otp.plugins.otp_totp",
        "django_scopes",
        "storages.backends.s3",
        "whitenoise.storage",
        "phonenumber_field.modelfields",
        "openpyxl",
        "sentry_sdk",
        "argon2",
    ],
)
def test_pinned_library_imports(module):
    importlib.import_module(module)


def test_weasyprint_renders_gujarati_and_hindi_with_system_libraries():
    """WeasyPrint needs Pango and HarfBuzz from the Docker image (D-019)."""
    from weasyprint import HTML

    pdf = HTML(string="<p lang='gu'>શ્રી સ્ટોક</p><p lang='hi'>स्टॉक ₹1,25,000</p>").write_pdf()
    assert pdf.startswith(b"%PDF")


def test_argon2_is_the_default_hasher_outside_tests():
    from config.settings import base

    assert base.PASSWORD_HASHERS[0].endswith("Argon2PasswordHasher")
