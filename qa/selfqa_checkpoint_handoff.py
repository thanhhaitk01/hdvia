"""Transfer one offline Self-QA checkpoint between isolated CI jobs or runs."""
import argparse
import json
from pathlib import Path
import re

from selfqa_feedback_loop import check_checkpoint, run_cycle
from selfqa_research_queue import SUBJECTS, build_handoff, digest, json_bytes, require

CHECKPOINT = "selfqa-feedback/checkpoint.json"
LEDGER = "selfqa-feedback/sandbox/data/warehouse/research_completion_ledger.jsonl"
REQUIRED = {"report.json", "handoff.json", "cycle-1.json", CHECKPOINT}
OPTIONAL = {
    "selfqa-feedback/sandbox/data/acquisition/continuous_learning_candidates.json",
    "selfqa-feedback/sandbox/data/acquisition/continuous_learning_state.json",
    LEDGER,
}
MANIFEST = "manifest.json"
WORKFLOW_PATH = ".github/workflows/hdvia-continuous-self-qa.yml"


def read(root, name):
    path = root / name
    require(path.is_file() and path.stat().st_size <= 4_000_000, f"Missing or oversized {name}")
    return path.read_bytes()


def seal(root, identity):
    paths = REQUIRED | {name for name in OPTIONAL if (root / name).is_file()}
    hashes = {name: digest(read(root, name)) for name in sorted(paths)}
    receipt = json.loads(read(root, "cycle-1.json"))
    require(receipt["checkpoint_sha256"] == hashes[CHECKPOINT], "Producer checkpoint mismatch")
    raw = json_bytes({"version": 1, "identity": identity, "files": hashes})
    (root / MANIFEST).write_bytes(raw)
    return digest(raw)


def trusted_producer_job(run, jobs, *, repository, run_id, consumer_run_id, sha):
    """Select the successful fixture producer using GitHub API metadata."""
    require(str(run["id"]) == run_id != consumer_run_id, "Producer must be a different workflow run")
    require(run["repository"]["full_name"] == run["head_repository"]["full_name"] == repository
            and run["path"].split("@", 1)[0] == WORKFLOW_PATH
            and run["head_branch"] == "qa/issue-59-release-gate"
            and run["head_sha"] == sha and run["event"] == "workflow_dispatch"
            and run["status"] == "completed" and run["conclusion"] == "success", "Untrusted producer run")
    producers = [job for job in jobs if job["name"] == "offline-checkpoint-source"
                 and str(job["run_id"]) == run_id and job.get("run_attempt") == run["run_attempt"]
                 and job["head_sha"] == sha and job["conclusion"] == "success"]
    require(len(producers) == 1, "Missing successful fixture producer job")
    return producers[0]["id"]


def pin_from_job_log(log):
    pins = re.findall(r"^(?:\S+Z )?HDVIA_CROSS_RUN_MANIFEST_SHA256=([a-f0-9]{64})\s*$", log, re.M)
    require(len(pins) == 1, "Missing or ambiguous manifest pin in the producer job log")
    return pins[0]


def seed_fixture(root, identity):
    from self_qa_loop import evaluate_case
    from qa.score_policy import RUBRIC_VERSION

    failure = evaluate_case("Lịch sử của Huế có những giai đoạn nào?", "HISTORY", {
        "answer": "Huế chưa có đủ bằng chứng cho câu hỏi này.", "intent": "HISTORY", "data_status": "UNKNOWN",
    })
    report = json_bytes({"target_sha": identity["target_sha"], "review_version": RUBRIC_VERSION,
                         "questions_evaluated": 300,
                         "entities": sorted(SUBJECTS), "failures": [{**failure, "entity_name": "Huế"}],
                         "failed": 1, "passed": 299, "failure_types": {}, "evidence_layers": {},
                         "fixture_only": True})
    shas = {k: identity[k] for k in ("event_sha", "checkout_sha", "target_sha")}
    handoff = json_bytes(build_handoff(report, **shas))
    root.mkdir(parents=True)
    (root / "report.json").write_bytes(report)
    (root / "handoff.json").write_bytes(handoff)
    receipt = run_cycle(root, report, handoff, handoff_sha=digest(handoff),
                        expected_checkpoint=None, cycle_id=identity["producer_cycle_id"], **shas)
    (root / "cycle-1.json").write_bytes(json_bytes(receipt))


