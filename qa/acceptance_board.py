"""Read approved evidence for the administration readiness page."""
import json
import math
import re
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm

from qa import score_policy
from qa.selfqa_assessment import FIELDS, evaluation_identity, validate_assessment
from release_integrity_signature import verify_manifest

ARTIFACT = "hdvia-qa-readiness.json"
PHASES = (
    ("Phiên bản và dữ liệu", (
        "Mã câu và phiên bản", "Biên nhận web", "Mã nhiệm vụ", "Bảng điều hành", "Quyền và phiên", "Truy vấn và độ trễ")),
    ("Nhận diện và trả lời", (
        "Thành nhà Hồ", "Hát Xoan", "Làng nón Huế", "Câu nhiều ý và nối tiếp", "Định danh địa phương", "Hiển thị nguồn")),
    ("Kho tri thức", (
        "Phạm vi xác minh", "Chống trùng", "Quyền công bố", "Hồ sơ chờ duyệt", "Giao dịch revision", "Xuất xứ và hiệu lực")),
    ("Vòng tự học", (
        "Liên thông toàn luồng", "Câu gốc và retest", "Xác nhận nguồn web", "Luân phiên và chống lặp", "STOP và giới hạn", "Checkpoint")),
    ("Self-QA", (
        "Điểm nội dung và kỹ thuật", "Hợp đồng thực thi", "Phân lớp nghiệm thu", "Phân tích câu chưa đạt", "15 tham chiếu", "Hồi quy niêm phong")),
    ("Phát hành", (
        "PR và reviewer", "28 quy trình, 10 công nghệ, 11 bàn giao", "Chức năng nghiệp vụ", "PC, mobile và thiết bị thật",
        "Hồi quy đúng SHA", "Hồ sơ và rollback")),
)
STATES = {
    "TECHNICAL_PASS": "Đã qua kiểm thử kỹ thuật",
    "WEB_PENDING": "Chờ nghiệm thu web",
    "DATA_OR_ACCESS_PENDING": "Chờ dữ liệu hoặc quyền",
    "REVIEW_PENDING": "Chờ reviewer",
    "NOT_ASSESSED": "Chưa kiểm định",
    "FAILED": "Không đạt",
}
COMPONENTS = {"processes": 28, "technology_groups": 10, "handoffs": 11}


def _count(value, ceiling):
    return type(value) is int and 0 <= value <= ceiling


def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{40}", value)


