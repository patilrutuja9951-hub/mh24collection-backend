"""Product image optimization — converts uploads to WebP in memory.

Kept as a pure function (no Django model coupling) so it's reusable from
both Product.save() and the convert_product_images management command
without either one duplicating the conversion logic.
"""

import io
import logging
import os

from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)

MAX_DIMENSION = 1200
THUMBNAIL_DIMENSION = 400
QUALITY = 82


def _resize_to_max(im, max_dimension):
    w, h = im.size
    if max(w, h) <= max_dimension:
        return im
    ratio = max_dimension / max(w, h)
    return im.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)


def convert_image_to_webp(image_file, max_dimension=MAX_DIMENSION, quality=QUALITY):
    """Returns a (ContentFile, filename) tuple resized + WebP-encoded from
    `image_file`, or None if the source is unreadable/corrupt. Never raises
    — a bad upload should never block the save it's attached to.

    Deliberately re-encodes even an already-.webp source (needed since this
    is also used to generate the smaller thumbnail derivative regardless of
    the main image's format) — callers decide whether re-processing the
    *main* image is worthwhile (Product.save() skips it if already .webp).
    """
    name = getattr(image_file, "name", "") or ""

    try:
        image_file.seek(0)
        im = Image.open(image_file)
        im.load()
    except (UnidentifiedImageError, OSError) as exc:
        logger.warning("Skipping WebP conversion for %r: unreadable image (%s)", name, exc)
        return None

    try:
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "transparency" in im.info else "RGB")

        im = _resize_to_max(im, max_dimension)

        buffer = io.BytesIO()
        im.save(buffer, "WEBP", quality=quality)
        buffer.seek(0)

        base_name = os.path.splitext(os.path.basename(name))[0] or "image"
        return ContentFile(buffer.read()), f"{base_name}.webp"
    except Exception as exc:  # pragma: no cover - defensive, never block a save
        logger.warning("WebP conversion failed for %r: %s", name, exc)
        return None
