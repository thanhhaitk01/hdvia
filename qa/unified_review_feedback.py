"""Independent QA review of candidate handoff; never a publication decision.

The caller must run in an isolated exact-commit QA job. Existing answer retest
and socket guard are reused, not replaced by a synthetic answer/scoring path.
Read current completion before and after each retest. Store only review
metadata in a separate QA checkpoint; never change the knowledge or task ledger.
"""
from __future__ import annotations
import hashlib
import json
import re

MAX_REVIEWS = 6
MAX_BACKLOG = 24
REVIEW_KEY = 'unified-preview:independent-answer-review'
HANDOFF_KEY = 'unified-preview:catalog-rotation'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False,
                        separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def current_review(completion, identity):
    row = completion.pending_quality_review(identity)
    if row is None:
        return None
    require(isinstance(row, dict), 'Invalid completion receipt')
    for field in ('task_id', 'entity_id', 'topic_id', 'question', 'domain'):
        require(row.get(field) == identity.get(field), 'Completion scope changed')
    require((row.get('required_claim_scopes') or []) == (identity.get('required_claim_scopes') or []), 'Claim scope changed')
    require(row.get('review_only') is True and all(row.get(k) is False for k in
            ('execution_authorized', 'source_read_authorized', 'publication_authorized', 'quality_gap_closed')), 'Review grants are unsafe')
    require(all(isinstance(row.get(k), str) and 0 < len(row[k]) <= 200 for k in
            ('completion_id','record_id','next_action')), 'Missing review identity')
    return row


def editorial_diagnostic(row, identity, *, reference_lookup=None, metadata_lookup=None):
    """Read an exact retained reference, never turn metadata into a fact or grant."""
    actions = {
        'REVIEW_EXACT_CANDIDATE': 'IDENTITY_AND_FULL_EVIDENCE_REVIEW',
        'REVIEW_MISSING_EVIDENCE': 'EXACT_EVIDENCE_REQUIRED',
        'REVIEW_PUBLICATION_HOLD': 'EDITORIAL_PUBLICATION_DECISION_REQUIRED',
        'REVIEW_PUBLICATION_AND_SYNC': 'PUBLICATION_AND_CONSUMER_SYNC_REQUIRED',
        'REVIEW_MISSING_SCOPE': 'REMAINING_CLAIM_SCOPE_REQUIRED',
        'REVIEW_LEGACY_COMPLETION': 'CURRENT_EVIDENCE_RECONCILIATION_REQUIRED',
    }
    result = {'editorial_action': actions.get(row['next_action'], 'MANUAL_REVIEW_REQUIRED'),
              'reference_state': 'NO_EXACT_REFERENCE_LOCATOR',
              'identity_verified': False, 'claim_verified': False,
              'source_access_granted': False, 'publication_authorized': False}
    metadata_ids=row.get('official_metadata_evidence_ids') or []
    if metadata_ids:
        if metadata_lookup is None:
            result['official_metadata_state']='HOLD_METADATA_LOOKUP_REQUIRED'
        else:
            from official_authority_review import verify_scoped_candidate_evidence
            metadata=verify_scoped_candidate_evidence(identity,metadata_ids,metadata_lookup)
            result['official_metadata_state']=metadata['state']
            result['official_metadata_count']=metadata['count']
    locator = row.get('reference_review_locator')
    if locator is None:
        return result
    require(isinstance(locator, dict) and all(locator.get(k) == identity.get(k)
            for k in ('task_id','entity_id','question','domain')), 'Reference locator scope changed')
    rev = locator.get('revision')
    require(type(rev) is int and 0 < rev < 10**16
            and locator.get('source_url') == 'https://vi.wikipedia.org/w/index.php?oldid='+str(rev),
            'Invalid exact reference locator')
    result.update(reference_revision=rev, reference_state='EXACT_REFERENCE_LOOKUP_REQUIRED')
    if reference_lookup is None:
        return result
    receipt = reference_lookup(identity, rev)
    if receipt is None:
        result['reference_state'] = 'HOLD_MISSING_DURABLE_REFERENCE'
        return result
    require(isinstance(receipt, dict) and all(receipt.get(k) == locator.get(k)
            for k in ('task_id','entity_id','question','domain','revision','source_url'))
            and receipt.get('subject') == identity.get('entity')
            and receipt.get('reference_only') is True
            and all(receipt.get(k) is False for k in ('identity_verified','claim_verified','publication_authorized')),
            'Reference receipt scope or authority changed')
    tasks = receipt.get('reference_tasks')
    require(isinstance(tasks, list) and len(tasks) <= 64, 'Invalid retained source tasks')
    for task in tasks:
        require(isinstance(task, dict) and task.get('parent_task_id') == identity['task_id']
                and all(task.get(k)==identity.get(k) for k in ('entity_id','question','domain'))
                and task.get('status') == 'HOLD_SOURCE_ACCESS_REVIEW'
                and all(task.get(k) is False for k in ('collected','claim_verified',
                    'independence_verified','publication_authorized','automatic_collection')),
                'Reference task authority changed')
    result.update(reference_state='EXACT_REFERENCE_METADATA_CONFIRMED_NOT_VERIFIED',
                  reference_receipt_sha256=digest(receipt), held_source_tasks=len(tasks))
    return result


