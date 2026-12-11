const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
(async()=>{
 const browser=await chromium.launch({headless:true});
 fs.mkdirSync("workspace-evidence",{recursive:true});
 try{
  for(const [name,width,height] of [["pc",1440,900],["mobile",390,844]]){
   const page=await browser.newPage({viewport:{width,height}});
   const errors=[];page.on("pageerror",e=>errors.push(e.message));
   await page.route("**/api/v1/place-image?**",r=>r.fulfill({status:404,contentType:"application/json",body:'{"ok":false}'}));
   await page.route("**/api/v1/conversation",r=>{
    const {message}=r.request().postDataJSON();
    const replace=message==="Lập tour khác";
    const places=[{name:"Huế"}];
    const days=[{day:1,places:["Huế"]}];
    return r.fulfill({json:{
     ok:true,answer:replace?"Đã tạo tour khác":"Phản hồi kiểm thử",
     result:replace?{title:"Tour khác",places,days}:{},
     workspace:replace?{journey_id:43,places,days}: {},
     replace_workspace:replace,predicted_questions:[]
    }});
   });
   await page.goto("http://127.0.0.1:8765/journey");
   await page.waitForFunction(()=>document.querySelectorAll("#thoi-tiet tbody tr").length===21);
   const layout=await page.evaluate(()=>{
    const rect=s=>{const e=document.querySelector(s),r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,display:getComputedStyle(e).display}};
    return {nav:rect(".workspace-a-nav"),main:rect(".workspace-a-main"),analysis:rect(".workspace-a-analysis"),bottom:rect(".journey-workspace-bottom-nav"),scrollWidth:document.documentElement.scrollWidth,innerWidth:window.innerWidth};
   });
   assert.ok(layout.scrollWidth<=layout.innerWidth+1,JSON.stringify(layout));
   if(name==="pc"){assert.ok(layout.nav.w>0&&layout.main.x>layout.nav.x&&layout.analysis.x>layout.main.x,JSON.stringify(layout));assert.equal(layout.bottom.display,"none");}
   else{assert.equal(layout.nav.display,"none");assert.ok(Math.abs(layout.main.x-layout.analysis.x)<3&&layout.analysis.y>layout.main.y,JSON.stringify(layout));assert.notEqual(layout.bottom.display,"none");}
   assert.equal(await page.locator("#journey-chat-form").count(),1);
   assert.equal(await page.locator("#thoi-tiet tbody tr").count(),21);
   assert.ok(await page.locator("#workspace-map-content svg").count());
   await page.screenshot({path:"workspace-evidence/"+name+".png",fullPage:true});
   await page.locator("#query").fill("Câu hỏi kiểm thử");
   await page.locator("#journey-chat-form button[type=submit]").click();
   await page.waitForFunction(()=>document.querySelector("#hdvia-chat-log").textContent.includes("Phản hồi kiểm thử"));
   await page.waitForFunction(()=>!document.querySelector('#journey-chat-form button[type="submit"]').matches('[aria-busy="true"]'));
   assert.equal(await page.locator("#thoi-tiet tbody tr").count(),21);
   assert.ok(await page.locator("#workspace-map-content svg").count());
   assert.equal(await page.locator("#journey-feedback").getAttribute("hidden"),null);
   await page.locator("#query").fill("Lập tour khác");
   await page.locator("#journey-chat-form button[type=submit]").click();
   await page.waitForFunction(()=>document.querySelector("#workspace-itinerary-content").textContent.includes("Tour khác"));
   assert.equal(await page.locator("#thoi-tiet tbody tr").count(),0);
   assert.deepEqual(errors,[]);
   console.log(name+": PASS "+JSON.stringify(layout));
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
