"""Validate and store local snapshots without retaining image metadata."""
import io
import logging
import os
import re
import threading
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

import database

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 20_000_000
FORMATS = {"image/jpeg": ("JPEG", "jpg"), "image/png": ("PNG", "png"), "image/webp": ("WEBP", "webp")}
_OWNED_NAME = re.compile(r"where-[0-9a-f]{32}\.(?:jpg|png|webp)\Z")
lock = threading.RLock()
logger = logging.getLogger(__name__)


class InvalidSnapshot(ValueError):
    pass


def encode_image(data, content_type):
    """Decode bounded image bytes, apply EXIF orientation and re-encode pixels only."""
    if content_type not in FORMATS:
        raise InvalidSnapshot("Use a JPEG, PNG, or WebP image.")
    expected, extension = FORMATS[content_type]
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format != expected:
                raise InvalidSnapshot("Image content does not match its file type.")
            if source.width * source.height > MAX_PIXELS or source.width <= 0 or source.height <= 0:
                raise InvalidSnapshot("Image exceeds the 20 megapixel limit.")
            if getattr(source, "n_frames", 1) != 1:
                raise InvalidSnapshot("Animated images are not supported.")
            source.load()
            oriented = ImageOps.exif_transpose(source)
            mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
            if expected == "JPEG":
                mode = "RGB"
            pixels = oriented.convert(mode)
            # A fresh image avoids carrying EXIF, GPS, comments, or other source metadata.
            clean = Image.new(mode, pixels.size)
            clean.paste(pixels)
            output = io.BytesIO()
            clean.save(output, format=expected)
            encoded = output.getvalue()
            if len(encoded) > MAX_BYTES:
                raise InvalidSnapshot("Processed image exceeds the 8 MiB limit.")
            return encoded, extension
    except InvalidSnapshot:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise InvalidSnapshot("Could not decode this image.") from exc


def remove_unreferenced(directory, filename):
    """Only clean up generated files with no remaining database references."""
    if not filename or not _OWNED_NAME.fullmatch(filename):
        return
    try:
        if database.snapshot_referenced(filename):
            return
        path = os.path.join(directory, filename)
        # Never follow a link supplied in the storage directory.
        if not os.path.islink(path):
            os.remove(path)
    except FileNotFoundError:
        pass
    except Exception:
        # The DB change has committed. A leftover file is safer than reporting a false failure.
        logger.exception("Could not remove an unreferenced snapshot")


def replace(directory, obs_id, data, content_type):
    encoded, extension = encode_image(data, content_type)
    with lock:
        if database.get_observation_by_id(obs_id) is None:
            return None
        os.makedirs(directory, exist_ok=True)
        filename = f"where-{uuid.uuid4().hex}.{extension}"
        path = os.path.join(directory, filename)
        created = False
        try:
            with open(path, "xb") as output:
                created = True
                output.write(encoded)
            old, updated = database.set_snapshot(obs_id, filename)
            if updated is None:
                os.remove(path)
                return None
        except Exception:
            if created:
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
            raise
        remove_unreferenced(directory, old["image_path"])
        return updated


def detach(directory, obs_id):
    with lock:
        old, updated = database.set_snapshot(obs_id, "")
        if updated is not None:
            remove_unreferenced(directory, old["image_path"])
        return updated


def delete_observation(directory, obs_id):
    with lock:
        old = database.get_observation_by_id(obs_id)
        if old is None or not database.delete_observation(obs_id):
            return False
        remove_unreferenced(directory, old["image_path"])
        return True
