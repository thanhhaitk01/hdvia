"""Independent synthetic 638-cell recovery drill. Never a historical replay or a release approval.
Run from repository root with HDVIA_AUTOMATION_STOP=1 python qa/control_recovery_drill.py
"""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def fixtures():
    provinces = json.loads((ROOT / 'data/province_catalog_2026.json').read_text())['provinces']
    assert len({p['code'] for p in provinces}) == len(provinces) == 34
    queue = dict(mode='PLANNING_ONLY', formal_acceptance='LOCKED', published_facts=0,
                 verified_facts=0, production_write=False, queued=638, total=638, remaining=0, tasks=[])
    triage = dict(mode='SOURCE_CONTENT_TRIAGE_ONLY', formal_acceptance='LOCKED',
                  verified_facts=0, publication_authorized=False, original_claim_review_required=True,
                  planned_cells=638, rows=[])
    for i in range(638):
        province = provinces[i % 34]
        topic = 1 + i // 34
        cell = f"adm:{province['code']}:topic:{topic:02}"
        base = dict(cell_id=cell, task_id='drill-'+cell, province=province['name'], topic=f'QA {topic}')
        queue['tasks'].append(dict(**base, score=(i % 11)/10, publication_authorized=False,
                                   authoritative_source_review_required=True, external_ai_calls=0,
                                   state='PENDING_FACT_AND_SCOPE_REVIEW'))
        triage['rows'].append(dict(**base, verified=False, publication_authorized=False,
                                   original_claim_supplied=False, matched_intro_pages=[i+1] if i < 171 else [],
                                   official_reference_leads=['https://example.invalid/'] if i < 30 else [],
                                   state='INTRO_RELEVANCE_REVIEWED' if i < 171 else 'NEEDS_ALTERNATIVE_OR_FULLTEXT'))
    return queue, triage


def drill(p):
    q, t = fixtures()
    for name, data in [('q', q), ('t', t)]:
        (p / name).write_text(json.dumps(data))
    def cycle(step, budget, paused=False):
        out = p / f'{step}.json'
        env = dict(PATH=os.environ['PATH'], HOME=str(p), HDVIA_AUTOMATION_STOP='1' if paused else '0',
                   HDVIA_PRODUCTION_LEDGER_READ='0')
        subprocess.run([sys.executable, '-B', '-c',
            'import sys,runpy\ndef offline(event,args):\n if event.startswith("socket."): raise RuntimeError(event)\n'
            'sys.addaudithook(offline)\nrunpy.run_path("hdvia_automation_control.py",run_name="__main__")',
            '--queue', p/'q', '--triage', p/'t', '--checkpoint', p/('paused.sqlite' if paused else 'checkpoint.sqlite'),
            '--output', out, '--max-starts', str(budget), '--feedback'], cwd=ROOT, env=env,
            timeout=120, check=True, stdout=subprocess.DEVNULL)
        return json.loads(out.read_text())
    paused = cycle(0, 250, True)
    a,b,c,d = [cycle(i, n) for i,n in enumerate((250,1500,1500,1500),1)]
    assert paused['starts']==0 and paused['after']==paused['before']
    assert paused['external_ai_calls']==0 and paused['production_write'] is False
    assert a['starts']==250 and a['after']['checkpointed']==250
    assert b['before']==a['after'] and b['starts']==1500
    assert c['before']==b['after'] and c['starts']==164
    assert c['after']['states']=={'DONE':1914} and c['after']['review_plans']==638 and c['after']['feedback_plans']==638
    assert d['starts']==0 and d['after']==c['after']
    assert c['after']['claims']==1914 and c['after']['verified_facts']==0 and c['after']['published_facts']==0
    with sqlite3.connect(p/'checkpoint.sqlite') as db:
        feedback=[json.loads(r[0]) for r in db.execute("SELECT result FROM task WHERE stage='RESEARCH_FEEDBACK' AND state='DONE'")]
    ids=[f['task_id'] for r in feedback for f in r['followup_plans']]
    assert len(ids)==len(set(ids)) and 638<=len(ids)<=1276
    assert all(r['outcome']=='RESEARCH_AGAIN' and r['original_claim_required'] is True for r in feedback)
    assert all(x['external_ai_calls']==0 and x['production_write'] is False and x['formal_acceptance']=='LOCKED' for x in (a,b,c,d))
    assert len(feedback)==638 and d['before']==c['after']
    assert all(f['execution_authorized'] is False and f['publication_authorized'] is False
               and f['source_read_authorized'] is False for r in feedback for f in r['followup_plans'])
    print(json.dumps(dict(scope='SYNTHETIC_RECOVERY_ONLY', historical_replay=False,
                          starts=[x['starts'] for x in (paused,a,b,c,d)], results=d['after'],
                          unique_followups=len(ids), release_authorized=False)))


if __name__ == '__main__':
    if not __debug__ or os.environ.get('HDVIA_AUTOMATION_STOP') != '1':
        raise SystemExit('Require STOP=1 and enabled assertions')
    with tempfile.TemporaryDirectory() as tmp:
        drill(Path(tmp))
