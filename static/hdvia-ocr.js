/* HDVIA OCR candidate: same-origin resources; documents stay in browser. */
(function(root) {
  "use strict";
  const BASE=root.location ? new URL("/static/ocr/v1/",root.location.origin).href : "/static/ocr/v1/";
  const LIMIT=Object.freeze({bytes:4*1024*1024,sourcePixels:32000000,rasterPixels:3000000,side:2400,scanPages:5,chars:19000,timeoutMs:90000});
  const error=message=>new Error(message);
  const kind={"image/jpeg":true,"image/png":true,"image/webp":true};
  function validate(file,pdf) {
    if(!file||!Number.isInteger(file.size)||file.size<=0||file.size>LIMIT.bytes)throw error("Tệp rỗng hoặc vượt 4 MB.");
    if(pdf?!/\.pdf$/i.test(file.name||""):!Object.hasOwn(kind,file.type))throw error(pdf?"Hãy chọn PDF.":"OCR hỗ trợ JPG, PNG và WebP.");
  }
  function imageDimensions(buffer,type) {
    const b=new Uint8Array(buffer),d=new DataView(buffer),ascii=(i,n)=>String.fromCharCode(...b.subarray(i,i+n));let w,h;
    if(type==="image/png"&&b.length>=33&&d.getUint32(0)===0x89504e47&&d.getUint32(4)===0x0d0a1a0a&&d.getUint32(8)===13&&ascii(12,4)==="IHDR"){
      w=d.getUint32(16);h=d.getUint32(20);
    }else if(type==="image/jpeg"&&b.length>=4&&d.getUint16(0)===0xffd8){
      for(let p=2;p+3<b.length;){
        if(b[p++]!==255)break;while(p<b.length&&b[p]===255)p++;
        const m=b[p++];if(m===0xda||m===0xd9||p+2>b.length)break;
        if(m===1||(m>=0xd0&&m<=0xd7))continue;
        const len=d.getUint16(p);if(len<2||p+len>b.length)break;
        if([0xc0,0xc1,0xc2,0xc3,0xc5,0xc6,0xc7,0xc9,0xca,0xcb,0xcd,0xce,0xcf].includes(m)&&len>=8){h=d.getUint16(p+3);w=d.getUint16(p+5);break;}p+=len;
      }
    }else if(type==="image/webp"&&b.length>=30&&ascii(0,4)==="RIFF"&&ascii(8,4)==="WEBP"){
      const le24=p=>b[p]+b[p+1]*256+b[p+2]*65536,tag=ascii(12,4);
      if(tag==="VP8X"&&d.getUint32(16,true)>=10&&!(b[20]&2)){w=le24(24)+1;h=le24(27)+1;}
      else if(tag==="VP8 "&&b[23]===0x9d&&b[24]===1&&b[25]===0x2a){w=d.getUint16(26,true)&0x3fff;h=d.getUint16(28,true)&0x3fff;}
      else if(tag==="VP8L"&&b[20]===0x2f){const bits=d.getUint32(21,true);w=(bits&0x3fff)+1;h=((bits>>>14)&0x3fff)+1;}
    }
    if(!Number.isInteger(w)||!Number.isInteger(h)||w<1||h<1||w*h>LIMIT.sourcePixels)throw error("Ảnh không hợp lệ hoặc độ phân giải quá lớn.");
    return {width:w,height:h};
  }
  function rasterSize(w,h,maxScale=1){
    if(!Number.isFinite(w)||!Number.isFinite(h)||w<=0||h<=0)throw error("Kích thước trang không hợp lệ.");
    const scale=Math.min(maxScale,LIMIT.side/w,LIMIT.side/h,Math.sqrt(LIMIT.rasterPixels/(w*h)));
    return {width:Math.max(1,Math.floor(w*scale)),height:Math.max(1,Math.floor(h*scale)),scale};
  }
  function checkedText(value,page){
    if(typeof value!=="string")throw error("Không nhận được văn bản OCR.");
    const text=value.replace(/\r\n?/g,"\n").replace(/\u0000/g,"").trim();
    if(!text)throw error((page?"Trang "+page+": ":"")+"Không nhận diện được chữ.");
    if(text.length>LIMIT.chars)throw error("Nội dung OCR vượt 19.000 ký tự.");
    return text;
  }
  function composePages(pages){
    if(!Array.isArray(pages)||!pages.length||pages.length>LIMIT.scanPages)throw error("PDF scan tối đa 5 trang mỗi lần.");
    return checkedText(pages.map((p,i)=>"Trang "+(i+1)+"\n"+checkedText(p,i+1)).join("\n\n"));
  }
  let scriptPromise;
  function loadTesseract(){
    if(root.Tesseract?.createWorker)return Promise.resolve(root.Tesseract);
    if(!scriptPromise)scriptPromise=new Promise((resolve,reject)=>{
      const s=root.document.createElement("script");s.src=BASE+"tesseract.min.js";
      s.onload=()=>root.Tesseract?.createWorker?resolve(root.Tesseract):reject(error("Thiếu bộ OCR."));
      s.onerror=()=>{s.remove();reject(error("Bộ OCR chưa sẵn sàng."));};root.document.head.append(s);
    }).catch(e=>{scriptPromise=null;throw e;});
    return scriptPromise;
  }
  function job(){
    let closed=false,timer;const cleanup=[];
    const expired=new Promise((_,reject)=>{timer=setTimeout(()=>reject(error("OCR vượt giới hạn 90 giây.")),LIMIT.timeoutMs);});expired.catch(()=>{});
    const dispose=fn=>{try{Promise.resolve(fn()).catch(()=>{});}catch(_){}};
    return {wait:p=>Promise.race([Promise.resolve(p),expired]),add:fn=>{if(closed)dispose(fn);else cleanup.push(fn);},close(){closed=true;clearTimeout(timer);while(cleanup.length)dispose(cleanup.pop());}};
  }
  function canvas(w,h){
    const c=root.document.createElement("canvas");c.width=w;c.height=h;
    const ctx=c.getContext("2d",{alpha:false});if(!ctx)throw error("Trình duyệt không hỗ trợ xử lý ảnh.");
    ctx.fillStyle="#fff";ctx.fillRect(0,0,w,h);return {c,ctx};
  }
  // Some WebKit builds advertise SIMD but trap while recognizing a page.
  // Keep the same local worker, language data, LSTM model and time budget.
  function corePath(userAgent){
    const webkit=/AppleWebKit\//i.test(userAgent) && !/(?:Chrome|Chromium)\//i.test(userAgent);
    return BASE + (webkit ? "core/tesseract-core-lstm.wasm.js" : "core/");
  }
  async function newWorker(j,progress){
    const engine=await j.wait(loadTesseract());
    return j.wait(engine.createWorker(["vie","eng"],1,{workerPath:BASE+"worker.min.js",corePath:corePath(root.navigator?.userAgent),langPath:BASE+"lang/",workerBlobURL:false,cacheMethod:"none",logger:m=>{if(m.status==="recognizing text"&&typeof m.progress==="number")progress?.(Math.round(m.progress*100));}}).then(w=>{j.add(()=>w.terminate());return w;}));
  }
  async function recognize(j,worker,c,page){
    // Encode explicitly before invoking OCR. Avoid relying on the library's
    // canvas conversion callback, which cannot reject all encoding failures.
    const blob=await j.wait(new Promise((resolve,reject)=>{
      try{c.toBlob(b=>b&&b.size?resolve(b):reject(error("Không thể chuyển đổi ảnh.")),"image/png");}
      catch(e){reject(e);}
    }));
    const r=await j.wait(worker.recognize(blob));const confidence=r?.data?.confidence;
    return {text:checkedText(r?.data?.text,page),confidence:Number.isFinite(confidence)?confidence:null};
  }
  async function decodeImage(file,j){
    // One browser-native decode path for JPEG, PNG and WebP, including iOS.
    // Header dimensions are checked before decoding; no external image request.
    return j.wait(new Promise((resolve,reject)=>{
      const reader=new FileReader(),img=new Image();
      j.add(()=>{reader.onload=null;reader.onerror=null;img.onload=null;img.onerror=null;img.removeAttribute("src");if(reader.readyState===1)reader.abort();});
      reader.onerror=()=>reject(error("Không thể đọc ảnh."));
      img.onerror=()=>reject(error("Không thể giải mã ảnh."));
      img.onload=()=>resolve(img);
      reader.onload=()=>{img.src=String(reader.result);};
      reader.readAsDataURL(file);
    }));
  }
  async function readImage(file,progress){
    validate(file,false);const j=job();
    try{
      imageDimensions(await j.wait(file.arrayBuffer()),file.type);
      const bitmap=await decodeImage(file,j);
      const width=bitmap.naturalWidth||bitmap.width,height=bitmap.naturalHeight||bitmap.height;
      if(width*height>LIMIT.sourcePixels)throw error("Ảnh quá lớn.");
      const size=rasterSize(width,height),{c,ctx}=canvas(size.width,size.height);
      j.add(()=>{c.width=1;c.height=1;});ctx.drawImage(bitmap,0,0,c.width,c.height);
      const worker=await newWorker(j,progress);
      await j.wait(worker.setParameters({tessedit_pageseg_mode:"3"}));
      return await recognize(j,worker,c);
    }finally{j.close();}
  }
  async function readPdf(file,progress){
    validate(file,true);const j=job();
    try{
      const bytes=new Uint8Array(await j.wait(file.arrayBuffer()));
      if(String.fromCharCode(...bytes.subarray(0,5))!=="%PDF-")throw error("Tệp không đúng định dạng PDF.");
      const pdfjs=await j.wait(import(BASE+"pdf/pdf.mjs"));
      pdfjs.GlobalWorkerOptions.workerSrc=BASE+"pdf/pdf.worker.mjs";
      const task=pdfjs.getDocument({data:bytes,isEvalSupported:false,enableXfa:false,useWasm:false,disableAutoFetch:true,disableStream:true,disableRange:true,maxImageSize:LIMIT.sourcePixels,cMapUrl:BASE+"pdf/cmaps/",cMapPacked:true,standardFontDataUrl:BASE+"pdf/standard_fonts/",wasmUrl:BASE+"pdf/wasm/"});
      j.add(()=>task.destroy());const pdf=await j.wait(task.promise);
      if(pdf.numPages<1||pdf.numPages>LIMIT.scanPages)throw error("PDF scan tối đa 5 trang mỗi lần.");
      const worker=await newWorker(j,progress),pages=[],confidence=[];
      for(let i=1;i<=pdf.numPages;i++){
        const page=await j.wait(pdf.getPage(i)),v=page.getViewport({scale:1}),size=rasterSize(v.width,v.height,2.5),viewport=page.getViewport({scale:size.scale});
        const {c,ctx}=canvas(size.width,size.height);j.add(()=>{c.width=1;c.height=1;});
        const render=page.render({canvas:c,canvasContext:ctx,viewport,annotationMode:0});j.add(()=>render.cancel());
        await j.wait(render.promise);const out=await recognize(j,worker,c,i);pages.push(out.text);confidence.push(out.confidence);
        checkedText(pages.join("\n"));c.width=1;c.height=1;page.cleanup();
      }
      return {text:composePages(pages),confidence:confidence.every(Number.isFinite)?Math.min(...confidence):null};
    }finally{j.close();}
  }
  const api={readImage,readPdf,corePath,LIMIT,validate,imageDimensions,rasterSize,checkedText,composePages};
  if(typeof module==="object"&&module.exports)module.exports=api;else root.HDVIAOCR=Object.freeze(api);
})(globalThis);
