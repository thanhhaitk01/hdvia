"""Review-only handoff from the fixed, balanced national diagnostic.
No source acquisition, external calls, publication or queue execution.
"""
from __future__ import annotations
import hashlib, json
from collections import Counter
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qa.knowledge_coverage_diagnostic import FACETS
from province_data import PROVINCES_CURRENT
from research_brain import ResearchBrain
from source_registry import free_reference_access

# Exact scope of the four fixed diagnostic prompts, not inference about
# arbitrary user queries. Each subtopic needs its own evidence.
TOPICS = {
    'GEOGRAPHY': ('topic:01',),
    'HISTORY': ('topic:09', 'topic:12'),
    'CULTURE': ('topic:18', 'topic:25'),
    'FOOD': ('topic:26', 'topic:26/serving'),
}

def build_handoff(report):
    provinces = {str(p['code']): p['name'] for p in PROVINCES_CURRENT}
    expected = {(code, domain) for code in provinces for domain in FACETS}
    seen = set(); questions = []
    for row in report['rows']:
        key = (row['province_code'], row['domain'])
        if (key not in expected or key in seen or row['province'] != provinces[key[0]]
                or row['query'] != FACETS[key[1]].format(name=provinces[key[0]])
                or type(row['contract_pass']) is not bool
                or not isinstance(row.get('failures'), list)
                or row['contract_pass'] != (not row['failures'])):
            raise ValueError('Invalid or duplicate diagnostic scope')
        seen.add(key)
        if row['contract_pass']:
            continue
        for topic in TOPICS[key[1]]:
            # Stable IDs, never an alias or a different place with a similar name.
            questions.append({'question_id': f'national:diagnostic:{key[0]}:{topic}',
                'entity_id': 'adm:'+key[0], 'entity': row['province'],
                'entity_type': 'PROVINCE', 'domain': key[1], 'topic_id': topic,
                'question': row['query'], 'status': 'OPEN', 'review_only': True,
                'execution_authorized': False, 'source_read_authorized': False,
                'publication_policy': 'REVIEW_REQUIRED', 'curator_approved_for_publication': False})
    if seen != expected or report.get('publication_authorized') is not False:
        raise ValueError('Incomplete or unauthorized report')
    brain = ResearchBrain(); plans = []
    for start in range(0, len(questions), 50):
        plans.extend(brain.plan(questions[start:start+50], max_tasks=50))
    if len(plans) != len(questions) or len({p['task_id'] for p in plans}) != len(plans):
        raise ValueError('Lost or duplicate research plan')
    for p in plans:
        p.update(status='WAIT_APPROVED_EXECUTOR', review_only=True,
                 execution_authorized=False, source_read_authorized=False,
                 publication_authorized=False, curator_approved_for_publication=False,
                 publication_policy='REVIEW_REQUIRED',
                 free_reference_leads=[s for s in p['sources'] if free_reference_access(s)=='FREE_REFERENCE_CANDIDATE'])
    return {'scope':'held offline diagnostic research plans, not verified facts',
            'report_sha256':hashlib.sha256(json.dumps(report,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
            'questions_unresolved':sum(not r['contract_pass'] for r in report['rows']),
            'task_count':len(plans),'by_domain':dict(Counter(p['domain'] for p in plans)),
            'province_count':len({p['entity_id'] for p in plans}),
            'external_calls':0,'publication_authorized':False,'plans':plans}

if __name__ == '__main__':
    from selfqa_feedback_loop import offline
    with offline():
        print(json.dumps(build_handoff(json.loads(Path(sys.argv[1]).read_text())), ensure_ascii=False, indent=2))
