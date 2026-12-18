"""Explicit isolated CI handoff: collector then independent answer retest.
No automatic scheduling, publication, deployment or authority changes.
"""
from __future__ import annotations
import json
import os
import re
import subprocess
import sys

REVISION_ENV = 'HDVIA_EXPECTED_HANDOFF_REVISION'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


_STAGES = frozenset({'qa.preview_unified_cycle', 'qa.unified_review_feedback'})
_FAILURE_CODES = frozenset({
    'QA_DSN_MISSING', 'QA_DSN_INVALID', 'QA_DSN_PASSWORD_MISSING',
    'QA_DATABASE_AUTH_FAILED', 'QA_DATABASE_PERMISSION_DENIED',
    'QA_DATABASE_CONNECTION_FAILED', 'QA_DATABASE_DRIVER_MISSING',
    'QA_LEDGER_PREFLIGHT_FAILED', 'QA_LEDGER_UNAVAILABLE',
    'QA_WORKER_PERMISSION_PREFLIGHT_FAILED', 'QA_PRIOR_REVISION_MISMATCH',
    'QA_CATALOG_INVENTORY_INVALID', 'QA_CATALOG_RECEIPT_MISSING',
    'QA_CHECKPOINT_COMMIT_FAILED', 'QA_STAGE_TIMEOUT', 'QA_STAGE_UNCLASSIFIED',
    'QA_ALTERNATE_REFERENCE_SCOPE_DENIED', 'QA_PUBLIC_CATALOG_IDENTITY_INVALID',
    'QA_MONITOR_UNAVAILABLE', 'QA_MONITOR_HOLD',
    'QA_GOVERNANCE_APPROVAL_REQUIRED', 'QA_GOVERNANCE_APPROVAL_CONSUMED', 'QA_WORKER_IDENTITY_MISMATCH',
    'QA_OWNER_CHECKPOINT_MISMATCH',
})
_FAILURE_PREFIX = 'HDVIA_QA_FAILURE_CODE='


def failure_code(exc):
    # Map to fixed codes only. Never emit str(exc), its traceback, or a DSN.
    message = str(exc).lower()
    state = getattr(exc, 'sqlstate', None)
    if state == '28P01' or state == '28000' or 'password authentication failed' in message:
        return 'QA_DATABASE_AUTH_FAILED'
    if 'no password supplied' in message:
        return 'QA_DSN_PASSWORD_MISSING'
    if state == '42501':
        return 'QA_DATABASE_PERMISSION_DENIED'
    if message in ('protected qa governance approval unavailable',
                   'protected qa owner technical approval required',
                   'qa collection approval changed', 'qa review approval changed'):
        return 'QA_GOVERNANCE_APPROVAL_REQUIRED'
    if message == 'protected qa governance approval already consumed':
        return 'QA_GOVERNANCE_APPROVAL_CONSUMED'
    if message == 'protected qa owner checkpoint fingerprint mismatch':
        return 'QA_OWNER_CHECKPOINT_MISMATCH'
    if message == 'protected qa worker identity mismatch':
        return 'QA_WORKER_IDENTITY_MISMATCH'
    if message == 'independent qa monitor receipt unavailable':
        return 'QA_MONITOR_UNAVAILABLE'
    if message == 'independent qa monitor reports an active hold':
        return 'QA_MONITOR_HOLD'
    if message in ('shared ledger preflight failed', 'reviewed historical inventory unavailable'):
        return 'QA_LEDGER_PREFLIGHT_FAILED'
    if message.startswith('isolated worker privilege preflight failed:'):
        return 'QA_WORKER_PERMISSION_PREFLIGHT_FAILED'
    if message in ('prior cycle requires exact revision reconciliation',
                   'historical qa carryover receipt does not match',
                   'owner technical review requires exact handoff revision'):
        return 'QA_PRIOR_REVISION_MISMATCH'
    if message in ('unauthorized alternate reference search', 'invalid reference review plan',
                   'invalid source-specific reference id'):
        return 'QA_ALTERNATE_REFERENCE_SCOPE_DENIED'
    if message == 'invalid public catalog identity':
        return 'QA_PUBLIC_CATALOG_IDENTITY_INVALID'
    if message == 'catalog inventory invalid':
        return 'QA_CATALOG_INVENTORY_INVALID'
    if message == 'catalog attempt has no durable quality review receipt':
        return 'QA_CATALOG_RECEIPT_MISSING'
    if message == 'could not confirm cycle checkpoint':
        return 'QA_CHECKPOINT_COMMIT_FAILED'
    if type(exc).__name__ == 'LedgerUnavailable':
        return 'QA_LEDGER_UNAVAILABLE'
    if type(exc).__name__ in ('OperationalError', 'InterfaceError'):
        return 'QA_DATABASE_CONNECTION_FAILED'
    return 'QA_STAGE_UNCLASSIFIED'


