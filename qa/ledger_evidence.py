"""Read a current, independently signed observation batch from the QA ledger.

Only the separate QA custodian may provision the public key and expected
statement digest. Neither the reader nor the scoring process issues receipts.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import re
import stat

from knowledge_integrity import record_bytes
from qa.operational_evidence import _instant, _isolated_serving_allowed, _limits
from qa.selfqa_assessment import evaluation_identity
from release_integrity_signature import manifest, verify_manifest

PIN = "HDVIA_QA_EVIDENCE_STATEMENT_SHA256"
KEY = "HDVIA_QA_EVIDENCE_PUBLIC_KEY_FILE"
ENV_KEYS = (PIN, KEY)
SCHEMA = "hdvia-qa-ledger-evidence-v1"
ARTIFACT = "ledger-evidence-statement.json"
RECORD_KEYS = {"provider_sources","media_sources","provider_receipts","media_receipts"}


def _require(value):
    if not value:
        raise ValueError("Unverified QA ledger evidence")


def _hash(value):
    return sha256(record_bytes(value)).hexdigest()


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def _now():
    return datetime.now(timezone.utc)


def trust(env, *, board=None):
    """Never discover trust inputs in the ledger, a submission, or the checkout."""
    if not any(key in env for key in ENV_KEYS):
        return None
    pin, path = env.get(PIN), env.get(KEY)
    _require(_digest(pin) and path)
    key = Path(path)
    _require(key.is_absolute() and stat.S_ISREG(key.lstat().st_mode)
             and not key.resolve().is_relative_to(Path(__file__).resolve().parents[1])
             and (board is None or not key.resolve().is_relative_to(board)))
    with key.open("rb") as stream:
        pem = stream.read(4097)
    _require(0 < len(pem) <= 4096)
    return pin, pem


def bind_target(base, trusted):
    if trusted is None:
        return base
    return _hash(dict(scope=SCHEMA, ledger=base, statement=trusted[0],
                      public_key_sha256=sha256(trusted[1]).hexdigest()))


def _check_proof(proof, trusted, sha, tree, generation, target, instant, *, board_key=None):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key, Encoding, PublicFormat

    _require(trusted is not None and isinstance(proof, dict) and set(proof)=={"statement","signature"})
    stmt = proof["statement"]
    pin, pem = trusted
    _require(isinstance(stmt, dict) and _hash(stmt)==pin)
    key = load_pem_public_key(pem)
    _require(isinstance(key, Ed25519PublicKey))
    if board_key is not None:
        _require(key.public_bytes(Encoding.Raw, PublicFormat.Raw)
                 != board_key.public_bytes(Encoding.Raw, PublicFormat.Raw))
    fixed = dict(schema=SCHEMA, candidate_sha=sha, candidate_tree=tree, evaluation=evaluation_identity(),
                 generation=generation, purpose="STOPPED_QA_MEASUREMENT", publication_authorized=False,
                 execution_authorized=False, release_authorized=False)
    _require(set(stmt)==set(fixed)|{"ledger_sha256","records_sha256","revision","reviewed_at","expires_at"}
             and record_bytes({k:stmt[k] for k in fixed})==record_bytes(fixed)
             and type(stmt["revision"]) is int and stmt["revision"]>0
             and _digest(stmt["ledger_sha256"]) and _digest(stmt["records_sha256"])
             and bind_target(stmt["ledger_sha256"], trusted)==target)
    start, end = _instant(stmt["reviewed_at"]), _instant(stmt["expires_at"])
    _require(start and end and start <= instant < end and end-start <= timedelta(hours=24))
    artifacts = {ARTIFACT:record_bytes(stmt)}
    _require(verify_manifest(manifest(sha,artifacts),proof["signature"],key,
                             checkout=sha,artifacts=artifacts))
    return stmt


def check_selected(score, trusted, sha, tree, generation, target, board_key):
    """Bind the selected report to the evidence authority, distinct from its signer."""
    if trusted is None and "ledger_evidence" not in score:
        return
    proof = score.get("ledger_evidence")
    at = _instant(score["content_receipt"]["assessed_at"])
    _require(at and at <= _now())
    statement = _check_proof(proof,trusted,sha,tree,generation,target,at,board_key=board_key)
    _require(_now() < _instant(statement["expires_at"]))


def _records(batch, stmt):
    from qa.operational_evidence import (_compatible_observation, _covered_fields, _required_fields,
                                         _route_scope_mismatch, _scope)
    from qa.media_review_scope import _valid_asset
    from selfqa_catalog import catalog, fingerprint, PLACES
    from question_brain import QuestionBrain
    from self_qa_loop import evidence_layer

    _require(isinstance(batch,dict) and set(batch)==RECORD_KEYS and all(type(v) is list for v in batch.values())
             and _hash(batch)==stmt["records_sha256"])
    start, end = _instant(stmt["reviewed_at"]), _instant(stmt["expires_at"])
    # Receipt scope comes from the question bank, never from the returned answer.
    brain = QuestionBrain()
    n, extra = divmod(len(catalog()),len(PLACES))
    prompts = [(r["question"].strip(),r["domain"]) for i,(place,code) in enumerate(PLACES)
               for r in brain.generate(dict(name=place,entity_id="selfqa-"+code),limit=n+(i<extra))]
    _require(tuple(q for q,_ in prompts)==catalog())
    by_id = {fingerprint(q):(q,d,evidence_layer(q,d)) for q,d in prompts}
    fields = set()
    routes = {}
    for row in batch["provider_receipts"]:
        q,d,layer = by_id[row["request_sha256"]]
        _require(layer=="DYNAMIC_OR_OPERATIONAL" and row["domain"]==d and _digest(row["response_sha256"]))
        field = row.get("field")
        _require(isinstance(field,str) and field.strip() and (row["request_sha256"],field) not in fields)
        fields.add((row["request_sha256"],field))
        required = _required_fields(q,d)
        # Open prompts use a whole-scope record, not arbitrary typed fields.
        _require((field == "scope" or field in required) and _compatible_observation(d, row))
        observed = _instant(row["observed_at"])
        valid_from, valid_to = _instant(row["valid_from"]), _instant(row["valid_to"])
        _require(observed and valid_from and valid_to and observed <= start and valid_from <= start
                 and end <= valid_to and end <= observed+timedelta(hours=_limits[d]))
        if d == "ROUTE":
            routes.setdefault(q, {})[field] = row
    # A receipt for a closed detour or reversed journey is not eligible at intake.
    # Use the same route parser as delivery. A whole-scope answer must stand alone.
    for q, group in routes.items():
        endpoints = _scope(q)
        required = _required_fields(q, "ROUTE")
        _require(len(endpoints) == 2 and all(
            r.get("subject_ids") == [e["entity_id"] for e in endpoints] for r in group.values()))
        _require(not _route_scope_mismatch(q, required, group.values(), endpoints))
        if "scope" in group:
            _require(len(group) == 1 and required <= _covered_fields(group, required, endpoints))
    allowed = frozenset(batch["media_sources"])
    for row in batch["media_receipts"]:
        _,_,layer = by_id[row["request_sha256"]]
        checked = _instant(row["checked_at"])
        _require(layer=="MEDIA_REVIEW" and checked and checked <= start and end <= checked+timedelta(hours=24))
        for asset in row["assets"]:
            if asset.get("inventory_review") is not None:
                reviewed = _instant(asset["inventory_review"]["reviewed_at"])
                _require(reviewed and reviewed <= start)
                continue
            _require(_valid_asset(asset,row["entity_id"],allowed,start,checked_at=checked)
                     and _digest(asset["original_sha256"]) and type(asset["byte_count"]) is int
                     and asset["byte_count"]>0 and end <= _instant(asset["rights_valid_to"])
                     and asset["content_review"]["original_sha256"]==asset["original_sha256"])
    return batch


def read(store, trusted, sha, tree, generation, target, instant):
    """A single current row is an atomic snapshot. An appended revocation invalidates it."""
    _require(_isolated_serving_allowed() and trusted is not None)
    task = "qa-reviewed-evidence:"+sha
    row = store.current(task)
    _require(isinstance(row,dict) and row.get("task_key")==task and type(row.get("revision")) is int)
    payload = row["payload"]
    _require(isinstance(payload,dict) and set(payload)=={"statement","signature","records"}
             and len(record_bytes(payload)) <= 262144)
    proof = {k:payload[k] for k in ("statement","signature")}
    stmt = _check_proof(proof,trusted,sha,tree,generation,target,instant)
    _require(stmt["revision"]==row["revision"])
    return proof, _records(payload["records"],stmt)


@contextmanager
def serving(records, instant):
    from qa.reviewed_inputs import checked_records
    with checked_records(records, instant):
        yield
