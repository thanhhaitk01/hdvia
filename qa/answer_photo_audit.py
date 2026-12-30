"""Read-only quality checks on the packaged HDVIA answer photos.

Run python -m qa.answer_photo_audit from a checkout. Never fetch assets or
promote an image. A near match is a request to inspect both originals.
"""
from itertools import combinations
import json
from pathlib import Path

from PIL import Image, ImageOps

from answer_photos import CATALOGUE, PHOTO_DIR, _available, source_key, OTHER_VIEWS, other_views
from media_warehouse import media_dhash64, media_dhash_distance


def fingerprint(path):
    with Image.open(path) as src:
        if src.format != "JPEG" or src.width * src.height > 16_000_000:
            raise ValueError("Unsupported or oversized answer photo")
        # This thumbnail is for comparison only. Delivery uses the original.
        sample = ImageOps.exif_transpose(src).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        return media_dhash64([[sample.getpixel((x, y)) for x in range(9)] for y in range(8)])


def audit():
    units = json.loads((Path(__file__).resolve().parents[1] /
                        "data/province_catalog_2026.json").read_text(encoding="utf-8"))["provinces"]
    expected = {u["code"] for u in units}
    codes, issues, seen, checks = set(), [], set(), []
    for p in CATALOGUE + OTHER_VIEWS:
        if p in OTHER_VIEWS and sum(p in other_views(main) for main in CATALOGUE) != 1:
            issues.append([p.entity_id, "VIEW_IDENTITY_MISMATCH"])
        if p.admin_code not in expected or not _available(p):
            issues.append([p.entity_id, "UNAVAILABLE_OR_UNSCOPED"])
            continue
        for tag, key in (("file", source_key(p.source_url)), ("bytes", p.asset_sha256),
                         ("name", (p.name, p.locality, source_key(p.source_url).split(":")[0] if p in OTHER_VIEWS else "primary"))):
            if (tag, key) in seen:
                issues.append([p.entity_id, "DUPLICATE_" + tag.upper()])
            seen.add((tag, key))
        if p in CATALOGUE:
            codes.add(p.admin_code)
        checks.append((p.entity_id, fingerprint(PHOTO_DIR / (p.asset_sha256 + ".jpg"))))
    distances = []
    for (left, a), (right, b) in combinations(checks, 2):
        delta = media_dhash_distance(a, b)
        distances.append(delta)
        if delta <= 5:
            issues.append([left, right, "NEAR_DUPLICATE_MANUAL_REVIEW"])
    return {"units_checked": len(codes), "missing_codes": sorted(expected - codes),
            "renditions": len(checks), "alternate_views": len(OTHER_VIEWS), "pairs": len(distances),
            "min_distance": min(distances, default=None), "review": issues,
            "publication_authorized": False}


if __name__ == "__main__":
    report = audit()
    print(json.dumps(report, ensure_ascii=False))
    raise SystemExit(int(bool(report["review"] or report["missing_codes"])))