def review_handoff(handoff, completion, engine, *, lookup, sha, rotation=0,
                   retest=None, offline=None, reference_lookup=None, held_identities=(), held_rotation=0,
                   metadata_lookup=None):
    require(isinstance(sha, str) and re.fullmatch('[0-9a-f]{40}', sha), 'Invalid SHA')
    require(isinstance(handoff, dict) and handoff.get('target_sha') == sha
            and handoff.get('publication_authorized') is False, 'Invalid handoff scope')
    identities = handoff.get('review_identities')
    require(isinstance(identities, list) and len(identities) <= MAX_BACKLOG, 'Invalid review backlog')
    require(type(rotation) is int and rotation >= 0, 'Invalid rotation')
    ids = set()
    for identity in identities:
        tid = identity.get('task_id') if isinstance(identity, dict) else None
        require(isinstance(tid, str) and 0 < len(tid) <= 200 and tid not in ids, 'Invalid task identity')
        ids.add(tid)
    if retest is None:
        from qa.completed_research_answer_review import retest
    if offline is None:
        from selfqa_feedback_loop import offline
    # Rotate all identities, including held ones; do not let ready items starve holds.
    ordered = sorted(identities, key=lambda r:r['task_id'])
    offset = rotation % len(ordered) if ordered else 0
    # Reserve a bounded slot for an existing unresolved editorial hold.
    # Re-read the exact current completion, never reuse its previous diagnosis.
    require(isinstance(held_identities,(list,tuple)) and type(held_rotation) is int
            and held_rotation>=0,'Invalid held rotation')
    held=sorted(held_identities,key=lambda r:r['task_id'])
    held_ids=[r['task_id'] for r in held]
    require(len(held_ids)==len(set(held_ids)) and not ids.intersection(held_ids),
            'Overlapping held identities')
    held_window=([held[held_rotation%len(held)]] if held else [])
    active_window=(ordered[offset:] + ordered[:offset])[:MAX_REVIEWS-len(held_window)]
    window=active_window+held_window
    output = []
    for identity in window:
        row = current_review(completion, identity)
        item = {'task_id':identity['task_id'], 'state':'HOLD_MISSING_CURRENT_COMPLETION',
                'actual_answer_retested':False, 'quality_gap_closed':False,
                'publication_authorized':False, 'execution_authorized':False,
                'source_read_authorized':False, 'review_only':True}
        if row is None:
            output.append(item); continue
        item.update(completion_id=row['completion_id'], record_id=row['record_id'],
                    receipt_sha256=digest(row))
        if row['next_action'] != 'RETEST_EXACT_PUBLISHED_ANSWER':
            diagnostic = editorial_diagnostic(row, identity, reference_lookup=reference_lookup,
                                             metadata_lookup=metadata_lookup)
            after = current_review(completion, identity)
            if after is None or digest(after) != item['receipt_sha256']:
                item.update(state='HOLD_COMPLETION_CHANGED_DURING_REVIEW')
            else:
                item.update(state='HOLD_RESEARCH_OR_EDITORIAL_REVIEW',
                            next_action=row['next_action'], editorial=diagnostic)
            output.append(item); continue
        with offline():
            result = retest(row, engine, lookup=lookup)
        require(isinstance(result, dict) and all(result.get(k)==row[k] for k in
                ('completion_id','record_id','task_id')), 'Retest identity mismatch')
        require(result.get('quality_gap_closed') is False and result.get('publication_authorized') is False
                and type(result.get('actual_answer_retested')) is bool, 'Unsafe retest result')
        state = result.get('state')
        require(isinstance(state, str) and 0 < len(state) <= 100, 'Invalid retest state')
        after = current_review(completion, identity)
        if after is None or digest(after) != item['receipt_sha256']:
            item.update(state='HOLD_COMPLETION_CHANGED_DURING_RETEST',
                        actual_answer_retested=result['actual_answer_retested'])
        else:
            item.update(state=state, actual_answer_retested=result['actual_answer_retested'])
            # Only diagnostic metadata, never answer text or new knowledge.
            for key in ('knowledge_id','revision','answer_sha256','exact_revision_delivered',
                        'revision_unchanged','contract_pass','scope_review'):
                if key in result: item[key]=result[key]
        output.append(item)
    return {'target_sha':sha,'state':'INDEPENDENT_REVIEW_REQUIRED','rotation':rotation+len(active_window),
            'held_rotation':held_rotation+len(held_window),'editorial_holds_rechecked':len(held_window),
            'reviewed':len(output),'actual_answer_retests':sum(r['actual_answer_retested'] for r in output),
            'rows':output,'quality_gaps_closed':0,'score_delta':0,'publication_authorized':False,
            'all_processes_running':False}


