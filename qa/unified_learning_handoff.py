"""Candidate-only handoff for the exact-revision isolated Preview worker.
No fetch, publication, account changes, QA score changes or new execution grants.
Receipts are metadata; an answer retest must use the independent QA transport.
"""
import hashlib
import json
import re

SCOPE = ('task_id','entity_id','candidate_id','domain','question','question_id','topic_id',
         'related_entity_id','parent_task_id','national_scope_id','required_claim_scopes',
         'entity','place','identity_resolution_status','curator_approved_for_publication',
         'recognition_gap_key')
PERMISSIONS = ('execution_authorized','source_read_authorized','curator_approved_for_publication','publication_authorized')
MAX_REVIEW = 24
MAX_CHILDREN = 6  # Two catalog parents, at most three adaptive children each.


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _int(v, cap):
    return type(v) is int and 0 <= v <= cap


def _key(tid):
    _require(isinstance(tid,str) and 0 < len(tid) <= 200,'Invalid task identity')
    return 'research-task:' + hashlib.sha256(tid.encode('utf8')).hexdigest()


def _digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()).hexdigest()


def _validate_scope(row):
    _require(isinstance(row,dict),'Invalid task')
    _key(row.get('task_id'))
    _require(isinstance(row.get('question'),str) and 0 < len(row['question']) <= 2500,'Invalid question scope')


def _read_checkpoint(store, task):
    key=_key(task['task_id'])
    cp=store.current(key)
    _require(isinstance(cp,dict) and cp.get('task_key')==key and type(cp.get('revision')) is int and cp['revision']>0,'Missing durable followup')
    row=cp.get('payload')
    _validate_scope(row)
    _require(all(task.get(k)==row.get(k) for k in SCOPE),'Followup scope changed')
    # Current state may become more restrictive, but never more permissive.
    _require(all(row.get(k) is not True or task.get(k) is True for k in PERMISSIONS),'Followup authority widened')
    _require(task.get('review_only') is not True or row.get('review_only') is True,'Review hold removed')
    _require(task.get('publication_policy')!='REVIEW_REQUIRED' or row.get('publication_policy')=='REVIEW_REQUIRED','Publication hold removed')
    _require(row.get('publication_authorized') is not True and row.get('curator_approved_for_publication') is not True,'Unexpected publication authority')
    return {'task_id':row['task_id'],'revision':cp['revision'],'scope_sha256':_digest({k:row.get(k) for k in SCOPE}),
            'execution_held': row.get('review_only') is True or row.get('execution_authorized') is False or row.get('source_read_authorized') is False}


def handoff(selected, result, store, completion, *, sha, prior=None):
    """Re-read durable children and current review receipts before cursor advances.
    A prior report supplies identities only, never authority or review evidence.
    Keep review backlog bounded and fail closed on overflow instead of dropping it.
    """
    _require(isinstance(sha,str) and re.fullmatch('[0-9a-f]{40}',sha),'Invalid revision')
    _require(isinstance(selected,list) and len(selected)<=2,'Selection budget exceeded')
    _require(isinstance(result,dict),'Invalid execution result')
    for task in selected: _validate_scope(task)
    ids=[t['task_id'] for t in selected]
    _require(len(ids)==len(set(ids)),'Duplicate selected task')
    if selected:
        _require(result.get('ok') is True,'Execution not confirmed')
        for k in ('promoted_claims','verified_claims'):
            _require(type(result.get(k)) is int and result[k]==0,'Candidate-only contract violated')
        _require(_int(result.get('executed_tasks'),len(selected)),'Invalid execution count')
        _require(_int(result.get('durably_queued_followups'),200),'Invalid followup count')
    children=result.get('next_tasks',[])
    _require(isinstance(children,list) and len(children)<=MAX_CHILDREN,'Followup budget exceeded')
    _require(result.get('next_research_tasks',0)==len(children),'Followup count mismatch')
    _require(result.get('durably_queued_followups',0)==len(children),'Incomplete durable child handoff')
    receipts=[]
    for child in children:
        _validate_scope(child)
        _require(child.get('parent_task_id') in ids,'Child has no selected parent')
        receipts.append(_read_checkpoint(store,child))
    _require(len({r['task_id'] for r in receipts})==len(receipts),'Duplicate child')
    # Re-read all bounded retained quality identities; never copy prior consumer evidence.
    if prior is None: prior={}
    _require(isinstance(prior,dict),'Invalid prior checkpoint')
    _require(not prior or prior.get('target_sha')==sha,'Prior handoff belongs to another revision')
    saved=prior.get('review_identities',[])
    _require(isinstance(saved,list) and len(saved)<=MAX_REVIEW,'Review backlog exceeds limit')
    candidates={}
    for task in [*saved,*selected]:
        _validate_scope(task)
        identity={k:task.get(k) for k in SCOPE}
        tid=identity['task_id']
        _require(tid not in candidates or candidates[tid]==identity,'Conflicting retained identity')
        candidates[tid]=identity
    pending=[]; retained=[]; pending_ids=set()
    for identity in candidates.values():
        current=completion.pending_quality_review(identity)
        if current is None:
            # Retain previously queued identities until independent review explicitly reconciles them.
            if any(t['task_id']==identity['task_id'] for t in saved): retained.append(identity)
            continue
        _require(isinstance(current,dict) and current.get('task_id')==identity['task_id'] and all(current.get(k)==identity.get(k) for k in ('entity_id','topic_id','domain','question')) and (current.get('required_claim_scopes') or [])==(identity.get('required_claim_scopes') or []),'Review identity mismatch')
        _require(current.get('review_only') is True and all(current.get(k) is False for k in ('execution_authorized','source_read_authorized','publication_authorized','quality_gap_closed')),'Unsafe quality receipt')
        cid=current.get('completion_id')
        _require(isinstance(cid,str) and bool(cid) and cid not in pending_ids,'Invalid completion identity')
        pending_ids.add(cid)
        pending.append({'completion_id':cid,'task_id':identity['task_id'],'next_action':current.get('next_action'),'record_id':current.get('record_id')})
        retained.append(identity)
    _require(len(retained)<=MAX_REVIEW,'Review backlog full; independent review required')
    return {'target_sha':sha,'state':'HANDOFF_REVIEW_REQUIRED','followup_receipts':receipts,
            'review_identities':retained,'pending_reviews':pending,'unresolved_reviews':len(retained),
            'source_calls':0,'publication_authorized':False,'quality_gaps_closed':0,
            'actual_answer_retests':0,'all_processes_running':False}


