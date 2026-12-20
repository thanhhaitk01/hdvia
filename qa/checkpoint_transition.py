"""Rehearse and explicitly apply the bounded Issue 64 QA carryover."""
from qa.unified_learning_handoff import (
    SCOPE, _digest, _validate_scope, MAX_REVIEW, reconcile_catalog_children)
from qa.unified_review_feedback import current_review, HANDOFF_KEY, REVIEW_KEY
from qa.evolution_safety import require, sha as valid_sha

FLAGS={"execution_authorized":False,"source_read_authorized":False,
       "publication_authorized":False,"production_write":False,
       "quality_gap_closed":False,"migration_authorized":False}

def rehearse_carryover(store, completion, *, old_sha, candidate_sha, historical_catalog_revision=None):
    """Call with a read-only store and independently selected revisions."""
    require(valid_sha(old_sha) and valid_sha(candidate_sha) and old_sha!=candidate_sha,
            "Invalid transition revisions")

    def read_catalog():
        if historical_catalog_revision is not None:
            return store.current(HANDOFF_KEY, at_revision=historical_catalog_revision)
        return store.current(HANDOFF_KEY)

    before=read_catalog()
    reviewed=store.current(REVIEW_KEY)
    for cp,key in ((before,HANDOFF_KEY),(reviewed,REVIEW_KEY)):
        require(isinstance(cp,dict) and cp.get("task_key")==key
                and type(cp.get("revision")) is int and cp["revision"]>0
                and isinstance(cp.get("payload"),dict)
                and cp["payload"].get("target_sha")==old_sha,
                "Missing exact historical checkpoint")
    catalog=before["payload"]
    review=reviewed["payload"]
    require(catalog.get("state")=="CYCLE_REVIEW_REQUIRED" and
            review.get("state")=="INDEPENDENT_REVIEW_REQUIRED" and
            catalog.get("handoff_revision")==before["revision"] and
            review.get("handoff_revision")==before["revision"],
            "Unpaired historical checkpoints")
    require(all(x.get("publication_authorized") is False and
                type(x.get("quality_gaps_closed")) is int and x["quality_gaps_closed"]==0
                for x in (catalog,review)) and
            all(type(catalog.get(k)) is int and catalog[k]==0
                for k in ("published","production_writes","external_ai_calls")) and
            review.get("all_processes_running") is False,
            "Unsafe historical checkpoint")
    handoff=catalog.get("learning_handoff")
    require(isinstance(handoff,dict) and handoff.get("target_sha")==old_sha and
            handoff.get("publication_authorized") is False and
            handoff.get("editorial_hold_ids")==[],
            "Archived holds require separate reviewed migration")
    cursor=catalog.get("cursor")
    require(isinstance(cursor,str) and len(cursor)<=200,"Invalid historical cursor")
    parents=handoff.get("review_identities")
    require(isinstance(parents,list) and 0<len(parents)<=MAX_REVIEW,"Invalid active inventory")
    for parent in parents:
        _validate_scope(parent)
    ids=[p["task_id"] for p in parents]
    require(len(set(ids))==len(ids),"Duplicate historical parent")
    rows=review.get("rows")
    require(isinstance(rows,list) and len(rows)<=6 and all(isinstance(r,dict) for r in rows),
            "Invalid historical review")
    indexed={r.get("task_id"):r for r in rows}
    require(len(indexed)==len(rows) and set(indexed)==set(ids),
            "Complete independent review required")
    prior_children=handoff.get("retained_child_receipts")
    require(isinstance(prior_children,list),"Missing child inventory")
    children=reconcile_catalog_children(store,parents,prior_receipts=prior_children)
    require(children==sorted(prior_children,key=lambda r:r["task_id"]),
            "Child inventory changed during rehearsal")
    receipts=[]
    attempt_checkpoints={}
    for identity in parents:
        row=indexed[identity["task_id"]]
        exact=current_review(completion,identity)
        require(exact is not None and all(exact.get(k)==row.get(k)
                    for k in ("task_id","completion_id","record_id","next_action"))
                and _digest(exact)==row.get("receipt_sha256")
                and row.get("state")=="HOLD_RESEARCH_OR_EDITORIAL_REVIEW"
                and exact.get("next_action")=="REVIEW_MISSING_EVIDENCE"
                and all(row.get(k) is False for k in
                    ("execution_authorized","source_read_authorized",
                     "publication_authorized","quality_gap_closed","actual_answer_retested")),
                "Current completion differs from historical review")
        key="research-attempt:"+exact["completion_id"]
        attempt=store.current(key)
        require(isinstance(attempt,dict) and attempt.get("task_key")==key
                and type(attempt.get("revision")) is int and attempt["revision"]>0
                and isinstance(attempt.get("payload"),dict)
                and attempt["payload"].get("attempt_key")==key
                and attempt["payload"].get("status")=="STARTED_NOT_COMPLETED"
                and type(attempt["payload"].get("attempt_number")) is int
                and attempt["payload"]["attempt_number"]==attempt["revision"],
                "Attempt history requires reconciliation")
        attempt_checkpoints[key]=attempt
        receipts.append({"task_id":identity["task_id"],
            "scope_sha256":_digest({k:identity.get(k) for k in SCOPE}),
            "completion_id":exact["completion_id"],"record_id":exact["record_id"],
            "historical_review_sha256":_digest(exact),
            "attempt_markers":attempt["revision"],
            "attempt_checkpoint_sha256":_digest(attempt),
            "completed_retry_outcomes_verified":False,
            "state":"FRESH_INDEPENDENT_REVIEW_REQUIRED"})
    # Re-read before returning; this is a rehearsal, not a locked snapshot or
    # an exactly-once guarantee. A real transition must use a protected guard.
    require(read_catalog()==before and store.current(REVIEW_KEY)==reviewed,
            "Historical checkpoint advanced")
    require(all(store.current(k)==v for k,v in attempt_checkpoints.items()),
            "Attempt history advanced")
    require(reconcile_catalog_children(store,parents,prior_receipts=children)==children,
            "Child inventory advanced")
    for identity,receipt in zip(parents,receipts):
        exact=current_review(completion,identity)
        require(exact is not None and _digest(exact)==receipt["historical_review_sha256"],
                "Completion advanced")
    packet={"mode":"READ_ONLY_CARRYOVER_REHEARSAL","state":"FRESH_REVIEW_REQUIRED",
            "old_sha":old_sha,"candidate_sha":candidate_sha,
            "catalog_revision":before["revision"],"review_revision":reviewed["revision"],
            "catalog_checkpoint_sha256":_digest(before),
            "review_checkpoint_sha256":_digest(reviewed),
            "cursor":cursor,"retained_parent_count":len(parents),
            "retained_child_count":len(children),"parent_receipts":receipts,
            "child_receipts":children,"fresh_review_count":0,
            "executed_retries":0,"quality_gaps_closed":0,**FLAGS}
    return {**packet,"packet_sha256":_digest(packet)}

