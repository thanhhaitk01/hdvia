"""Optional, held national review lane for scheduled learning only.

Planning output is not an acquisition queue, claim, or permission. Failure
must never suppress existing user-driven or time-sensitive learning tasks.
"""
from pathlib import Path
import json

INPUT = Path('data/staging/national-review/learning-input.json')
MAX_INPUT_BYTES = 2 * 1024 * 1024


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
        required = {'handoff', 'candidates', 'preflight'}
        if not isinstance(bundle, dict) or set(bundle) not in (required, required | {'report'}):
            raise ValueError('bad input envelope')
        from qa.national_batch_plan import build
        plan = build(bundle['handoff'], bundle['candidates'], bundle['preflight'],
                     report=bundle.get('report'))
        # Keep the result in a disjoint namespace. Never append to tasks,
        # candidates, or research execution input. It is a review plan only.
        return _held('WAIT_APPROVED_EXECUTOR', plan=plan)
    except FileNotFoundError:
        return _held('NO_INPUT')
    except Exception:
        # Isolate optional lane failures; do not surface raw input or secrets.
        # No previously generated plan is returned on failure.
        return _held('INPUT_OR_PLANNER_ERROR')
