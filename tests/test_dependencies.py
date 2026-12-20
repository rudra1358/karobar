"""Smoke tests for pinned libraries that don't yet declare Django 6.1 / Python 3.14 support
(D-004). If one breaks after an upgrade, this file says which.
"""

import importlib
import logging
from pathlib import Path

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


def test_pdf_with_our_fonts_has_no_missing_glyphs(caplog):
    """Gujarati and Hindi with spaces, ₹ and digits, in our own font files.

    Two lessons from the Phase 1 re-run of docs/research/weasyprint-test/:
    - PDF stylesheets need one family name per script. One "Anek" family split by
      unicode-range (fine in browsers) makes WeasyPrint print the wrong glyphs.
    - The Indic files must hold the space and basic punctuation (tools/build_fonts.py,
      INDIC_EXTRAS), or every space in a Gujarati line prints as a box.
    """
    from django.conf import settings
    from weasyprint import HTML

    fonts = Path(settings.BASE_DIR) / "static" / "fonts"
    faces = "".join(
        f'@font-face {{ font-family: "Anek {script.title()}"; font-weight: {weight};'
        f' src: url("{(fonts / f"anek-{script}-{weight}.woff2").as_uri()}"); }}'
        for script in ("latin", "gujarati", "devanagari")
        for weight in (400, 600)
    )
    html = f"""<style>{faces}
      body {{ font-family: "Anek Latin", "Anek Gujarati", "Anek Devanagari"; }}
      b {{ font-weight: 600; }}</style>
      <p lang="gu">શ્રી ગણેશ ટ્રેડર્સ, તુવેર દાળ: 250.000 kg \u00d7 ₹118.00 = ₹29,500.00</p>
      <p lang="hi"><b>सरसों का तेल</b> (Mustard oil) — ₹1,25,000.00।</p>"""
    with caplog.at_level(logging.WARNING, logger="weasyprint"):
        pdf = HTML(string=html).write_pdf()
    assert pdf.startswith(b"%PDF")
    assert [r.getMessage() for r in caplog.records if r.name == "weasyprint"] == []


def test_argon2_is_the_default_hasher_outside_tests():
    from config.settings import base

    assert base.PASSWORD_HASHERS[0].endswith("Argon2PasswordHasher")