def reconcile_catalog_children(store, parents, *, prior_receipts=()):
    """Recover durable supervised descendants across worker restarts.

    The parent identities must come from the current catalog handoff, never
    a caller-provided source request. Reconcile the existing task inventory;
    do not generate new questions, grant source access or call a provider.
    """
    _require(isinstance(parents,list) and len(parents)<=MAX_REVIEW+2,
             'Invalid parent inventory')
    parent_index={}
    for parent in parents:
        _validate_scope(parent)
        _require(parent.get('identity_resolution_status')=='UNRESOLVED'
                 and parent.get('curator_approved_for_publication') is False
                 and isinstance(parent.get('recognition_gap_key'),str)
                 and parent['recognition_gap_key'].startswith('gap:')
                 and parent.get('question_id')==parent['recognition_gap_key'],
                 'Invalid supervised catalog parent')
        tid=parent['task_id']
        _require(tid not in parent_index or all(parent.get(k)==parent_index[tid].get(k)
                 for k in SCOPE),'Conflicting catalog parent')
        parent_index[tid]=parent
    _require(isinstance(prior_receipts,(list,tuple)) and len(prior_receipts)<=5000,
             'Invalid retained child receipts')
    if not parent_index:
        _require(not prior_receipts,'Retained children have no parent')
        return []
    receipts={}
    for cp in store.research_tasks():
        row=cp.get('payload')
        _require(isinstance(row,dict),'Invalid durable task')
        pid=row.get('parent_task_id')
        if pid not in parent_index:
            continue
        parent=parent_index[pid]
        _validate_scope(row)
        _require(cp.get('task_key')==_key(row['task_id'])
                 and type(cp.get('revision')) is int and cp['revision']>0,
                 'Invalid durable child checkpoint')
        _require(row.get('entity_id')==parent.get('entity_id')
                 and row.get('candidate_id')==parent.get('candidate_id')
                 and row.get('identity_resolution_status')==parent.get('identity_resolution_status'),
                 'Child identity changed')
        _require(row.get('review_lane') is True and row.get('review_source_allowlist')==['wikipedia']
                 and row.get('review_only') is True
                 and all(row.get(k) is False for k in PERMISSIONS)
                 and row.get('publication_policy')=='REVIEW_REQUIRED',
                 'Unsafe retained catalog child')
        tid=row['task_id']
        _require(tid not in receipts,'Duplicate durable child')
        receipts[tid]={'task_id':tid,'parent_task_id':pid,'revision':cp['revision'],
                       'scope_sha256':_digest({k:row.get(k) for k in SCOPE}),
                       'execution_held':True}
    _require(len(receipts)<=5000,'Retained child inventory exceeds QA limit')
    for receipt in prior_receipts:
        _require(isinstance(receipt,dict) and receipt.get('parent_task_id') in parent_index
                 and receipt.get('execution_held') is True,'Invalid retained child receipt')
        current=receipts.get(receipt.get('task_id'))
        _require(current is not None and current['parent_task_id']==receipt['parent_task_id']
                 and current['scope_sha256']==receipt.get('scope_sha256')
                 and type(receipt.get('revision')) is int
                 and current['revision']>=receipt['revision'],
                 'Missing or changed retained child')
    return sorted(receipts.values(),key=lambda row:row['task_id'])


def process_inventory(routes):
    """Report the original IDs; inventory is never proof of execution."""
    _require(isinstance(routes,dict) and set(routes)=={f'{i:02}' for i in range(1,29)},'Missing or extra process IDs')
    return [{'id':i,'route':routes[i][0],'trigger':routes[i][1],
             'scope':routes[i][2],'acceptance':'NOT_VERIFIED'} for i in sorted(routes)]
