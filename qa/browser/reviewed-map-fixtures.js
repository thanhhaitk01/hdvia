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
