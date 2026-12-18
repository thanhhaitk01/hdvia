const {runController}=require("./ci_candidate_controller.cjs");
async function controllerTests(runController){
  const repo={full_name:"thanhhaitk01/hdvia"},branch="qa/issue-59-release-gate",sha="a".repeat(40);
  const pr={number:62,state:"open",draft:true,head:{repo,ref:branch,sha},base:{repo,ref:"main"}};
  const ref={ref:"refs/heads/"+branch,object:{sha}};
  const rows=Array.from({length:101},(_,i)=>({id:i+1}));
  const passed={state:"CI_ELIGIBLE_FOR_ISOLATED_REVIEW",sha,secret_access_authorized:false,publication_authorized:false,production_writes_authorized:false};
  let checks=0;
  const assert=(ok)=>{if(!ok)throw Error("controller test failed "+(checks+1));checks++;};
  function fixture({headChange=false,countChange=false,duplicate=false,readError=false,wrongPR=false,shortPage=false}={}){
    let reads=0,prReads=0,refReads=0;
    return {get reads(){return reads;},async read(path){reads++;if(readError)throw Error("private error");
      if(path.endsWith("/pulls/62")){prReads++;return wrongPR?{...pr,draft:false}:pr;}
      if(path.includes("/git/ref/")){refReads++;return headChange&&refReads>1?{...ref,object:{sha:"b".repeat(40)}}:ref;}
      if(path.includes("page=1")&&!path.includes("page=2"))return {total_count:101,workflow_runs:shortPage?rows.slice(0,99):rows.slice(0,100)};
      if(path.includes("page=2"))return {total_count:countChange?102:101,workflow_runs:duplicate?[rows[0]]:rows.slice(100)};
      throw Error("unexpected path");
    }};
  }
  const evaluate=(p,r,s)=>p.head.sha===s&&r.length===101?passed:{state:"HOLD",reason:"CI_INCOMPLETE"};
  let f=fixture();assert((await runController({read:f.read,evaluate})).state===passed.state&&f.reads===6);
  f=fixture();assert((await runController({read:f.read,evaluate,stopped:true})).reason==="STOPPED"&&f.reads===0);
  for(const [opts,reason] of [[{headChange:true},"HEAD_CHANGED"],[{countChange:true},"RUN_INVENTORY_CHANGED"],[{duplicate:true},"RUN_INVENTORY_DUPLICATE"],[{readError:true},"GITHUB_READ_UNAVAILABLE"],[{wrongPR:true},"PR_OR_HEAD_MISMATCH"],[{shortPage:true},"RUN_INVENTORY_INCOMPLETE"]]){
    f=fixture(opts);assert((await runController({read:f.read,evaluate})).reason===reason);
  }
  f=fixture();assert((await runController({read:f.read,evaluate:()=>({...passed,secret_access_authorized:true})})).reason==="INVALID_GATE_RECEIPT");
  f=fixture();assert((await runController({read:f.read,evaluate:()=>({state:"HOLD",reason:"CI_INCOMPLETE"})})).state==="HOLD");
  return checks;
}
controllerTests(runController).then(n=>console.log(n+" controller fixture tests passed")).catch(e=>{console.error(e.message);process.exitCode=1;});
