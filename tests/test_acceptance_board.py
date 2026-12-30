"""Synthetic readiness evidence and separation from release approval."""
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from qa.acceptance_board import ARTIFACT, readiness
from qa.selfqa_quality_gate import evaluation_identity
from release_integrity_signature import manifest, sign_manifest


@pytest.fixture
def signed_evidence(tmp_path):
    sha = "a" * 40
    key = Ed25519PrivateKey.generate()
    pubkey = tmp_path / "key.pem"
    pubkey.write_bytes(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    root = tmp_path / "evidence"
    root.mkdir(exist_ok=True)

    def prepare(**changes):
        receipt = dict(candidate_sha=sha, candidate_tree="b" * 40, content_sha256="d" * 64,
                       evaluation=evaluation_identity(), technical=300, content=92, references=8,
                       latency_ms={"p50": 4, "p95": 20},
                       components={"processes": 28, "technology_groups": 10, "handoffs": 11},
                       items={"25": "TECHNICAL_PASS"})
        receipt.update(changes)
        raw = json.dumps(receipt).encode()
        envelope = manifest(sha, {ARTIFACT: raw})
        (root / ARTIFACT).write_bytes(raw)
        (root / "manifest.json").write_text(json.dumps(envelope))
        (root / "signature.hex").write_text(sign_manifest(envelope, key))
        env = {"HDVIA_QA_BOARD_DIRECTORY": str(root), "HDVIA_QA_BOARD_PUBLIC_KEY_FILE": str(pubkey)}
        return env, root

    return prepare


def test_readiness_separates_candidate_web_and_release(signed_evidence):
    env, _ = signed_evidence()
    result = readiness(env, "b" * 40)
    assert result["candidate"]["candidate_sha"] == "a" * 40 and result["web_sha"] == "b" * 40
    assert {"technical", "content", "references"}.isdisjoint(result["candidate"])
    assert result["scorecard"] is result["quality_identity"] is None
    assert result["web_acceptance"] == "PENDING" and result["formal_acceptance"] == "LOCKED"
    assert result["release_authorized"] is False
    assert sum(len(phase["items"]) for phase in result["phases"]) == 36
    phase, = readiness(env, "b" * 40, phase="5")["phases"]
    assert phase["items"][0]["state"] == "TECHNICAL_PASS"


@pytest.mark.parametrize("changes", [
    {"technical": True}, {"references": 16}, {"candidate_sha": "b" * 40},
    {"latency_ms": {"p50": 40, "p95": 10}}, {"items": {"37": "TECHNICAL_PASS"}},
    {"release_authorized": True},
])
def test_invalid_readiness_metadata_cannot_publish(signed_evidence, changes):
    env, root = signed_evidence(**changes)
    assert readiness(env, None)["candidate_evidence"] == "UNVERIFIED"
    env, root = signed_evidence()
    with (root / ARTIFACT).open("ab") as stream:
        stream.write(b" ")
    assert readiness(env, None)["candidate"] is None


def test_claimed_verified_observation_requires_safe_sources_and_exact_identity():
    from qa.selfqa_technical import _observation_error
    observation = dict(question="Hỏi về Hội An", answer="Câu thử", ok=True, intent="DESTINATION",
                       data_status="VERIFIED", evidence_count=0, sources=[], knowledge_evidence=[],
                       subjects=[{"name": "Huế", "entity_id": "dst:hue"}])
    assert _observation_error(observation) == "UNSUPPORTED_VERIFICATION"
    evidence = {"subject": "Huế", "entity_id": "dst:hue", "status": "VERIFIED",
                "source_urls": ["https://example.invalid/source/1"]}
    observation.update(evidence_count=1, knowledge_evidence=[evidence])
    assert _observation_error(observation) == "VERIFIED_ENTITY_MISMATCH"
    evidence["source_urls"] = ["https://user@example.invalid/source/1"]
    assert _observation_error(observation) == "UNSUPPORTED_VERIFICATION"
    observation.update(data_status="UNKNOWN", evidence_count=0, knowledge_evidence=[])
    assert _observation_error(observation) is None


@pytest.mark.parametrize("config", [
    {"HDVIA_UNIFIED_PREVIEW_SHA": "b"*40},
    {"HDVIA_UNIFIED_PREVIEW_SHA": "not-a-sha"},
    {"HDVIA_QA_APPROVED_RESULT_FILE": "missing-approval.json"},
])
def test_no_historical_phase_status_when_candidate_changes_or_selection_is_unverified(signed_evidence, config):
    env, _ = signed_evidence()
    result = readiness(dict(env, **config), "a"*40, phase="5")
    assert result["quality_state"] == "HOLD" and result["scorecard"] is None
    assert result["candidate"] is None and result["version_alignment"] == "UNKNOWN"
    assert result["phases"][0]["items"][0]["state"] == "NOT_ASSESSED"


def test_metadata_cannot_supply_its_own_trust_key(signed_evidence):
    from pathlib import Path
    env, root = signed_evidence()
    key = root / "reviewer.pem"
    key.write_bytes(Path(env["HDVIA_QA_BOARD_PUBLIC_KEY_FILE"]).read_bytes())
    env["HDVIA_QA_BOARD_PUBLIC_KEY_FILE"] = str(key)
    result = readiness(env, "a"*40)
    assert result["candidate_evidence"] == "UNVERIFIED" and result["candidate"] is None