def run_independent_cycle(store, completion, engine, *, lookup, sha, env,
                          retest=None, offline=None, expected_handoff_revision=None,
                          reference_lookup=None, metadata_lookup=None, authorization=None):
    """Separate QA checkpoint CAS; no automatic research execution or new grant."""
    require(env.get('VERCEL_ENV')=='qa' and env.get('GITHUB_ACTIONS')=='true'
            and env.get('GITHUB_REPOSITORY')=='thanhhaitk01/hdvia'
            and env.get('GITHUB_REF')=='refs/heads/qa/issue-59-release-gate'
            and env.get('GITHUB_EVENT_NAME')=='workflow_dispatch'
            and env.get('GITHUB_SHA')==sha and env.get('HDVIA_UNIFIED_PREVIEW_SHA')==sha
            and env.get('HDVIA_AUTOMATION_STOP','0')=='0'
            and env.get('HDVIA_KNOWLEDGE_LEDGER_BACKEND')=='postgres'
            and env.get('HDVIA_TASK_CHECKPOINT_BACKEND')=='postgres', 'Explicit isolated QA required')
    # Use the collector’s same lock key so its handoff cannot advance mid-review.
    with store.catalog_execution_guard(HANDOFF_KEY) as acquired:
        if not acquired: return {'state':'BUSY','publication_authorized':False,'quality_gaps_closed':0}
        cp=store.current(HANDOFF_KEY)
        require(isinstance(cp,dict) and cp.get('task_key')==HANDOFF_KEY and type(cp.get('revision')) is int
                and cp['revision']>0 and isinstance(cp.get('payload'),dict), 'Missing durable handoff')
        require(cp['payload'].get('target_sha')==sha, 'Stale handoff')
        if expected_handoff_revision is not None:
            require(type(expected_handoff_revision) is int and expected_handoff_revision > 0
                    and cp['revision'] == expected_handoff_revision, 'Handoff revision differs from collector receipt')
        prior=store.current(REVIEW_KEY)
        rotation=0
        held_rotation=0
        carried_over=False
        if prior is not None:
            require(prior.get('task_key')==REVIEW_KEY and type(prior.get('revision')) is int and prior['revision']>0
                    and isinstance(prior.get('payload'),dict),
                    'Review checkpoint requires revision reconciliation')
            if prior['payload'].get('target_sha') != sha:
                # Only the existing one-time transition contract may bridge
                # this exact historical revision. Start a fresh review; the
                # old review is not current evidence and grants no execution.
                from qa.checkpoint_transition import permits_fresh_review
                require(permits_fresh_review(store, cp, prior),
                        'Review checkpoint requires revision reconciliation')
                require(prior['payload'].get('state')=='INDEPENDENT_REVIEW_REQUIRED'
                        and prior['payload'].get('publication_authorized') is False
                        and type(prior['payload'].get('quality_gaps_closed')) is int
                        and prior['payload']['quality_gaps_closed']==0,
                        'Unsafe historical review')
                carried_over=True
            else:
                rotation=prior['payload'].get('rotation')
                held_rotation=prior['payload'].get('held_rotation',0)
        if authorization is not None:
            from qa.preview_governance import claim_execution, require_checkpoint_scope
            require_checkpoint_scope(store, authorization)
            claim_execution(store, authorization, stage="reviewer")
        from qa.editorial_hold_queue import read_holds
        handoff=cp['payload'].get('learning_handoff')
        require(isinstance(handoff,dict),'Missing learning handoff')
        holds=read_holds(store,handoff.get('editorial_hold_ids',[]),sha)
        report=review_handoff(handoff, completion, engine,
                             lookup=lookup, sha=sha, rotation=rotation, retest=retest, offline=offline,
                             reference_lookup=reference_lookup,
                             held_identities=[row['identity'] for row in holds.values()],
                             held_rotation=held_rotation,metadata_lookup=metadata_lookup)
        if carried_over:
            # Each retained parent must be independently re-read at the new
            # revision. A changed or unavailable completion stops the handoff.
            historical = {row['task_id']: row['receipt_sha256']
                          for row in prior['payload']['rows']}
            fresh = {row['task_id']: row.get('receipt_sha256')
                     for row in report['rows']
                     if row['state'] == 'HOLD_RESEARCH_OR_EDITORIAL_REVIEW'}
            require(len(historical) == 2 and fresh == historical,
                    'Carried completion changed during independent review')
        current=store.current(HANDOFF_KEY)
        require(current==cp,'Handoff advanced during review; retry against current checkpoint')
        report['handoff_revision']=cp['revision']
        from hdvia_evolution_control import preview_recovery_plan
        report['evolution_recovery_feedback']=preview_recovery_plan(sha,report['rows'])
        from qa.recovery_preflight import prepare_held_recovery
        report['held_recovery_preflight']=prepare_held_recovery(
            holds,report['rows'],completion,sha=sha)
        if authorization is not None:
            from qa.preview_governance import require_runtime_authorization
            from qa.preview_security_gate import require_clearance
            require(require_runtime_authorization(env, sha) == authorization, "QA review approval changed")
            require_clearance(env, sha)
            report["governance_approval_digest"] = authorization.approval_digest
            report.update(authorization.owner_technical_receipt())
        status=store.append(REVIEW_KEY,report,expected_revision=prior['revision'] if prior else 0)
        require(status=='COMMITTED','Independent QA checkpoint not confirmed')
        return report


