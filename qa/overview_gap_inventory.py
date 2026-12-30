"""Private offline triage for the canonical development overview questions.

Run as a standalone process only. The native isolated engine blocks network,
uses a frozen snapshot and keeps STOP enabled. No remote calls or approvals.
A source link for one subject or facet never verifies another facet.
"""
import argparse
from collections import Counter, defaultdict
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from knowledge_claims import claim_citations, has_public_evidence, validate_ledger_record
from online_adaptive_review import eligible_rows
from provider_budget import provider_budget
from qa.adaptive_training import Manifest, grade, isolated_engine
from research_brain import ResearchBrain


_HELD = {"review_only": True, "publication_authorized": False, "execution_authorized": False,
         "source_read_authorized": False, "curator_approved_for_publication": False,
         "publication_policy": "REVIEW_REQUIRED"}


def _development(rows):
    selected = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("entity_id"), str):
            raise ValueError("Expected current scoped ledger records")
        if Manifest.split(row["entity_id"]) != "development":
            continue
        key = validate_ledger_record(row)
        if key in seen:
            raise ValueError("Expected one current revision per claim")
        seen.add(key)
        if any(item.get(flag) for item in (row, *row.get("provenance", ()))
               for flag in ("synthetic", "reference_only", "fixture_only")):
            continue
        if (row.get("publication_authorized") is True
                and row.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                and has_public_evidence(row)):
            selected.append(row)
    return selected


def _public_query(query):
    pairs = parse_qsl(query, keep_blank_values=True)
    return len(pairs) == 1 and pairs[0][0].lower() in {"item", "id", "oldid"} and pairs[0][1].isdigit()


def _links(rows, entity):
    # List previously reviewed sources only as leads. Do not export prose,
    # locators, user queries, unmatched URLs or neighboring places.
    urls = defaultdict(set)
    for row in rows:
        if row.get("entity") != entity["name"] or row.get("related_entity_id"):
            continue
        for item in claim_citations(row):
            if all(item.get(key) == row[key] for key in ("entity_id", "topic_id", "revision", "status")):
                url = item.get("url") or item["source_url"]
                parts = urlsplit(url)
                # Retain public numeric item IDs, omit credentials, fragments and signatures.
                if parts.fragment or (parts.query and not _public_query(parts.query)):
                    continue
                urls[row["topic_id"]].add(url)
    return [{"original_topic_id": topic, "urls": sorted(values)} for topic, values in sorted(urls.items())]


def _requests(coverage, entity, brain, records):
    eid = entity["entity_id"]
    matrix = [{"entity_id": eid, "topic_id": c["topic_id"], "state": c["status"]}
              for c in coverage if c["status"] != "AVAILABLE"]
    questions = {q["topic_id"]: q for q in brain.answer_gap_questions(
        {"action": "LOOKUP", "matrix": matrix}, {}, [entity])}
    requests = []
    for gap in matrix:
        topic, status = gap["topic_id"], gap["state"]
        task = questions.get(topic, {})
        # A missing answer can still have a published record in a different
        # domain or a narrower scope. Route it to review before re-collecting.
        prior = [r for r in records if r["entity_id"] == eid and r["topic_id"] == topic
                 and r.get("entity") == entity["name"] and not r.get("related_entity_id")]
        if prior:
            task = {**task, "existing_scope": {
                "records": len(prior),
                "missing_slots": sum(not isinstance(r.get("claim_slot"), str)
                                     or not re.fullmatch(r"[a-z][a-z0-9_:-]{0,79}", r["claim_slot"])
                                     for r in prior),
                "domain_mismatch": sum(bool(task.get("domain")) and r.get("domain") != task["domain"]
                                       for r in prior)}}
        if "CONFLICT" in status:
            action = "REVIEW_CONFLICT"
        elif status == "MISSING" and task and not prior:
            action = "RESEARCH_MISSING"
        else:
            action = "REVIEW_SCOPE"
        requests.append({**task, **gap, "action": action, "status": "HOLD_REVIEW",
                         "required_claim_scopes": [{"entity_id": eid, "topic_id": topic}], **_HELD})
    return requests


