"""Deterministic synthetic inputs for local control CI. No historical replay."""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INPUT_HASHES = {
    'queue-input/review-queue.json': '7458b1c8849fb8aa9524104d7f2c6ed0ec87cb4a4b57c9741a61c03b75535d10',
    'triage-input/triage.json': '8be708c147758ab36f8efbf756888108dbdd5fcd5bb258fe82a0c623edc13341',
}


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


def write_inputs():
    if not __debug__ or os.environ.get('HDVIA_AUTOMATION_STOP') != '1':
        raise SystemExit('Require STOP=1 and enabled assertions')
    queue, triage = fixtures()
    ids = [r['cell_id'] for r in queue['tasks']]
    assert len(ids) == len(set(ids)) == 638
    assert ids == [r['cell_id'] for r in triage['rows']]
    assert sum(bool(r['matched_intro_pages']) for r in triage['rows']) == 171
    assert sum(bool(r['official_reference_leads']) for r in triage['rows']) == 30
    receipt = dict(mode='SYNTHETIC_CONTROL_V1', cells=638, historical_replay=False,
                   historical_runs=[47769743898, 47770397010], release_authorized=False, hashes={})
    for filename, obj in [('queue-input/review-queue.json', queue), ('triage-input/triage.json', triage)]:
        file = Path(filename)
        file.parent.mkdir(exist_ok=False)
        raw = json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()
        file.write_bytes(raw)
        receipt['hashes'][filename] = hashlib.sha256(raw).hexdigest()
    assert receipt['hashes'] == INPUT_HASHES, 'Control fixture changed. Review and version the input contract.'
    out = Path('control-evidence/input-provenance.json')
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt))


def simulate_cycle(number):
    """Exercise local checkpoint resume with exactly the pinned synthetic inputs."""
    from types import SimpleNamespace
    from unittest.mock import patch

    import hdvia_automation_control as control
    from qa.phase1_regression import require_stopped
    from selfqa_feedback_loop import offline

    require_stopped(os.environ)
    budgets = (250, 1500, 1500, 1500)
    if number not in range(1, len(budgets) + 1):
        raise ValueError("Invalid synthetic control cycle")
    inputs = []
    for name, expected in INPUT_HASHES.items():
        raw = Path(name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Unexpected synthetic control input")
        inputs.append(json.loads(raw))

    evidence = Path("control-evidence")
    evidence.mkdir(exist_ok=True)
    model = SimpleNamespace(getenv={"HDVIA_AUTOMATION_STOP": "0"}.get)
    with offline(), patch.object(control, "os", model):
        ledger = control.Ledger(evidence / "checkpoint.sqlite")
        try:
            ledger.seed(control.task_inputs(*inputs, feedback=True))
            report = ledger.cycle(max_starts=budgets[number - 1])
        finally:
            ledger.close()
    require_stopped(os.environ)
    report["scope"] = "LOCAL_SYNTHETIC_CONTROL"
    output = evidence / f"cycle-{number}.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate-cycle", type=int, choices=range(1, 5))
    cycle = parser.parse_args().simulate_cycle
    if cycle:
        simulate_cycle(cycle)
    else:
        write_inputs()
