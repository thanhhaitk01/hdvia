"""Optional, held national review lane for scheduled learning only.

Planning output is not an acquisition queue, claim, or permission. Failure
must never suppress existing user-driven or time-sensitive learning tasks.
"""
from pathlib import Path
import json

# Historical snapshot remains readable for audits, never as scheduled input.
LEGACY_INPUT = Path('data/staging/national-review/learning-input.json')
INPUT = Path('data/staging/national-review/learning-input-v2.json')
# A full 34-province diagnostic includes answer and evidence traces. Keep the
# producer and reader on one explicit finite limit, without dropping rows or
# weakening the exact-report digest checks. Larger inputs remain held.
MAX_INPUT_BYTES = 16 * 1024 * 1024


def _held(state, **extra):
    return {"state": state, "review_only": True, "execution_authorized": False,
            "source_read_authorized": False, "publication_authorized": False,
            "external_calls": 0, **extra}


def plan_cycle(root):
    path = Path(root) / INPUT
    try:
        with path.open('rb') as stream:
            data = stream.read(MAX_INPUT_BYTES + 1)
        if len(data) > MAX_INPUT_BYTES:
            raise ValueError('input exceeds bound')
        bundle = json.loads(data)
        required = {'handoff', 'candidates', 'preflight', 'report'}
        if not isinstance(bundle, dict) or set(bundle) != required:
            raise ValueError('bad input envelope')
        if (not isinstance(bundle['handoff'], dict)
                or bundle['handoff'].get('primary_assessment') != 'ROTATING_NATIONAL_CAPABILITIES'
                or not isinstance(bundle['report'], dict)):
            raise ValueError('current rotating diagnostic required')
        from qa.national_batch_plan import build
        plan = build(bundle['handoff'], bundle['candidates'], bundle['preflight'],
                     report=bundle['report'])
        # Keep the result in a disjoint namespace. Never append to tasks,
        # candidates, or research execution input. It is a review plan only.
        return _held('WAIT_APPROVED_EXECUTOR', plan=plan)
    except FileNotFoundError:
        # Do not parse or replay the retired snapshot, even if it is valid.
        return _held('LEGACY_INPUT_QUARANTINED' if (Path(root) / LEGACY_INPUT).is_file()
                     else 'NO_INPUT')
    except Exception:
        # Isolate optional lane failures; do not surface raw input or secrets.
        # No previously generated plan is returned on failure.
        return _held('INPUT_OR_PLANNER_ERROR')


def prepare_current_input(report, handoff, *, target):
    """Make a bounded, exact-revision held input for separate reviewed staging."""
    from qa.national_gap_handoff import capability_release_evidence
    from qa.national_batch_plan import build
    capability_release_evidence(report, handoff, target)
    build(handoff, report=report)
    bundle = {'report': report, 'handoff': handoff, 'candidates': None, 'preflight': None}
    data = json.dumps(bundle, ensure_ascii=False, sort_keys=True, allow_nan=False).encode('utf8')
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError('current input exceeds bound')
    return data


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--handoff', type=Path, required=True)
    parser.add_argument('--target', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    from selfqa_feedback_loop import offline
    with offline():
        data = prepare_current_input(json.loads(args.report.read_text()),
                                     json.loads(args.handoff.read_text()), target=args.target)
    args.output.write_bytes(data)
