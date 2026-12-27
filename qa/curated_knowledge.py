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


def lookup(cards, *, place, topic, year=None):
    """Retrieve notes for one exact scope. Never infer locality from its parent."""
    _scope()
    _require(explicit_topic_id(topic) and (year is None or
             (type(year) is int and 1000 <= year <= 9999 and topic == "topic:19")))
    entities = recognize(place)["entities"]
    if len(entities) != 1 or normalize(entities[0]["name"]) != normalize(place):
        return []
    entity_id = entities[0]["entity_id"]
    return [r for r in cards if r["entity_id"] == entity_id and r["topic_id"] == topic
            and (year is None or r["event_year"] == year)]


def main():
    from qa.reviewed_qa_preflight import inspect_stopped
    from task_checkpoint_store import configured_task_checkpoints
    parser = argparse.ArgumentParser(description="Internal notes for one reviewed place and topic")
    parser.add_argument("--place")
    parser.add_argument("--topic")
    parser.add_argument("--year", type=int)
    args = parser.parse_args()
    if bool(args.place) != bool(args.topic) or (args.year is not None and not args.topic):
        parser.error("Use --place and --topic together")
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
        if args.place:
            result["references"] = lookup(cards, place=args.place, topic=args.topic, year=args.year)
        _require(before == inspect_stopped(root) and reviewed_cards(store) == cards)
        _scope()
    except Exception:
        print(json.dumps({"state": "HOLD", "publication_authorized": False}))
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
