"""Shared contract for one selected assessment. Does not assign a score."""
import json
import re

from qa.reference_source_registry import URLS, VERSION as SOURCE_POLICY
from qa.score_policy import RUBRIC_VERSION
from selfqa_catalog import CATALOG_SHA, fingerprint, reference_catalog

FIELDS = ("candidate_sha", "candidate_tree", "target_sha256", "generation", "content_sha256", "evaluation")


def evaluation_identity():
    references = json.dumps(reference_catalog(), ensure_ascii=False, separators=(",", ":"))
    sources = json.dumps(URLS, sort_keys=True, separators=(",", ":"))
    return {"rubric_version": RUBRIC_VERSION, "catalog_sha": CATALOG_SHA,
            "reference_catalog_sha": fingerprint(references),
            "source_policy": SOURCE_POLICY, "source_policy_sha": fingerprint(sources)}


def validate_assessment(value):
    """Reject incomplete and loosely typed identities, including boolean generations."""
    if (not isinstance(value, dict) or set(value) != set(FIELDS)
            or type(value["generation"]) is not int or value["generation"] < 0
            or value["evaluation"] != evaluation_identity()):
        raise ValueError("Expected a single current QA assessment")
    for key, length in (("candidate_sha", 40), ("candidate_tree", 40),
                        ("target_sha256", 64), ("content_sha256", 64)):
        token = value[key]
        if not isinstance(token, str) or len(token) != length or not re.fullmatch(r"[a-f0-9]+", token):
            raise ValueError("Invalid QA assessment identity")