def resume(source, destination, *, manifest_sha, identity, paused=False, consumer_run_id=None):
    """A failed restore never invokes the collector or creates a replacement checkpoint."""
    try:
        require(identity["run_id"] != consumer_run_id, "Producer must be a different workflow run")
        manifest_raw = read(source, MANIFEST)
        require(digest(manifest_raw) == manifest_sha, "Manifest SHA-256 mismatch")
        manifest = json.loads(manifest_raw)
        require(manifest["version"] == 1 and manifest["identity"] == identity, "Stale producer or target")
        files = manifest["files"]
        require(REQUIRED <= set(files) <= REQUIRED | OPTIONAL, "Unexpected checkpoint files")
        staged = {name: read(source, name) for name in files}
        require(all(digest(raw) == files[name] for name, raw in staged.items()), "Artifact file SHA-256 mismatch")
        receipt = json.loads(staged["cycle-1.json"])
        provenance = receipt["provenance"]
        require(all(provenance[k] == identity[k] for k in ("event_sha", "checkout_sha", "target_sha")),
                "Cycle 1 provenance mismatch")
        require(receipt["cycle_id"] == identity["producer_cycle_id"]
                and receipt["checkpoint_sha256"] == files[CHECKPOINT]
                and provenance["handoff_sha256"] == files["handoff.json"]
                and provenance["report_sha256"] == files["report.json"], "Cycle 1 receipt mismatch")
        revision = {k: identity[k] for k in ("checkout_sha", "target_sha")}
        state = check_checkpoint(staged[CHECKPOINT], files[CHECKPOINT], revision, staged.get(LEDGER, b""))
        if consumer_run_id is not None:
            require(json.loads(staged["report.json"]).get("fixture_only") is True,
                    "Cross-run restoration is fixture-only")
        require(state["cycles"][identity["producer_cycle_id"]]["result"] ==
                {k: v for k, v in receipt.items() if k not in {"checkpoint_sha256", "replayed"}},
                "Checkpoint does not contain the producer receipt")
        require(not destination.exists(), "Restore destination must be fresh")
    except (KeyError, OSError, TypeError, ValueError) as exc:
        return {"status": "HOLD", "reason": str(exc), "executed_this_cycle": 0, "checkpoint_restored": False}

    destination.mkdir(parents=True)
    for name in {CHECKPOINT} | (OPTIONAL & set(files)):
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(staged[name])
    result = run_cycle(
        destination, staged["report.json"], staged["handoff.json"],
        handoff_sha=files["handoff.json"], expected_checkpoint=files[CHECKPOINT],
        cycle_id=(f"{consumer_run_id}-2" if consumer_run_id is not None
                  else identity["producer_cycle_id"].removesuffix("-1") + "-2"),
        paused=paused, **{k: identity[k] for k in ("event_sha", "checkout_sha", "target_sha")},
    )
    return {**result, "checkpoint_restored": True, "producer": identity,
            **({"consumer_run_id": consumer_run_id, "proof_scope": "SYNTHETIC_FIXTURE_ONLY"}
               if consumer_run_id is not None else {}),
            "restored_checkpoint_sha256": files[CHECKPOINT], "manifest_sha256": manifest_sha}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seal", "seed-fixture", "resume"))
    parser.add_argument("source", type=Path)
    for key in ("repository", "run-id", "run-attempt", "event-sha",
                "checkout-sha", "target-sha", "producer-cycle-id"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--manifest-sha")
    parser.add_argument("--consumer-run-id")
    args = parser.parse_args()
    identity = {key: getattr(args, key) for key in ("repository", "run_id", "run_attempt", "event_sha",
                                                   "checkout_sha", "target_sha", "producer_cycle_id")}
    if args.mode in ("seal", "seed-fixture"):
        if args.mode == "seed-fixture":
            seed_fixture(args.source, identity)
        print(seal(args.source, identity))
        return
    if args.destination is None:
        parser.error("--destination is required for resume")
    result = resume(args.source, args.destination, manifest_sha=args.manifest_sha, identity=identity,
                    consumer_run_id=args.consumer_run_id)
    print(json_bytes(result).decode(), end="")
    if not result["checkpoint_restored"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
