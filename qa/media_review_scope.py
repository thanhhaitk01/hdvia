"""Isolated QA transport for separately reviewed media and inventory receipts."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from urllib.parse import urlsplit
import json
import re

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
    _check_consistency(selected)
    token = _active.set((selected, frozenset(allowed_sources), instant))
    try:
        yield
    finally:
        _active.reset(token)


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def _consistent_original(row):
    """A supplied original digest cannot disappear or change at content review."""
    review = row.get("content_review")
    reviewed = isinstance(review, dict) and "original_sha256" in review
    if "original_sha256" not in row:
        return not reviewed
    original = row["original_sha256"]
    if not isinstance(original, str) or not re.fullmatch("[a-f0-9]{64}", original):
        return False
    if row.get("inventory_review") is not None:
        return not reviewed or review["original_sha256"] == original
    return reviewed and review["original_sha256"] == original


def _record_identity(row):
    """Validate identifiers before grouping records or rendering a finding."""
    return (isinstance(row, dict) and _nonblank(row.get('media_id'))
            and row['media_id'].isprintable() and row['media_id'] == row['media_id'].strip()
            and type(row.get('revision')) is int and row['revision'] > 0 and _consistent_original(row)
            and row.get('kind') in ('image', 'video')
            and public_source_url(row.get('media_url')))


def _file_key(row):
    # A fragment or the default HTTPS port does not identify a new file.
    url = urlsplit(row['media_url'])
    return url.hostname, url.path or '/', url.query


def _check_consistency(entries):
    """One review may reuse an identical record, never conflicting copies."""
    seen = {}
    for request, receipt in entries.items():
        records = receipt.get('assets')
        if not isinstance(records, list) or len(records) > 200:
            continue  # rejected by _receipt_result
        for row in records:
            if not _record_identity(row):
                continue
            digest = _digest(row)
            keys = [row['media_id'], _file_key(row)]
            if 'original_sha256' in row:
                keys.append(('original', row['original_sha256']))
            for key in keys:
                previous, value = seen.setdefault(key, (request, digest))
                if previous != request and value != digest:
                    raise ValueError('Conflicting media records across requests')


def _binding(row):
    return {key: row.get(key) for key in
            ('media_id', 'entity_id', 'revision', 'media_url', 'source_url', 'kind')}


def _bound_finding(row, eid, instant):
    review = row.get('inventory_review')
    if not isinstance(review, dict):
        return False
    decision = review.get('decision')
    snapshot = dict(_binding(row), review_entity_id=eid, decision=decision)
    reviewed = _instant(review.get('reviewed_at'))
    return (decision in ('WRONG_SUBJECT', 'SOURCE_UNCONFIRMED', 'RIGHTS_WITHDRAWN')
            and review.get('binding_sha256') == _digest(snapshot)
            and reviewed is not None and reviewed <= instant and _nonblank(row.get('entity_id'))
            and (row['entity_id'] == eid or
                 (row.get('state') == 'QUARANTINED' and decision == 'WRONG_SUBJECT')))


def _valid_asset(asset, entity_id, allowed, instant, *, checked_at):
    # An inventory finding disputes the asset itself. Never fall back to an
    # earlier display approval on a contradictory or malformed record. The
    # inventory path separately checks the decision, binding and timestamp.
    if (not _record_identity(asset) or asset.get('entity_id') != entity_id
            or asset.get('inventory_review') is not None
            or asset.get('state') != 'APPROVED' or asset.get('rights') != 'DISPLAY_ALLOWED'
            or not _nonblank(asset.get('license')) or not _nonblank(asset.get('locator'))
            or not isinstance(asset.get('content_review'), dict)
            or not isinstance(asset.get('source_url'), str)
            or asset.get('source_url') not in allowed or not public_source_url(asset.get('source_url'))
            or not public_source_url(asset.get('media_url'))):
        return False
    check = asset.get('content_review') or {}
    binding = _binding(asset)
    reviewed = _instant(check.get('reviewed_at'))
    # Capture is optional outside newest-file comparisons. When supplied it
    # must be timezone-aware and precede or coincide with both inspections.
    if 'captured_at' in asset:
        capture = _instant(asset['captured_at'])
        if not capture or not reviewed or capture > min(checked_at, reviewed):
            return False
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
            or not records or len(records) > 200 or not all(_record_identity(r) for r in records)
            or len({r['media_id'] for r in records}) != len(records)
            or len({_file_key(r) for r in records}) != len(records)
            or len({r['original_sha256'] for r in records if 'original_sha256' in r})
               != sum('original_sha256' in r for r in records)
            or receipt.get('inventory_sha256') != _digest(records)
            or any(r.get('inventory_review') is not None and not _bound_finding(r, eid, instant)
                   for r in records)):
        return None
    checked = [asset for asset in records if _valid_asset(asset, eid, allowed, instant, checked_at=captured)]
    if is_inventory_request(question):
        # The digest above covers the entire mixed snapshot. Count only
        # photos in this answer. Videos are still checked for other requests.
        records = [r for r in records if r['kind'] == 'image']
        checked = [r for r in checked if r['kind'] == 'image']
        if receipt.get('complete_inventory') is not True or not records:
            return None
        # Quarantine is an individual review decision, not a count-based verdict.
        usable = {r['media_id'] for r in checked}
        findings = []
        for asset in records:
            if asset['media_id'] in usable:
                continue
            review = asset.get('inventory_review')
            # All findings (including quarantined mislabels) were checked
            # against this inventory and the file type before filtering.
            if review is None:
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
            if (not capture
                    or asset.get('capture_basis') != 'SOURCE_CAPTURE_METADATA'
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
