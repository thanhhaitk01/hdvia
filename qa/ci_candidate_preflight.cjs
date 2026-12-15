// Read-only advisory gate. Run from a trusted controller, NOT candidate code.
// Raw GitHub REST metadata, fully paginated; re-read current head before use.
// CI eligibility is never a secret or publication authorization.
const required = [449817635,448039638,448069274,441662813,448062783,444175681,443828172,447854068,434404052,441598555,444225412,439112356,443877150,446454020];
function evaluateCandidate(pr, runs, observedHead, stopped=false) {
  const repo="thanhhaitk01/hdvia", branch="qa/issue-59-release-gate", sha=pr?.head?.sha;
  const hold=(reason, extra={})=>({state:"HOLD",reason,sha:sha??null,secret_access_authorized:false, ...extra});
  if(stopped!==false) return hold("STOPPED");
  if(pr?.number!==62 || pr?.state!=="open" || pr?.draft!==true || pr?.base?.ref!=="main" || pr?.base?.repo?.full_name!==repo || pr?.head?.repo?.full_name!==repo || pr?.head?.ref!==branch || !/^[a-f0-9]{40}$/.test(sha??"") || observedHead!==sha) return hold("PR_OR_HEAD_MISMATCH");
  if(!Array.isArray(runs)) return hold("MISSING_RUN_DATA");
  let missing=[], unsuccessful=[], passed=[];
  for(const id of required) {
    const rows=runs.filter(r=>r.workflow_id===id && r.event==="pull_request" && r.head_sha===sha && r.head_branch===branch && r.repository?.full_name===repo && r.head_repository?.full_name===repo && r.pull_requests?.some(p=>p.number===62 && p.head?.sha===sha));
    if(!rows.length){missing.push(id);continue;}
    if(rows.some(r=>!Number.isSafeInteger(r.run_number)||!Number.isSafeInteger(r.run_attempt)||!Number.isSafeInteger(r.id))) return hold("INVALID_RUN_IDENTITY",{workflow_id:id});
    rows.sort((a,b)=>b.run_number-a.run_number||b.run_attempt-a.run_attempt);
    const a=rows[0], b=rows[1];
    if(b && a.run_number===b.run_number && a.run_attempt===b.run_attempt) return hold("AMBIGUOUS_RUN",{workflow_id:id});
    if(a.status!=="completed" || a.conclusion!=="success") unsuccessful.push({workflow_id:id,run_id:a.id,status:a.status,conclusion:a.conclusion});
    else passed.push({workflow_id:id,run_id:a.id});
  }
  if(missing.length||unsuccessful.length) return hold("CI_INCOMPLETE",{missing,unsuccessful,passed});
  return {state:"CI_ELIGIBLE_FOR_ISOLATED_REVIEW",sha,passed,secret_access_authorized:false,publication_authorized:false,production_writes_authorized:false};
}
module.exports = {evaluateCandidate,required};