def dsn_failure(env):
    dsn = env.get('HDVIA_QA_KNOWLEDGE_DATABASE_URL', '').strip()
    if not dsn:
        return 'QA_DSN_MISSING'
    try:
        from psycopg.conninfo import conninfo_to_dict
    except ImportError:
        return 'QA_DATABASE_DRIVER_MISSING'
    try:
        cfg = conninfo_to_dict(dsn)
    except Exception:
        return 'QA_DSN_INVALID'
    if not cfg.get('host') or not cfg.get('dbname') or not cfg.get('user'):
        return 'QA_DSN_INVALID'
    if not cfg.get('password'):
        return 'QA_DSN_PASSWORD_MISSING'
    return None


def diagnostic_child(module):
    # Only the two existing QA stages can be launched; their own scope checks
    # and publication restrictions remain unchanged.
    require(module in _STAGES, 'Unknown QA stage')
    import runpy
    code = dsn_failure(os.environ)
    if code is None:
        try:
            runpy.run_module(module, run_name='__main__')
            return 0
        except Exception as exc:
            code = failure_code(exc)
    print(_FAILURE_PREFIX + code, file=sys.stderr)
    return 1


def invoke(module, env):
    require(module in _STAGES, 'Unknown QA stage')
    # Child output stays private. Only exact, fixed diagnostic codes may leave
    # this boundary; provider messages and database details never do.
    try:
        result = subprocess.run([sys.executable, '-m', 'qa.unified_cycle_pair',
                                 '--diagnostic-child', module], env=env,
                                capture_output=True, text=True, timeout=150, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError('QA stage failed: ' + module + ' [QA_STAGE_TIMEOUT]') from None
    if result.returncode != 0:
        codes = [line[len(_FAILURE_PREFIX):] for line in result.stderr.splitlines()
                 if line.startswith(_FAILURE_PREFIX) and line[len(_FAILURE_PREFIX):] in _FAILURE_CODES]
        code = codes[0] if len(codes) == 1 else 'QA_STAGE_UNCLASSIFIED'
        raise RuntimeError('QA stage failed: ' + module + ' [' + code + ']') from None
    lines = result.stdout.strip().splitlines()
    require(bool(lines) and len(lines[-1]) <= 262144, 'Missing or oversized receipt')
    try:
        row = json.loads(lines[-1])
    except ValueError:
        raise RuntimeError('Invalid QA stage receipt') from None
    require(isinstance(row, dict), 'Invalid QA stage receipt')
    return row


def run_pair(env, sha, *, runner=invoke, authorization=None):
    require(isinstance(sha, str) and re.fullmatch('[0-9a-f]{40}', sha), 'Invalid SHA')
    require(env.get('VERCEL_ENV') == 'qa' and env.get('GITHUB_ACTIONS') == 'true'
            and env.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
            and env.get('GITHUB_REPOSITORY') == 'thanhhaitk01/hdvia'
            and env.get('GITHUB_REF') == 'refs/heads/qa/issue-59-release-gate'
            and env.get('GITHUB_SHA') == sha and env.get('HDVIA_UNIFIED_PREVIEW_SHA') == sha
            and env.get('HDVIA_AUTOMATION_STOP', '0') == '0'
            and env.get('HDVIA_KNOWLEDGE_LEDGER_BACKEND') == 'postgres'
            and env.get('HDVIA_TASK_CHECKPOINT_BACKEND') == 'postgres', 'Isolated exact-revision QA required')
    proof = authorization.owner_technical_receipt() if authorization else {}

    def matches_proof(row):
        return all(type(row.get(key)) is type(value) and row[key] == value for key, value in proof.items())

    clean = dict(env)
    clean.pop(REVISION_ENV, None)
    # Only the explicitly approved, exact-SHA collector may use the existing
    # bounded candidate-reference route. Its task/source/identity gates,
    # source budget, cooldown and publication holds remain in force.
    flags = ('HDVIA_RESEARCH_ADVISORY_SHADOW', 'HDVIA_RESEARCH_ALTERNATE_ENABLED')
    for flag in flags:
        clean.pop(flag, None)
    collector_env = {**clean, **dict.fromkeys(flags, '1')}
    collection = runner('qa.preview_unified_cycle', collector_env)
    require(isinstance(collection, dict) and collection.get('state') == 'CYCLE_REVIEW_REQUIRED'
            and collection.get('target_sha') == sha, 'No confirmed fresh collector receipt')
    require(collection.get('publication_authorized') is False
            and all(type(collection.get(k)) is int and collection[k] == 0 for k in
                    ('published', 'external_ai_calls', 'production_writes', 'quality_gaps_closed')),
            'Unsafe collector receipt')
    require(matches_proof(collection), 'Owner collection receipt mismatch')
    revision = collection.get('handoff_revision')
    require(type(revision) is int and revision > 0, 'No committed handoff revision')
    review = runner('qa.unified_review_feedback', {**clean, REVISION_ENV: str(revision)})
    require(isinstance(review, dict) and review.get('state') == 'INDEPENDENT_REVIEW_REQUIRED'
            and review.get('target_sha') == sha and type(review.get('handoff_revision')) is int
            and review['handoff_revision'] == revision, 'No matching independent review receipt')
    require(review.get('publication_authorized') is False and review.get('all_processes_running') is False
            and all(type(review.get(k)) is int and review[k] == 0 for k in ('quality_gaps_closed', 'score_delta')),
            'Unsafe review receipt')
    for k, maximum in (('executed_tasks', 2),):
        require(type(collection.get(k)) is int and 0 <= collection[k] <= maximum, 'Invalid collector count')
    require(type(review.get('reviewed')) is int and 0 <= review['reviewed'] <= 6
            and type(review.get('actual_answer_retests')) is int
            and 0 <= review['actual_answer_retests'] <= review['reviewed'], 'Invalid review count')
    require(matches_proof(review), 'Owner review receipt mismatch')
    return {**proof, 'state': 'PAIRED_QA_RECEIPTS_CONFIRMED_REVIEW_REQUIRED', 'target_sha': sha,
            'handoff_revision': revision, 'executed_tasks': collection['executed_tasks'],
            'reviewed': review['reviewed'], 'actual_answer_retests': review['actual_answer_retests'],
            'quality_gaps_closed': 0, 'score_delta': 0, 'published': 0,
            'production_writes': 0, 'all_processes_running': False, 'publication_authorized': False}


def main():
    from qa.preview_unified_cycle import require_scope
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    require_scope(os.environ, sha)
    from qa.preview_governance import require_runtime_authorization
    authorization = require_runtime_authorization(os.environ, sha)
    print(json.dumps(run_pair(os.environ, sha, authorization=authorization), ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--diagnostic-child':
        raise SystemExit(diagnostic_child(sys.argv[2]))
    main()
