"""Isolated QA transport for separately reviewed media and inventory receipts."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
import json

from knowledge_claims import public_source_url
from knowledge_recognition import recognize
from media_warehouse import inventory_subject, is_inventory_request
from qa.operational_evidence import _instant, _isolated_serving_allowed
from selfqa_catalog import fingerprint

_active = ContextVar('hdvia_media_review', default=None)


def _digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


@contextmanager
def media_review_scope(entries, *, allowed_sources, instant):
    """Supply the output of an independent rights and pixel reviewer, never the delivered response."""
    if not _isolated_serving_allowed() or instant.utcoffset() is None:
        raise ValueError('Media review requires isolated stopped QA')
    selected = {}
    for entry in entries:
        request = entry['request_sha256']
        if request in selected:
            raise ValueError('Ambiguous independent media receipt')
        selected[request] = deepcopy(entry)
    token = _active.set((selected, frozenset(allowed_sources), instant))
    try:
        yield
    finally:
        _active.reset(token)


def _valid_asset(asset, entity_id, allowed, instant):
    # An inventory finding disputes the asset itself. Never fall back to an
    # earlier display approval on a contradictory or malformed record. The
    # inventory path separately checks the decision, binding and timestamp.
    if (not isinstance(asset, dict) or not asset.get('media_id') or asset.get('entity_id') != entity_id
            or asset.get('inventory_review') is not None
            or type(asset.get('revision')) is not int or asset['revision'] < 1
            or asset.get('kind') not in {'image', 'video'} or asset.get('state') != 'APPROVED'
            or asset.get('rights') != 'DISPLAY_ALLOWED' or not asset.get('license') or not asset.get('locator')
            or asset.get('source_url') not in allowed or not public_source_url(asset.get('source_url'))
            or not public_source_url(asset.get('media_url'))):
        return False
    check = asset.get('content_review') or {}
    binding = {key: asset[key] for key in ('media_id', 'entity_id', 'revision', 'media_url', 'source_url')}
    reviewed = _instant(check.get('reviewed_at'))
    until = _instant(asset.get('rights_valid_to'))
    return (check.get('state') == 'EXACT_CONTENT_CONFIRMED' and check.get('binding_sha256') == _digest(binding)
            and bool(reviewed and reviewed <= instant and until and instant < until))


def _receipt_result(question, receipt, allowed, instant):
    from conversation_engine import _image_recency_request, _norm, _stored_image_request

    entity = inventory_subject(recognize(question))
    if not entity or receipt.get('entity_id') != entity['entity_id']:
        return None
    eid, name = entity['entity_id'], entity['name']
    captured = _instant(receipt.get('checked_at'))
    records = receipt.get('assets')
    if (not captured or not timedelta(0) <= instant - captured <= timedelta(hours=24)
            or receipt.get('scope') != 'EXACT_REQUEST_SNAPSHOT' or not isinstance(records, list)
            or not records or len(records) > 200 or any(not isinstance(r, dict) or not r.get('media_id') for r in records)
            or len({r['media_id'] for r in records}) != len(records)
            or receipt.get('inventory_sha256') != _digest(records)):
        return None
    checked = [asset for asset in records if _valid_asset(asset, eid, allowed, instant)]
    if is_inventory_request(question):
        if receipt.get('complete_inventory') is not True:
            return None
        # Quarantine is an individual review decision, not a count-based verdict.
        usable = {r['media_id'] for r in checked}
        findings = []
        for asset in records:
            if asset['media_id'] in usable:
                continue
            review = asset.get('inventory_review')
            snapshot = {key: asset.get(key) for key in ('media_id','entity_id','revision','media_url','source_url')}
            if (not isinstance(review, dict) or review.get('binding_sha256') != _digest(snapshot)
                    or review.get('decision') not in ('WRONG_SUBJECT', 'SOURCE_UNCONFIRMED', 'RIGHTS_WITHDRAWN')
                    or not (reviewed := _instant(review.get('reviewed_at'))) or reviewed > instant):
                return None
            findings.append({'media_id': asset['media_id'], 'decision': review['decision']})
        labels = {'WRONG_SUBJECT':'không khớp đối tượng', 'SOURCE_UNCONFIRMED':'chưa xác nhận được nguồn',
                  'RIGHTS_WITHDRAWN':'đã rút quyền sử dụng'}
        lines = [f'{name}: đối chiếu {len(records)} hồ sơ ảnh lưu, {len(checked)} hồ sơ đủ quyền hiển thị.']
        lines += [f'{item["media_id"]}: {labels[item["decision"]]}.' for item in findings]
        return {'answer':'\n'.join(lines), 'data_status':'REFERENCE', 'matched_media':checked,
                'inventory_findings':findings, 'media_mode':'INVENTORY'}
    text = _norm(question)
    image, video = _stored_image_request(text)
    if not (image or video):
        return None
    recency = _image_recency_request(text)
    required = ({'image'} if image else set()) | ({'video'} if video else set())
    if recency:
        if receipt.get('complete_comparison') is not True or recency != 'newest':
            return None
        dated = []
        for asset in checked:
            if asset['kind'] not in required:
                continue
            capture = _instant(asset.get('captured_at'))
            if (not capture or capture > instant or asset.get('capture_basis') != 'SOURCE_CAPTURE_METADATA'
                    or asset.get('content_review', {}).get('capture_sha256') != _digest({
                        'media_id': asset['media_id'], 'revision': asset['revision'], 'captured_at': asset.get('captured_at')})):
                return None
            dated.append((capture, asset))
        if not dated or len(checked) != len(records):
            return None
        checked = [max((record for record in dated if record[1]['kind'] == kind),
                       default=(None, None), key=lambda record:(record[0], record[1]['media_id']))[1]
                   for kind in sorted(required)]
        checked = [asset for asset in checked if asset]
    else:
        checked = [asset for asset in checked if asset['kind'] in required]
    if required != {asset['kind'] for asset in checked}:
        return None
    lines = [f'{name}: phương tiện có hồ sơ xác minh và quyền hiển thị trong phạm vi đã kiểm.']
    for asset in checked:
        date = f", chụp lúc {asset['captured_at']}" if recency else ''
        lines.append(f"{asset['media_id']}: {asset['license']}{date}. Nguồn: {asset['source_url']}")
    return {'answer':'\n'.join(lines), 'data_status':'REFERENCE', 'matched_media':checked,
            'media_mode':'LATEST_IN_SCOPED_SNAPSHOT' if recency else 'ILLUSTRATION'}


def reviewed_media_answer(question, *, instant=None):
    state = _active.get()
    if state is None or not _isolated_serving_allowed():
        return None
    entries, allowed, checked_at = state
    if instant is not None and checked_at != instant:
        return None
    receipt = entries.get(fingerprint(question))
    if receipt is None:
        return None
    result = _receipt_result(question, receipt, allowed, checked_at)
    if result is None:
        return None
    media = result.pop('matched_media')
    entity = inventory_subject(recognize(question))
    return {**result, 'ok':True, 'intent':'MEDIA', 'subjects':[entity],
            'sources':sorted({asset['source_url'] for asset in media}), 'media_evidence':media,
            'media_review_sha256':_digest(receipt), 'media_inventory_sha256':receipt['inventory_sha256'],
            'knowledge_evidence':[]}
