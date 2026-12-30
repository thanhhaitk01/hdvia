"""Read-only diagnostics for a stopped QA worker. Never authorizes dispatch."""
import argparse
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from uuid import UUID

from knowledge_ledger import configured_postgres
from qa.preview_unified_preflight import CarryoverRequired, inspect_worker, require_worker_permissions
from task_checkpoint_store import PostgresTaskCheckpoints
from qa.reviewed_snapshot import ENV_KEYS, read_inputs
from qa import ledger_evidence as live

DIAGNOSTIC_SHA = "HDVIA_QA_DIAGNOSTIC_SHA"
CARRYOVER_DIGEST = "HDVIA_QA_CARRYOVER_INVENTORY_SHA256"


def _descendant(root, anchor, candidate):
    """Compare two explicitly reviewed commits without accepting local object replacements."""
    return (anchor != candidate and subprocess.run(
        ["git", "--no-replace-objects", "merge-base", "--is-ancestor", anchor, candidate],
        cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15
    ).returncode == 0)


def _check_anchor(root, store, anchor, digest):
    from qa.checkpoint_transition import HANDOFF_KEY, REVIEW_KEY, matches_carryover, permits_fresh_review
    from qa.preview_unified_preflight import _packaged_inventory_retired

    if not _packaged_inventory_retired(Path(root)):
        raise CarryoverRequired("Packaged ledger changed")
    catalog, prior = store.current(HANDOFF_KEY), store.current(REVIEW_KEY)
    if (not catalog or not prior or catalog["revision"] != 2
            or catalog["payload"].get("handoff_revision") != 2
            or catalog != store.current(HANDOFF_KEY, at_revision=2)
            or not matches_carryover(store, catalog, anchor, expected_inventory=digest)
            or not permits_fresh_review(store, catalog, prior)):
        raise CarryoverRequired("Historical QA handoff changed")


def checkout_matches(root, sha):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=root, text=True, timeout=15, stderr=subprocess.DEVNULL
        ).strip()
    return (git("rev-parse", "HEAD") == sha and git("rev-parse", "--is-shallow-repository") == "false"
            and not git("status", "--porcelain", "--untracked-files=all"))


def checkout_tree(root):
    return subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=root, text=True,
                                   timeout=15, stderr=subprocess.DEVNULL).strip()