def inventory(rows, sha):
    """Group unresolved facets by exact ID, preferring the fewest open slots."""
    # Restrict the questions, not the available evidence. The same entity
    # can have approved TOURISM facts outside the campaign's question types.
    approved = _development(rows)
    manifest = Manifest(approved, sha)
    targets = {row["knowledge_id"] for row in eligible_rows(approved)
               if row["topic_id"] == "overview" and row["domain"] == "DESTINATION"}
    by_entity = defaultdict(list)
    for row in manifest.rows.values():
        by_entity[row["entity_id"]].append(row)
    totals, grouped = Counter(), {}
    with isolated_engine(manifest) as engine:
        brain = ResearchBrain()
        for case in manifest.cases():
            if case.split != "development" or case.level != 1:
                continue
            if case.claim_id not in targets:
                continue
            row = manifest.verify_case(case)
            rec = engine.recognition(case.prompt)
            entities = rec.get("entities", [])
            if (rec.get("purpose") != "LOOKUP" or rec.get("ambiguities") or rec.get("unresolved_specific")
                    or rec.get("unresolved_geographic_mentions") or len(entities) != 1
                    or not entities[0].get("is_geographic") or entities[0]["entity_id"] != case.entity_id
                    or entities[0]["name"] != row.get("entity")
                    or entities[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
                totals["identity_hold"] += 1
                continue
            entity, eid = entities[0], case.entity_id
            with provider_budget(.05):
                answer = engine.answer(case.prompt, allow_inline_research=False)
            cog = answer.get("cognition") or {}
            coverage = cog.get("coverage") or []
            topics = [c["topic_id"] for c in coverage]
            if (not answer.get("ok") or cog.get("action") != "LOOKUP"
                    or (cog.get("synthesis") or {}).get("answer_depth") != "BALANCED"
                    or not topics or "overview" not in topics or len(set(topics)) != len(topics)
                    or any(c["entity_id"] != eid for c in coverage)):
                totals["outside_balanced_scope"] += 1
                continue
            requests = _requests(coverage, entity, brain, by_entity[eid])
            if not requests:
                totals["complete_coverage"] += 1
                continue
            bundle = {"entity_id": eid, "name": entity["name"], "entity_type": entity["entity_type"],
                      "overview_result": grade(answer, row),
                      "available_topics": [c["topic_id"] for c in coverage if c["status"] == "AVAILABLE"],
                      "source_leads_only": _links(by_entity[eid], entity), "requests": requests}
            if grouped.setdefault(eid, bundle) != bundle:
                raise ValueError("Inconsistent canonical overview scope for the same identity")
    entities = sorted(grouped.values(), key=lambda e: (len(e["requests"]), e["entity_id"]))
    requests = [q for group in entities for q in group["requests"]]
    return {"schema": "hdvia-private-overview-gaps-v1", "split": "development",
            "private": True, "target_sha": sha, "development_snapshot": manifest.identity["snapshot_sha256"],
            "summary": {**totals, "entities": len(entities), "unresolved_slots": len(requests),
                        "by_action": dict(Counter(q["action"] for q in requests)),
                        "by_state": dict(Counter(q["state"] for q in requests)),
                        "by_topic": dict(Counter(q["topic_id"] for q in requests)),
                        "by_result": dict(Counter(e["overview_result"] for e in entities))},
            "entities": entities, **_HELD}


def save_private(report, path):
    path = Path(path).absolute()
    root = Path(__file__).resolve().parents[1]
    parent = path.parent.resolve(strict=True)
    if parent.is_relative_to(root) or any((d / ".git").exists() for d in (parent, *parent.parents)):
        raise ValueError("Choose a private location outside the repository")
    payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    fd = os.open(parent / path.name, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(payload + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("sha")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = inventory(json.loads(args.snapshot.read_text(encoding="utf-8")), args.sha)
    save_private(report, args.output)
    print(json.dumps(report["summary"], sort_keys=True))
