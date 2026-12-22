"""Audit the clean 1.0 checkout independently of learned runtime stores."""
import os
import re
from pathlib import Path

from qa.foundation_version_contract import validate_empty_knowledge


def audit(root):
    if os.getenv("HDVIA_REQUIRE_LEARNED_STORE") == "1" or os.getenv("HDVIA_LEARNING_CANDIDATE_ONLY") == "1":
        raise ValueError("Packaged checks cannot replace a live ledger audit")
    validate_empty_knowledge(root)
    print("CLEAN_1_0_PACKAGE_OK / LIVE_KNOWLEDGE_NOT_ASSESSED")


def reference_tasks(report):
    from self_qa_loop import UNESCO_INSCRIPTION_CASES
    from qa.release_reference_cases import CASES
    specs = {key: (row[3], row[2]) for key, row in UNESCO_INSCRIPTION_CASES.items()}
    specs.update({key: (case.question, case.source) for key, case in CASES.items() if case.source})
    return build_tasks(report, specs)


def build_tasks(report, specs):
    sha = report["target_sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Invalid checkout identity")
    refs = report["reference_checks"]
    tasks = {}
    seen = set()
    for row in refs["cases"] + refs["independent"]["cases"]:
        key = row["case_id"]
        if key in seen:
            raise ValueError("Duplicate reference")
        seen.add(key)
        if key not in specs:
            continue
        question, url = specs[key]
        if question != row["question"]:
            raise ValueError("Reference mismatch")
        if row["status"] != "INSUFFICIENT_DATA":
            continue
        task = tasks.setdefault(url, {"target_sha": sha, "source_lead": url,
                                     "state": "PENDING_EVIDENCE_REVIEW",
                                     "verified": False, "publication_authorized": False,
                                     "checks": []})
        task["checks"].append({"case_id": key, "question": question})
    if set(specs) - seen:
        raise ValueError("Incomplete reference inventory")
    return list(tasks.values())


if __name__ == "__main__":
    audit(Path(__file__).resolve().parents[1])
