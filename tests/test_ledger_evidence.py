"""Ephemeral fake keys, fake subjects, isolated test ledger. Never an operational receipt."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from unittest.mock import Mock, patch

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from qa import ledger_evidence as live, reviewed_qa_preflight as reader, selfqa_quality_gate as gate
from knowledge_integrity import record_bytes
from release_integrity_signature import manifest, sign_manifest
from test_reviewed_qa_preflight import probe, EPOCH
from test_knowledge_publication_regressions import reviewed_claim
from synthetic_ops import make_inputs, cases
from media_fixtures import build_media, media_questions, digest

SHA, TREE = 'a'*40, 'c'*40


def fake_records(at):
    raw = json.loads(make_inputs(at, SHA, TREE, named_detours=True))
    data = {k:raw[k] for k in ('provider_receipts','provider_sources')}
    data.update(build_media(at))
    for row in data['provider_receipts']:
        row['response_sha256'] = sha256(('test only:'+row['receipt_id']).encode()).hexdigest()
    for row in data['media_receipts']:
        for item in row['assets']:
            if item.get('inventory_review'):
                continue
            fake = item['media_id'].encode()
            item['byte_count'] = len(fake)
            item['original_sha256'] = item['content_review']['original_sha256'] = sha256(fake).hexdigest()
        row['inventory_sha256']=digest(row['assets'])
    return data


@pytest.fixture
def sample(probe,tmp_path):
    os.environ["HDVIA_PRODUCTION_LEDGER_READ"]="0"
    at = datetime.now(timezone.utc) - timedelta(seconds=2)
    key = Ed25519PrivateKey.generate()
    pem=tmp_path/'input.pem'
    pem.write_bytes(key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo))
    base=reader.base_fingerprint(os.environ,(EPOCH,42))
    def prepare(records=None, **updates):
        records = fake_records(at) if records is None else records
        stmt=dict(schema=live.SCHEMA, candidate_sha=SHA, candidate_tree=TREE, evaluation=gate.evaluation_identity(),
                  generation=42, purpose="STOPPED_QA_MEASUREMENT",publication_authorized=False,
                  execution_authorized=False,release_authorized=False,ledger_sha256=base,
                  records_sha256=live._hash(records),revision=1,reviewed_at=at.isoformat(),
                  expires_at=(at+timedelta(minutes=3)).isoformat())
        stmt.update(updates)
        signed=manifest(SHA,{live.ARTIFACT:record_bytes(stmt)})
        payload=dict(statement=stmt,signature=sign_manifest(signed,key),records=records)
        assert len(json.dumps(payload,ensure_ascii=False).encode()) < 262144
        os.environ[live.KEY]=str(pem)
        os.environ[live.PIN]=live._hash(stmt)
        return dict(task_key='qa-reviewed-evidence:'+SHA,revision=1,payload=payload)
    return prepare,at,key


def receive(row,at):
    store=Mock()
    store.current.return_value=row
    return live.read(store,live.trust(os.environ),SHA,TREE,42,
                     reader.target_fingerprint(os.environ,(EPOCH,42)),at)


@pytest.mark.parametrize("change", [
    dict(candidate_sha='1'*40),dict(candidate_tree='2'*40),dict(generation=43),dict(revision=2),
    dict(expires_at="2020-01-01T00:00:00Z"),dict(reviewed_at="2090-01-01T00:00:00Z"),
    dict(ledger_sha256='0'*64),dict(records_sha256='0'*64),dict(execution_authorized=True),
    dict(publication_authorized=True),dict(release_authorized=True),dict(purpose='INTERNAL_QA_ONLY'),
    dict(schema="hdvia-reviewed-inputs-v1"),dict(evaluation={}),dict(revision=True),dict(extra=True)])
def test_signed_but_wrong_scope(sample,change):
    prepare,at,_=sample
    with pytest.raises(ValueError):
        receive(prepare(**change),at)


@pytest.mark.parametrize("fault",["tamper","key","sig","pin","missing","extra","wrong-key","wrong-rev"])
def test_no_fallback(sample, fault):
    prepare,at,_=sample
    row=prepare()
    if fault=="tamper":row['payload']['records']['provider_receipts'][0]['fact']='changed'
    if fault=="key":os.environ.pop(live.KEY)
    if fault=="sig":row['payload']['signature']='0'*128
    if fault=="pin":os.environ[live.PIN]='1'*64
    if fault=="missing":row=None
    if fault=="extra":row['payload']['detached_inputs']={}
    if fault=="wrong-key":row['task_key']='other'
    if fault=="wrong-rev":row['revision']=2
    with pytest.raises(ValueError):
        receive(row,at)


@pytest.mark.parametrize("fault",["expiry","observed","bytes","file","response","subject","duplicate",
    "coordinates","source","revoked","swapped","unrelated","inventory","expired_image"])
def test_still_requires_real_evidence_contract(sample,fault):
    prepare,at,_=sample
    records=fake_records(at)
    providers,media=records['provider_receipts'],records['media_receipts']
    row=next(r for r in providers if r["domain"]=="ROUTE")
    image=media[0]['assets'][0]
    if fault=='expiry':row['valid_to']=(at+timedelta(seconds=1)).isoformat()
    if fault=='observed':row['observed_at']=(at+timedelta(seconds=1)).isoformat()
    if fault=='response':row['response_sha256']=None
    if fault=='subject':row['subject_ids'].reverse()
    if fault=='coordinates':row['coordinates'][0][0]+=1
    if fault=='source':records['provider_sources']=[]
    if fault=='bytes':image['byte_count']=0
    if fault=='file':image['original_sha256']='1'*64
    if fault=='revoked':image['rights']='REVOKED'
    if fault=='expired_image':image['rights_valid_to']=at.isoformat()
    if fault=='duplicate':providers.append(deepcopy(row))
    if fault=='swapped':row['domain']='WEATHER'
    if fault=='unrelated':row['request_sha256']='f'*64
    if fault=='inventory':media[0]['inventory_sha256']='8'*64
    if fault!='inventory':media[0]['inventory_sha256']=digest(media[0]['assets'])
    with pytest.raises((KeyError,TypeError,ValueError)):
        _,data=receive(prepare(records),at)
        with live.serving(data,at):
            pytest.fail("invalid records admitted")


def test_ledger_rejects_capture_after_inventory_before_serving(sample):
    prepare, at, _ = sample
    data = fake_records(at)
    row = data["media_receipts"][0]
    video = next(a for a in row["assets"] if a["kind"] == "video")
    # Same testing key and receipt before changing the chronology.
    receive(prepare(data), at)
    row["checked_at"] = (at - timedelta(minutes=30)).isoformat()
    video["content_review"]["reviewed_at"] = (at - timedelta(minutes=10)).isoformat()
    video["captured_at"] = (at - timedelta(minutes=20)).isoformat()
    video["content_review"]["capture_sha256"] = digest({
        key: video[key] for key in ("media_id", "revision", "captured_at")
    })
    row["inventory_sha256"] = digest(row["assets"])
    signed = prepare(data)
    with pytest.raises(ValueError):
        receive(signed, at)


@pytest.mark.parametrize("section,field", [
    ("asset", "captured_at"), ("asset", "rights_valid_to"), ("receipt", "checked_at"),
    ("content_review", "reviewed_at"), ("inventory_review", "reviewed_at"),
    ("provider", "valid_from"), ("provider", "valid_to"),
])
def test_ledger_rejects_normalized_offset_at_intake(sample, section, field):
    prepare, at, _ = sample
    data = fake_records(at)
    row = next(r for r in data["media_receipts"] if r.get("complete_inventory"))
    data["media_receipts"] = [row]
    receive(prepare(data), at)
    image = row["assets"][0]
    target = {"asset": image, "receipt": row, "content_review": image["content_review"],
              "inventory_review": row["assets"][-1]["inventory_review"],
              "provider": data["provider_receipts"][0]}[section]
    # Preserve the same effective time under a permissive parser. Only the
    # written offset is invalid, and all affected synthetic digests are fresh.
    local = datetime.fromisoformat(target[field]).astimezone(timezone(timedelta(hours=8)))
    target[field] = local.replace(tzinfo=None).isoformat() + "+07:60"
    image["content_review"]["capture_sha256"] = digest({
        key: image[key] for key in ("media_id", "revision", "captured_at")
    })
    row["inventory_sha256"] = digest(row["assets"])
    signed = prepare(data)
    with pytest.raises(ValueError):
        receive(signed, at)


def test_cannot_mix_replay(sample):
    prepare,at,_=sample
    prepare()
    os.environ["HDVIA_QA_RECEIPTS_PATH"]="/not-a-real-file"
    assert reader.inspect_stopped(".",selfqa=True)["state"]=="HOLD"
    with pytest.raises(ValueError):
        reader.score_stopped_qa(None,None,SHA,TREE,evidence=(),receipts=())


def test_rotation_discards_score(sample):
    prepare,at,_=sample
    row=prepare()
    with patch.object(reader.PostgresTaskCheckpoints,"current",side_effect=[row,None]), \
         patch.object(reader,"score_stopped_qa",return_value={"content":{},"ledger_evidence":row["payload"]}):
        assert reader.inspect_stopped(".",selfqa=True)["state"]=="HOLD"


def test_full_read_through_108_synthetic_cases_and_separate_verifier(probe, sample, monkeypatch):
    import knowledge_layer
    prepare,at,evidence_key=sample
    batch=prepare()
    ledger=probe[1].return_value
    ledger.snapshot.return_value=(json.dumps(reviewed_claim()),)
    monkeypatch.setattr(knowledge_layer,"configured_postgres",lambda:ledger)
    with patch.object(reader.PostgresTaskCheckpoints,"current",return_value=batch) as current, \
         patch.object(reader.PostgresTaskCheckpoints,"current_many",return_value={}), \
         patch.object(reader.PostgresTaskCheckpoints,"append",side_effect=AssertionError) as append:
        report=reader.inspect_stopped(".",selfqa=True)
    append.assert_not_called()
    assert current.call_count==3
    assert report["state"]=="QA_DIAGNOSTIC_ONLY",report.get("stage")
    score=report["selfqa"]
    assert score["execution"]["executed"]==300 and not score["execution"]["errors"]
    assert len(score["references"])==15 and "detached_inputs" not in score
    assert "ledger_evidence" in score and "records" not in score["ledger_evidence"]
    assert report["publication_authorized"] is report["deployment_authorized"] is False
    ids={r["number"] for r in cases()}|set(media_questions())
    assert len(ids)==108
    assert [r["number"] for r in score["cases"] if r["number"] in ids and r["diagnostic"] is not None]==[]
    raw=json.dumps(report).encode()
    assert b"test-source.invalid" not in raw and b"synthetic-ops.invalid" not in raw
    def check(key, trust):
        signed=manifest(SHA,{gate.ARTIFACT:raw})
        return gate.verify(raw,signed,sign_manifest(signed,key),trusted_key=key.public_key(),
            expected_sha=SHA,expected_tree=TREE,expected_generation=42,
            expected_evaluation=gate.evaluation_identity(),expected_target_sha256=report["target_sha256"],
            expected_content_sha256=score["content_receipt"]["content_sha256"],evidence_trust=trust)
    board=Ed25519PrivateKey.generate()
    trusted=live.trust(os.environ)
    checked=check(board,trusted)
    assert checked["state"]=="BELOW_QUALITY_GATE" and checked["release_authorized"] is False
    with pytest.raises(ValueError):check(board,None)
    with pytest.raises(ValueError):check(evidence_key,trusted)
    with patch.object(live,"_now",return_value=at+timedelta(minutes=4)):
        with pytest.raises(ValueError):check(board,trusted)


def test_preflight_without_score_checks_current_record(sample):
    prepare,at,_=sample
    row=prepare()
    with patch.object(reader.PostgresTaskCheckpoints,"current",return_value=row):
        result=reader.inspect_stopped(".")
        assert result["state"]=="INVENTORY_MATCH_ONLY" and "selfqa" not in result
    with patch.object(reader.PostgresTaskCheckpoints,"current",side_effect=[row,None]):
        assert reader.inspect_stopped(".")["state"]=="HOLD"


def test_late_withdrawal_discards_result(sample):
    prepare,at,_=sample
    row=prepare()
    with patch.object(reader.PostgresTaskCheckpoints,"current", side_effect=[row,None]):
        with patch("qa.frozen_answer_scope.stopped_review_scope") as scope, \
             patch.object(reader,"_evaluate",return_value={"content":{}}):
            scope.return_value.__enter__.return_value=None
            store=reader.PostgresTaskCheckpoints(None)
            with pytest.raises(ValueError):
                reader.score_stopped_qa(None,store,SHA,TREE,evidence=(live.trust(os.environ),42,
                                         reader.target_fingerprint(os.environ,(EPOCH,42))))