def _bounded_read(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular evidence file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Evidence file exceeds bound")
    return raw


def _trusted_key(path):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    key = load_pem_public_key(_bounded_read(Path(path), 4096))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Unexpected reviewer key")
    return key


def _external_key(root, path):
    if Path(root).resolve() in Path(path).resolve().parents:
        raise ValueError("Reviewer key must be external to the evidence directory")
    return _trusted_key(path)


def _read_json(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate readiness field")
        return result
    return json.loads(raw, object_pairs_hook=unique)


def _candidate_summary(root, key):
    raw = _bounded_read(root / ARTIFACT, 16_384)
    manifest = _read_json(_bounded_read(root / "manifest.json", 4096))
    signature = _bounded_read(root / "signature.hex", 256).decode("ascii").strip()
    checkout = manifest.get("checkout") if isinstance(manifest, dict) else None
    if not verify_manifest(manifest, signature, key, checkout=checkout, artifacts={ARTIFACT: raw}):
        raise ValueError("Untrusted candidate evidence")
    receipt = _read_json(raw)
    expected = {"candidate_sha", "technical", "content", "references", "latency_ms", "components", "items",
                "evaluation", "candidate_tree", "content_sha256"}
    # Older summaries can stand alone as technical history. Only an explicitly
    # scoped receipt may be associated with a selected quality assessment.
    scope = {"generation", "target_sha256"}
    if (not isinstance(receipt, dict) or set(receipt) not in (expected, expected | scope)
            or receipt["candidate_sha"] != checkout
            or not _sha(receipt["candidate_tree"]) or not isinstance(receipt["content_sha256"], str)
            or not re.fullmatch(r"[a-f0-9]{64}", receipt["content_sha256"])):
        raise ValueError("Candidate evidence schema mismatch")
    if "generation" in receipt:
        validate_assessment({key: receipt[key] for key in FIELDS})
    elif receipt["evaluation"] != evaluation_identity():
        raise ValueError("Unrecognized scoring identity")
    for field, total in (("technical", score_policy.TOTAL), ("content", score_policy.TOTAL),
                         ("references", score_policy.REFERENCE_TOTAL)):
        if not _count(receipt[field], total):
            raise ValueError("Invalid candidate counts")
    components, latency, items = (receipt[key] for key in ("components", "latency_ms", "items"))
    if (not isinstance(components, dict) or set(components) != set(COMPONENTS)
            or any(not _count(components[key], maximum) for key, maximum in COMPONENTS.items())):
        raise ValueError("Invalid component counts")
    if (not isinstance(latency, dict) or set(latency) != {"p50", "p95"} or
            any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 600_000 for v in latency.values())
            or latency["p50"] > latency["p95"]):
        raise ValueError("Invalid candidate timings")
    if (not isinstance(items, dict) or any(not re.fullmatch(r"0[1-9]|[12][0-9]|3[0-6]", key)
             or not isinstance(state, str) or state not in STATES for key, state in items.items())):
        raise ValueError("Invalid candidate items")
    return receipt


def readiness(env, web_sha, *, phase="all"):
    """Read local, bounded evidence only. The issue #59 gate is independent."""
    from qa.selfqa_quality_gate import selected_result

    web_sha = web_sha if _sha(web_sha) else None
    result = {"candidate": None, "candidate_evidence": "MISSING", "web_sha": web_sha,
              "web": None, "web_acceptance": "PENDING", "formal_acceptance": "LOCKED",
              "release_authorized": False, "release_issue": "https://github.com/thanhhaitk01/hdvia/issues/59"}
    root = env.get("HDVIA_QA_BOARD_DIRECTORY")
    candidate_key = env.get("HDVIA_QA_BOARD_PUBLIC_KEY_FILE")
    reviewer_key = env.get("HDVIA_WEB_REVIEW_PUBLIC_KEY_FILE")
    if root and candidate_key:
        try:
            result["candidate"] = _candidate_summary(Path(root), _external_key(root, candidate_key))
            result["candidate_evidence"] = "OBSERVED"
        except (OSError, ValueError, TypeError, RuntimeError, OverflowError, UnsupportedAlgorithm):
            result["candidate_evidence"] = "UNVERIFIED"
    # The signed board summary is operational metadata only. Even a valid
    # summary cannot substitute for the independently selected QA receipt.
    quality = selected_result(env)
    result.update(quality_state=quality["state"], quality_reason=quality.get("reason"),
                  quality_identity=None, scorecard=None, gaps=None, version_alignment="UNKNOWN")
    candidate = result["candidate"]
    totals = ("technical", "content", "references")
    if quality["state"] in {"QUALITY_PASS", "BELOW_QUALITY_GATE"}:
        score = quality["scorecard"]
        result["quality_identity"] = {k: quality[k] for k in FIELDS}
        if candidate and (any(candidate.get(k) != quality[k] for k in FIELDS)
                          or any(candidate[k] != score[k] for k in totals)):
            candidate = None
            result["candidate_evidence"] = "DIFFERENT"
        result["scorecard"] = dict(score, rubric_version=quality["evaluation"]["rubric_version"],
                                   rubric_verified=True)
        items = candidate["items"] if candidate else {}
        result["gaps"] = dict(
            technical=score["total"] - score["technical"], content=score["shortfall"],
            references=score["missing_references"],
            unassessed=36 - sum(value != "NOT_ASSESSED" for value in items.values()))
    elif candidate:
        # Never let a previous technical pass fill an unresolved selection.
        if env.get("HDVIA_UNIFIED_PREVIEW_SHA", candidate["candidate_sha"]) != candidate["candidate_sha"]:
            candidate = None
            result["candidate_evidence"] = "DIFFERENT"
        elif "HDVIA_QA_APPROVED_RESULT_FILE" in env:
            candidate = None
            result["candidate_evidence"] = "UNVERIFIED"
    result["candidate"] = {k: v for k, v in candidate.items() if k not in totals} if candidate else None
    revision = result["quality_identity"] or result["candidate"]
    if revision and web_sha:
        result["version_alignment"] = "MATCH" if web_sha == revision["candidate_sha"] else "DIFFERENT"
    # A web receipt for the running site cannot describe a different candidate.
    result["web_evidence"] = "MISSING"
    if root and reviewer_key and result["version_alignment"] == "MATCH":
        from qa.selfqa_web_receipts import ARTIFACT as WEB_ARTIFACT, summarize
        directory = Path(root) / "web"
        try:
            if directory.is_symlink():
                raise ValueError("Expected local web observations")
            packet = _bounded_read(directory / WEB_ARTIFACT, 2_000_000)
            web_manifest = _read_json(_bounded_read(directory / "manifest.json", 4096))
            signature = _bounded_read(directory / "signature.hex", 256).decode("ascii").strip()
            web = summarize(packet, web_manifest, signature,
                            trusted_key=_external_key(root, reviewer_key), web_sha=web_sha)
            # A legacy web packet can accompany a standalone technical view.
            # Once a score is selected, all six identifiers must match.
            if web.get("assessment") != result["quality_identity"]:
                result["web_evidence"] = "DIFFERENT"
            else:
                result["web"] = web
                result["web_evidence"] = "OBSERVED"
        except (OSError, ValueError, TypeError, RuntimeError, OverflowError, UnsupportedAlgorithm):
            result["web_evidence"] = "UNVERIFIED"
    selected = phase if phase in {str(n) for n in range(1, 7)} else "all"
    states = (result["candidate"] or {}).get("items", {})
    result["selected_phase"] = selected
    result["phases"] = []
    for number, (name, topics) in enumerate(PHASES, 1):
        if selected != "all" and selected != str(number):
            continue
        items = []
        for i, title in enumerate(topics, (number - 1) * 6 + 1):
            key = f"{i:02d}"
            state = states.get(key, "NOT_ASSESSED")
            items.append({"id": key, "label": title, "state": state, "status": STATES[state]})
        result["phases"].append({"id": number, "title": name, "items": items})
    return result