# Issue 64 is a one-time carryover of the independently inspected QA inventory.
LEGACY_SHA = "278fafaec5eff5d7e8fd06ded0e91c82c448dc9d"
TRANSITION_KEY = "unified-preview:issue-64-transition"
LEGACY_PAYLOAD_DIGESTS = {
    HANDOFF_KEY: "cac74bfb9d1b87c75969beeb5509bd5273bd5bce155eca1b45675e2b3a0df52c",
    REVIEW_KEY: "604c66899006f643e6111aff7ec3969958416421d82efb178797e27f3aac12f6",
}


def transition_inventory(store, completion, transaction, candidate_sha, *, historical_catalog_revision=None):
    """Fingerprint the complete bounded inventory while writes are fenced."""
    packet = rehearse_carryover(store, completion, old_sha=LEGACY_SHA,
                                candidate_sha=candidate_sha,
                                historical_catalog_revision=historical_catalog_revision)
    require(packet["catalog_revision"] == packet["review_revision"] == 1
            and packet["retained_parent_count"] == 2
            and packet["retained_child_count"] == 3, "Unexpected Issue 64 inventory")
    for key, digest in LEGACY_PAYLOAD_DIGESTS.items():
        require(transaction.payload_digest(key, 1) == digest, "Historical payload changed")
    parents = packet["parent_receipts"]
    require(sorted(p["attempt_markers"] for p in parents) == [1, 2],
            "Unexpected historical attempt counts")
    histories = {}
    retained = {}
    for parent in parents:
        key = "research-attempt:" + parent["completion_id"]
        history = transaction.history(key, 3)
        require(len(history) == parent["attempt_markers"], "Incomplete history")
        from research_completion_ledger import ResearchCompletionLedger
        for revision, cp in enumerate(history, 1):
            require(cp["revision"] == revision and cp["payload"].get("attempt_number") == revision,
                    "Invalid historical marker sequence")
            ResearchCompletionLedger.attempt_time(cp, key)
        histories[key] = history
        completion_key = "completion:" + parent["completion_id"]
        retained[completion_key] = store.current(completion_key)
        require(retained[completion_key] is not None, "Missing durable completion")
    from qa.unified_learning_handoff import _key
    for child in packet["child_receipts"]:
        child_key = _key(child["task_id"])
        retained[child_key] = store.current(child_key)
        require(retained[child_key] is not None, "Missing durable child")
    return _digest({"rehearsal": packet, "attempt_histories": histories, "retained_records": retained})


