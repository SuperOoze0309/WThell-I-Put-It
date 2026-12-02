"""Validate and store local snapshots without retaining image metadata."""
import io
import logging
import os
import re
import threading
import uuid
from functools import lru_cache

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


@lru_cache(maxsize=4)
def _cached_preview(path, modified_ns, file_size):
    """Keep only four small previews in memory; never write derived files."""
    if file_size <= 0 or file_size > MAX_BYTES:
        raise InvalidSnapshot("Image exceeds the 8 MiB limit.")
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
        if not data or len(data) > MAX_BYTES:
            raise InvalidSnapshot("Image exceeds the 8 MiB limit.")
        with Image.open(io.BytesIO(data)) as source:
            if source.format not in ("JPEG", "PNG", "WEBP"):
                raise InvalidSnapshot("Unsupported image format.")
            if source.width <= 0 or source.height <= 0 or source.width * source.height > MAX_PIXELS:
                raise InvalidSnapshot("Image exceeds the 20 megapixel limit.")
            if getattr(source, "n_frames", 1) != 1:
                raise InvalidSnapshot("Animated images are not supported.")
            source.thumbnail((960, 960), Image.Resampling.LANCZOS, reducing_gap=3.0)
            oriented = ImageOps.exif_transpose(source)
            rgba = oriented.convert("RGBA")
            clean = Image.new("RGB", rgba.size, "white")
            clean.paste(rgba, mask=rgba.getchannel("A"))
            out = io.BytesIO()
            clean.save(out, format="JPEG", quality=70, optimize=True)
            return out.getvalue()
    except InvalidSnapshot:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise InvalidSnapshot("Could not decode this image.") from exc


def preview(path):
    """Read an existing image while coordinating with in-process deletion."""
    with lock:
        if os.path.islink(path) or not os.path.isfile(path):
            raise FileNotFoundError(path)
        info = os.stat(path)
        return _cached_preview(path, info.st_mtime_ns, info.st_size)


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
        _cached_preview.cache_clear()
        return updated


def create_observation(directory, data, image, content_type, *, idempotency_key=None, fingerprint=None):
    """Validate first, write a unique photo, then commit its observation.

    On ordinary failures the new file is removed. If the database cannot be
    inspected after an exception, retain the file rather than risk deleting a
    snapshot referenced by a commit whose outcome is unknown.
    """
    encoded, extension = encode_image(image, content_type)
    with lock:
        os.makedirs(directory, exist_ok=True)
        filename = f"where-{uuid.uuid4().hex}.{extension}"
        path = os.path.join(directory, filename)
        created = False
        try:
            with open(path, "xb") as output:
                created = True
                output.write(encoded)
            # The server owns the snapshot name; no client-provided path is used.
            saved = {**data, "image_path": filename}
            if idempotency_key is None:
                return database.add_observation(saved)
            result = database.add_observation(saved, idempotency_key=idempotency_key, fingerprint=fingerprint)
            if result["image_path"] != filename:
                # Another process won the key race. Do not leave our photo.
                remove_unreferenced(directory, filename)
            return result
        except BaseException:
            if created:
                try:
                    referenced = database.snapshot_referenced(filename)
                except Exception:
                    # Commit outcome cannot be proven; avoid breaking a record.
                    referenced = True
                    logger.exception("Could not verify snapshot reference after a failed write")
                if not referenced:
                    try:
                        os.remove(path)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        logger.exception("Could not remove snapshot after a failed write")
            raise


def detach(directory, obs_id):
    with lock:
        old, updated = database.set_snapshot(obs_id, "")
        if updated is not None:
            remove_unreferenced(directory, old["image_path"])
            _cached_preview.cache_clear()
        return updated


def delete_observation(directory, obs_id):
    with lock:
        old = database.get_observation_by_id(obs_id)
        if old is None or not database.delete_observation(obs_id):
            return False
        remove_unreferenced(directory, old["image_path"])
        _cached_preview.cache_clear()
        return True
