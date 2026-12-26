"""Offline paired scoring of a CI artifact. Never issues a release receipt."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from zipfile import ZipFile

from qa.reference_diagnostics_v2 import VERSION, compare_reference_checks
from qa.selfqa_technical import execution_receipt, observe_execution
from qa.selfqa_web_receipts import _unique_json
from self_qa_loop import SelfQALoop, evaluate_case, evidence_layer
from selfqa_catalog import CATALOG_SHA
from selfqa_feedback_loop import offline


def _load(bundle, name):
    items = [i for i in bundle.infolist() if i.filename == name]
    if len(items) != 1 or items[0].file_size > 32_000_000:
        raise ValueError("Missing, duplicate, or oversized input")
    return json.loads(bundle.read(items[0]), object_pairs_hook=_unique_json)


def _paired(number, check, observed, result):
    question = check["query"]
    if (observed["question"] != question
            or observe_execution(question, result) != observed):
        raise ValueError(f"Observation drift at question {number}")
    domain = check["domain"]
    before = evaluate_case(question, domain, result)["ok"]
    if before is not check["ok"]:
        raise ValueError(f"Baseline drift at question {number}")
    after = evaluate_case(question, domain, result, review_version=VERSION)["ok"]
    return before, after, evidence_layer(question, domain)


def review(raw, expected_sha, expected_digest):
    if (os.environ.get("HDVIA_AUTOMATION_STOP") != "1" or
            os.environ.get("HDVIA_PRODUCTION_LEDGER_READ") != "0"):
        raise ValueError("Requires stopped, isolated QA with production reads disabled")
    if not re.fullmatch("[0-9a-f]{40}", expected_sha) or sha256(raw).hexdigest() != expected_digest:
        raise ValueError("Invalid SHA or mismatched artifact digest")
    with ZipFile(BytesIO(raw)) as bundle:
        report = _load(bundle, "data/self_qa/latest_report.json")
        observations = _load(bundle, "qa-results/selfqa-actual-answers.json")
    with offline():
        receipt = execution_receipt(report, observations, expected_sha)
        if receipt != dict(executed=300, total=300, catalog_sha=CATALOG_SHA, errors=[]):
            raise ValueError("Invalid execution, reference inventory or checkout")
        instant = datetime.fromisoformat(report["generated_at"])
        if instant.utcoffset() is None or instant > datetime.now(timezone.utc):
            raise ValueError("Invalid report time")
        archived = compare_reference_checks(report["reference_checks"], now=instant)
        # Replay against full evidence because a V1 export may have lost valid_from.
        live = SelfQALoop().run_reference_checks(review_version=VERSION, review_time=instant)
        if ([r["v1"] for r in archived["comparison"]] != [r["v1"] for r in live["comparison"]]):
            raise ValueError("Baseline reference drift")
        loop = SelfQALoop()
        added, lost = [], []
        by_layer = {}
        for n, (check, observed) in enumerate(zip(report["quality_checks"], observations["answers"]), 1):
            result = loop.engine.answer(check["query"], allow_inline_research=False)
            before, after, layer = _paired(n, check, observed, result)
            counts = by_layer.setdefault(layer, Counter(total=0, v1=0, v2=0))
            counts.update(total=1, v1=int(before), v2=int(after))
            if before != after:
                (lost if before else added).append(n)
    return dict(mode="OFFLINE_REPLAY_ONLY", version=VERSION, target_sha=expected_sha,
                artifact_sha256=expected_digest, catalog_sha=CATALOG_SHA, matched_observations=300,
                original_time=report["generated_at"], grouped=by_layer, v1=report["passed"],
                v2=report["passed"] + len(added) - len(lost), gained=added, lost=lost,
                archived_references=archived, replay_references=live,
                formal_acceptance="LOCKED", release_authorized=False, production_write=False,
                deployment_authorized=False, publication_authorized=False, web_acceptance="PENDING")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--expected-digest", required=True)
    args = parser.parse_args()
    result = review(args.artifact.read_bytes(), args.expected_sha, args.expected_digest)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
