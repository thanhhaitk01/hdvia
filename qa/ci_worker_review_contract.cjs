// Data-only boundary, not authorization. Execute from trusted controller code.
const {required}=require("./ci_candidate_preflight.cjs");
function buildReviewRequest({ci,observedHead,workerSha,approvedWorkerSha,stopped=true}={}){
 const flags={secret_access_authorized:false,publication_authorized:false,production_writes_authorized:false,execution_authorized:false};
 const hold=reason=>({state:"HOLD",reason,...flags});
 const sha=v=>typeof v==="string"&&/^[0-9a-f]{40}$/.test(v);
 if(stopped!==false)return hold("STOPPED");
 if(!sha(workerSha)||workerSha!==approvedWorkerSha)return hold("TRUSTED_WORKER_NOT_CONFIRMED");
 if(!sha(observedHead)||ci?.state!=="CI_ELIGIBLE_FOR_ISOLATED_REVIEW"||ci.sha!==observedHead||ci.secret_access_authorized!==false||ci.publication_authorized!==false||ci.production_writes_authorized!==false)return hold("CI_RECEIPT_INVALID");
 if(!Array.isArray(ci.passed)||ci.passed.length!==required.length)return hold("CI_INVENTORY_INVALID");
 const ids=new Set(),runs=new Set();
 for(const row of ci.passed){
   if(!required.includes(row?.workflow_id)||ids.has(row.workflow_id)||!Number.isSafeInteger(row.run_id)||row.run_id<=0||runs.has(row.run_id))return hold("CI_INVENTORY_INVALID");
   ids.add(row.workflow_id);runs.add(row.run_id);
 }
 // Never pass candidate file paths, code, commands, URLs, credentials or tasks.
 return {state:"REVIEW_REQUEST_ONLY",candidate_sha:observedHead,worker_sha:workerSha,
   workflow_run_ids:ci.passed.slice().sort((a,b)=>a.workflow_id-b.workflow_id).map(({workflow_id,run_id})=>({workflow_id,run_id})),
   max_tasks:2,source_policy:"WORKER_OWN_APPROVED_CATALOG",...flags};
}
function assessReviewResult(request, receipt){
 const hold=reason=>({state:"HOLD",reason,publication_authorized:false,production_writes_authorized:false});
 if(request?.state!=="REVIEW_REQUEST_ONLY"||request.execution_authorized!==false||request.max_tasks!==2)return hold("REQUEST_INVALID");
 if(receipt?.state!=="PAIRED_QA_RECEIPTS_CONFIRMED_REVIEW_REQUIRED"||receipt.target_sha!==request.worker_sha||receipt.publication_authorized!==false||receipt.all_processes_running!==false)return hold("WORKER_RECEIPT_INVALID");
 if(!["quality_gaps_closed","score_delta","published","production_writes"].every(k=>receipt[k]===0))return hold("UNEXPECTED_WORKER_EFFECT");
 const n=(v,min,max)=>Number.isSafeInteger(v)&&v>=min&&v<=max;
 if(!n(receipt.handoff_revision,1,Number.MAX_SAFE_INTEGER)||!n(receipt.executed_tasks,0,2)||!n(receipt.reviewed,0,6)||!n(receipt.actual_answer_retests,0,receipt.reviewed))return hold("WORKER_RECEIPT_INVALID");
 return {state:receipt.executed_tasks>0&&receipt.actual_answer_retests>0?"CYCLE_RECEIPT_REVIEW_REQUIRED":"NO_FULL_CYCLE_EVIDENCE",candidate_sha:request.candidate_sha,worker_sha:request.worker_sha,handoff_revision:receipt.handoff_revision,executed_tasks:receipt.executed_tasks,actual_answer_retests:receipt.actual_answer_retests,publication_authorized:false,production_writes_authorized:false,formal_acceptance:false};
}
module.exports={buildReviewRequest,assessReviewResult};
