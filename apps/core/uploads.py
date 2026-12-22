"""Photos and PDFs people add (a supplier's bill now, task photos in Phase 5): checked,
cleaned, and kept private (D-049, D-057).

    clean(upload)    what the browser sent -> a Clean file, or a ValidationError in plain words
    stored(...)      keeps a Clean file while the caller saves its row; if that fails, the
                     file is removed again
    serve(file, ..)  answers a request with the file

Never trust a file's name or the type the browser says it has: both can be made up. So
`clean` looks inside. A photo is opened with Pillow, turned the right way up, made
smaller, and written again as a new JPEG. The new file has only the pixels: no GPS
position, no phone model, nothing hidden after the picture. A PDF is kept as it is, after
checking that it is one.

The files live in the "private" storage (settings.STORAGES): a folder on your computer, a
private bucket in production. It has no public address. The only way to a file is a view
that checks who is asking and then calls `serve`.
"""

import io
import uuid
from contextlib import contextmanager
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.http import FileResponse, Http404
from django.utils.cache import add_never_cache_headers
from django.utils.translation import gettext as _
from PIL import Image, ImageOps

MAX_BYTES = 10 * 1024 * 1024  # a phone photo is 3 to 8 MB
LONGEST_SIDE = 2000  # pixels: a bill stays readable, and the file is about 0.5 MB
# A small file can unpack to a huge picture and fill the server's memory. JPEGs are read
# at a reduced size (draft), so they may be bigger than the others.
MAX_PIXELS = {"JPEG": 80_000_000, "PNG": 25_000_000, "WEBP": 25_000_000}

ACCEPT = "image/jpeg,image/png,image/webp,application/pdf"  # for <input type="file">
CONTENT_TYPES = {"jpg": "image/jpeg", "pdf": "application/pdf"}


@dataclass(frozen=True)
class Clean:
    content: bytes
    extension: str  # "jpg" or "pdf"


def private_storage():
    """For a FileField's `storage`: worked out when used, so tests can swap it."""
    return storages["private"]


def clean(upload) -> Clean:
    if upload.size > MAX_BYTES:
        raise ValidationError(_("This file is over 10 MB. Take a smaller photo."))
    content = upload.read()
    if content.startswith(b"%PDF-"):
        return Clean(content, "pdf")
    return Clean(_photo(content), "jpg")


def _photo(content: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(content), formats=tuple(MAX_PIXELS)) as image:
            if image.width * image.height > MAX_PIXELS[image.format]:
                raise ValidationError(_("This photo is too large. Take a smaller one."))
            image.draft("RGB", (LONGEST_SIDE, LONGEST_SIDE))  # JPEG only; others ignore it
            turned = ImageOps.exif_transpose(image)  # phones store "turn me" as a note
            turned.thumbnail((LONGEST_SIDE, LONGEST_SIDE))
            if turned.mode in ("RGBA", "LA", "P"):  # see-through parts become white
                turned = turned.convert("RGBA")
                turned = Image.alpha_composite(Image.new("RGBA", turned.size, "white"), turned)
            # A new image from the pixels alone, so no notes come along.
            fresh = Image.new("RGB", turned.size)
            fresh.paste(turned.convert("RGB"))
    except ValidationError:
        raise
    except Exception as error:  # Pillow raises many kinds for a broken or made-up file
        raise ValidationError(
            _("This file can't be opened. Add a photo (JPG, PNG or WebP) or a PDF.")
        ) from error
    out = io.BytesIO()
    fresh.save(out, "JPEG", quality=80, optimize=True)
    return out.getvalue()


@contextmanager
def stored(file: Clean | None, business, folder: str):
    """Keep `file` and give its name ("" for no file). If the block fails, for example
    because the receipt can't be saved, the file is removed: nothing would point to it.

    Use it around the transaction, not inside: sending a photo to the bucket can take a
    second, and nobody else should wait on locked rows for that long."""
    if file is None:
        yield ""
        return
    storage = private_storage()
    # The name says nothing about the content, and can't be guessed.
    name = f"{business.public_id}/{folder}/{uuid.uuid4()}.{file.extension}"
    name = storage.save(name, ContentFile(file.content))
    try:
        yield name
    except BaseException:
        storage.delete(name)
        raise


def serve(file, name: str) -> FileResponse:
    """The file, shown in the browser. `name` is what it's called if someone saves it.
    The caller has checked that this person may see it."""
    extension = file.name.rsplit(".", 1)[-1]
    try:
        opened = file.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    response = FileResponse(
        opened, content_type=CONTENT_TYPES[extension], filename=f"{name}.{extension}"
    )
    # Believe the type we send; don't guess another from the content.
    response["X-Content-Type-Options"] = "nosniff"
    add_never_cache_headers(response)
    return response
