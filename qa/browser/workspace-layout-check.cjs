const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const fs=require("node:fs");
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.HDVIA_QA_CHROMIUM || undefined});
 fs.mkdirSync("workspace-evidence",{recursive:true});
 try{
  for(const [name,width,height] of [["pc",1440,900],["mobile",390,844]]){
   const page=await browser.newPage({viewport:{width,height}});
   const errors=[];page.on("pageerror",e=>errors.push(e.message));
   // Synthetic image bytes and metadata, never a request to a live provider.
   const imageHost="https://hdvia-image-fixture.invalid";
   const png=Buffer.from("iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAGUlEQVR4nGPUqd/LQApgIkn1qIZRDUNKAwB/awGIdyB9qQAAAABJRU5ErkJggg==","base64");
   const imageQueries=[];
   await page.route(imageHost+"/**",r=>r.request().url().endsWith("/broken.png")
     ?r.fulfill({status:404,body:"fixture missing"})
     :r.fulfill({contentType:"image/png",body:png}));
   await page.route("**/api/v1/place-image?**",r=>{
    const q=new URL(r.request().url()).searchParams;
    imageQueries.push({name:q.get("name"),lat:q.get("lat"),lon:q.get("lon")});
    if(q.get("name")==="Điểm mẫu B") return r.fulfill({json:{ok:true,image_url:imageHost+"/fallback.png",source_url:imageHost+"/source-b",artist:"Fixture B",provenance:{license:"CC BY 4.0"}}});
    return r.fulfill({status:404,contentType:"application/json",body:'{"ok":false}'});
   });
   const sent=[];
   await page.route("**/api/v1/conversation",async r=>{
    const {message,request_id}=r.request().postDataJSON();
    sent.push({message,request_id});
    if(message==="Thử lại câu hỏi"&&sent.filter(x=>x.message===message).length===1){
     await new Promise(resolve=>setTimeout(resolve,300));
     return r.fulfill({status:503,json:{ok:false}});
    }
    const replace=message==="Lập tour khác";
    const places=[{name:"Điểm mẫu A",lat:16,lon:108},{name:"Điểm mẫu B",lat:15,lon:107},{name:"Điểm mẫu C",lat:14,lon:106}];
    const days=[{day:1,places:places.map(p=>p.name)}];
    const destination_context=places.slice(0,2).map((p,i)=>({...p,
      image_url:imageHost+(i?"/broken.png":"/curated.png"),
      image_source_url:imageHost+(i?"/source-b-old":"/source-a"),
      image_artist:i?"Fixture B old":"Fixture A",
      image_license:"CC BY 4.0"
    }));
    return r.fulfill({json:{
     ok:true,answer:replace?"Đã tạo tour khác":"Phản hồi kiểm thử",
     reliability_notice:replace?"":"Một phần thông tin còn thiếu. Bạn nên xác nhận các nội dung chưa rõ.",
     result:replace?{title:"Tour khác",places,days,destination_context}:{},
     workspace:replace?{journey_id:43,places,days}: {},
     replace_workspace:replace,predicted_questions:replace?[]:["Tìm hiểu lịch sử Huế","Chuẩn bị thuyết minh Huế"]
    }});
   });
   await page.goto("http://127.0.0.1:8765/journey");
   await page.waitForFunction(()=>document.querySelectorAll("#thoi-tiet tbody tr").length===21);
   if(name==="mobile"){
    const button=page.locator('button[data-mobile-target="thoi-tiet"]');
    assert.equal(await page.locator("#journey-map").isVisible(),false);
    assert.equal(await page.locator("#journey-itinerary").isVisible(),true);
    assert.equal(await page.locator("#journey-analysis").isVisible(),false);
    assert.ok(await page.locator("#mobile-risk-summary").isVisible());
    await button.click();
    assert.ok(await page.locator("#thoi-tiet").isVisible());
    assert.equal(await page.locator("#canh-bao").isVisible(),false);
    assert.equal(await button.getAttribute("aria-expanded"),"true");
   }
   const layout=await page.evaluate(()=>{
    const rect=s=>{const e=document.querySelector(s),r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,display:getComputedStyle(e).display}};
    return {nav:rect(".workspace-a-nav"),main:rect(".workspace-a-main"),analysis:rect(".workspace-a-analysis"),context:rect("#journey-tools"),mobileNav:rect(".workspace-context-nav"),scrollWidth:document.documentElement.scrollWidth,innerWidth:window.innerWidth};
   });
   assert.ok(layout.scrollWidth<=layout.innerWidth+1,JSON.stringify(layout));
   if(name==="pc"){
    assert.ok(layout.main.x+layout.main.w<=layout.context.x&&layout.analysis.x>=layout.nav.x,JSON.stringify(layout));
    assert.equal(await page.locator(".workspace-a-main > #journey-itinerary").count(),1);
    assert.equal(layout.mobileNav.display,"none");
   }else{
    assert.equal(layout.nav.display,"none");
    assert.equal(await page.locator("#journey-tools #journey-itinerary").count(),1);
    assert.ok(Math.abs(layout.main.x-layout.context.x)<3&&layout.analysis.y>layout.main.y,JSON.stringify(layout));
    assert.notEqual(layout.mobileNav.display,"none");
    assert.equal(await page.locator(".workspace-context-nav").evaluate(node=>getComputedStyle(node).position),"static");
   }
   assert.equal(await page.locator("#journey-chat-form").count(),1);
   const initialText=await page.locator("body").innerText();
   for(const label of ["Gợi ý và đề xuất của HDVIA","Bản thử nghiệm fixture","Phân tích từ HDVIA","Enter để gửi · Shift + Enter để xuống dòng","Một nơi để lập lịch trình"]) assert.ok(!initialText.includes(label),name+": "+label);
   assert.equal(await page.locator('#journey-knowledge a[href="/kho-nghe"]').count(),1);
   if(name==="mobile"){
    await page.locator('button[data-mobile-target="thoi-tiet"]').click();
    assert.equal(await page.locator("#journey-analysis").isVisible(),false);
    for(const id of ["journey-map","journey-itinerary","journey-knowledge"]){
      const control=page.locator('.workspace-context-nav [data-mobile-target="'+id+'"]');
      await control.click();
      assert.ok(await page.locator("#"+id).isVisible());
      await control.click();
      assert.equal(await page.locator("#"+id).isVisible(),false);
    }
    assert.equal(await page.locator('[data-mobile-target="gio-song"]').isVisible(),false);
    for(const id of ["canh-bao","lo-trinh","du-phong","kinh-nghiem-hdv"]){
      const control=page.locator('.mobile-info-buttons [data-mobile-target="'+id+'"]');
      await control.click();
      assert.ok(await page.locator("#"+id).isVisible());
      await control.click();
      assert.equal(await page.locator("#journey-analysis").isVisible(),false);
    }
   }
   assert.equal(await page.locator("#thoi-tiet tbody tr").count(),21);
   assert.ok(await page.locator("#workspace-map-content .map-key button").count());
   await page.screenshot({path:"workspace-evidence/"+name+".png",fullPage:true});
   const input=page.locator("#query"),send=page.locator("#journey-chat-form button[type=submit]"),plus=page.locator("#journey-attachment-plus");
   assert.equal(await send.isVisible(),false);
   assert.ok(await page.locator("#journey-voice").isVisible());
   await plus.click();
   assert.equal(await plus.getAttribute("aria-expanded"),"true");
   assert.ok(await page.locator("#journey-document-button").isVisible());
   await page.keyboard.press("Escape");
   assert.equal(await plus.getAttribute("aria-expanded"),"false");
   await page.locator("#journey-document-file").setInputFiles({name:"tour.txt",mimeType:"text/plain",buffer:Buffer.from("Ngày 1: Huế")});
   assert.ok(await page.locator("#journey-photo-preview").isVisible());
   assert.ok(await send.isVisible());
   assert.equal(sent.length,0);
   await page.locator("#journey-photo-remove").click();
   assert.equal(await page.locator("#journey-photo-preview").isVisible(),false);
   const initialHeight=await input.evaluate(e=>e.getBoundingClientRect().height);
   await input.fill(Array.from({length:30},(_,i)=>"Ngày "+i+": Huế – Đà Nẵng").join("\n"));
   const expanded=await input.evaluate(e=>({height:e.getBoundingClientRect().height,scroll:e.scrollHeight,overflow:getComputedStyle(e).overflowY}));
   assert.ok(expanded.height>initialHeight&&expanded.height<=161&&expanded.scroll>expanded.height);
   assert.equal(expanded.overflow,"auto");
   await input.fill("Dòng một");
   await input.press("Shift+Enter");
   await input.press("End");
   assert.ok((await input.inputValue()).includes("\n"));
   assert.equal(sent.length,0);
   await input.fill("Câu hỏi kiểm thử");
   await input.press("Enter");
   await page.waitForFunction(()=>document.querySelector("#hdvia-chat-log").textContent.includes("Phản hồi kiểm thử"));
   await page.waitForFunction(()=>!document.querySelector('#journey-chat-form button[type="submit"]').matches('[aria-busy="true"]'));
   assert.equal(await page.locator("#thoi-tiet tbody tr").count(),21);
   assert.ok(await page.locator("#workspace-map-content .map-key button").count());
   assert.equal(await page.locator("#journey-feedback").getAttribute("hidden"),null);
   const notice=page.locator("#hdvia-chat-log .ai-reliability-notice");
   assert.equal(await notice.count(),1);
   assert.match(await notice.textContent(),/Một phần thông tin còn thiếu/);
   const followups=page.locator("#hdvia-chat-log .hdvia-chat-followups button");
   assert.equal(await followups.count(),2);
   assert.ok(!(await page.locator("#hdvia-chat-log").innerText()).includes("Gợi ý và đề xuất của HDVIA"));
   assert.equal(await input.inputValue(),"");
   assert.equal(sent.length,1);
   const alignment=await page.evaluate(()=>{
    const log=document.querySelector("#hdvia-chat-log").getBoundingClientRect();
    const user=document.querySelector(".hdvia-chat-message.is-user").getBoundingClientRect();
    const assistant=document.querySelector(".hdvia-chat-message.is-assistant").getBoundingClientRect();
    return {right:Math.abs(user.right-log.right),left:Math.abs(assistant.left-log.left)};
   });
   assert.ok(alignment.right<4&&alignment.left<4,JSON.stringify(alignment));
   await page.screenshot({path:"workspace-evidence/"+name+"-chat.png",fullPage:true});
   await followups.first().click();
   assert.equal(await page.locator("#query").inputValue(),"Tìm hiểu lịch sử Huế");
   assert.equal(await followups.count(),2);
   assert.ok(!(await page.locator("#hdvia-chat-log").innerText()).includes("Gợi ý và đề xuất của HDVIA"));
   const missingResponse=page.waitForResponse(r=>{const u=new URL(r.url());return u.pathname==="/api/v1/place-image"&&u.searchParams.get("name")==="Điểm mẫu C"&&r.status()===404;});
   await page.locator("#query").fill("Lập tour khác");
   await page.locator("#journey-chat-form button[type=submit]").click();
   await page.waitForFunction(()=>document.querySelector("#workspace-itinerary-content").textContent.includes("Tour khác"));
   await page.waitForFunction(()=>!document.querySelector('#journey-chat-form button[type="submit"]').matches('[aria-busy="true"]'));
   assert.equal(await page.locator("#thoi-tiet tbody tr").count(),0);
   assert.equal(await followups.count(),0);
   assert.equal(await notice.count(),1);
   if(name==="mobile"){
    if(!await page.locator("#journey-itinerary").isVisible()){
     await page.locator('.workspace-context-nav [data-mobile-target="journey-itinerary"]').click();
    }
    assert.ok(await page.locator("#journey-itinerary").isVisible());
   }
   for(const [point,source,artist] of [["Điểm mẫu A","source-a","Fixture A"],["Điểm mẫu B","source-b","Fixture B"]]){
    const card=page.locator("#workspace-itinerary-content [data-place-image]").filter({has:page.locator("img[alt='Ảnh "+point+"']")});
    await card.scrollIntoViewIfNeeded();
    await page.waitForFunction(p=>{const n=[...document.querySelectorAll("#workspace-itinerary-content [data-place-image]")].find(e=>e.dataset.placeImage===p);const im=n?.querySelector("img");return im&&!im.hidden&&im.naturalWidth>0;},point);
    const photoLink=card.locator(".journey-image-link");
    const credit=card.locator(".journey-image-source");
    assert.ok(await photoLink.isVisible());
    assert.equal((await card.innerText()).trim(),"");
    assert.equal(await card.locator("xpath=..").locator(".journey-place-name").innerText(),point);
    assert.equal(await photoLink.locator("img").count(),1);
    assert.equal(await photoLink.getAttribute("href"),imageHost+"/"+source);
    assert.equal(await photoLink.getAttribute("target"),"_blank");
    assert.equal(await photoLink.getAttribute("aria-describedby"),await credit.getAttribute("id"));
    assert.equal(await credit.isVisible(),false);
    assert.ok((await credit.textContent()).includes(artist));
    assert.ok((await credit.textContent()).includes("CC BY 4.0"));
   }
   const missing=page.locator("#workspace-itinerary-content [data-place-image='Điểm mẫu C']");
   await missing.scrollIntoViewIfNeeded();
   await missingResponse;
   await page.waitForFunction(()=>{const n=document.querySelector("#workspace-itinerary-content [data-place-image='Điểm mẫu C']");return n&&!n.dataset.imageQueued&&n.querySelector("img").hidden;});
   assert.equal(await missing.locator(".journey-image-source").getAttribute("hidden"),"");
   assert.equal(await missing.locator(".journey-place-icon").getAttribute("hidden"),null);
   assert.ok(!imageQueries.some(q=>q.name==="Điểm mẫu A"));
   assert.ok(imageQueries.some(q=>q.name==="Điểm mẫu B"&&q.lat==="15"&&q.lon==="107"));
   assert.ok(imageQueries.some(q=>q.name==="Điểm mẫu C"&&q.lat==="14"&&q.lon==="106"));
   if(name==="mobile")await page.locator('.workspace-context-nav [data-mobile-target="journey-assistant"]').click();
   await input.fill("Thử lại câu hỏi");await send.click();
   await page.waitForFunction(()=>document.querySelector("#query").readOnly);
   await page.waitForFunction(()=>!document.querySelector("#query").readOnly);
   assert.equal(await input.inputValue(),"Thử lại câu hỏi");
   await send.click();
   await page.waitForFunction(()=>!document.querySelector("#query").readOnly);
   const retries=sent.filter(x=>x.message==="Thử lại câu hỏi");
   assert.equal(retries.length,2);assert.equal(retries[0].request_id,retries[1].request_id);
   assert.equal(await input.inputValue(),"");
   assert.deepEqual(errors,[]);
   console.log(name+": PASS "+JSON.stringify(layout));
   await page.close();
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