def snapshot_retest(row, engine, *, ledger, retest, offline, scope_var, store=None, sha=None,
                    clean_genesis_epoch=None):
    """Freeze the exact shared ledger before blocking network, recheck after.

    The actual answer uses knowledge_layer's request-scoped ledger view.
    Do not patch the process-wide backend or read the database under offline().
    A changed snapshot invalidates the retest, even if the target still exists.
    """
    def snapshot():
        raw = ledger.snapshot()
        require(isinstance(raw, tuple) and len(raw) <= 10000, 'Invalid shared snapshot')
        if not raw:
            # Legacy review still requires a nonempty published inventory.
            # Only an explicitly identified, verified empty QA genesis may
            # provide a baseline. Never infer readiness from an empty list.
            require(clean_genesis_epoch is not None and store is not None,
                    'Invalid shared snapshot')
            from pathlib import Path
            from qa.preview_unified_preflight import inspect_clean_foundation
            preflight = inspect_clean_foundation(Path(__file__).resolve().parents[1],
                                                 ledger, expected_epoch=clean_genesis_epoch)
            require(preflight['ledger_preflight_pass'], 'Unverified empty genesis')
        require(all(isinstance(v, str) for v in raw) and sum(map(len, raw)) <= 32_000_000,
                'Invalid shared snapshot size')
        claims = {}
        for value in raw:
            record = json.loads(value)
            kid = record.get('knowledge_id') if isinstance(record, dict) else None
            require(isinstance(kid, str) and kid and kid not in claims
                    and type(record.get('revision')) is int and record['revision'] > 0,
                    'Invalid snapshot identity')
            claims[kid] = value
        return raw, claims
    before, claims = snapshot()
    if clean_genesis_epoch is not None:
        require(not before, 'Clean genesis baseline must be empty')
    def lookup(kid):
        return json.loads(claims[kid]) if kid in claims else None
    from contextlib import nullcontext
    from qa.frozen_answer_scope import dispatch_snapshot, manual_scope
    require((store is None)==(sha is None), 'Manual answer scope requires store and revision')
    decoded={kid:json.loads(value) for kid,value in claims.items()}
    dispatches=dispatch_snapshot(store,decoded) if store is not None else {}
    scope=manual_scope(sha,decoded,dispatches) if store is not None else nullcontext()
    token = scope_var.set([(None, before)])
    try:
        with scope, offline():
            result = retest(row, engine, lookup=lookup)
    finally:
        scope_var.reset(token)
    after, _ = snapshot()
    dispatch_changed = store is not None and dispatch_snapshot(store,decoded)!=dispatches
    require(isinstance(result, dict), 'Invalid frozen retest receipt')
    if before != after or dispatch_changed:
        return {**result, 'state':'HOLD_LEDGER_CHANGED_DURING_RETEST',
                'revision_unchanged':False,'exact_revision_delivered':False,
                'contract_pass':False,'scope_review':'STALE_SNAPSHOT'}
    return result


