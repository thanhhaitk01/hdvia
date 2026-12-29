"""Bounded, evidence-preserving editorial ranking (not fact verification).

Rank whole, already admitted source claims for a limited-duration script.
Lexical overlap is only a redundancy signal, never equivalence or negation
detection. It never deletes claims or changes their text or provenance.
"""
import re
import unicodedata

_ROLES = frozenset({"CAUSE", "PROCESS", "SIGNIFICANCE"})
_ROLE_WEIGHTS = {
    "STUDENTS": {"CAUSE": 3, "PROCESS": 4, "SIGNIFICANCE": 2},
    "FAMILY": {"CAUSE": 2, "PROCESS": 4, "SIGNIFICANCE": 3},
    "SPECIALIST": {"CAUSE": 4, "PROCESS": 3, "SIGNIFICANCE": 4},
    "INTERNATIONAL": {"CAUSE": 3, "PROCESS": 3, "SIGNIFICANCE": 4},
}
POLICY = "REVIEWED_ROLE_AND_NOVELTY_V1"
# Bound pairwise editorial work; larger pools keep existing round-robin.
MAX_CANDIDATES_PER_FACET = 64
MAX_PROFILE_CHARS = 2400


def lexical_profile(text):
    # Preserve Vietnamese accents and numbers; no synonym or factual inference.
    words = re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text[:MAX_PROFILE_CHARS]).casefold())
    return frozenset(zip(words, words[1:]))


def _overlap(a, b):
    union = a | b
    return (100 * len(a & b) // len(union)) if union else 0


def ranked_details(indices, candidates, selected, *, audience="GENERAL"):
    """Return candidate indices, highest marginal editorial priority first.

    Coverage anchors are selected upstream. Rank within the same subject/facet
    only. Recalculate each round from claims actually admitted by the caller.
    New reviewed explanation roles matter more than lexical variety. Preserve
    original order as final tie-breaker and do not infer a new explanatory role.
    """
    indices = list(indices)
    if not indices:
        return []
    scope = (candidates[indices[0]]["subject"], candidates[indices[0]]["facet"])
    if any((candidates[i]["subject"], candidates[i]["facet"]) != scope for i in indices):
        raise ValueError("Editorial ranking requires one subject and facet")
    admitted = [i for i in selected if (candidates[i]["subject"], candidates[i]["facet"]) == scope]
    if len(indices) + len(admitted) > MAX_CANDIDATES_PER_FACET:
        return sorted(indices, key=lambda i: (not bool(candidates[i]["trace"].get("reviewed_aspects")), i))
    weights = _ROLE_WEIGHTS.get(audience, {})
    def roles(i):
        return _ROLES.intersection(candidates[i]["trace"].get("reviewed_aspects") or [])
    represented = set().union(*(roles(i) for i in admitted))
    references = [lexical_profile(candidates[i]["key"][1]) for i in admitted]

    def score(i):
        row = candidates[i]
        role_set = roles(i)
        depth = sum(weights.get(role, 3) for role in role_set - represented)
        profile = lexical_profile(row["key"][1])
        redundancy = max((_overlap(profile, ref) for ref in references), default=0)
        return (-depth, -int(bool(role_set)), redundancy, len(row["sentence"].split()), i)

    return sorted(indices, key=score)
