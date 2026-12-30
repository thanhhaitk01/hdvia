"""Offline comparison of a reviewed photograph and one supplied JPEG.

Shared image regions can suggest a crop or another rendition. A different
viewpoint can have no overlap, even for the same site. Neither outcome
establishes a landmark's identity, the photographer or permission to publish.
"""
import hashlib
from io import BytesIO
from itertools import combinations

import answer_photos as photos

try:
    import numpy as np
    from PIL import Image
    from scipy import ndimage
    from scipy.spatial.distance import cdist
except ImportError:
    np = None


MAX_INPUT = 4 * 1024 * 1024
MAX_PIXELS = 12_000_000
SIDE = 384
MAX_CORNERS = 180


def _features(raw):
    if (type(raw) is not bytes or len(raw) > MAX_INPUT or not raw.startswith(b"\xff\xd8\xff")
            or not raw.endswith(b"\xff\xd9")):
        raise ValueError("Invalid JPEG")
    with Image.open(BytesIO(raw), formats=["JPEG"]) as src:
        if (src.format != "JPEG" or min(src.size) < 48 or max(src.size) > 8192
                or src.width * src.height > MAX_PIXELS):
            raise ValueError("Unsupported dimensions")
        size = tuple(max(1, round(n * SIDE / max(src.size))) for n in src.size)
        src.draft("L", size)
        gray = np.asarray(src.convert("L").resize(size, Image.Resampling.BILINEAR), dtype=np.float32)
    if min(gray.shape) < 32:
        raise ValueError("Unsupported aspect ratio")

    # Harris corners with non-maximum suppression and a fixed descriptor budget.
    gray = ndimage.gaussian_filter(gray, 1)
    dy, dx = np.gradient(gray)
    a, b, c = (ndimage.gaussian_filter(x, 1.5) for x in (dx * dx, dy * dy, dx * dy))
    response = a * b - c * c - 0.04 * (a + b) ** 2
    response[:9] = response[-9:] = response[:, :9] = response[:, -9:] = 0
    peaks = (response == ndimage.maximum_filter(response, size=11)) & (response > 1)
    y, x = np.nonzero(peaks)
    order = np.argsort(-response[y, x], kind="stable")[:MAX_CORNERS]
    y, x = y[order], x[order]
    offsets = np.arange(-8, 9, 2)
    patches = gray[y[:, None, None] + offsets[:, None], x[:, None, None] + offsets].reshape(len(y), 81)
    patches -= patches.mean(axis=1, keepdims=True)
    norm = np.linalg.norm(patches, axis=1)
    keep = norm > 36
    return (x + 1j * y)[keep], patches[keep] / norm[keep, None]


def _consensus(left, right):
    """Deterministic two-point RANSAC for a bounded similarity transform."""
    if len(left) < 2:
        return 0, False
    pairs = np.asarray(list(combinations(range(len(left)), 2)))
    if len(pairs) > 128:
        pairs = np.random.default_rng(0).choice(pairs, 128, replace=False, axis=0)
    i, j = pairs.T
    far = abs(left[j] - left[i]) >= 24
    i, j = i[far], j[far]
    scale = (right[j] - right[i]) / (left[j] - left[i])
    valid = (abs(scale) >= 0.5) & (abs(scale) <= 2)
    if not valid.any():
        return 0, False
    i, scale = i[valid], scale[valid, None]
    predicted = scale * (left - left[i, None]) + right[i, None]
    masks = abs(predicted - right) <= 3
    best = masks[masks.sum(axis=1).argmax()]
    # Reject a tiny cluster, such as a shared corner watermark.
    spread = all(min(np.ptp(p[best].real), np.ptp(p[best].imag)) >= 48 for p in (left, right))
    return int(best.sum()), spread


def compare_photo_geometry(reference, candidate_bytes):
    """Check a catalogue Photo against supplied bytes. No lookup or publication."""
    report = {"status": "DEPENDENCIES_UNAVAILABLE", "matches": 0, "inliers": 0,
              "inlier_ratio": 0.0, "identity_verified": False, "publication_authorized": False}
    if np is None:
        return report
    report["status"] = "REFERENCE_UNAVAILABLE"
    try:
        if (type(reference) is not photos.Photo or reference not in photos.CATALOGUE + photos.OTHER_VIEWS
                or not photos._available(reference)):
            return report
        with (photos.PHOTO_DIR / (reference.asset_sha256 + ".jpg")).open("rb") as stream:
            raw = stream.read(photos.MAX_BYTES + 1)
        if len(raw) > photos.MAX_BYTES or hashlib.sha256(raw).hexdigest() != reference.asset_sha256:
            return report
        a, desc_a = _features(raw)
        report["status"] = "INVALID_CANDIDATE"
        b, desc_b = _features(candidate_bytes)
    except (OSError, ValueError, TypeError, SyntaxError, Image.DecompressionBombError):
        return report
    report["status"] = "INSUFFICIENT_GEOMETRIC_EVIDENCE"
    if min(len(a), len(b)) < 2:
        return report
    # Mutual nearest neighbours, absolute similarity and Lowe's ratio test.
    distances = cdist(desc_a, desc_b, metric="sqeuclidean")
    j = distances.argmin(axis=1)
    nearest, second = np.partition(distances, 1, axis=1)[:, :2].T
    good = ((distances.argmin(axis=0)[j] == np.arange(len(a))) &
            (nearest < 0.35) & (nearest < 0.75 ** 2 * second))
    count = int(good.sum())
    inliers, spread = _consensus(a[good], b[j[good]])
    ratio = inliers / max(1, count)
    report.update(matches=count, inliers=inliers, inlier_ratio=round(ratio, 3))
    if inliers >= 12 and ratio >= 0.7 and spread:
        report["status"] = "GEOMETRIC_OVERLAP_REVIEW"
    return report