def main():
    """Explicit manual QA entry point; never called by Production or Cron."""
    import os
    import subprocess
    from pathlib import Path
    from qa.preview_unified_cycle import require_scope
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    require_scope(os.environ,sha)
    from qa.preview_security_gate import require_clearance
    from qa.preview_governance import require_runtime_authorization
    approval = require_runtime_authorization(os.environ, sha)
    require_clearance(os.environ, sha)
    from knowledge_ledger import configured_postgres
    from task_checkpoint_store import configured_task_checkpoints
    from qa.preview_unified_preflight import inspect_worker,require_worker_permissions
    from research_completion_ledger import ResearchCompletionLedger
    from memory_brain import MemoryBrain
    from conversation_engine import ConversationIntelligenceEngine
    root=Path(__file__).resolve().parents[1]
    ledger=configured_postgres()
    store=configured_task_checkpoints()
    require_worker_permissions(ledger, expected_role=approval.worker_role)
    require(inspect_worker(root,ledger,store,sha)["ledger_preflight_pass"], "Shared ledger preflight failed")
    expected=os.environ.get('HDVIA_EXPECTED_HANDOFF_REVISION')
    if approval.checkpoint_fingerprint is not None:
        require(expected is not None, 'Owner technical review requires exact handoff revision')
    if expected is not None:
        require(re.fullmatch('[1-9][0-9]{0,9}',expected), 'Invalid expected handoff revision')
        expected=int(expected)
    from contextlib import nullcontext
    from knowledge_layer import _request_ledger
    from qa.completed_research_answer_review import retest
    from selfqa_feedback_loop import offline
    def frozen_retest(row, engine, *, lookup):
        return snapshot_retest(row, engine, ledger=ledger, retest=retest,
                               offline=offline, scope_var=_request_ledger,
                               store=store, sha=sha)
    # The exact metadata lookup uses the existing immutable QA checkpoint,
    # outside the offline actual-answer transport. It cannot fetch a source.
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(prefix="hdvia-editorial-qa-") as tmp:
        memory=MemoryBrain(root,runtime_root=Path(tmp))
        from research_evidence_ledger import ResearchEvidenceLedger
        evidence=ResearchEvidenceLedger(Path(tmp))
        report=run_independent_cycle(store,ResearchCompletionLedger(root),
                 ConversationIntelligenceEngine(),lookup=ledger.current,sha=sha,env=os.environ,
                 retest=frozen_retest,offline=nullcontext,expected_handoff_revision=expected,
                 reference_lookup=memory.get_shared_reference_review,
                 metadata_lookup=evidence.get_shared,authorization=approval)
    print(json.dumps(report,ensure_ascii=False,sort_keys=True))


if __name__ == '__main__':
    main()