def apply_carryover(store, completion, *, candidate_sha, approved_inventory):
    """Append a candidate handoff atomically after independent fingerprint review."""
    import re
    require(valid_sha(candidate_sha) and candidate_sha != LEGACY_SHA,
            "Invalid transition revisions")
    require(isinstance(approved_inventory, str) and
            re.fullmatch(r"[0-9a-f]{64}", approved_inventory), "Invalid inventory fingerprint")
    with store.checkpoint_transition_transaction(HANDOFF_KEY) as transaction:
        committed = store.current(TRANSITION_KEY)
        if committed is not None:
            # A connection can die after COMMIT, before the operator receives
            # the acknowledgement. Confirm that exact receipt without writing
            # a second transition or relabelling a newer review.
            marker = committed["payload"]
            catalog = store.current(HANDOFF_KEY)
            reviewed = store.current(REVIEW_KEY)
            require(catalog is not None and reviewed is not None
                    and marker.get("target_sha") == candidate_sha
                    and marker.get("inventory_digest") == approved_inventory
                    and permits_fresh_review(store, catalog, reviewed),
                    "Transition already recorded with different or advanced state")
            # Reuse the original catalog bytes, but check every retained
            # dependency in its current state before confirming the old ACK.
            inventory = transition_inventory(store, completion, transaction, candidate_sha,
                                             historical_catalog_revision=1)
            require(inventory == approved_inventory, "Retained transition inventory changed")
            return marker
        inventory = transition_inventory(store, completion, transaction, candidate_sha)
        require(inventory == approved_inventory, "Independent inventory approval required")
        cp = store.current(HANDOFF_KEY)
        report = {**cp["payload"], "target_sha": candidate_sha,
                  "handoff_revision": cp["revision"] + 1,
                  "learning_handoff": {**cp["payload"]["learning_handoff"],
                                       "target_sha": candidate_sha}}
        # Retained work is carried over. Counters for execution in this
        # revision start at zero; the old report remains unchanged in rev1.
        for key in ("selected", "executed_tasks", "evidence_records", "new_held_followups",
                    "retained_followups"):
            report[key] = 0
        marker = {"old_sha": LEGACY_SHA, "target_sha": candidate_sha,
                  "handoff_revision": report["handoff_revision"], "old_review_revision": 1,
                  "handoff_digest": _digest(report), "inventory_digest": inventory,
                  "publication_authorized": False}
        transaction.stage(HANDOFF_KEY, report, cp["revision"])
        transaction.stage(TRANSITION_KEY, marker, 0)
    return marker


def matches_carryover(store, catalog, sha, *, expected_inventory=None):
    """Check the immutable first candidate handoff, without granting clearance."""
    marker = store.current(TRANSITION_KEY)
    if marker is None or marker["revision"] != 1 or not catalog or not valid_sha(sha):
        return False
    data = marker["payload"]
    inventory = data.get("inventory_digest")
    return (data.get("old_sha") == LEGACY_SHA and data.get("old_review_revision") == 1
            and catalog["revision"] == data.get("handoff_revision") == 2
            and catalog["payload"].get("target_sha") == data.get("target_sha") == sha
            and _digest(catalog["payload"]) == data.get("handoff_digest")
            and (expected_inventory is None or inventory == expected_inventory)
            and isinstance(inventory, str) and len(inventory) == 64
            and all(char in "0123456789abcdef" for char in inventory)
            and data.get("publication_authorized") is False)


def permits_fresh_review(store, catalog, prior):
    """The marker bridges revision identity only. Old rows are never reused."""
    return (prior["payload"].get("target_sha") == LEGACY_SHA and prior["revision"] == 1
            and matches_carryover(store, catalog, catalog["payload"].get("target_sha")))


def main():
    import argparse
    import os
    import re
    import subprocess
    from pathlib import Path
    from task_checkpoint_store import configured_task_checkpoints
    from research_completion_ledger import ResearchCompletionLedger

    parser = argparse.ArgumentParser(description="Protected QA checkpoint transition")
    parser.add_argument("candidate_sha")
    parser.add_argument("--approved-inventory", help="Independently reviewed inventory fingerprint")
    args = parser.parse_args()
    require(os.environ.get("VERCEL_ENV") == "qa"
            and os.environ.get("HDVIA_AUTOMATION_STOP") == "1"
            and os.environ.get("HDVIA_TASK_CHECKPOINT_BACKEND") == "postgres"
            and os.environ.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND") == "postgres",
            "Stopped isolated QA required")
    require(args.candidate_sha == subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True).strip(), "Exact candidate checkout required")
    store = configured_task_checkpoints()
    completion = ResearchCompletionLedger(Path(__file__).resolve().parents[1])
    if args.approved_inventory is None:
        with store.checkpoint_transition_transaction(HANDOFF_KEY) as transaction:
            print(transition_inventory(store, completion, transaction, args.candidate_sha))
    else:
        require(re.fullmatch(r"[0-9a-f]{64}", args.approved_inventory), "Invalid inventory fingerprint")
        result = apply_carryover(store, completion, candidate_sha=args.candidate_sha,
                                 approved_inventory=args.approved_inventory)
        print(result["inventory_digest"])


if __name__ == "__main__":
    main()
