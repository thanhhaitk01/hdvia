// Advisory-only controller. Install and execute from an independently trusted revision.
// No database, secrets, workflow dispatch, deployment or writes.
const REPO="thanhhaitk01/hdvia", BRANCH="qa/issue-59-release-gate";
const {evaluateCandidate}=require("./ci_candidate_preflight.cjs");
async function runController({read, evaluate, stopped=false}){
  const fail=(reason)=>({state:"HOLD",reason,secret_access_authorized:false,publication_authorized:false,production_writes_authorized:false});
  if(stopped!==false)return fail("STOPPED");
  if(typeof read!=="function"||typeof evaluate!=="function")return fail("INVALID_CONTROLLER");
  try {
    const pr=await read("/repos/"+REPO+"/pulls/62");
    const sha=pr?.head?.sha;
    if(!/^[a-f0-9]{40}$/.test(sha??"")||pr?.number!==62||pr?.draft!==true||pr?.state!=="open"||pr?.base?.ref!=="main"||pr?.base?.repo?.full_name!==REPO||pr?.head?.repo?.full_name!==REPO||pr?.head?.ref!==BRANCH)return fail("PR_OR_HEAD_MISMATCH");
    const branchPath="/repos/"+REPO+"/git/ref/heads/"+BRANCH;
    const before=await read(branchPath);
    if(before?.ref!=="refs/heads/"+BRANCH||before?.object?.sha!==sha)return fail("HEAD_CHANGED");
    const runs=[], seen=new Set(); let expected=null, finished=false;
    for(let page=1;page<=10;page++){
      const row=await read("/repos/"+REPO+"/actions/runs?event=pull_request&head_sha="+sha+"&per_page=100&page="+page);
      if(!Array.isArray(row?.workflow_runs)||!Number.isSafeInteger(row?.total_count)||row.total_count<0||row.total_count>1000||row.workflow_runs.length>100)return fail("RUN_INVENTORY_INVALID");
      if(expected===null)expected=row.total_count;
      if(expected!==row.total_count)return fail("RUN_INVENTORY_CHANGED");
      for(const item of row.workflow_runs){
        if(!Number.isSafeInteger(item?.id)||seen.has(item.id))return fail("RUN_INVENTORY_DUPLICATE");
        seen.add(item.id);runs.push(item);
      }
      if(runs.length===expected){finished=true;break;}
      if(runs.length>expected||row.workflow_runs.length<100)return fail("RUN_INVENTORY_INCOMPLETE");
    }
    if(!finished)return fail("RUN_INVENTORY_INCOMPLETE");
    const afterPr=await read("/repos/"+REPO+"/pulls/62");
    const after=await read(branchPath);
    if(afterPr?.head?.sha!==sha||after?.ref!=="refs/heads/"+BRANCH||after?.object?.sha!==sha)return fail("HEAD_CHANGED");
    const receipt=evaluate(afterPr,runs,sha,stopped);
    if(!receipt||!["HOLD","CI_ELIGIBLE_FOR_ISOLATED_REVIEW"].includes(receipt.state))return fail("INVALID_GATE_RECEIPT");
    if(receipt.state==="CI_ELIGIBLE_FOR_ISOLATED_REVIEW"&&(receipt.sha!==sha||receipt.secret_access_authorized!==false||receipt.publication_authorized!==false||receipt.production_writes_authorized!==false))return fail("INVALID_GATE_RECEIPT");
    return {...receipt,secret_access_authorized:false,publication_authorized:false,production_writes_authorized:false};
  } catch {return fail("GITHUB_READ_UNAVAILABLE");}
}
async function readGitHub(path){
  if(typeof path!=="string"||!path.startsWith("/repos/"+REPO+"/"))throw Error("OUTSIDE_SCOPE");
  const url=new URL(path,"https://api.github.com");
  if(url.origin!=="https://api.github.com"||!url.pathname.startsWith("/repos/"+REPO+"/"))throw Error("OUTSIDE_SCOPE");
  const response=await fetch(url,{method:"GET",redirect:"error",signal:AbortSignal.timeout(12000),headers:{"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28","User-Agent":"HDVIA-read-only-QA-controller/1.0"}});
  if(!response.ok)throw Error("GITHUB_READ_UNAVAILABLE");
  return response.json();
}
module.exports={runController,readGitHub};
if(require.main===module){runController({read:readGitHub,evaluate:evaluateCandidate,stopped:process.env.HDVIA_AUTOMATION_STOP!=="0"}).then(r=>{console.log(JSON.stringify(r));if(r.state!=="CI_ELIGIBLE_FOR_ISOLATED_REVIEW")process.exitCode=1;});}
