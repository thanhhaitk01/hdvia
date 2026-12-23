"""Retrieve only reviewed introductions and measure source-backed replay."""
import re
from knowledge_claims import claim_source_urls, has_public_evidence


def _title(q):
    text = " ".join(q.casefold().split()).rstrip("?.!")
    return re.sub(r"^(?:giới thiệu (?:về )?|kể về |cho tôi biết về )", "", text)


def introduction(q, recognition, rows):
    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(q) > 180):
        return None
    ids = {e["entity_id"] for e in recognition["entities"]}
    key = _title(q)
    if not ids or not key:
        return None
    matches = []
    for row in rows:
        if (row.get("entity_id") not in ids or row.get("topic_id") not in {"topic:18", "topic:27", "topic:25", "topic:16"}
                or not row.get("origin_candidate_ids") or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or not isinstance(row.get("question"), str)
                or not isinstance(row.get("value"), str) or not row["value"].strip()
                or not row.get("knowledge_id") or not row.get("revision")):
            continue
        if not row["question"].casefold().startswith("giới thiệu "):
            continue
        if key == _title(row["question"]) and has_public_evidence(row):
            matches.append(row)
    if len(matches) != 1:
        return None
    return reviewed_answer(matches[0])


def reviewed_answer(x):
    urls = list(claim_source_urls(x))
    if not urls:
        return None
    evidence = dict(entity_id=x["entity_id"], subject=x["entity"], claim_key=x["topic_id"],
                    fact=x["value"], source="HDVIA Verified Knowledge Warehouse", status="VERIFIED",
                    confidence="MEDIUM", claim_ids=[x["knowledge_id"]], source_urls=urls,
                    claim_revisions=[dict(knowledge_id=x["knowledge_id"], revision=x["revision"])])
    return dict(answer=x["value"], data_status="VERIFIED", confidence="MEDIUM",
                sources=urls, knowledge_evidence=[evidence])


def traceable(result, row):
    if not has_public_evidence(row) or result.get("data_status") != "VERIFIED":
        return False
    ref = dict(knowledge_id=row["knowledge_id"], revision=row["revision"])
    return bool(row["value"] and row["value"] in result.get("answer", "") and any(
        e.get("entity_id") == row["entity_id"] and e.get("claim_key") == row["topic_id"]
        and ref in e.get("claim_revisions", []) and row["knowledge_id"] in e.get("claim_ids", [])
        and set(claim_source_urls(row)).intersection(e.get("source_urls", []))
        for e in result.get("knowledge_evidence", [])))