def target_matches(ledger, env):
    """Parse the exact cached DSN with the worker's driver, without opening a socket."""
    if any(env.get(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGPORT")):
        return False
    config = ledger._driver.conninfo.conninfo_to_dict(ledger._dsn)
    host = config.get("host", "")
    return (bool(re.fullmatch(r"[a-zA-Z0-9.-]+", host))
            and host.lower() == env["HDVIA_QA_EXPECTED_HOST"].lower()
            and config.get("dbname") == env["HDVIA_QA_EXPECTED_DATABASE"]
            and config.get("user") == env["HDVIA_QA_EXPECTED_WORKER_ROLE"]
            and config.get("port", "5432") == "5432"
            and config.get("sslmode") in ("require", "verify-ca", "verify-full")
            and not any(key in config for key in ("hostaddr", "service", "options")))


def inventory_failure(report, exc):
    # Whitelist the diagnostic, never forward database errors or credentials.
    if isinstance(exc, CarryoverRequired):
        return dict(report, reason="CHECKPOINT_64_REQUIRED")
    return report


def inventory_counts_match(counts):
    # Preserve revoked extras. New public revisions need independent review.
    return (0 < counts["expected_public_records"] <= counts["expected_records"]
            and counts["exact_expected"] == counts["expected_records"]
            and counts["current_public_records"] == counts["expected_public_records"]
            and counts["current_records"] >= counts["expected_records"])


def _media_inventory_coverage(answers):
    from knowledge_recognition import recognize
    from media_warehouse import INVENTORY_READ_FAILURES, inventory_subject, is_inventory_request
    from selfqa_catalog import fingerprint

    audits = []
    reads = []
    for row in answers:
        question = row["question"]
        if not is_inventory_request(question) or inventory_subject(recognize(question)) is None:
            continue
        question_sha = fingerprint(question)
        if "media_inventory_audit" in row:
            audits.append({"question_sha256": question_sha, **row["media_inventory_audit"]})
            state = "READ"
        else:
            state = row.get("media_inventory_read", "UNREPORTED")
        reads.append({"question_sha256": question_sha, "state": state})
    counts = Counter(row["state"] for row in reads)
    if len({row["inventory_sha256"] for row in audits}) > 1:
        state = "CHANGED"
    elif not reads:
        state = "NOT_REQUESTED"
    else:
        state = "COMPLETE" if len(audits) == len(reads) else "INCOMPLETE"
    return audits, {"state": state, "requested": len(reads), "successful": len(audits),
                    **{key.lower(): counts[key] for key in (*INVENTORY_READ_FAILURES, "UNREPORTED")},
                    "reads": reads}


def base_fingerprint(env, version):
    """Bind the checked authority and snapshot without publishing the connection."""
    from qa.selfqa_technical import observation_digest
    return observation_digest({
        "scope": "hdvia-stopped-qa-postgres-v1",
        **{name: env[name] for name in ENV_KEYS if name.endswith("_SHA256") and name in env},
        "host": env["HDVIA_QA_EXPECTED_HOST"].lower(), "port": 5432,
        "database": env["HDVIA_QA_EXPECTED_DATABASE"], "role": env["HDVIA_QA_EXPECTED_WORKER_ROLE"],
        "epoch": str(version[0]), "generation": version[1],
        "revoked_sha256": env["HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256"],
        **({"diagnostic_sha": env[DIAGNOSTIC_SHA],
            "carryover_sha": env["HDVIA_UNIFIED_PREVIEW_SHA"],
            "carryover_inventory_sha256": env[CARRYOVER_DIGEST]} if DIAGNOSTIC_SHA in env else {}),
    })


def target_fingerprint(env, version):
    return live.bind_target(base_fingerprint(env, version), live.trust(env))


def score_stopped_qa(ledger, store, sha, tree, *, supplement=None, receipts=None, evidence=None):
    from qa.frozen_answer_scope import stopped_review_scope
    from selfqa_feedback_loop import offline

    instant = None
    if evidence is not None:
        if supplement is not None or receipts is not None:
            raise ValueError("Detached and ledger sources cannot mix")
        trusted, generation, target = evidence
        instant = datetime.now(timezone.utc)
        proof, records = live.read(store, trusted, sha, tree, generation, target, instant)
    if receipts is not None:
        from qa.reviewed_inputs import MAX_BYTES, reviewed_inputs
        from hashlib import sha256
        raw, digest = receipts
        if not (type(raw) is bytes and 0 < len(raw) <= MAX_BYTES and sha256(raw).hexdigest() == digest):
            raise ValueError("Invalid input pin")
        instant = datetime.fromisoformat(json.loads(raw)["review_time"])
        if instant.utcoffset() is None or instant > datetime.now(timezone.utc):
            raise ValueError("Invalid replay time")
    # Read dispatches before closing sockets and check them after restoring
    # sockets. Keep detached providers bound through independent verification.
    with stopped_review_scope(ledger, store, supplement=supplement, target_sha=sha,
                              target_tree=tree, instant=instant) as inventory, offline(), ExitStack() as scopes:
        replay = {}
        if inventory is not None:
            replay["supplement"] = inventory
        if receipts is not None:
            replay["receipts"] = scopes.enter_context(reviewed_inputs(
                raw, expected_sha256=digest, target_sha=sha, target_tree=tree, review_time=instant))
        if evidence is not None:
            scopes.enter_context(live.serving(records, instant))
        result = _evaluate(sha, tree, instant)
        if replay:
            result["detached_inputs"] = replay
    if evidence is not None:
        after = live.read(store, trusted, sha, tree, generation, target, datetime.now(timezone.utc))
        if after != (proof, records):
            raise ValueError("QA evidence changed")
        result["ledger_evidence"] = proof
    return result


def _evaluate(sha, tree, instant):
    from unittest.mock import patch

    from qa.scorecard import build
    from qa.selfqa_technical import execution_receipt, observe_execution, web_review_index
    from self_qa_loop import SelfQALoop
    from selfqa_catalog import PLACES

    loop = SelfQALoop()
    original = loop.engine.answer
    answers = []
    knowledge = Counter()

    def observed(question, **options):
        result = original(question, **{**options, "allow_inline_research": False})
        answers.append(observe_execution(question, result))
        read = result.get("knowledge_input_diagnostics", {})
        if read.get("state") == "NOT_REQUESTED":
            knowledge["NOT_REQUESTED"] += 1
        elif read.get("authority") == "SHARED_POSTGRES" and read.get("state") == "LEDGER_VIEW_AVAILABLE":
            knowledge["QA_LEDGER_AVAILABLE"] += 1
        else:
            knowledge["QA_LEDGER_UNAVAILABLE"] += 1
        return result

    entities = [{"name": name, "entity_id": f"selfqa-{slug}"} for name, slug in PLACES]
    with patch.object(loop.engine, "answer", new=observed):
        report = loop.run_many(entities, save_report=False, review_time=instant)
    report["reference_checks"] = loop.run_reference_checks(review_time=datetime.fromisoformat(report["assessed_at"]))
    report["target_sha"] = sha
    report["target_tree"] = tree
    observations = {"target_sha": sha, "target_tree": tree, "count": len(answers), "answers": answers}
    receipt = execution_receipt(report, observations, sha)
    result = {"execution": receipt, "ledger_states": dict(knowledge), "formal_acceptance": "LOCKED"}
    if not receipt["errors"]:
        media_audits, coverage = _media_inventory_coverage(answers)
        result["media_inventory_coverage"] = coverage
        if coverage["state"] == "CHANGED":
            receipt["errors"] = ["MEDIA_INVENTORY_CHANGED"]
    if receipt["errors"] or not knowledge["QA_LEDGER_AVAILABLE"] or knowledge["QA_LEDGER_UNAVAILABLE"]:
        return result
    try:
        card = build(report, observations, sha, expected_tree=tree)
    except (ValueError, TypeError):
        receipt["errors"] = ["CONTENT_BINDING_INVALID"]
        return result
    review = web_review_index(report, receipt)
    return {**result, "evaluation": card["evaluation"], "scorecard": card["score"],
            "content_receipt": card["content_receipt"],
            "content": {"passed": card["score"]["content"], "evaluated": receipt["executed"],
                        "gate_failures": card["failures"]},
            "cases": review["cases"], "references": review["references"],
            "media_inventory_audits": media_audits}


def inspect_stopped(root, *, selfqa=False, review_notes=False):
    selfqa = selfqa or review_notes
    env = os.environ
    anchor = env.get("HDVIA_UNIFIED_PREVIEW_SHA", "")
    diagnostic = DIAGNOSTIC_SHA in env or CARRYOVER_DIGEST in env
    sha = env.get(DIAGNOSTIC_SHA, "") if diagnostic else anchor
    digest = env.get(CARRYOVER_DIGEST, "")
    expected_revoked_digest = env.get("HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256", "")
    report = dict(state="HOLD", stage="scope", execution_authorized=False,
                  publication_authorized=False, deployment_authorized=False,
                  web_acceptance="PENDING", production_write=False)
    required = {"VERCEL_ENV": "qa", "HDVIA_AUTOMATION_STOP": "1",
                "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "postgres",
                "HDVIA_TASK_CHECKPOINT_BACKEND": "postgres"}
    configured = ("HDVIA_QA_KNOWLEDGE_DATABASE_URL", "HDVIA_QA_EXPECTED_WORKER_ROLE",
                  "HDVIA_QA_EXPECTED_HOST", "HDVIA_QA_EXPECTED_DATABASE")
    missing = [k for k, v in required.items() if env.get(k) != v]
    for key in configured:
        if not env.get(key, "").strip():
            missing.append(key)
    if not re.fullmatch("[0-9a-f]{40}", anchor):
        missing.append("HDVIA_UNIFIED_PREVIEW_SHA")
    if diagnostic:
        if not re.fullmatch("[0-9a-f]{40}", sha) or sha == anchor:
            missing.append(DIAGNOSTIC_SHA)
        if not re.fullmatch("[0-9a-f]{64}", digest):
            missing.append(CARRYOVER_DIGEST)
    if not re.fullmatch("[0-9a-f]{64}", expected_revoked_digest):
        missing.append("HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256")
    if env.get("GITHUB_ACTIONS") == "true" and env.get("GITHUB_SHA") != sha:
        missing.append("GITHUB_SHA")
    try:
        expected_epoch = UUID(env.get("HDVIA_QA_EXPECTED_EPOCH", ""))
        if not expected_epoch.int:
            raise ValueError
    except ValueError:
        missing.append("HDVIA_QA_EXPECTED_EPOCH")
    if missing:
        return dict(report, unmet=missing)
    other_connections = ("HDVIA_RUNTIME_DATABASE_URL", "HDVIA_PRODUCTION_KNOWLEDGE_READ_URL",
                         "DATABASE_URL", "NEON_DATABASE_URL", "HDVIA_PREVIEW_DATABASE_URL",
                         "NEON_POSTGRES_URL", "NEON_DATABASE_URL_UNPOOLED", "POSTGRES_URL",
                         "POSTGRES_PRISMA_URL", "SUPABASE_DB_URL")
    if (any(env.get(k) for k in other_connections)
            or env.get("HDVIA_PRODUCTION_LEDGER_READ", "0") != "0"):
        return report
    # Retain only in memory. The report contains no credentials or connection details.
    watched = (*required, *configured, *ENV_KEYS, *live.ENV_KEYS, *other_connections, "HDVIA_PRODUCTION_LEDGER_READ",
               "HDVIA_UNIFIED_PREVIEW_SHA", DIAGNOSTIC_SHA, CARRYOVER_DIGEST,
               "HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256",
               "HDVIA_QA_EXPECTED_EPOCH", "CI", "GITHUB_ACTIONS", "GITHUB_SHA",
               "PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGPORT")
    frozen = {name: env.get(name) for name in watched}

    def same_context():
        return all(os.environ.get(name) == value for name, value in frozen.items())

    report["candidate_sha"] = sha
    try:
        initial_trust = live.trust(env)
        if any(k in env for k in live.ENV_KEYS):
            report["stage"] = "ledger_evidence"
            if any(k in env for k in ENV_KEYS) or not initial_trust:
                return report
        report["stage"] = "checkout"
        if not checkout_matches(root, sha):
            return report
        if diagnostic:
            if not _descendant(root, anchor, sha):
                return report
            report.update(carryover_sha=anchor, diagnostic_descendant=True)
        if any(key in env for key in ENV_KEYS):
            report["stage"] = "detached_inputs"
            if not selfqa or env.get("CI") or env.get("GITHUB_ACTIONS"):
                return report
        inputs = read_inputs(env)
        report["stage"] = "reader"
        ledger = configured_postgres()
        report["stage"] = "target"
        if not target_matches(ledger, env):
            return report
        report["stage"] = "worker_permissions"
        require_worker_permissions(ledger, expected_role=env["HDVIA_QA_EXPECTED_WORKER_ROLE"])
        report["stage"] = "ledger_version"
        version = ledger.scoped_version()
        if (not version or len(version) != 2 or version[0] != expected_epoch
                or type(version[1]) is not int or version[1] < 0):
            return report
        report["stage"] = "checkpoint_and_reviewed_inventory"
        store = PostgresTaskCheckpoints(ledger)
        if diagnostic:
            from qa.preview_unified_preflight import _inspect_history
            _check_anchor(root, store, anchor, digest)
            check = _inspect_history(root, ledger, revocation_scope=(sha, version))
        else:
            check = inspect_worker(root, ledger, store, sha, inventory_version=version)
        alignment = check["alignment"]
        keys = ("expected_records", "current_records", "expected_public_records",
                "current_public_records", "exact_expected")
        if any(type(alignment.get(k)) is not int or alignment[k] < 0 for k in keys):
            return report
        report["counts"] = {k: alignment[k] for k in keys}
        if (not all(check.get(k) is True for k in ("ledger_preflight_pass", "schema_present",
                                                    "checkpoint_read"))
                or alignment.get("all_expected_exact") is not True
                or not inventory_counts_match(alignment)):
            return report
        if alignment.get("outside_baseline_revoked_sha256") != expected_revoked_digest:
            return dict(report, reason="REVOKED_INVENTORY_MISMATCH")
        if not same_context() or not target_matches(ledger, os.environ):
            return report
        if live.trust(env) != initial_trust:
            return report
        if initial_trust and not selfqa:
            report["stage"] = "ledger_evidence"
            target = live.bind_target(base_fingerprint(env, version), initial_trust)
            tree = checkout_tree(root)
            at = datetime.now(timezone.utc)
            checked = live.read(store, initial_trust, sha, tree, version[1], target, at)
            with live.serving(checked[1], at):
                pass
        if selfqa:
            report["stage"] = "selfqa"
            target = target_fingerprint(env, version)
            tree = checkout_tree(root)
            trusted = initial_trust
            options = dict(inputs)
            if trusted is not None:
                if live.bind_target(base_fingerprint(env,version),trusted) != target:
                    return report
                options["evidence"] = (trusted,version[1],target)
            score = score_stopped_qa(ledger, store, sha, tree, **options)
            if review_notes and "content" in score:
                from qa.curated_gap_review import review_queue
                report["stage"] = "curated_review"
                queue = review_queue(store, score, sha, tree)
        report["stage"] = "recheck"
        if diagnostic:
            if not same_context() or not _descendant(root, anchor, sha):
                return report
            _check_anchor(root, store, anchor, digest)
        if (not same_context() or ledger.scoped_version() != version
                or not checkout_matches(root, sha) or not same_context()
                or not target_matches(ledger, os.environ)):
            return report
        if selfqa:
            if target_fingerprint(os.environ, version) != target or read_inputs(os.environ) != inputs:
                return report
            if trusted is not None:
                current, _ = live.read(store,trusted,sha,tree,version[1],target,datetime.now(timezone.utc))
                if current != score.get("ledger_evidence") or live.trust(env)!=trusted or not same_context():
                    return report
            report.update(selfqa=score, generation=version[1], target_sha256=target, stage="selfqa")
            if "content" not in score:
                return report
            if review_notes:
                report["curated_review"] = queue
            report.update(state="QA_REPLAY_ONLY" if inputs else "QA_DIAGNOSTIC_ONLY", stage="complete")
            return report
        if initial_trust:
            if (live.read(store, initial_trust, sha, tree, version[1], target, datetime.now(timezone.utc)) != checked
                    or live.trust(env) != initial_trust or not same_context()):
                return report
            # Bind a fresh read to the same reviewed target without exposing the records.
            report.update(candidate_tree=tree, target_sha256=target)
        report.update(state="INVENTORY_MATCH_ONLY", stage="complete", generation=version[1])
    except Exception as exc:
        return inventory_failure(report, exc)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selfqa", action="store_true", help="score the existing catalog on the stopped QA ledger")
    parser.add_argument("--review-notes", action="store_true", help="include internal editorial counts after Self-QA")
    parser.add_argument("--private-queue", action="store_true", help="show review identifiers in a private QA session")
    args = parser.parse_args()
    if args.private_queue and (os.getenv("CI") or os.getenv("GITHUB_ACTIONS")):
        parser.error("Private review identifiers are unavailable in CI")
    report = inspect_stopped(Path(__file__).resolve().parents[1], selfqa=args.selfqa,
                             review_notes=args.review_notes or args.private_queue)
    if "curated_review" in report and not args.private_queue:
        del report["curated_review"]["items"]
    print(json.dumps(report, sort_keys=True))
    return 0 if report["state"] in {"INVENTORY_MATCH_ONLY", "QA_DIAGNOSTIC_ONLY", "QA_REPLAY_ONLY"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
