"""Synthetic fixtures only. The receipts use .invalid URLs and simulated observations.
Never used for publication, operational answers or selection of an official score.
"""
from collections import Counter
from datetime import datetime, timedelta
import json

from qa.operational_evidence import _coordinates, _isolated_serving_allowed, _scope
from selfqa_catalog import catalog, fingerprint
from selfqa_feedback_loop import offline

COUNTS = dict(CURRENT=8, FESTIVAL=8, SAFETY=24, ROUTE=16, SERVICE=16, WEATHER=16)
SOURCE = 'https://synthetic-ops.invalid/test-only/'
TEST_SHA, TEST_TREE = 'a' * 40, 'b' * 40


def cases():
    from selfqa_catalog import PLACES
    from question_brain import QuestionBrain
    from self_qa_loop import evidence_layer
    items=[]
    for i,(name,slug) in enumerate(PLACES):
        for row in QuestionBrain().generate({"name":name,"entity_id":"selfqa-"+slug},limit=37+(i<4)):
            items.append(dict(place=name,question=row["question"].strip(),domain=row["domain"],number=len(items)+1))
    assert tuple(r["question"] for r in items)==catalog()
    rows=[r for r in items if evidence_layer(r["question"],r["domain"])=="DYNAMIC_OR_OPERATIONAL"]
    assert Counter(r["domain"] for r in rows)==COUNTS
    return rows


def _fields(row, subjects, split_distances, named_detours):
    if row["domain"] != "ROUTE":
        return {"scope": f"[MÔ PHỎNG] {row['place']} · Mẫu thử hư cấu {row['domain']} số {row['number']}, không dùng thực tế."}
    if len(subjects) != 2:
        raise ValueError("Expected two route endpoints")
    start, end = (s["name"] for s in subjects)
    if "tuyến thay thế" in row['question']:
        bound = f" từ {start} đến {end}" if named_detours else ""
        return {"alternative": f"Tuyến thay thế{bound} qua Điểm Mô Phỏng Hư Cấu"}
    if "bao xa và bao lâu" not in row['question']:
        raise ValueError("Unknown route request")
    distance = f"Tuyến thử từ {start} đến {end} dài 99999 km"
    duration = "Tuyến thử mất 99999 phút"
    if split_distances:
        return {"distance": distance, "duration": duration}
    return {"scope": f"{distance} và {duration}"}


def make_inputs(review_time, target_sha=TEST_SHA, target_tree=TEST_TREE, *,
                split_distances=False, named_detours=False):
    """Return in-memory test bytes for review in an isolated stopped scope."""
    if (not _isolated_serving_allowed() or not isinstance(review_time, datetime)
            or review_time.utcoffset() is None):
        raise ValueError("Require stopped isolated QA and an offset-aware clock")
    providers = []
    with offline():
        for row in cases():
            entities = _scope(row['question'])
            if not entities:
                raise ValueError(f"Unresolved destination in question {row['number']}")
            for field, fact in _fields(row, entities, split_distances, named_detours).items():
                item = dict(receipt_id=f"synthetic-only:{row['number']}:{field}",
                            request_sha256=fingerprint(row["question"]), status='AUTHORIZED',
                            provider_revision='synthetic-only-v1', transport_status=200,
                            source_url=SOURCE + str(row['number']), domain=row['domain'],
                            subject_ids=[e['entity_id'] for e in entities],
                            field=field, fact=fact, observed_at=review_time.isoformat(),
                            valid_from=review_time.isoformat(),
                            valid_to=(review_time + timedelta(minutes=5)).isoformat())
                if row['domain'] in ('ROUTE', 'WEATHER'):
                    item['coordinates'] = _coordinates(entities)
                    if not item['coordinates']:
                        raise ValueError(f"Unresolved coordinates in question {row['number']}")
                providers.append(item)
    packet = dict(schema='hdvia-reviewed-inputs-v1', purpose='INTERNAL_QA_ONLY',
                  target_sha=target_sha, target_tree=target_tree, review_time=review_time.isoformat(),
                  execution_authorized=False, publication_authorized=False,
                  provider_sources=sorted({p['source_url'] for p in providers}),
                  provider_receipts=providers, media_sources=[], media_receipts=[])
    return json.dumps(packet, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')
