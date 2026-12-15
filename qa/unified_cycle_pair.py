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


def invoke(module, env):
    # Never print subprocess output on error: provider or database errors may
    # contain configuration details. Only the final JSON receipt is consumed.
    result = subprocess.run([sys.executable, '-m', module], env=env,
                            capture_output=True, text=True, timeout=150, check=False)
    require(result.returncode == 0, 'QA stage failed: ' + module)
    lines = result.stdout.strip().splitlines()
    require(bool(lines) and len(lines[-1]) <= 262144, 'Missing or oversized receipt')
    try:
        row = json.loads(lines[-1])
    except ValueError:
        raise RuntimeError('Invalid QA stage receipt') from None
    require(isinstance(row, dict), 'Invalid QA stage receipt')
    return row


def run_pair(env, sha, *, runner=invoke):
    require(isinstance(sha, str) and re.fullmatch('[0-9a-f]{40}', sha), 'Invalid SHA')
    require(env.get('VERCEL_ENV') == 'qa' and env.get('GITHUB_ACTIONS') == 'true'
            and env.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
            and env.get('GITHUB_REPOSITORY') == 'thanhhaitk01/hdvia'
            and env.get('GITHUB_REF') == 'refs/heads/qa/issue-59-release-gate'
            and env.get('GITHUB_SHA') == sha and env.get('HDVIA_UNIFIED_PREVIEW_SHA') == sha
            and env.get('HDVIA_AUTOMATION_STOP', '0') == '0'
            and env.get('HDVIA_KNOWLEDGE_LEDGER_BACKEND') == 'postgres'
            and env.get('HDVIA_TASK_CHECKPOINT_BACKEND') == 'postgres', 'Isolated exact-revision QA required')
    clean = dict(env)
    clean.pop(REVISION_ENV, None)
    collection = runner('qa.preview_unified_cycle', clean)
    require(isinstance(collection, dict) and collection.get('state') == 'CYCLE_REVIEW_REQUIRED'
            and collection.get('target_sha') == sha, 'No confirmed fresh collector receipt')
    require(collection.get('publication_authorized') is False
            and all(type(collection.get(k)) is int and collection[k] == 0 for k in
                    ('published', 'external_ai_calls', 'production_writes', 'quality_gaps_closed')),
            'Unsafe collector receipt')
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
    return {'state': 'PAIRED_QA_RECEIPTS_CONFIRMED_REVIEW_REQUIRED', 'target_sha': sha,
            'handoff_revision': revision, 'executed_tasks': collection['executed_tasks'],
            'reviewed': review['reviewed'], 'actual_answer_retests': review['actual_answer_retests'],
            'quality_gaps_closed': 0, 'score_delta': 0, 'published': 0,
            'production_writes': 0, 'all_processes_running': False, 'publication_authorized': False}


def main():
    from qa.preview_unified_cycle import require_scope
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    require_scope(os.environ, sha)
    print(json.dumps(run_pair(os.environ, sha), ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
