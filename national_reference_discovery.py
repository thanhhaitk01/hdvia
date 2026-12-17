"""Explicit, bounded reference discovery for the held national review lane.

Search public catalogs only; no claim generation, source approval or publishing.
Never called by the periodic worker, and never consumes its task budget.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from national_review_cycle import plan_cycle
from qa.national_batch_plan import fingerprint
from source_registry import free_reference_access, get_source
from public_apis import PublicProvider
from province_data import PROVINCES_CURRENT

MAX_GROUPS = 3
MAX_RESULTS = 5
# Fixed endpoints; no URLs, source identifiers or search strings supplied by results.
ENDPOINTS = {'wikipedia': 'https://vi.wikipedia.org',
             'wikivoyage': 'https://vi.wikivoyage.org'}
SUFFIX = {'HISTORY': 'lịch sử', 'CULTURE': 'văn hóa làng nghề',
          'FOOD': 'ẩm thực đặc sản', 'GEOGRAPHY': 'địa lý'}


def _search(source, query):
    meta = get_source(source)
    if free_reference_access(source) != 'FREE_REFERENCE_CANDIDATE' or meta.get('base_url') != ENDPOINTS[source] + '/w/api.php':
        raise ValueError('source policy changed')
    return PublicProvider(source, ENDPOINTS[source], meta['attribution']).get(
        '/w/api.php', {'action': 'query', 'list': 'search', 'srsearch': query,
                     'srlimit': MAX_RESULTS, 'srprop': '', 'format': 'json'},
        timeout=5, max_attempts=1, follow_redirects=False)


def _references(response):
    if not isinstance(response, dict) or response.get('ok') is not True:
        return None
    data = response.get('data')
    query = data.get('query') if isinstance(data, dict) and not data.get('error') else None
    rows = query.get('search') if isinstance(query, dict) else None
    if not isinstance(rows, list) or len(rows) > MAX_RESULTS:
        return None
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        pid, title = row.get('pageid'), row.get('title')
        if (type(pid) is not int or not 0 < pid < 10**16 or pid in seen
                or not isinstance(title, str) or not 0 < len(title.strip()) <= 250
                or any(ord(c) < 32 for c in title) or row.get('ns') != 0):
            continue
        seen.add(pid)
        result.append({'page_id': pid, 'title': title.strip(), 'reference_only': True})
    return result


def discover(root, *, packet=0, offset=0, limit=1, allow_public_reads=False, search=None):
    """Rebuild trusted plan from local inputs. A cursor is explicit, not a scheduler.

    An attempted call counts even on failure. Stop on the first failed provider
    response. A reference receipt is bound to plan and task fingerprints, never
    accepted as a claim or curator approval.
    """
    if (type(packet) is not int or packet < 0 or type(offset) is not int or offset < 0
            or type(limit) is not int or not 1 <= limit <= MAX_GROUPS):
        raise ValueError('invalid discovery bounds')
    lane = plan_cycle(root)
    report = {'state': lane['state'], 'external_calls': 0, 'receipts': [],
              'claim_verified': False, 'publication_authorized': False,
              'execution_authorized': False, 'source_read_authorized': False}
    if lane['state'] != 'WAIT_APPROVED_EXECUTOR':
        return report
    plan = lane['plan']
    packets = plan['packets']
    if packet >= len(packets) or offset >= len(packets[packet]):
        raise ValueError('cursor outside plan')
    report.update(plan_sha256=fingerprint(plan), state='READS_NOT_ENABLED',
                  cursor={'packet': packet, 'offset': offset}, next_cursor=None)
    if allow_public_reads is not True:
        return report
    provinces = {f"adm:{p['code']}": p['name'] for p in PROVINCES_CURRENT}
    fetch = _search if search is None else search
    selected = packets[packet][offset:offset+limit]
    report['state'] = 'REFERENCE_DISCOVERY_ONLY'
    for index, group in enumerate(selected, offset):
        domain = group['domain']
        source = 'wikivoyage' if domain == 'FOOD' else 'wikipedia'
        if (domain not in SUFFIX or source not in group['shared_free_reference_leads'] or source not in ENDPOINTS
                or free_reference_access(source) != 'FREE_REFERENCE_CANDIDATE'):
            report['state'] = 'SOURCE_POLICY_HOLD'
            report['next_cursor'] = {'packet': packet, 'offset': index}
            break
        query = provinces[group['entity_id']] + ' ' + SUFFIX[domain]
        report['external_calls'] += 1
        receipt = {'batch_id': group['batch_id'], 'batch_sha256': fingerprint(group),
                   'entity_id': group['entity_id'], 'domain': domain, 'tasks': group['tasks'],
                   'source_id': source, 'source_endpoint': ENDPOINTS[source] + '/w/api.php',
                   'claim_verified': False, 'publication_authorized': False,
                   'state': 'SOURCE_UNAVAILABLE', 'references': []}
        try:
            response = fetch(source, query)
            refs = _references(response)
        except Exception:
            response, refs = None, None
        if refs is None:
            # Expose no arbitrary response content, credentials or error messages.
            code = response.get('status_code') if isinstance(response, dict) else None
            if type(code) is int and 100 <= code <= 599:
                receipt['http_status'] = code
            report['receipts'].append(receipt)
            report['state'] = 'STOPPED_SOURCE_FAILURE'
            report['next_cursor'] = {'packet': packet, 'offset': index}
            break
        receipt.update(state='AWAIT_CLAIM_SPECIFIC_REVIEW' if refs else 'NO_REFERENCE_FOUND', references=refs)
        report['receipts'].append(receipt)
        next_offset = index + 1
        report['next_cursor'] = ({'packet': packet, 'offset': next_offset} if next_offset < len(packets[packet])
                                 else {'packet': packet+1, 'offset': 0} if packet+1 < len(packets) else None)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--packet', type=int, default=0)
    parser.add_argument('--offset', type=int, default=0)
    parser.add_argument('--limit', type=int, default=1)
    parser.add_argument('--allow-public-reads', action='store_true')
    args = parser.parse_args()
    print(json.dumps(discover(args.root, packet=args.packet, offset=args.offset, limit=args.limit,
                              allow_public_reads=args.allow_public_reads), ensure_ascii=False, indent=2))
