// Test the actual browser tile-loader functions with deterministic fake transport.
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const source=fs.readFileSync("qa/browser/reviewed-map-fixtures.js","utf8");
const start=source.indexOf("  class ReviewedReleaseUnavailable");
const end=source.indexOf("  function drawReviewedLayer(",start);
assert(start>=0&&end>start);
const version="a".repeat(64);
const meta={status:"APPROVED_FOR_PUBLICATION",version:"fixture",attribution:[{layer:"province",credit:"fixture",license:"fixture"}]};
let inflight=0,peak=0,requests=[],fail=new Set(),unapproved=new Set(),withdrawn=new Set(),cancelOnRequest=null;
const context=vm.createContext({mapRoot:{dataset:{releaseVersion:version,tileRelease:"1"}},DOMException,
  fetch:async(url,{signal,cache})=>{
    const key=url.split("/maps/view/")[1].split("?")[0];
    assert.equal(url.split("?v=")[1],version);
    assert.equal(cache,"no-store");
    requests.push(key);inflight++;peak=Math.max(peak,inflight);
    try{
      if(cancelOnRequest)cancelOnRequest();
      await new Promise(resolve=>setImmediate(resolve));
      if(signal.aborted)throw new DOMException("Aborted","AbortError");
      if(withdrawn.has(key))return {ok:false,status:404};
      if(fail.has(key))return {ok:false,status:503};
      return {ok:true,text:async()=>JSON.stringify({type:"FeatureCollection",grid:key.split("/").map(Number),
        hdvia:unapproved.has(key)?{...meta,status:"REFERENCE_ONLY"}:meta,
        features:[{key}]})};
    }finally{inflight--;}
  }});
vm.runInContext(source.slice(start,end)+"\n globalThis.qa={visibleTileKeys,loadReviewedTiles,selectMapLabels};",context);
const qa=context.qa;
const plain=x=>JSON.parse(JSON.stringify(x));
function testLabels(){
 const fixtures=[
   {name:"Tỉnh thử A",kind:"province",code:"test-a",x:40,y:50},
   {name:"Tỉnh thử A",kind:"province",code:"test-a",x:300,y:50},
   {name:"Quần đảo thử",kind:"archipelago",code:"test-b",x:250,y:120},
   {name:"Xã thử",kind:"commune",code:"test-c",x:40,y:170},
   {name:"Điểm tham quan thử",kind:"place",x:40,y:50},
   {name:"Điểm thử khác",kind:"place",x:300,y:220},
   {name:"Ngoài khung",kind:"province",x:759,y:350},
   {name:"",kind:"province",x:70,y:100},
   {name:"Lỗi tọa độ",kind:"province",x:NaN,y:100}
 ];
 const overview=plain(qa.selectMapLabels(fixtures,760,380,5));
 assert.equal(overview.length,2);
 assert.deepEqual(new Set(overview.map(x=>x.kind)),new Set(["province","archipelago"]));
 const detailed=plain(qa.selectMapLabels(fixtures,760,380,11));
 assert.equal(detailed.length,4);
 assert.equal(detailed.filter(x=>x.name==="Tỉnh thử A").length,1);
 assert(detailed.some(x=>x.kind==="commune"));
 assert(detailed.some(x=>x.name==="Điểm thử khác"));
 assert(!detailed.some(x=>x.name==="Điểm tham quan thử"));
 assert.deepEqual(plain(qa.selectMapLabels(fixtures,760,380,11)),detailed);
 assert.equal(qa.selectMapLabels(fixtures,760,380,4).length,0);
 const crowded=Array.from({length:100},(_,i)=>({name:"P"+i,kind:"province",code:String(i),x:20+(i%10)*65,y:20+Math.floor(i/10)*30}));
 assert(qa.selectMapLabels(crowded,760,380,5).length<=60);
 console.log("PASS: reviewed label zoom, priority, duplicate suppression, bounds, malformed records, deterministic layout and density cap");
}
async function run(){
 testLabels();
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
 assert.equal(requests.length,18,"repeat rechecks the reviewed release");
 withdrawn.add(cells[2]);
 await assert.rejects(()=>qa.loadReviewedTiles(key,new AbortController().signal,()=>{}),/Bản đồ nền chưa sẵn sàng/);
 withdrawn.clear();fail.add(cells[1]);unapproved.add(cells[2]);
 result=await qa.loadReviewedTiles(key,new AbortController().signal,()=>{});
 assert.equal(result.loaded,7);assert.equal(result.failed,2);assert.equal(result.features.length,7);
 fail=new Set(cells);unapproved.clear();
 await assert.rejects(()=>qa.loadReviewedTiles(key,new AbortController().signal,()=>{}),/Chưa tải được/);
 fail.clear();const c=new AbortController();cancelOnRequest=()=>c.abort();
 await assert.rejects(()=>qa.loadReviewedTiles(key,c.signal,()=>assert.fail("stale progress")),e=>e.name==="AbortError");
 assert.equal(inflight,0);
 console.log("PASS: center priority, bounded concurrency, revalidation, withdrawal, partial failure, review gate, all-failed state, cancellation");
}
run().catch(e=>{console.error(e);process.exitCode=1;});
