"""
photos.py -- turn an uploaded file into a safe JPEG (and a small thumbnail).

An upload is NEVER trusted or stored as received:
1. size limit (MAX_BYTES) before anything else;
2. Pillow must recognise it as a real image of an allowed format -- the file
   name and the browser's "Content-Type" are ignored, they can be faked;
3. "decompression bombs" (a tiny file that expands to billions of pixels)
   are refused;
4. the picture is RE-ENCODED to a new JPEG: whatever else the file contained
   is dropped, including EXIF metadata such as the phone's GPS position
   (privacy: these photos are shown to other users).
"""
import io
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024            # 5 MB per photo
MAX_PHOTOS = 4                         # per review
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}
FULL_SIZE = 1600                       # longest side of the stored photo, px
THUMB_SIZE = 480                       # longest side of the thumbnail, px
Image.MAX_IMAGE_PIXELS = 40_000_000    # bigger than this = refused (bomb)


class PhotoError(Exception):
    """str(error) is a message that can be shown to the user."""


def _jpeg(image, size, quality):
    copy = image.copy()
    copy.thumbnail((size, size))       # keeps the proportions, never enlarges
    out = io.BytesIO()
    copy.save(out, "JPEG", quality=quality, optimize=True)   # no exif= -> metadata dropped
    return out.getvalue(), copy.size


def process_photo(file_storage):
    """Return (full_jpeg_bytes, thumb_jpeg_bytes, width, height) or raise PhotoError."""
    name = file_storage.filename or "photo"
    raw = file_storage.read(MAX_BYTES + 1)
    if not raw:
        raise PhotoError(f"{name} is empty.")
    if len(raw) > MAX_BYTES:
        raise PhotoError(f"{name} is larger than {MAX_BYTES // (1024 * 1024)} MB.")

    try:
        with warnings.catch_warnings():
            # A "possible bomb" warning is treated as an error too.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as probe:
                probe.verify()                       # checks the file is not broken
            image = Image.open(io.BytesIO(raw))      # verify() uses the file up: open again
            if image.format not in ALLOWED_FORMATS:
                raise PhotoError(f"{name}: only JPEG, PNG, WebP or GIF photos are accepted.")
            image.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning,
            OSError, SyntaxError, ValueError):
        raise PhotoError(f"{name} is not a valid image.")

    image = ImageOps.exif_transpose(image)          # phone photos: turn upright first
    image = image.convert("RGB")                    # JPEG has no transparency
    full, (width, height) = _jpeg(image, FULL_SIZE, 82)
    thumb, _ = _jpeg(image, THUMB_SIZE, 78)
    return full, thumb, width, height
