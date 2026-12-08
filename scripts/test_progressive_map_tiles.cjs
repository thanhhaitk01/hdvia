// Test the actual browser tile-loader functions with deterministic fake transport.
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const source=fs.readFileSync("static/hdvia-workspace-a.js","utf8");
const start=source.indexOf("  const viewCache=new Map();");
const end=source.indexOf("  function drawReviewedLayer(",start);
assert(start>=0&&end>start);
const version="a".repeat(64);
const meta={status:"APPROVED_FOR_PUBLICATION",version:"fixture",attribution:[{layer:"province",credit:"fixture",license:"fixture"}]};
let inflight=0,peak=0,requests=[],fail=new Set(),unapproved=new Set(),cancelOnRequest=null;
const context=vm.createContext({mapRoot:{dataset:{releaseVersion:version,tileRelease:"1"}},DOMException,
  fetch:async(url,{signal})=>{
    const key=url.split("/maps/view/")[1].split("?")[0];
    assert.equal(url.split("?v=")[1],version);
    requests.push(key);inflight++;peak=Math.max(peak,inflight);
    try{
      if(cancelOnRequest)cancelOnRequest();
      await new Promise(resolve=>setImmediate(resolve));
      if(signal.aborted)throw new DOMException("Aborted","AbortError");
      if(fail.has(key))return {ok:false,status:503};
      return {ok:true,text:async()=>JSON.stringify({type:"FeatureCollection",grid:key.split("/").map(Number),
        hdvia:unapproved.has(key)?{...meta,status:"REFERENCE_ONLY"}:meta,
        features:[{key}]})};
    }finally{inflight--;}
  }});
vm.runInContext(source.slice(start,end)+"\n globalThis.qa={visibleTileKeys,loadReviewedTiles,clear:()=>viewCache.clear()};",context);
const qa=context.qa;
const plain=x=>JSON.parse(JSON.stringify(x));
async function run(){
 const key="8/100/100/102/102",cells=plain(qa.visibleTileKeys(key));
 assert.equal(cells.length,9);assert.equal(cells[0],"8/101/101/101/101");
 assert.throws(()=>qa.visibleTileKeys("8/0/0/6/0"));
 assert.throws(()=>qa.visibleTileKeys("7/0/0/1/1"));
 let progress=[];
 let result=await qa.loadReviewedTiles(key,new AbortController().signal,r=>progress.push(r.loaded));
 assert.equal(result.loaded,9);assert.equal(result.total,9);assert.equal(result.failed,0);
 assert.equal(result.features.length,9);assert(peak<=3);assert(progress[0]<9);
 assert.equal(requests.length,9);
 await qa.loadReviewedTiles(key,new AbortController().signal,()=>{});
 assert.equal(requests.length,9,"repeat uses cached cells");
 qa.clear();fail.add(cells[1]);unapproved.add(cells[2]);
 result=await qa.loadReviewedTiles(key,new AbortController().signal,()=>{});
 assert.equal(result.loaded,7);assert.equal(result.failed,2);assert.equal(result.features.length,7);
 qa.clear();fail=new Set(cells);unapproved.clear();
 await assert.rejects(()=>qa.loadReviewedTiles(key,new AbortController().signal,()=>{}),/Chưa tải được/);
 qa.clear();fail.clear();const c=new AbortController();cancelOnRequest=()=>c.abort();
 await assert.rejects(()=>qa.loadReviewedTiles(key,c.signal,()=>assert.fail("stale progress")),e=>e.name==="AbortError");
 assert.equal(inflight,0);
 console.log("PASS: center priority, bounded concurrency, caching, partial failure, review gate, all-failed state, cancellation");
}
run().catch(e=>{console.error(e);process.exitCode=1;});
