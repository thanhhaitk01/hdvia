(function () {
  "use strict";
  const mapRoot = document.getElementById("workspace-map-content");
  const analysis = document.getElementById("workspace-analysis-content");
  if (!mapRoot || !analysis) return;
  const list = value => Array.isArray(value) ? value : [];
  const object = value => value && typeof value === "object" && !Array.isArray(value) ? value : {};
  const text = value => value == null || value === "" ? "—" : String(value);
  const el = (tag, value) => { const node = document.createElement(tag); if (value != null) node.textContent = String(value); return node; };
  const svg = (tag, attrs) => { const node = document.createElementNS("http://www.w3.org/2000/svg", tag); Object.keys(attrs || {}).forEach(k => node.setAttribute(k, String(attrs[k]))); return node; };
  const valid = (x,y) => typeof x==="number" && typeof y==="number" && Number.isFinite(x) && Number.isFinite(y) && Math.abs(x)<=180 && Math.abs(y)<=90;
  const riskLabel = level => ({LOW:"Thấp",MEDIUM:"Trung bình",HIGH:"Cao",CRITICAL:"Rất cao",VERY_HIGH:"Rất cao",UNKNOWN:"Chưa xác định"}[String(level||"").toUpperCase()] || "Chưa xác định");
  // HDVIA Maps: local coordinate renderer, no external map tiles or navigation links.
  // Geographic background data remains quarantined until reviewed and licensed for publication.
  const layerStyles = {
    border:["#f1cf72","none",1.8],
    coastline:["#709daf","none",1.5],river:["#589fca","none",1.2],lake:["#589fca","#153c55",1],
    province:["#9ca9b6","none",1.4],commune:["#68869a","none",.7],
    road:["#c4b384","none",1],rail:["#aa9bc5","none",1],
    terrain:["#7d9d86","none",1],island:["#a0c3ba","#254e48",1.1],place:["#b7d2d9","none",1]
  };
  const layerLabels={border:"Biên giới quốc gia (đất liền)",coastline:"Bờ biển",river:"Sông",lake:"Hồ",province:"Tỉnh, thành",commune:"Xã, phường",road:"Đường bộ",rail:"Đường sắt",terrain:"Địa hình",island:"Đảo",place:"Địa danh"};
  // Stable cartographic paint order, independent of asynchronous tile arrival.
  const layerOrder=["terrain","island","lake","river","coastline","commune","province","road","rail","border","place"];
  const layerGroups=[
    {title:"Địa lý tự nhiên",keys:["coastline","island","river","lake","terrain"]},
    {title:"Hành chính và địa danh",keys:["border","province","commune","place"]},
    {title:"Giao thông",keys:["road","rail"]}
  ];
  const defaultLayers=new Set(["coastline","island","river","lake","border","province","commune","place","road"]);
  const layerMinZoom={road:8,rail:8,commune:10};
  class ReviewedReleaseUnavailable extends Error {}
  function viewRequest(view,w,h,tile) {
    const tiled=mapRoot.dataset.tileRelease==="1";
    const z=tiled?(view.z>=11?11:view.z>=8?8:5):Math.min(12,Math.max(0,Math.floor(view.z)));
    const n=2**z, scale=tile*2**view.z;
    const bound=v=>Math.max(0,Math.min(n-1,Math.floor(v*n)));
    return [z,bound(view.cx-w/(2*scale)),bound(view.cy-h/(2*scale)),bound(view.cx+w/(2*scale)),bound(view.cy+h/(2*scale))].join("/");
  }
  async function loadReviewedView(key,signal) {
    const version=mapRoot.dataset.releaseVersion||"";
    if(!/^[0-9a-f]{64}$/.test(version))throw Error("Chưa có phiên bản đã duyệt");
    const url="/api/v1/maps/view/"+key+"?v="+version;
    const response=await fetch(url,{credentials:"same-origin",cache:"no-store",signal});
    if(response.status===404)throw new ReviewedReleaseUnavailable("Bản đồ nền chưa sẵn sàng");
    if(!response.ok)throw Error(response.status===413?"Hãy phóng to để xem vùng nhỏ hơn":"Bản đồ nền chưa sẵn sàng");
    const body=await response.text();
    if(body.length>524288)throw Error("Vùng bản đồ quá lớn");
    const data=JSON.parse(body);
    if(data.type!=="FeatureCollection"||data.hdvia?.status!=="APPROVED_FOR_PUBLICATION"||!Array.isArray(data.features)||!Array.isArray(data.hdvia.attribution)||data.grid?.join("/")!==key)throw Error("Vùng bản đồ chưa được duyệt");
    return data;
  }
  // A tiled release requests each visible cell independently. Keep the
  // existing checksum-pinned view endpoint; do not join the entire grid server-side.
  function visibleTileKeys(key) {
    const [z,x0,y0,x1,y1]=key.split("/").map(Number);
    if(![5,8,11].includes(z)||![x0,y0,x1,y1].every(Number.isInteger)||
       x0<0||y0<0||x1<x0||y1<y0||x1>=2**z||y1>=2**z||x1-x0>5||y1-y0>5)throw Error("Vùng bản đồ không hợp lệ");
    const cells=[],cx=(x0+x1)/2,cy=(y0+y1)/2;
    for(let x=x0;x<=x1;x++)for(let y=y0;y<=y1;y++)cells.push({key:[z,x,y,x,y].join("/"),distance:(x-cx)**2+(y-cy)**2});
    return cells.sort((a,b)=>a.distance-b.distance).map(c=>c.key);
  }
  async function loadReviewedTiles(key,signal,onProgress) {
    const keys=visibleTileKeys(key),results=new Map(),failures=[];
    let next=0,meta=null,unavailable=null;
    async function worker() {
      while(next<keys.length&&!signal.aborted&&!unavailable){
        const cell=keys[next++];
        try{
          const result=await loadReviewedView(cell,signal);
          if(signal.aborted||unavailable)return;
          if(meta&&JSON.stringify(meta)!==JSON.stringify(result.hdvia))throw Error("Phiên bản ô không đồng nhất");
          meta=result.hdvia;results.set(cell,result.features);
        }catch(error){
          if(signal.aborted)return;
          if(error instanceof ReviewedReleaseUnavailable){
            unavailable=error;return;
          }
          failures.push(cell);
        }
        if(meta&&!signal.aborted)onProgress({hdvia:meta,features:[...results.values()].flat(),loaded:results.size,total:keys.length,failed:failures.length});
      }
    }
    await Promise.all(Array.from({length:Math.min(3,keys.length)},()=>worker()));
    if(signal.aborted)throw new DOMException("Aborted","AbortError");
    if(unavailable)throw unavailable;
    if(!meta)throw Error("Chưa tải được ô bản đồ nào");
    return {hdvia:meta,features:[...results.values()].flat(),loaded:results.size,total:keys.length,failed:failures.length};
  }
  function selectMapLabels(candidates,w,h,zoom) {
  const accepted=[], boxes=[], seen=new Set();
  const sorted=candidates.filter(c=>c&&typeof c.name==="string"&&c.name.trim()&&Number.isFinite(c.x)&&Number.isFinite(c.y))
    .map(c=>({...c,name:c.name.trim().slice(0,120),priority:c.kind==="archipelago"?-1:c.kind==="province"?0:c.kind==="commune"?1:2}))
    .filter(c=>zoom>=(c.kind==="province"||c.kind==="archipelago"?5:c.kind==="commune"?10:9))
    .sort((a,b)=>a.priority-b.priority||a.name.localeCompare(b.name,"vi")||a.x-b.x||a.y-b.y);
  for(const c of sorted){
    const key=c.kind+"|"+(c.code||c.name+"|"+Math.round(c.x)+"|"+Math.round(c.y));
    if(seen.has(key))continue;
    if(c.x<0||c.y<0||c.x>w||c.y>h)continue;
    const lines=c.kind==="archipelago"?c.name.split(" - "):[c.name];
    const width=Math.min(730,Math.max(20,...lines.map(line=>Array.from(line).length*7.6)));
    const x=c.kind==="archipelago"?Math.max(3,Math.min(w-width-4,c.x-width/2)):c.x+5;
    const y=c.kind==="archipelago"?Math.max(13,Math.min(h-5-(lines.length-1)*13,c.y-5)):c.y-5;
    const bounds={l:x-2,r:x+width+3,t:y-12,b:y+4+(lines.length-1)*13};
    if(bounds.l<0||bounds.t<0||bounds.r>w||bounds.b>h)continue;
    if(boxes.some(b=>bounds.l<b.r&&bounds.r>b.l&&bounds.t<b.b&&bounds.b>b.t))continue;
    accepted.push({name:c.name,lines,x,y,kind:c.kind});boxes.push(bounds);seen.add(key);
    if(accepted.length>=60)break;
  }
  return accepted;
}
  function drawReviewedLayer(canvas,features,active,project,w,h,zoom) {
    const group=svg("g",{"aria-hidden":"true"});
    const layerGroupsByKey=new Map(layerOrder.map(key=>[key,svg("g",{"data-map-layer":key})]));
    const labels=[];
    const clip=([x,y])=>x>=-30&&x<=w+30&&y>=-30&&y<=h+30;
    function pathFor(lines,close) {
      const validLines=lines.filter(line=>Array.isArray(line)&&line.length>=(close?4:2)&&line.every(p=>Array.isArray(p)&&valid(p[0],p[1])));
      let d="";
      for(const line of validLines){
        const projected=line.map(p=>project(p[0],p[1]));
        let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
        for(const [x,y] of projected){minX=Math.min(minX,x);minY=Math.min(minY,y);maxX=Math.max(maxX,x);maxY=Math.max(maxY,y);}
        if(maxX<-30||maxY<-30||minX>w+30||minY>h+30)continue;
        d+=projected.map(([x,y],i)=>(i?"L":"M")+x.toFixed(1)+","+y.toFixed(1)).join("")+(close?"Z":"");
      }
      return d;
    }
    for(const f of features){
      const layer=f?.properties?.layer,style=layerStyles[layer],g=f?.geometry;
      if(!style||!g||!active.has(layer)||zoom<(layerMinZoom[layer]||0))continue;
      const target=layerGroupsByKey.get(layer);
      if(!target)continue;
      const [stroke,fill,width]=style;
      const add=(lines,closed)=>{const d=pathFor(lines,closed);if(d)target.append(svg("path",{d,stroke:closed&&f.properties.tile_clipped_fill?"none":stroke,fill:closed?fill:"none","stroke-width":width,"fill-rule":"evenodd","stroke-linejoin":"round",...(layer==="rail"?{"stroke-dasharray":"4 3"}:{})}));};
      if(g.type==="LineString")add([g.coordinates],false);
      else if(g.type==="MultiLineString")add(list(g.coordinates),false);
      else if(g.type==="Polygon")add(list(g.coordinates),true);
      else if(g.type==="MultiPolygon")list(g.coordinates).forEach(p=>add(list(p),true));
      else if(g.type==="Point"||g.type==="MultiPoint"){
        const points=g.type==="Point"?[g.coordinates]:list(g.coordinates);
        points.filter(p=>Array.isArray(p)&&valid(p[0],p[1])).forEach(p=>{
          const xy=project(p[0],p[1]);if(!clip(xy))return;
          // A cartographic label anchor must never appear as a destination pin.
          if(f.properties.coordinate_scope!=="cartographic_label_anchor_only"){
            target.append(svg("circle",{cx:xy[0],cy:xy[1],r:2.5,fill:stroke}));
          }
          // Only names and positions in an already reviewed release are eligible.
          // Do not infer an administrative label or anchor from a polygon.
          if(typeof f.properties.name==="string"){
            const kind=f.properties.kind==="archipelago"?"archipelago":
              f.properties.kind==="province"?"province":f.properties.kind==="commune"?"commune":layer;
            labels.push({name:f.properties.name,code:f.properties.code,kind,x:xy[0],y:xy[1]});
          }
        });
      }
    }
    for(const key of layerOrder){const layerGroup=layerGroupsByKey.get(key);if(layerGroup.childNodes.length)group.append(layerGroup);}
    for(const item of selectMapLabels(labels,w,h,zoom)){
      const label=svg("text",{x:item.x,y:item.y,fill:"#e4f4fa","font-size":10,
        stroke:"#082638","stroke-width":2.5,"paint-order":"stroke","stroke-linejoin":"round"});
      if(item.lines.length>1){
        label.setAttribute("aria-label",item.name);
        item.lines.forEach((line,i)=>{const span=svg("tspan",{x:item.x,dy:i?13:0});span.textContent=line;label.append(span);});
      }else label.textContent=item.name;
      group.append(label);
    }
    canvas.append(group);
  }
  let mapResizeObserver=null;
  let disposeReleaseMonitor=()=>{};
  function renderMap(data) {
    disposeReleaseMonitor();
    disposeReleaseMonitor=()=>{};
    if(mapResizeObserver)mapResizeObserver.disconnect();
    mapRoot.replaceChildren();
    const points = list(data.places).filter(p => p && typeof p.name==="string" && valid(p.lon,p.lat));
    const routes = list(data.days).flatMap(d => {
      const g = object(d.route_geometry), coords = list(g.coordinates);
      return ["LIVE_OSRM_GEOJSON","CACHE_OSRM_GEOJSON"].includes(d.route_geometry_status) && g.type==="LineString" && coords.length>=2 && coords.every(p=>Array.isArray(p)&&valid(p[0],p[1])) ? [{day:d.day,coords}] : [];
    });
    list(data.road_segments).forEach(s => {
      const g = object(s.route_geometry), coords = list(g.coordinates);
      if (["OSRM_LIVE_GEOMETRY","OSRM_CACHE_GEOMETRY"].includes(s.route_geometry_status)
          && g.type==="LineString" && coords.length>=2 && coords.length<=20000
          && coords.every(p=>Array.isArray(p)&&valid(p[0],p[1]))) {
        routes.push({day:s.day,coords});
      }
    });
    const hasJourney=points.length>0||routes.length>0;
    const hasBase=mapRoot.dataset.reviewedRelease==="1";
    if (!hasJourney&&!hasBase) {
      mapRoot.append(el("p","Chưa có tọa độ hoặc hình học tuyến đã nhận diện. Không hiển thị vị trí suy đoán."));
      return;
    }
    const mercator=(x,y)=>{const lat=Math.max(-85.05112878,Math.min(85.05112878,y))*Math.PI/180;return [(x+180)/360,(1-Math.log(Math.tan(lat)+1/Math.cos(lat))/Math.PI)/2];};
    const all = points.map(p=>mercator(p.lon,p.lat)).concat(routes.flatMap(r=>r.coords.map(p=>mercator(p[0],p[1]))));
    let minX=1,maxX=0,minY=1,maxY=0;
    all.forEach(([x,y])=>{minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);});
    const mapWidth=()=>Math.max(300,Math.min(760,Math.floor(mapRoot.clientWidth||760)));
    let w=mapWidth();
    const h=380,tile=256;
    const [vnX,vnY]=mercator(110,16);
    const fitJourney=()=>hasJourney?{cx:(minX+maxX)/2,cy:(minY+maxY)/2,z:Math.max(0,Math.min(15,Math.floor(Math.log2(Math.min((w-100)/(tile*Math.max(maxX-minX,1e-8)),(h-80)/(tile*Math.max(maxY-minY,1e-8)))))))}:{cx:vnX,cy:vnY,z:4.5};
    let initial=fitJourney();
    let view={...initial},showRoutes=true,showPoints=true,showRisk=false,selectedDay="";
    let background=null,baseEnabled=false,loadedKey="",requestedKey="",viewTimer=null,viewController=null,requestSerial=0;const activeLayers=new Set();
    let scheduleView=()=>{};
    const weather=object(data.weather), risks=object(data.risk_map);
    const note=el("p",hasBase?"Bản đồ du lịch HDVIA · Dữ liệu tham khảo, không thay thế chỉ dẫn giao thông chính thức.":"Sơ đồ tuyến tham khảo. Bản đồ nền chưa sẵn sàng.");
    const canvas=svg("svg",{viewBox:`0 0 ${w} ${h}`,role:"img","aria-label":"HDVIA Maps – sơ đồ tuyến theo tọa độ"});
    const status=el("p");status.setAttribute("role","status");
    canvas.setAttribute("tabindex","0");
    canvas.setAttribute("aria-label","HDVIA Map – bản đồ du lịch. Dùng phím mũi tên để di chuyển, dấu cộng hoặc trừ để thu phóng.");
    const toolbar=el("div");toolbar.className="map-controls map-primary-toolbar";toolbar.setAttribute("role","group");toolbar.setAttribute("aria-label","Điều khiển bản đồ");
    const panel=el("div");panel.className="map-option-panel";panel.id="hdvia-map-options";panel.hidden=true;
    mapRoot.append(note,toolbar,panel,canvas,status);
    const draw=()=>{
      if(baseEnabled)scheduleView();
      canvas.replaceChildren();
      const scale=tile*2**view.z,left=view.cx*scale-w/2,top=view.cy*scale-h/2;
      const project=(x,y)=>{const [a,b]=mercator(x,y);return [a*scale-left,b*scale-top];};
      if(!background){
        for(let x=0;x<=w;x+=76)canvas.append(svg("line",{x1:x,x2:x,y1:0,y2:h,stroke:"#214659","stroke-width":1}));
        for(let y=0;y<=h;y+=76)canvas.append(svg("line",{x1:0,x2:w,y1:y,y2:y,stroke:"#214659","stroke-width":1}));
      }
      if(background&&loadedKey===viewRequest(view,w,h,tile))drawReviewedLayer(canvas,background.features,activeLayers,project,w,h,Math.max(5,view.z));
      if(showRoutes)routes.filter(r=>!selectedDay||String(r.day)===selectedDay).forEach(r=>canvas.append(svg("polyline",{points:r.coords.map(p=>project(p[0],p[1]).join(",")).join(" "),fill:"none",stroke:"#51dded","stroke-width":4,"stroke-linejoin":"round","stroke-linecap":"round"})));
      if(showPoints)points.forEach((p,i)=>{
        const [x,y]=project(p.lon,p.lat);const risk=String(object(risks[p.name]).level||"").toUpperCase();
        const fill=showRisk?({LOW:"#86efac",MEDIUM:"#ffd166",HIGH:"#fca5a5",CRITICAL:"#f87171"}[risk]||"#b8d1df"):"#f4c45c";
        const dot=svg("circle",{cx:x,cy:y,r:10,fill,stroke:"#082b40","stroke-width":2});
        const label=svg("title");label.textContent=p.name;dot.append(label);canvas.append(dot);
        const n=svg("text",{x,y:y+4,"text-anchor":"middle",fill:"#082b40","font-size":10,"font-weight":"bold"});n.textContent=String(i+1);canvas.append(n);
      });
      const latitude=Math.atan(Math.sinh(Math.PI*(1-2*view.cy)))*180/Math.PI;
      const longitude=view.cx*360-180;
      status.textContent="Tâm sơ đồ: "+latitude.toFixed(4)+"°, "+longitude.toFixed(4)+"° · Mức thu phóng "+view.z;
    };
    const controls=el("div");controls.className="map-controls";controls.setAttribute("role","group");controls.setAttribute("aria-label","Lớp hành trình");
    const btn=(label,fn,target=toolbar,accessibleName=label)=>{const button=el("button",label);button.type="button";button.title=accessibleName;button.setAttribute("aria-label",accessibleName);button.addEventListener("click",fn);target.append(button);return button;};
    const toggle=(label,value,change)=>{const button=btn(label,()=>{value=!value;button.setAttribute("aria-pressed",String(value));button.textContent=(value?"✓ ":"○ ")+label;change(value);draw();},controls);button.setAttribute("aria-pressed",String(value));button.textContent=(value?"✓ ":"○ ")+label;};
    const zoom=(delta)=>{view.z=Math.max(baseEnabled&&mapRoot.dataset.tileRelease==="1"?4.5:0,Math.min(17,view.z+delta));draw();};
    const move=(dx,dy)=>{const step=120/(tile*2**view.z);view.cx=Math.max(0,Math.min(1,view.cx+dx*step));view.cy=Math.max(0,Math.min(1,view.cy+dy*step));draw();};
    const zoomIn=btn("+",()=>zoom(1),toolbar,"Phóng to");zoomIn.className="map-compact";
    const zoomOut=btn("−",()=>zoom(-1),toolbar,"Thu nhỏ");zoomOut.className="map-compact";
    let enableBase=null;
    if(hasBase){
      btn("Việt Nam",()=>{view={cx:vnX,cy:vnY,z:4.5};if(!baseEnabled&&enableBase)enableBase();else draw();},toolbar,"Toàn cảnh Việt Nam");
    }
    btn("Hành trình",()=>{view={...initial};if(baseEnabled&&mapRoot.dataset.tileRelease==="1")view.z=Math.max(4.5,view.z);draw();},toolbar,"Về khung hành trình");
    const layersButton=btn("▱ Lớp bản đồ",()=>{panel.hidden=!panel.hidden;layersButton.setAttribute("aria-expanded",String(!panel.hidden));layersButton.textContent=panel.hidden?"▱ Lớp bản đồ":"Đóng lớp";},toolbar,"Lớp bản đồ và điều khiển");
    layersButton.setAttribute("aria-expanded","false");layersButton.setAttribute("aria-controls",panel.id);
    canvas.addEventListener("keydown",event=>{
      const actions={ArrowLeft:()=>move(-1,0),ArrowRight:()=>move(1,0),ArrowUp:()=>move(0,-1),ArrowDown:()=>move(0,1),"+":()=>zoom(1),"=":()=>zoom(1),"-":()=>zoom(-1)};
      if(actions[event.key]){event.preventDefault();actions[event.key]();}
    });
    // Mouse drag; mobile retains page scrolling and dedicated pan buttons.
    let drag=null;
    canvas.addEventListener("pointerdown",e=>{if(e.pointerType!=="mouse"||e.button!==0)return;const r=canvas.getBoundingClientRect();if(!r.width||!r.height)return;drag={id:e.pointerId,x:e.clientX,y:e.clientY,cx:view.cx,cy:view.cy,sx:w/r.width,sy:h/r.height};canvas.setPointerCapture(e.pointerId);});
    canvas.addEventListener("pointermove",e=>{if(!drag||e.pointerId!==drag.id)return;const scale=tile*2**view.z;view.cx=Math.max(0,Math.min(1,drag.cx-(e.clientX-drag.x)*drag.sx/scale));view.cy=Math.max(0,Math.min(1,drag.cy-(e.clientY-drag.y)*drag.sy/scale));draw();});
    const stopDrag=e=>{if(drag&&drag.id===e.pointerId)drag=null;};
    canvas.addEventListener("pointerup",stopDrag);canvas.addEventListener("pointercancel",stopDrag);canvas.addEventListener("lostpointercapture",stopDrag);
    if(mapRoot.dataset.reviewedRelease==="1"){
      const layerControls=el("section");layerControls.className="map-layer-section";
      const layerSummary=el("h3","Lớp nền và chú giải");layerControls.append(layerSummary);
      const layerBody=el("div");layerControls.append(layerBody);
      const layerHint=el("p","Tổng quan: tỉnh thành, đặc khu và địa lý tự nhiên. Phóng to để xem giao thông và địa danh chi tiết.");layerBody.append(layerHint);
      const creditDetails=el("details");creditDetails.append(el("summary","Nguồn dữ liệu bản đồ"));
      const credits=el("p");creditDetails.append(credits);const baseStatus=el("p");baseStatus.setAttribute("role","status");
      const refreshLayerSummary=()=>{layerSummary.textContent="Lớp bản đồ và chú giải ("+activeLayers.size+" đang bật)";};
      let controlsReady=false;
      let releasePaused=false, recheck=null;
      const cancelView=()=>{
        requestSerial++;
        clearTimeout(viewTimer);
        if(viewController)viewController.abort();
        background=null;loadedKey="";requestedKey="";
        credits.textContent="";
      };
      const cancelRecheck=()=>{
        if(recheck)recheck.abort();
        recheck=null;
      };
      const suspendRelease=(message)=>{
        releasePaused=true;
        cancelRecheck();
        cancelView();
        if(!baseEnabled)return;
        note.textContent="Sơ đồ tuyến tham khảo. Bản đồ nền chưa sẵn sàng.";
        baseStatus.textContent=message;
        draw();
      };
      const checkRelease=async()=>{
        if(!baseEnabled||!canvas.isConnected||document.hidden||!navigator.onLine||recheck)return;
        const controller=new AbortController();recheck=controller;
        const timeout=setTimeout(()=>controller.abort(),8000);
        try{
          const version=mapRoot.dataset.releaseVersion||"";
          const response=await fetch("/api/v1/maps/release-status?v="+encodeURIComponent(version),{
            credentials:"same-origin",cache:"no-store",redirect:"error",signal:controller.signal});
          if(recheck!==controller||!baseEnabled||!canvas.isConnected||document.hidden||!navigator.onLine||controller.signal.aborted)return;
          if(response.status!==204){
            suspendRelease("Chưa xác nhận được phiên bản bản đồ. Hãy tải lại trang nếu phiên bản đã đổi.");
          }else if(releasePaused){
            releasePaused=false;
            draw();
          }
        }catch{
          if(recheck===controller&&baseEnabled&&canvas.isConnected&&!document.hidden&&navigator.onLine)
            suspendRelease("Mất kết nối khi xác minh bản đồ nền. Sơ đồ tuyến vẫn hoạt động.");
        }finally{
          clearTimeout(timeout);
          if(recheck===controller)recheck=null;
        }
      };
      const events=new AbortController();
      const options={signal:events.signal};
      const checkOnReturn=()=>{
        if(document.hidden)suspendRelease("Đang chờ xác minh lại bản đồ nền.");
        else checkRelease();
      };
      document.addEventListener("visibilitychange",checkOnReturn,options);
      window.addEventListener("pagehide",()=>suspendRelease("Đang chờ xác minh lại bản đồ nền."),options);
      window.addEventListener("pageshow",event=>{if(event.persisted)checkOnReturn();},options);
      window.addEventListener("offline",()=>suspendRelease("Mất kết nối. Sơ đồ tuyến vẫn hoạt động."),options);
      window.addEventListener("online",checkOnReturn,options);
      const monitor=setInterval(checkRelease,45000);
      disposeReleaseMonitor=()=>{
        events.abort();clearInterval(monitor);
        cancelRecheck();
        cancelView();
      };
      scheduleView=()=>{
        if(!baseEnabled||releasePaused||document.hidden||!navigator.onLine||!canvas.isConnected||!mapRoot.clientWidth)return;
        const key=viewRequest(view,w,h,tile);
        if(key===loadedKey&&background?.complete){if(requestedKey!==key){requestSerial++;clearTimeout(viewTimer);if(viewController)viewController.abort();requestedKey=key;}return;}
        if(key===requestedKey)return;
        requestedKey=key;const serial=++requestSerial;
        clearTimeout(viewTimer);if(viewController)viewController.abort();
        background=null;loadedKey="";
        credits.textContent="";
        note.textContent="Bản đồ du lịch HDVIA · Dữ liệu tham khảo, không thay thế chỉ dẫn giao thông chính thức.";
        baseStatus.textContent="Đang tải vùng bản đồ…";
        viewTimer=setTimeout(async()=>{
          const controller=new AbortController();viewController=controller;
          const timeout=setTimeout(()=>controller.abort(),12000);
          try{
            const isCurrent=()=>baseEnabled&&canvas.isConnected&&serial===requestSerial&&!controller.signal.aborted;
            const applyResult=(result,complete)=>{
            if(!isCurrent())return;
            background={...result,complete:complete&&!result.failed};loadedKey=key;
            if(!controlsReady){
              const present=[...new Set(result.hdvia.attribution.map(a=>a.layer))].filter(k=>Object.prototype.hasOwnProperty.call(layerStyles,k));
              for(const group of layerGroups){
                const available=group.keys.filter(k=>present.includes(k));
                if(!available.length)continue;
                const heading=el("p",group.title);layerBody.append(heading);
                const buttons=el("div");buttons.className="map-controls";buttons.setAttribute("role","group");buttons.setAttribute("aria-label",group.title);
                available.forEach(k=>{
                  if(defaultLayers.has(k))activeLayers.add(k);
                  const button=el("button");button.type="button";
                  const caption=k==="place"?"Tên tỉnh, xã và đặc khu":layerLabels[k];
                  const sync=()=>{const on=activeLayers.has(k);button.setAttribute("aria-pressed",String(on));button.textContent=(on?"✓ ":"○ ")+caption;};
                  sync();button.addEventListener("click",()=>{if(activeLayers.has(k))activeLayers.delete(k);else activeLayers.add(k);sync();refreshLayerSummary();draw();});
                  buttons.append(button);
                });
                layerBody.append(buttons);
              }
              layerBody.append(el("p","Biên giới đất liền: vàng. Sông, hồ: xanh lam. Đường bộ: vàng nhạt. Đường sắt: tím nét đứt. Tuyến hành trình: cyan nổi bật."));
              refreshLayerSummary();controlsReady=true;
            }
            credits.replaceChildren();
            const link=(url,label)=>{
              try{
                const parsed=new URL(url);
                if(parsed.protocol!=="https:"||parsed.username||parsed.password)return null;
                const a=el("a",label);a.href=parsed.href;a.target="_blank";a.rel="noopener noreferrer";return a;
              }catch{return null;}
            };
            const seenCredits=new Set();
            result.hdvia.attribution.forEach(a=>{
              const key=JSON.stringify([a.credit,a.license,a.source_url,a.license_url,a.modification_note]);
              if(seenCredits.has(key))return;
              seenCredits.add(key);
              if(credits.childNodes.length)credits.append(document.createTextNode(" | "));
              credits.append(link(a.source_url,String(a.credit||""))||document.createTextNode(String(a.credit||"")));
              credits.append(document.createTextNode(" · "));
              credits.append(link(a.license_url,String(a.license||""))||document.createTextNode(String(a.license||"")));
              if(a.modification_note)credits.append(document.createTextNode(" · "+String(a.modification_note)));
            });
            note.textContent="Bản đồ du lịch HDVIA · Tự điều chỉnh chi tiết theo mức phóng to; dùng tham khảo, không thay thế chỉ dẫn giao thông chính thức.";
            baseStatus.textContent=result.total
              ? (complete?(result.failed?"Chỉ tải được ":"Đã tải "):"Đang tải ")+result.loaded+"/"+result.total+" ô bản đồ"+(complete&&result.failed?" · Một số ô chưa tải được; chọn Tải lại vùng bản đồ.":"")
              : (result.features.length?"Đã tải vùng đang xem · "+String(result.hdvia.version||""):"Chưa có dữ liệu nền ở vùng này.");
            draw();
            };
            if(mapRoot.dataset.tileRelease==="1"){
              const result=await loadReviewedTiles(key,controller.signal,r=>applyResult(r,false));
              applyResult(result,true);
            }else{
              const result=await loadReviewedView(key,controller.signal);
              applyResult(result,true);
            }
          }catch(error){
            if(serial!==requestSerial||!baseEnabled||!canvas.isConnected)return;
            if(error instanceof ReviewedReleaseUnavailable){
              suspendRelease("Bản đồ nền chưa sẵn sàng. Sơ đồ tuyến vẫn hoạt động.");
              return;
            }
            const partial=background&&loadedKey===key;
            if(!partial){
              background=null;loadedKey="";credits.textContent="";
              note.textContent="Sơ đồ tuyến tham khảo. Bản đồ nền chưa sẵn sàng.";
              draw();
            }
            baseStatus.textContent=(error.name==="AbortError"?"Tải vùng bản đồ quá thời gian.":String(error.message||"Chưa tải được vùng bản đồ."))+(partial?" Một số ô đã tải; chọn Tải lại vùng bản đồ.":" Sơ đồ tuyến vẫn hoạt động.");
            // Leave requestedKey set to avoid repeated requests until viewport changes or user retries.
          }finally{clearTimeout(timeout);}
        },100);
      };
      const baseActions=el("div");baseActions.className="map-controls";baseActions.setAttribute("aria-label","Bản đồ nền");panel.append(baseActions);
      const load=btn("Bật bản đồ nền HDVIA",()=>{
        if(baseEnabled){
          baseEnabled=false;
          cancelRecheck();
          cancelView();activeLayers.clear();controlsReady=false;layerBody.replaceChildren(layerHint);refreshLayerSummary();baseStatus.textContent="";
          load.textContent="Bật bản đồ nền HDVIA";load.setAttribute("aria-label","Bật bản đồ nền HDVIA");note.textContent="Sơ đồ tuyến theo tọa độ; bản đồ nền đang tắt.";draw();return;
        }
        baseEnabled=true;load.textContent="Tắt bản đồ nền";load.setAttribute("aria-label","Tắt bản đồ nền");if(mapRoot.dataset.tileRelease==="1"&&view.z<4.5)view.z=4.5;
        if(!navigator.onLine)suspendRelease("Mất kết nối. Sơ đồ tuyến vẫn hoạt động.");
        else if(releasePaused)checkRelease();
        else draw();
      },baseActions);
      enableBase=()=>{if(!baseEnabled)load.click();};
      btn("Tải lại bản đồ",()=>{if(baseEnabled){cancelView();if(releasePaused)checkRelease();else draw();}},baseActions);
      panel.append(layerControls);
      mapRoot.append(baseStatus,creditDetails);
    }
    toggle("Tuyến đường",true,v=>showRoutes=v);
    toggle("Điểm đến",true,v=>showPoints=v);
    toggle("Màu cảnh báo",false,v=>showRisk=v);
    const panControls=el("div");panControls.className="map-controls map-pan-controls";panControls.setAttribute("role","group");panControls.setAttribute("aria-label","Di chuyển bản đồ");
    [["←",-1,0,"Sang trái"],["→",1,0,"Sang phải"],["↑",0,-1,"Lên trên"],["↓",0,1,"Xuống dưới"]].forEach(([label,dx,dy,name])=>btn(label,()=>move(dx,dy),panControls,name));
    mapRoot.insertBefore(panControls,status);
    if(routes.length>1){const days=el("select");days.setAttribute("aria-label","Chọn tuyến theo ngày");const option=el("option","Tất cả ngày");option.value="";days.append(option);[...new Set(routes.map(r=>String(r.day)))].forEach(day=>{const o=el("option","Ngày "+day);o.value=day;days.append(o);});days.addEventListener("change",()=>{selectedDay=days.value;draw();});controls.append(days);}
    const journeyTitle=el("h3","Hiển thị");panel.append(journeyTitle,controls);
    mapRoot.append(el("p",routes.length?"Đường xanh: tuyến đường bộ tham khảo. Chặng thiếu dữ liệu không hiển thị.":"Chỉ hiển thị điểm đến; chưa có tuyến đường."),el("p","Màu cảnh báo: xanh – thấp; vàng – trung bình; hồng/đỏ – cao hoặc rất cao; xám – chưa xác định."));
    const key=el("div");key.className="map-key";
    const detail=el("p");detail.setAttribute("role","status");
    points.forEach((p,i)=>{
      const link=el("button",(i+1)+". "+p.name);link.type="button";
      link.addEventListener("click",()=>{
        const [cx,cy]=mercator(p.lon,p.lat);view={cx,cy,z:Math.max(view.z,14)};draw();
        const forecasts=list(weather[p.name]);const current=forecasts[0]||{};const risk=object(risks[p.name]);
        detail.textContent=p.name+" · "+p.lat.toFixed(5)+"°, "+p.lon.toFixed(5)+" · Cảnh báo: "+riskLabel(risk.level)+(forecasts.length?" · Dự báo "+text(current.date)+": "+text(current.tmax)+"/"+text(current.tmin)+" °C, mưa "+(current.rain==null?"chưa có":text(current.rain)+"%"):" · Chưa có dự báo.");
      });key.append(link);
    });
    mapRoot.append(key,detail);if(enableBase)enableBase();else draw();
    let resizeFrame=null;
    mapResizeObserver=new ResizeObserver(()=>{
      if(resizeFrame!==null)return;
      resizeFrame=requestAnimationFrame(()=>{
        resizeFrame=null;
        if(!canvas.isConnected||!mapRoot.clientWidth)return;
        const width=mapWidth();
        if(width===w){scheduleView();return;}
        const minimum=baseEnabled&&mapRoot.dataset.tileRelease==="1"?4.5:0;
        const atInitial=view.cx===initial.cx&&view.cy===initial.cy&&view.z===Math.max(minimum,initial.z);
        w=width;initial=fitJourney();
        if(atInitial)view={...initial,z:Math.max(minimum,initial.z)};
        canvas.setAttribute("viewBox",`0 0 ${w} ${h}`);
        draw();
      });
    });
    mapResizeObserver.observe(mapRoot);
  }
  function renderAnalysis(data) {
    const section=(id,heading)=>{const node=document.getElementById(id);node.replaceChildren(el("h3",heading));return node;};
    const weather=section("thoi-tiet","Thời tiết 7 ngày theo điểm");
    const entries=Object.entries(object(data.weather)).filter(([,rows])=>list(rows).length);
    if(!entries.length)weather.append(el("p","Chưa có dự báo."));
    entries.forEach(([name,rows])=>{
      const details=el("details");details.open=!window.matchMedia("(max-width: 800px)").matches;details.append(el("summary",name+" · "+Math.min(list(rows).length,7)+" ngày"));
      const table=el("table"),head=el("thead"),tr=el("tr");["Ngày","Nhiệt độ","Mưa","Gió"].forEach(x=>tr.append(el("th",x)));head.append(tr);table.append(head);
      const tbody=el("tbody");list(rows).slice(0,7).forEach(w=>{if(!w||typeof w!=="object")return;const tr=el("tr");[text(w.date),text(w.tmax)+"/"+text(w.tmin)+" °C",w.rain==null?"—":text(w.rain)+"%",w.wind==null?"—":text(w.wind)+" km/h"].forEach(x=>tr.append(el("td",x)));tbody.append(tr);});table.append(tbody);details.append(table);weather.append(details);
    });
    const risk=section("canh-bao","Cảnh báo an toàn");const risks=Object.entries(object(data.risk_map));
    if(!risks.length)risk.append(el("p","Chưa có đánh giá rủi ro; không đồng nghĩa với an toàn."));
    risks.forEach(([name,r])=>{const p=el("p",name+" · "+riskLabel(r?.level));risk.append(p);if(r?.reason)risk.append(el("p",r.reason));if(r?.action)risk.append(el("p",r.action));});
    const wind=section("gio-song","Gió và sóng");const marine=Object.entries(object(object(data.live_data_fusion).destinations));let marineCount=0;
    marine.forEach(([name,d])=>{const m=object(object(d?.marine).summary);if(m.wave_height!=null||m.wind_speed_kmh!=null||m.wind_speed!=null){marineCount++;wind.append(el("p",name+": sóng "+(m.wave_height!=null?text(m.wave_height)+" m":"chưa có")+"; gió "+(m.wind_speed_kmh!=null?text(m.wind_speed_kmh)+" km/h":m.wind_speed!=null?text(m.wind_speed)+" (đơn vị theo nguồn)":"chưa có")));}});if(!marineCount)wind.append(el("p","Chưa có dữ liệu biển. Gió dự báo trên đất liền xem trong bảng thời tiết."));
    const distance=section("lo-trinh","Khoảng cách và di chuyển");const days=list(data.days);if(!days.length)distance.append(el("p","Chưa có hành trình."));
    days.forEach(d=>distance.append(el("p","Ngày "+text(d.day)+": "+(d.interday_transfer_from?"chặng đường bộ đề xuất từ "+text(d.interday_transfer_from)+" · ":"")+(d.interday_transfer_unknown?"chặng nối cần xác nhận phương tiện/thời lượng · ":"")+(d.distance_km==null?"chưa có khoảng cách":text(d.distance_km)+" km")+" · "+(d.estimated_drive_minutes==null?"chưa có thời lượng":text(d.estimated_drive_minutes)+" phút")+" · "+(d.routing_confidence==="LIVE"?"tuyến từ nguồn trực tuyến":(d.routing_confidence==="CACHE"?"tuyến từ dữ liệu đã lưu":"ước tính hoặc chưa xác nhận")))));
    const plan=section("du-phong","Phương án dự phòng");const plans=list(data.plan_b);if(!plans.length)plan.append(el("p","Chưa có phương án đề xuất."));
    plans.forEach(p=>{plan.append(el("p","Ngày "+text(p.day)+": "+text(p.action)));if(p.plan_c)plan.append(el("p",p.plan_c));});
    const exp=section("kinh-nghiem-hdv","Kinh nghiệm HDV");const contexts=list(data.destination_context).filter(d=>d&&d.best_for);if(!contexts.length)exp.append(el("p","Chưa có gợi ý phù hợp."));
    contexts.forEach(d=>exp.append(el("p",text(d.name)+": "+text(d.best_for))));
    return {
      "thoi-tiet": entries.length > 0,
      "canh-bao": days.length > 0 || risks.length > 0,
      "gio-song": marineCount > 0,
      "lo-trinh": days.length > 0,
      "du-phong": plans.length > 0,
      "kinh-nghiem-hdv": contexts.length > 0
    };
  }
  const mobileRoot=document.querySelector(".hdvia-workspace-a");
  const contextPanel=document.getElementById("journey-tools");
  const itineraryPanel = document.getElementById("journey-itinerary");
  const mainColumn = mobileRoot.querySelector(".workspace-a-main");
  const itineraryPosition = document.createComment("Vị trí lịch trình trong bảng ngữ cảnh");
  itineraryPanel.before(itineraryPosition);
  const desktopMedia = window.matchMedia("(min-width: 1050px)");
  function placeItinerary() {
    if (desktopMedia.matches && !itineraryPanel.hidden) {
      if (itineraryPanel.parentElement !== mainColumn) mainColumn.append(itineraryPanel);
    } else if (itineraryPanel.previousSibling !== itineraryPosition) {
      itineraryPosition.after(itineraryPanel);
    }
  }
  desktopMedia.addEventListener("change", placeItinerary);
  const mobileMedia=window.matchMedia("(max-width: 800px)");
  const mobilePanels=["journey-map","journey-itinerary","journey-knowledge","journey-feedback"];
  const analysisPanels=["thoi-tiet","canh-bao","gio-song","lo-trinh","du-phong","kinh-nghiem-hdv"];
  const allMobilePanels=[...mobilePanels,...analysisPanels];
  const mobileControls=()=>Array.from(document.querySelectorAll("[data-mobile-target]"));
  let mobileActive=null;
  let hasContext=false;
  let availablePanels = new Set();
  function applyMobilePanels(){
    if(!mobileRoot)return;
    mobileRoot.classList.add("mobile-panels-ready");
    allMobilePanels.forEach(id=>document.getElementById(id)?.classList.toggle("mobile-section-closed",id!==mobileActive));
    document.getElementById("journey-analysis")?.classList.toggle("mobile-section-closed",!analysisPanels.includes(mobileActive));
    mobileControls().forEach(control=>{
      const id=control.dataset.mobileTarget;
      if(id==="journey-assistant"){
        if(mobileActive===null)control.setAttribute("aria-current","page");
        else control.removeAttribute("aria-current");
      }else control.setAttribute("aria-expanded",String(id===mobileActive && mobileMedia.matches));
    });
  }
  function openMobilePanel(id,scroll=true){
    if(!mobileMedia.matches)return;
    mobileActive=allMobilePanels.includes(id)&&mobileActive!==id?id:null;
    if(mobileActive&&contextPanel)contextPanel.open=true;
    applyMobilePanels();
    if(scroll){
      const target=document.getElementById(mobileActive||"journey-assistant");
      target?.scrollIntoView({block:"start",behavior:"auto"});
    }
  }
  document.addEventListener("click",event=>{
    const control=event.target.closest("[data-mobile-target]");
    if(control&&mobileMedia.matches){
      event.preventDefault();openMobilePanel(control.dataset.mobileTarget);return;
    }
    const link=event.target.closest('a[href="#journey-assistant"]');
    if(link&&mobileMedia.matches){event.preventDefault();mobileActive=null;applyMobilePanels();document.getElementById("journey-assistant")?.scrollIntoView({block:"start"});}
  });
  mobileMedia.addEventListener("change",applyMobilePanels);
  function updateMobileRisk(data){
    const node=document.getElementById("mobile-risk-summary");
    if(!node)return;
    if(!availablePanels.has("canh-bao")){node.hidden=true;node.replaceChildren();return;}
    const risks=Object.entries(object(data.risk_map));
    const serious=risks.filter(([,r])=>["HIGH","CRITICAL","VERY_HIGH"].includes(String(r?.level||"").toUpperCase()));
    const official=risks.some(([,r])=>list(r?.official_alerts).length)||list(data.plan_b).some(p=>list(p?.official_alerts).length);
    const unknown=!risks.length||risks.some(([,r])=>!["LOW","MEDIUM","HIGH","CRITICAL","VERY_HIGH"].includes(String(r?.level||"").toUpperCase()));
    node.replaceChildren();
    if(!serious.length&&!official&&!unknown){node.hidden=true;return;}
    const messages=[];
    if(serious.length)messages.push("Cảnh báo mức cao: "+serious.map(([name])=>name).join(", ")+".");
    if(official)messages.push("Có thông báo an toàn cần xem.");
    if(unknown)messages.push("Thông tin an toàn chưa đầy đủ.");
    node.append(el("span",messages.join(" ")));
    const button=el("button","Xem cảnh báo");button.type="button";button.dataset.mobileTarget="canh-bao";button.setAttribute("aria-controls","canh-bao");node.append(button);
    node.hidden=false;
  }
  function revealFragment(){
    const id=location.hash.slice(1);
    const target=document.getElementById(id);
    if(target&&hasContext&&contextPanel?.contains(target)){
      contextPanel.open=true;
      const panel = target.closest(".workspace-a-panel")?.id || id;
      if(availablePanels.has(panel))mobileActive=panel;
    }else if(id==="journey-assistant"){
      mobileActive=null;
    }
    applyMobilePanels();
  }
  revealFragment();
  window.addEventListener("hashchange",revealFragment);
  const feedback=document.getElementById("journey-feedback"),feedbackForm=document.getElementById("workspace-feedback-form"),feedbackStatus=document.getElementById("workspace-feedback-status");
  let feedbackJourney=null;
  function render(data) {
    if (!data || typeof data!=="object") return;
    renderMap(data);
    const analysisVisibility = renderAnalysis(data);
    feedbackJourney=Number.isSafeInteger(data.journey_id)&&data.journey_id>0?data.journey_id:null;
    const visibility = {
      ...analysisVisibility,
      "journey-itinerary": list(data.days).length > 0,
      "journey-map": Boolean(mapRoot.querySelector("svg")),
      "journey-knowledge": Boolean(document.querySelector("#workspace-knowledge-content .ai-knowledge-item")),
      "journey-feedback": Boolean(feedbackJourney),
      "journey-analysis": Object.values(analysisVisibility).some(Boolean)
    };
    const newItinerary = visibility["journey-itinerary"] && !availablePanels.has("journey-itinerary");
    availablePanels = new Set(Object.keys(visibility).filter(id => visibility[id]));
    const showContext = availablePanels.size > 0;
    for (const [id, visible] of Object.entries(visibility)) {
      document.getElementById(id).hidden = !visible;
    }
    placeItinerary();
    for (const control of document.querySelectorAll("[data-mobile-target], [data-context-target]")) {
      const target = control.dataset.mobileTarget || control.dataset.contextTarget;
      control.hidden = target !== "journey-assistant" && !availablePanels.has(target);
    }
    contextPanel.hidden = !showContext;
    contextPanel.querySelector("summary").textContent = visibility["journey-itinerary"]
      ? "Thông tin hành trình" : "Thông tin thực địa";
    if(showContext&&!hasContext&&contextPanel)contextPanel.open=true;
    if (newItinerary) mobileActive = "journey-itinerary";
    else if (!availablePanels.has(mobileActive)) mobileActive = null;
    hasContext=showContext;
    if(feedback&&feedbackForm){feedbackForm.reset();feedbackStatus.textContent="";}
    updateMobileRisk(data);
    revealFragment();
  }
  if(feedbackForm)feedbackForm.addEventListener("submit",async e=>{
    e.preventDefault();if(!feedbackJourney)return;
    const id=feedbackJourney,button=feedbackForm.querySelector('button[type="submit"]');button.disabled=true;
    try{
      const token=document.querySelector('#journey-chat-form input[name="csrf_token"]')?.value||"";
      const response=await fetch(feedbackForm.getAttribute("action"),{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-CSRF-Token":token},body:JSON.stringify({journey_id:id,score:Number(document.getElementById("workspace-score").value),comment:document.getElementById("workspace-comment").value})});
      const result=await response.json();if(!response.ok||!result.ok)throw new Error("Không thể gửi đánh giá. Vui lòng thử lại.");
      if(feedbackJourney===id){feedbackStatus.textContent="Đã ghi nhận đánh giá.";feedbackForm.reset();}
    }catch(e){if(feedbackJourney===id)feedbackStatus.textContent="Không thể gửi đánh giá. Vui lòng thử lại.";}
    finally{button.disabled=false;}
  });
  const initial=document.getElementById("workspace-initial-data");
  if(initial){try{render(JSON.parse(initial.textContent));}catch(e){mapRoot.replaceChildren(el("p","Không thể đọc dữ liệu tuyến. Hãy thử lại."));}}
  document.addEventListener("hdvia:workspace-result", e=>render(e.detail||{}));
})();
