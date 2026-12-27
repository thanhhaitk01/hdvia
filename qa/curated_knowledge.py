"""Read an immutable, independently checked editorial batch in stopped QA.

The committed fingerprint binds both the decisions and all original evidence.
No claim, approval for publication, score or dispatch is produced here.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from evidence_content import valid_content_binding
from knowledge_claims import explicit_topic_id
from knowledge_recognition import normalize, recognize
from research_evidence_ledger import ResearchEvidenceLedger

# Only the lock is public. Content and source excerpts remain in the QA store.
BATCH_SHA256 = "966ca83543faecc4450077d8c324522adf5c33ec21911ba0d7bfe63a07491ca3"
BASE = "522ae21377ddd7ca7191698fbf73dbf7cdac65ee"


class ReviewUnavailable(ValueError):
    pass


def _require(ok):
    if not ok:
        raise ReviewUnavailable("Reviewed knowledge unavailable or changed")


def _digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                     allow_nan=False).encode("utf-8")
    return sha256(raw).hexdigest()


def _scope():
    _require(os.getenv("VERCEL_ENV") == "qa" and os.getenv("HDVIA_AUTOMATION_STOP") == "1"
             and os.getenv("HDVIA_PRODUCTION_LEDGER_READ", "0") == "0"
             and not os.getenv("VERCEL"))


def _revision(records, key):
    item = records.get(key)
    _require(isinstance(item, dict) and item.get("task_key") == key
             and type(item.get("revision")) is int and item["revision"] == 1
             and isinstance(item.get("payload"), dict))
    return item["payload"]


def _source(row, decision, binding):
    qualifiers = row.get("task_qualifiers") or {}
    _require(_digest(row) == binding["digest"]
             and row.get("evidence_id") == binding["id"] == ResearchEvidenceLedger._identity(row)
             and row.get("publication_status") == "NOT_PUBLISHED"
             and row.get("evidence_status") == "CANDIDATE_REVIEW"
             and row.get("entity_id") == decision["subject"]
             and qualifiers.get("claim_slot") == decision["slot"]
             and qualifiers.get("event_year") == decision["year"]
             and valid_content_binding(row))
    attribution = row["attribution"]
    _require(attribution["review_only"] is True and attribution["publication_authorized"] is False)
    return {"url": row["source_url"], "publisher": attribution["publisher"],
            "locator": attribution["locator"], "date": attribution.get("publication_or_update_date")}


def _card(decision, records):
    rows, sources, families = [], [], set()
    for binding in decision["source_check"]:
        row = _revision(records, "evidence:" + binding["id"])
        source = _source(row, decision, binding)
        rows.append(row)
        if binding["direct"] is True:
            families.add(row["source_family"].casefold())
            sources.append(source)
    _require(len(rows) >= 2 and len({(r["entity"], r["domain"], r["topic_id"], r["question"],
             r["candidate_id"], r["related_entity_id"], r["value_excerpt"]["description"],
             _digest(r["task_qualifiers"])) for r in rows}) == 1)
    if decision["decision"] == "HOLD_IDENTITY":
        _require(decision["text"] is None)
        return None
    row = rows[0]
    _require(decision["decision"] == "APPROVED_FOR_QA" and decision["review_type"] == "SUPPORT"
             and isinstance(decision["slot"], str) and decision["slot"].strip()
             and row["entity_id"] and not row["candidate_id"] and not row["related_entity_id"]
             and decision["text"] == row["value_excerpt"]["description"]
             and decision["scope"] == row["task_qualifiers"]["scope"]
             and explicit_topic_id(decision["topic"]))
    entities = recognize(row["entity"])["entities"]
    _require(len(entities) == 1 and entities[0]["entity_id"] == row["entity_id"]
             and entities[0]["name"] == row["entity"])
    for source in decision["corroboration"]:
        families.add(source["publisher"].casefold())
        sources.append(dict(source))
    hosts = set()
    for src in sources:
        address = urlsplit(src["url"])
        _require(address.scheme == "https" and address.hostname and not address.username
                 and not address.password and src["locator"] and src["publisher"])
        hosts.add(address.hostname)
    _require(len(hosts) >= 2 and len(families) >= 2)
    return {"review_id": decision["id"], "entity": row["entity"], "entity_id": row["entity_id"],
            "question": row["question"], "topic_id": decision["topic"], "domain": row["domain"],
            "claim_slot": decision["slot"],
            "answer": decision["text"], "sources": sources, "scope": decision["scope"],
            "event_year": decision["year"], "data_status": "REFERENCE", "review_only": True,
            "publication_authorized": False, "publication_status": "NOT_PUBLISHED"}


def reviewed_cards(store):
    """Re-read the pinned decision and its sources together. Fail the whole batch on drift."""
    _scope()
    key = "qa-curation:" + BATCH_SHA256
    batch = _revision(store.current_many([key]), key)
    _require(_digest(batch) == BATCH_SHA256 and batch.get("schema") == "hdvia-qa-curation-v1"
             and batch["purpose"] == "INTERNAL_QA_ONLY" and batch["evidence_base"] == BASE
             and batch["publication_authorized"] is False and batch["execution_authorized"] is False)
    decisions = batch["decisions"]
    _require(0 < len(decisions) <= 100 and len({d["id"] for d in decisions}) == len(decisions)
             and len({d["slot"] for d in decisions}) == len(decisions))
    evidence = ["evidence:" + b["id"] for d in decisions for b in d["source_check"]]
    _require(len(evidence) <= 500 and len(set(evidence)) == len(evidence))
    records = store.current_many([key, *evidence])
    _require(_digest(_revision(records, key)) == BATCH_SHA256)
    cards = tuple(card for d in decisions if (card := _card(d, records)) is not None)
    _scope()
    return cards


def _exact_entity(label):
    if not isinstance(label, str) or not normalize(label):
        return None
    recognition = recognize(label)
    entities = recognition["entities"]
    if (recognition["status"] != "RECOGNIZED" or len(entities) != 1
            or normalize(entities[0]["name"]) != normalize(label)
            or entities[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    return entities[0]


def reviewed_subject(card):
    """Return a geographic search label, never a replacement evidence identity."""
    _scope()
    owner = _exact_entity(card["entity"])
    if not owner or owner["entity_id"] != card["entity_id"]:
        return None
    question = recognize(card["question"])
    answer = recognize(card["answer"])
    if (question["status"] != "RECOGNIZED" or question["purpose"] != "LOOKUP"
            or answer["ambiguities"] or answer.get("unresolved_geographic_mentions")):
        return None

    # Only an explicit shared name can narrow a card. Multiple non-owner
    # mentions, even an island and a nearby destination, need manual review.
    asked = {item["entity_id"]: item for item in question["entities"]}
    mentioned = {item["entity_id"] for item in answer["entities"]}
    other = (asked.keys() | mentioned) - {owner["entity_id"]}
    if len(other) > 1:
        return None
    key = next(iter(other), owner["entity_id"])
    if key not in asked or key not in mentioned:
        return None
    name = asked[key]["name"]
    subject = _exact_entity(name)
    if (not subject or subject["entity_id"] != key or not subject.get("is_geographic")
            or not all(" " + normalize(name) + " " in " " + normalize(card[k]) + " "
                       for k in ("question", "answer"))):
        return None
    # A site name can be absent from the local index. In that case its city
    # must not become the site merely because it was the only recognized name.
    observation = None
    if card["topic_id"] == "topic:40":
        from answer_recovery import site_observation_scope
        observation = site_observation_scope(card["question"], question)
        if observation and (observation[1]["entity_id"] != owner["entity_id"]
                            or normalize(observation[0]) != normalize(name)):
            return None
    if key == owner["entity_id"]:
        return name
    parent = subject.get("parent_destination")
    if parent:
        return name if normalize(parent) == normalize(owner["name"]) else None
    if owner["entity_type"] == "PROVINCE":
        return name if normalize(subject.get("admin_unit")) == normalize(owner["name"]) else None
    # Some local landmarks have no registered parent. Require an explicit
    # site/locality observation, not just a nearby city in the answer.
    return name if observation and not subject.get("admin_unit") else None


def lookup(cards, *, place, topic, year=None, subject=None, slot=None):
    """List one pinned scope. Optional subject/slot filters require a unique note."""
    _scope()
    _require(explicit_topic_id(topic) and (year is None or
             (type(year) is int and 1000 <= year <= 9999 and topic == "topic:19")))
    owner = _exact_entity(place)
    if not owner:
        return []
    matches = [r for r in cards if r["entity_id"] == owner["entity_id"] and r["topic_id"] == topic
               and (year is None or r["event_year"] == year)]
    if slot is None and subject is None:
        return matches
    if slot is not None:
        if not isinstance(slot, str) or not slot.strip():
            return []
        matches = [r for r in matches if r.get("claim_slot") == slot]
    if subject is not None:
        entity = _exact_entity(subject)
        if not entity:
            return []
        matches = [r for r in matches if reviewed_subject(r) == entity["name"]]
    return matches if len(matches) == 1 else []


def main():
    from qa.reviewed_qa_preflight import inspect_stopped
    from task_checkpoint_store import configured_task_checkpoints
    parser = argparse.ArgumentParser(description="Internal notes for one reviewed place and topic")
    parser.add_argument("--place")
    parser.add_argument("--topic")
    parser.add_argument("--year", type=int)
    parser.add_argument("--subject", help="Exact geographic subject within the original place")
    parser.add_argument("--slot", help="Exact claim slot recorded by the internal review")
    parser.add_argument("--review-id", help="Open a single note from the private editorial queue")
    args = parser.parse_args()
    narrowed = any(x is not None for x in (args.year, args.subject, args.slot))
    if bool(args.place) != bool(args.topic) or (narrowed and not args.topic):
        parser.error("Use --place and --topic together")
    if args.review_id is not None and (not args.review_id.strip() or args.place or args.topic or narrowed):
        parser.error("Use --review-id alone")
    if (args.place or args.review_id) and (os.getenv("CI") or os.getenv("GITHUB_ACTIONS")):
        parser.error("Private notes are unavailable in CI")
    try:
        root = Path(__file__).resolve().parents[1]
        _scope()
        before = inspect_stopped(root)
        _require(before.get("state") == "INVENTORY_MATCH_ONLY")
        store = configured_task_checkpoints()
        cards = reviewed_cards(store)
        result = {"state": "INTERNAL_QA_ONLY", "batch_sha256": BATCH_SHA256,
                  "topics": dict(Counter(c["topic_id"] for c in cards)), "eligible": len(cards),
                  "publication_authorized": False}
        if args.review_id:
            result["references"] = [c for c in cards if c["review_id"] == args.review_id]
        elif args.place:
            result["references"] = lookup(cards, place=args.place, topic=args.topic, year=args.year,
                                          subject=args.subject, slot=args.slot)
        _require(before == inspect_stopped(root) and reviewed_cards(store) == cards)
        _scope()
    except Exception:
        print(json.dumps({"state": "HOLD", "publication_authorized": False}))
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
