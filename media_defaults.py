"""Representative media lookup interface; clean foundation has no seeded images."""
from __future__ import annotations
from urllib.parse import quote


def commons_file_url(filename: str) -> str:
    return "https://commons.wikimedia.org/wiki/Special:Redirect/file/" + quote(filename, safe="")


REPRESENTATIVE_MEDIA = {}


def media_for_slug(slug: str) -> dict:
    item = REPRESENTATIVE_MEDIA.get(slug)
    if not item:
        return {}
    return {**item, "image_url": commons_file_url(item["filename"]), "status": "PIXEL_VERIFICATION_REQUIRED"}
