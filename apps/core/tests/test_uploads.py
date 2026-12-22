"""Photos and PDFs people add: what is accepted, what is taken out, where it goes."""

import io

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import storages
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.businesses.tests.factories import make_business
from apps.core import uploads

ORIENTATION, GPS, MAKER = 0x0112, 0x8825, 0x010F


def picture(kind="JPEG", size=(60, 40), mode="RGB", colour="red", **save) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, kind, **save)
    return out.getvalue()


def upload(content: bytes, name="bill.jpg") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, content, content_type="image/jpeg")


def opened(clean: uploads.Clean) -> Image.Image:
    return Image.open(io.BytesIO(clean.content))


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_photos_become_plain_jpegs(kind):
    clean = uploads.clean(upload(picture(kind), "whatever.exe"))
    assert clean.extension == "jpg"
    assert opened(clean).format == "JPEG"


def test_where_and_with_what_the_photo_was_taken_is_removed():
    exif = Image.Exif()
    exif[MAKER] = "Some Phone Maker"
    exif[ORIENTATION] = 6  # "turn me a quarter"
    exif.get_ifd(GPS)[2] = (22.0, 33.0, 0.0)
    photo = picture(exif=exif) + b"hidden after the picture"
    assert b"Some Phone Maker" in photo
    clean = uploads.clean(upload(photo))
    image = opened(clean)
    assert dict(image.getexif()) == {}
    assert b"Some Phone Maker" not in clean.content
    assert b"hidden after" not in clean.content
    assert image.size == (40, 60)  # turned the right way up first


def test_a_large_photo_is_made_smaller():
    image = opened(uploads.clean(upload(picture(size=(6000, 3000)))))
    assert max(image.size) <= uploads.LONGEST_SIDE
    assert image.width == pytest.approx(image.height * 2, abs=2)


def test_see_through_parts_become_white():
    clean = uploads.clean(upload(picture("PNG", mode="RGBA", colour=(0, 0, 0, 0))))
    assert all(part > 250 for part in opened(clean).getpixel((5, 5)))


def test_a_pdf_is_kept_as_it_is():
    clean = uploads.clean(upload(b"%PDF-1.7 the rest", "bill.pdf"))
    assert clean == uploads.Clean(b"%PDF-1.7 the rest", "pdf")


@pytest.mark.parametrize(
    "content",
    [
        b"<script>alert(1)</script>",
        b"",
        b"\xff\xd8\xff\xe0 broken",
        picture()[:200],  # cut off half way
        picture("GIF"),
        picture("TIFF"),
    ],
)
def test_anything_else_is_refused(content):
    with pytest.raises(ValidationError, match="can't be opened"):
        uploads.clean(upload(content))


def test_too_big_is_refused(monkeypatch):
    monkeypatch.setattr(uploads, "MAX_BYTES", 100)
    with pytest.raises(ValidationError, match="over 10 MB"):
        uploads.clean(upload(picture()))
    monkeypatch.undo()
    monkeypatch.setitem(uploads.MAX_PIXELS, "PNG", 1000)
    with pytest.raises(ValidationError, match="too large"):
        uploads.clean(upload(picture("PNG")))


@pytest.mark.django_db
def test_a_file_is_kept_only_if_the_rest_is_saved():
    business = make_business()
    file = uploads.Clean(b"abc", "jpg")
    with uploads.stored(file, business, "receipts") as name:
        assert name.startswith(f"{business.public_id}/receipts/")
        assert name.endswith(".jpg")
    assert storages["private"].exists(name)
    with (
        pytest.raises(ZeroDivisionError),
        uploads.stored(file, business, "receipts") as failed,
    ):
        raise ZeroDivisionError
    assert not storages["private"].exists(failed)
    with uploads.stored(None, business, "receipts") as nothing:
        assert nothing == ""


def test_the_private_folder_has_no_public_address(settings):
    from config.settings import base

    assert settings.MEDIA_URL in ("", "/")
    assert "base_url" not in base.STORAGES["private"]["OPTIONS"]
