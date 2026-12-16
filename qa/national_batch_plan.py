"""Read-only national research batching. Never fetch, approve, or publish.

A search group is not proof that one page answers every facet. Keep every
individual task and every claim-specific evidence locator in the handoff.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from qa.national_gap_handoff import TOPICS
from province_data import PROVINCES_CURRENT
from research_brain import task_identity
from source_registry import free_reference_access
from qa.knowledge_coverage_diagnostic import FACETS

FALSE_FLAGS = ('execution_authorized', 'source_read_authorized', 'publication_authorized', 'curator_approved_for_publication')


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _url(value):
    # The URL is a grouping identifier only, never a network target.
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
        return False
    try:
        u = urlsplit(value)
        return u.scheme == 'https' and bool(u.hostname) and u.username is None and not u.fragment
    except ValueError:
        return False


def build(handoff, candidates=None, preflight=None, *, batch_size=12, report=None):
    _require(type(batch_size) is int and 1 <= batch_size <= 50, 'invalid batch size')
    _require(handoff.get('publication_authorized') is False, 'unsafe handoff')
    plans = handoff['plans']
    _require(isinstance(plans, list) and len(plans) == handoff['task_count'], 'task count mismatch')
    provinces = {str(p['code']): p['name'] for p in PROVINCES_CURRENT}
    primary = handoff.get('primary_assessment')
    rotating = primary == 'ROTATING_NATIONAL_CAPABILITIES'
    _require(primary in (None, 'LEGACY_DIAGNOSTIC', 'ROTATING_NATIONAL_CAPABILITIES'),
             'unknown assessment contract')
    _require(rotating == (report is not None), 'rotating report required only for rotating handoff')
    if rotating:
        # Recompute the exact scope set from the source diagnostic, including
        # identity/live/media holds and partial fixed facets. Do not trust a
        # question, topic or claimed review lane supplied by the handoff alone.
        from qa.national_gap_handoff import capability_release_evidence
        _require(isinstance(report, dict), 'invalid diagnostic report')
        capability_release_evidence(report, handoff, report.get('target_sha'))
        _require(handoff['questions_unresolved'] == sum(not row['contract_pass']
                 for row in report['rows']), 'question count mismatch')
    by_task, by_scope = {}, {}
    for p in plans:
        _require(p.get('review_only') is True and all(p.get(k) is False for k in FALSE_FLAGS)
                 and p.get('status') == 'WAIT_APPROVED_EXECUTOR' and p.get('publication_policy') == 'REVIEW_REQUIRED', 'unsafe task')
        eid, topic, domain = p['entity_id'], p['topic_id'], p['domain']
        code = eid.removeprefix('adm:')
        _require(eid == 'adm:' + code and code in provinces and p['entity'] == provinces[code]
                 and p['entity_type'] == 'PROVINCE' and p['task_id'] == task_identity(p),
                 'scope mismatch')
        if not rotating:
            _require(topic in TOPICS.get(domain, ())
                     and p['question'] == FACETS[domain].format(name=provinces[code])
                     and p['question_id'] == f'national:diagnostic:{code}:{topic}',
                     'legacy scope mismatch')
        _require(p['task_id'] not in by_task and (eid, topic) not in by_scope, 'duplicate task')
        by_task[p['task_id']] = p
        by_scope[eid, topic] = p
    _require(len({p['entity_id'] for p in plans}) == handoff['province_count'], 'province count mismatch')
    _require(dict(Counter(p['domain'] for p in plans)) == handoff['by_domain'], 'domain count mismatch')
    if not rotating:
        _require(len({(p['entity_id'], p['domain']) for p in plans}) ==
                 handoff['questions_unresolved'], 'question count mismatch')
        for eid, domain in {(p['entity_id'], p['domain']) for p in plans}:
            _require(all((eid, topic) in by_scope for topic in TOPICS[domain]), 'missing facet')

    # A structural preflight is only a review handoff. Missing or held evidence
    # stays outstanding. A receipt must refer to the exact candidate bytes.
    _require((candidates is None) == (preflight is None), 'candidate/receipt pair required')
    ready, pages = {}, defaultdict(list)
    if candidates is not None:
        _require(candidates.get('publication_authorized') is False and preflight.get('publication_authorized') is False, 'unsafe review')
        receipts = {r['knowledge_id']: r for r in preflight['records']}
        _require(len(receipts) == len(preflight['records']), 'duplicate receipt')
        seen_ids, seen_tasks = set(), set()
        for r in candidates['records']:
            kid, tid = r['knowledge_id'], r['task_id']
            _require(kid not in seen_ids and tid not in seen_tasks and tid in by_task, 'duplicate or unknown candidate')
            seen_ids.add(kid); seen_tasks.add(tid)
            p = by_task[tid]
            _require(all(r.get(k) == p[k] for k in ('entity_id','entity','topic_id','question_id')), 'candidate scope mismatch')
            _require(all(r.get(k) is False for k in ('execution_authorized','publication_authorized','curator_approved_for_publication')), 'unsafe candidate')
            receipt = receipts.get(kid)
            _require(receipt is not None and receipt.get('fingerprint') == fingerprint(r)
                     and receipt.get('publication_authorized') is False, 'receipt mismatch')
            if receipt.get('state') != 'READY_FOR_CURATOR_REVIEW_ONLY':
                continue
            _require(receipt.get('reasons') == [] and receipt.get('identity_matches') == [p['entity_id']]
                     and receipt.get('topic_id') == p['topic_id'] and receipt.get('entity') == p['entity']
                     and r.get('access') == 'FULL_PAGE_REVIEWED' and isinstance(r.get('proposed_value'), str)
                     and bool(r['proposed_value'].strip()), 'invalid ready candidate')
            evidence = r.get('source_evidence')
            _require(isinstance(evidence,list) and evidence and all(_url(s.get('url')) and isinstance(s.get('locator'),str) and s['locator'].strip() for s in evidence), 'missing source evidence')
            ready[tid] = kid
            for s in evidence:
                pages[s['url']].append({'task_id':tid,'knowledge_id':kid,'entity_id':p['entity_id'],
                                       'topic_id':p['topic_id'],'locator':s['locator'],'candidate_sha256':fingerprint(r)})
        _require(seen_ids == set(receipts), 'orphan preflight receipt')

    groups = defaultdict(list)
    for p in plans:
        if p['task_id'] not in ready:
            groups[p['entity_id'],p['domain'],p['question']].append(p)
    batches = []
    for (eid, domain, question), tasks in sorted(groups.items()):
        tasks.sort(key=lambda p:p['topic_id'])
        # A free-reference lead is a hint, not authority to access or publish.
        allowed = [set(s for s in p['free_reference_leads'] if s in p['sources'] and free_reference_access(s)=='FREE_REFERENCE_CANDIDATE') for p in tasks]
        common = sorted(set.intersection(*allowed))
        batches.append({'batch_id':'national-batch:'+fingerprint([eid,domain,question])[:24],
                        'entity_id':eid,'domain':domain,'question':question,
                        'tasks':[{'task_id':p['task_id'],'question_id':p['question_id'],'topic_id':p['topic_id'],
                                  'task_sha256':fingerprint(p)} for p in tasks],
                        'shared_free_reference_leads':common,'state':'WAIT_APPROVED_EXECUTOR',
                        'review_only':True, **dict.fromkeys(FALSE_FLAGS,False)})
    # Stable scope ordering across bounded review packets; no task loss.
    packets = [batches[i:i+batch_size] for i in range(0,len(batches),batch_size)]
    return {'scope':'review planning only; no fetching or approval','handoff_sha256':fingerprint(handoff),
            'task_count':len(plans),'awaiting_curator_count':len(ready),
            'unresearched_task_count':len(plans)-len(ready),'search_group_count':len(batches),
            'packet_count':len(packets),'max_groups_per_packet':batch_size,
            'packets':packets,'source_review_groups':[{'url':url,'claims':rows,'publication_authorized':False} for url,rows in sorted(pages.items())],
            'external_calls':0,'publication_authorized':False,'execution_authorized':False}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('handoff', type=Path)
    parser.add_argument('--candidates',type=Path)
    parser.add_argument('--preflight',type=Path)
    parser.add_argument('--batch-size',type=int,default=12)
    parser.add_argument('--report',type=Path,help='Exact source diagnostic for a rotating handoff')
    args=parser.parse_args()
    load=lambda p:json.loads(p.read_text()) if p is not None else None
    print(json.dumps(build(load(args.handoff),load(args.candidates),load(args.preflight),
                           batch_size=args.batch_size,report=load(args.report)),ensure_ascii=False,indent=2))
