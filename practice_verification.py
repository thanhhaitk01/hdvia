"""Compare saved online evidence to current public claims. Never issue queries or writes."""
from collections import Counter, defaultdict
import re

from selfqa_catalog import fingerprint


def reconcile(evidence, rows, current_sha):
    from knowledge_claims import claim_source_urls, explicit_topic_id, has_public_evidence

    claims = defaultdict(list)
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("knowledge_id"), str):
            claims[row["knowledge_id"]].append(row)

    def check(item, urls, key, entity_id, topic_id):
        matches = claims.get(item["claim_id"], ())
        if len(matches) != 1:
            return "CHECK_CLAIM"
        row = matches[0]
        origins = row.get("origin_candidate_ids")
        if (not isinstance(origins, (list, tuple)) or
                not any(type(i) is int and i == item["id"] for i in origins)
                or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or not has_public_evidence(row)):
            return "CHECK_CLAIM"
        if (not isinstance(entity_id, str) or not entity_id.strip()
                or explicit_topic_id(topic_id) is None
                or (entity_id, topic_id) != (row.get("entity_id"), row.get("topic_id"))):
            return "CHECK_SCOPE"
        question = row.get("question")
        if not isinstance(question, str) or not question.strip() or fingerprint(question) != key:
            return "CHECK_QUESTION"
        if item["state"] in {"PENDING", "TRACE_OK"}:
            return "NEEDS_WEB"
        if (not all(isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha)
                    for sha in (current_sha, item["sha"]))
                or type(item["revision"]) is not int or item["revision"] < 1):
            return "NO_VERSION"
        if (type(row.get("revision")) is not int
                or row["revision"] != item["revision"] or item["sha"] != current_sha):
            return "RETEST_CHANGED"
        if item["state"] == "ONLINE_ANSWER_ONLY":
            return "CHECK_SOURCE"
        if item["state"] != "ONLINE_VERIFIED":
            return "CHECK_ANSWER"
        allowed = set(claim_source_urls(row))
        if not urls or not all(isinstance(url, str) and url in allowed for url in urls):
            return "CHECK_SOURCE"
        return "CONFIRMED"

    counts = Counter()
    for item, urls, key, (entity_id, topic_id) in evidence:
        reason = check(item, urls, key, entity_id, topic_id)
        counts[reason] += 1
        item["audit_state"] = reason
    return dict(counts)
