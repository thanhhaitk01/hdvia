"""Flag possible reprints in public excerpts for one proposed fact.

Supply the relevant article paragraphs, one per line, without navigation or
comments. A short or missing page is inconclusive. Lack of overlap does not
establish independent reporting, rights, or factual support. No web access.
"""
from itertools import combinations
import re
import unicodedata


def _features(text):
    short, long = set(), set()
    for line in unicodedata.normalize("NFC", text).lower().splitlines():
        words = re.findall(r"[^\W_]+", line)
        for size, index in ((4, short), (25, long)):
            index.update(tuple(words[i:i + size]) for i in range(len(words) - size + 1))
    return short, long


def compare_sources(excerpts):
    """Return only one-based source positions and aggregate overlap signals."""
    if (not isinstance(excerpts, (list, tuple)) or not 2 <= len(excerpts) <= 8
            or any(not isinstance(x, str) or len(x) > 120_000 for x in excerpts)
            or sum(map(len, excerpts)) > 300_000):
        raise ValueError("Expected a bounded group of 2–8 public excerpts")

    usable, insufficient, pairs = {}, [], []
    for position, text in enumerate(excerpts, start=1):
        short, long = _features(text)
        if len(short) < 40:
            insufficient.append(position)
        else:
            usable[position] = short, long

    for i, j in combinations(usable, 2):
        a, long_a = usable[i]
        b, long_b = usable[j]
        shared = len(a & b)
        # Jaccard can be low for an entire short article inside a digest.
        containment = shared / min(len(a), len(b))
        phrase = not long_a.isdisjoint(long_b)
        pairs.append({
            "pair": [i, j], "fourgrams": [len(a), len(b)], "shared": shared,
            "jaccard": round(shared / (len(a) + len(b) - shared), 4),
            "containment": round(containment, 4), "phrase_25": phrase,
            "flag": phrase or (shared >= 16 and containment >= .28),
        })
    return {"review_only": True, "status": "HOLD_REVIEW", "publication_authorized": False,
            "release_authorized": False, "execution_authorized": False,
            "source_read_authorized": False, "curator_approved_for_publication": False,
            "publication_policy": "REVIEW_REQUIRED",
            "insufficient_sources": insufficient, "pairs": pairs}
