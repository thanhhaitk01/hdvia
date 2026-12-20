"""Bounded storage for private guide-card images on serverless workers."""

from base64 import b64decode, b64encode
from io import BytesIO

from PIL import Image, ImageOps


CARD_PREFIX = "inline-jpeg:"
MAX_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 16_000_000
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}


def normalize_card(stream, extension):
    if extension not in FORMATS:
        raise ValueError("Chỉ nhận ảnh JPG, PNG hoặc WebP.")
    raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Ảnh thẻ HDV phải nhỏ hơn hoặc bằng 2 MB.")
    try:
        with Image.open(BytesIO(raw), formats=[FORMATS[extension]]) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Dùng ảnh tĩnh không quá 16 triệu điểm ảnh.")
            source = ImageOps.exif_transpose(image)
            source.thumbnail((1800, 1800))
            # Re-encode pixels on an opaque canvas, leaving original metadata behind.
            pixels = source.convert("RGBA")
            canvas = Image.new("RGB", pixels.size, "white")
            canvas.paste(pixels, mask=pixels.getchannel("A"))
            result = BytesIO()
            canvas.save(result, "JPEG", quality=88, optimize=True)
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Không đọc được ảnh thẻ. Hãy chọn lại ảnh JPG, PNG hoặc WebP hợp lệ.") from exc
    data = result.getvalue()
    if len(data) > MAX_BYTES:
        raise ValueError("Ảnh thẻ sau khi xử lý vượt quá 2 MB. Hãy chọn ảnh nhỏ hơn.")
    return CARD_PREFIX + b64encode(data).decode("ascii")


def card_bytes(record):
    if not record.startswith(CARD_PREFIX) or len(record) > len(CARD_PREFIX) + 4 * ((MAX_BYTES + 2) // 3):
        raise ValueError("Invalid guide card")
    data = b64decode(record[len(CARD_PREFIX):], validate=True)
    if not 0 < len(data) <= MAX_BYTES or not data.startswith(b"\xff\xd8"):
        raise ValueError("Invalid guide card")
    return data
