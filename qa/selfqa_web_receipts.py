"""Read independently reviewed browser observations for a pinned web deployment."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit

from qa.reference_source_registry import allowed_urls
from qa.selfqa_assessment import validate_assessment
from release_integrity_signature import verify_manifest
from selfqa_catalog import CATALOG_SHA, catalog, fingerprint, reference_catalog

ARTIFACT = "selfqa-web-observations.json"
STATES = frozenset({"ONLINE_VERIFIED", "ONLINE_ANSWER_ONLY", "RECHECK_FAILED"})
ROW_FIELDS = frozenset({
    "case_id", "question_sha256", "context_sha256", "variant_sha256",
    "observed_at", "latency_ms", "state", "observation_sha256", "source_urls", "claim",
})


def _sha256(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _source_url(value):
    if not isinstance(value, str) or any(char.isspace() or ord(char) < 32 for char in value):
        return False
    try:
        url = urlsplit(value)
        return bool(url.scheme == "https" and url.hostname and not url.username and not url.password
                    and "@" not in url.netloc and "\\" not in value and url.port in (None, 443)
                    and (url.path.strip("/") or url.query))
    except ValueError:
        return False


def _observed_at(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
        return False
    try:
        return datetime.fromisoformat(value).utcoffset() == timezone.utc.utcoffset(None)
    except ValueError:
        return False


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate web observation field")
        result[key] = value
    return result


def _review_inventory():
    originals = {str(i): (fingerprint(question), None) for i, question in enumerate(catalog(), 1)}
    references = {case_id: (fingerprint(question), fingerprint(context) if context else None)
                  for case_id, question, context in reference_catalog()}
    return originals, references


def _check_reference_source(row):
    """A signed URL still has to identify the source pinned by this case."""
    allowed = allowed_urls(row["case_id"])
    if allowed and allowed.isdisjoint(row["source_urls"]):
        raise ValueError("Web observation missing the required reference URL")


def _validate_row(row, inventory):
    if (not isinstance(row, dict) or set(row) != ROW_FIELDS or not isinstance(row["case_id"], str)
            or inventory.get(row["case_id"]) != (row["question_sha256"], row["context_sha256"])
            or not _sha256(row["observation_sha256"]) or not _observed_at(row["observed_at"])
            or type(row["latency_ms"]) is not int or row["latency_ms"] < 0
            or not isinstance(row["state"], str) or row["state"] not in STATES
            or (row["variant_sha256"] is not None and (not _sha256(row["variant_sha256"])
                                                       or row["variant_sha256"] == row["question_sha256"]))):
        raise ValueError("Invalid web observation identity or outcome")
    claim = row["claim"]
    if claim is not None and (not isinstance(claim, dict) or set(claim) != {"claim_id", "revision"}
                              or not isinstance(claim["claim_id"], str)
                              or not re.fullmatch(r"[a-z0-9][a-z0-9:._/-]{0,119}", claim["claim_id"])
                              or type(claim["revision"]) is not int or claim["revision"] < 1):
        raise ValueError("Invalid observed claim revision")
    sources = row["source_urls"]
    if (not isinstance(sources, list) or not all(_source_url(url) for url in sources)
            or len(set(sources)) != len(sources) or (row["state"] == "ONLINE_VERIFIED" and not sources)):
        raise ValueError("Invalid web observation source evidence")


def summarize(raw, manifest, signature, *, trusted_key, web_sha):
    """Check an independent reviewer manifest and summarize coverage by channel.

    The retained observation digest refers to evidence held by the reviewer.
    This reader does not call the website, write the ledger or grant release.
    """
    return _summarize_at(raw, manifest, signature, trusted_key=trusted_key, web_sha=web_sha,
                         instant=datetime.now(timezone.utc))


def _summarize_at(raw, manifest, signature, *, trusted_key, web_sha, instant):
    if not verify_manifest(manifest, signature, trusted_key, checkout=web_sha, artifacts={ARTIFACT: raw}):
        raise ValueError("Invalid independent web review signature or deployment SHA")
    packet = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_json)
    if not isinstance(packet, dict) or type(packet.get("version")) is not int or packet["version"] not in (1, 2):
        raise ValueError("Unsupported web observation version")
    fields = {"version", "web_sha", "catalog_sha", "observations"}
    if packet["version"] == 2:
        fields.add("assessment")
    if (set(packet) != fields or packet["web_sha"] != web_sha or packet["catalog_sha"] != CATALOG_SHA
            or not isinstance(packet["observations"], list) or not packet["observations"]):
        raise ValueError("Invalid web observation packet")
    if packet["version"] == 2:
        validate_assessment(packet["assessment"])
        if packet["assessment"]["candidate_sha"] != web_sha:
            raise ValueError("Web observations belong to another assessment")
    originals, references = _review_inventory()
    inventory = originals | references
    observed = {}
    latencies = []
    for row in packet["observations"]:
        _validate_row(row, inventory)
        if datetime.fromisoformat(row["observed_at"]) > instant:
            raise ValueError("Web evidence cannot be dated in the future")
        if row["case_id"] in references and row["state"] == "ONLINE_VERIFIED":
            _check_reference_source(row)
        key = (row["case_id"], row["variant_sha256"])
        if key in observed:
            raise ValueError("Ambiguous duplicate web observations")
        observed[key] = row["state"]
        if row["case_id"] in originals and row["variant_sha256"] is None:
            latencies.append(row["latency_ms"])
    latencies.sort()
    timing = ({"observations": len(latencies), "p50": latencies[math.ceil(len(latencies) * 0.5) - 1],
               "p95": latencies[math.ceil(len(latencies) * 0.95) - 1]} if latencies else None)

    def counts(cases):
        return dict(Counter(observed.get((case_id, None), "PENDING") for case_id in cases))

    summary = dict(web_sha=web_sha, catalog_sha=CATALOG_SHA, originals=counts(originals),
                   references=counts(references), latency_ms=timing,
                   variants=dict(Counter(state for (_, variant), state in observed.items() if variant is not None)),
                   formal_acceptance="LOCKED", deployment_authorized=False)
    if packet["version"] == 2:
        summary["assessment"] = packet["assessment"]
    return summary


def main():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("web_sha")
    parser.add_argument("observations", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("signature", type=Path)
    parser.add_argument("trusted_public_key", type=Path)
    args = parser.parse_args()
    try:
        key = load_pem_public_key(args.trusted_public_key.read_bytes())
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError("Reviewer key must be Ed25519")
        with args.observations.open("rb") as stream:
            raw = stream.read(2_000_001)
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"), object_pairs_hook=_unique_json)
        result = summarize(raw, manifest, args.signature.read_text(encoding="ascii").strip(),
                           trusted_key=key, web_sha=args.web_sha)
    except (OSError, ValueError, TypeError, RecursionError):
        parser.exit(1, "Web review evidence is missing, invalid or from a different deployment.\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
