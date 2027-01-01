"""Small, bounded inputs for offline classification experiments."""

import json
import re
import unicodedata
import zlib
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import pairwise

HEADS = ("semantics", "context", "relations", "routing", "language", "vision")
TEXT_WIDTH = 512
PIXELS = 8 * 8 * 3
WIDTH = TEXT_WIDTH + PIXELS
HIDDEN = 48
MAX_SAMPLES = 50_000


def encode(obj):
    return json.dumps(
        obj, allow_nan=False, separators=(",", ":"), ensure_ascii=False, sort_keys=True
    ).encode("utf-8")


def _field(value, size):
    if not isinstance(value, str) or not value.strip() or len(value) > size:
        raise ValueError("Missing or oversized field")
    return unicodedata.normalize("NFC", value.strip())


def normalized(head, text, pixels):
    if head == "vision":
        if (
            text is not None
            or not isinstance(pixels, (list, tuple))
            or len(pixels) != PIXELS
            or any(type(x) is not int or not 0 <= x <= 255 for x in pixels)
        ):
            raise ValueError("Expected 8x8 RGB as 192 integers in range 0..255")
        return tuple(pixels)
    if head not in HEADS or pixels is not None:
        raise ValueError("Invalid text head or unexpected pixels")
    raw = unicodedata.normalize("NFKC", _field(text, 4096)).casefold()
    tokens = re.findall(r"\w+", raw)
    if not tokens:
        raise ValueError("Expected words")
    return " ".join(tokens)


def features(values):
    import numpy as np

    matrix = np.zeros((len(values), WIDTH), dtype=np.float32)
    for vector, value in zip(matrix, values):
        if isinstance(value, tuple):
            vector[TEXT_WIDTH:] = np.asarray(value, dtype=np.float32) / 127.5 - 1
        else:
            # Word unigrams, bigrams, and character trigrams. No fitted vocabulary.
            words = value.split()
            keys = Counter(words)
            keys.update(f"{x} {y}" for x, y in pairwise(words))
            keys.update("#" + value[i : i + 3] for i in range(len(value) - 2))
            for key, count in keys.items():
                idx = zlib.crc32(key.encode("utf-8"))
                vector[idx % TEXT_WIDTH] += (1 if idx >> 31 else -1) * count**0.5
        vector /= max(float(np.linalg.norm(vector)), 1e-6)
    return matrix


def split(rows, *, labels=None, forbidden=(), validation=False):
    """Detect seen samples by ID, upstream source group and canonical input."""
    import numpy as np

    expected = "train" if labels is None else "validation" if validation else "test"
    parts = defaultdict(list)
    seen, ids, unique = set(), set(), set()
    forbidden = set(forbidden)
    manifest = sha256()
    for index, row in enumerate(rows):
        if index >= MAX_SAMPLES or not isinstance(row, dict):
            raise ValueError("Expected at most 50,000 dicts in an offline pilot split")
        if row.get("split", expected) != expected:
            raise ValueError("Split declaration mismatch")
        head = row.get("head")
        label = _field(row.get("label"), 80)
        sid = _field(row.get("id"), 256)
        group = _field(row.get("group"), 256)
        value = normalized(head, row.get("text"), row.get("pixels"))
        tokens = {
            sha256(encode([kind, key])).hexdigest()
            for kind, key in (("id", sid), ("group", group), ("input", value))
        }
        if tokens & forbidden:
            raise ValueError("Split overlap by id, group or normalized input")
        if sid in ids or (head, value) in unique:
            raise ValueError("Duplicate id or duplicate input within a head")
        ids.add(sid)
        unique.add((head, value))
        seen.update(tokens)
        manifest.update(encode([sid, group, head, label, value]))
        parts[head].append((value, label))
    if not parts:
        raise ValueError("Empty split")
    observed = {h: sorted({y for _, y in items}) for h, items in parts.items()}
    if labels is None:
        if any(not 2 <= len(classes) <= 256 for classes in observed.values()):
            raise ValueError("Each trained head needs 2..256 classes")
        labels = observed
    elif validation and set(labels) != set(observed):
        raise ValueError("Missing validation head")
    data = {}
    # Canonical order makes shuffling reproducible across a saved/reloaded model.
    for h in sorted(parts):
        if h not in labels or not set(observed[h]).issubset(labels[h]):
            raise ValueError("Unknown head or class")
        indices = {label: i for i, label in enumerate(labels[h])}
        data[h] = (
            features([x for x, _ in parts[h]]),
            np.asarray([indices[y] for _, y in parts[h]], dtype=np.int64),
        )
    return data, labels, seen, manifest.hexdigest()
