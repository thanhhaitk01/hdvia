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
  const riskLabel = level => ({LOW:"Thấp",MEDIUM:"Trung bình",HIGH:"Cao",CRITICAL:"Rất cao",UNKNOWN:"Chưa xác định"}[String(level||"").toUpperCase()] || "Chưa xác định");
  function renderMap(data) {
    mapRoot.replaceChildren();
    const points = list(data.places).filter(p => p && typeof p.name==="string" && valid(p.lon,p.lat));
    const days = list(data.days);
    const routes = days.flatMap(d => {
      const g = object(d.route_geometry);
      const coords = list(g.coordinates);
      return d.route_geometry_status==="LIVE_OSRM_GEOJSON" && g.type==="LineString" && coords.length>=2 && coords.every(p=>Array.isArray(p)&&valid(p[0],p[1])) ? [coords] : [];
    });
    if (!points.length && !routes.length) {
      mapRoot.append(el("p","Chưa có tọa độ hoặc hình học tuyến đã nhận diện. Không hiển thị vị trí suy đoán."));
      return;
    }
    const all = points.map(p=>[p.lon,p.lat]).concat(routes.flat());
    const xs=all.map(p=>p[0]),ys=all.map(p=>p[1]);
    const minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
    const midX=(minX+maxX)/2,midY=(minY+maxY)/2;
    const ratio=Math.max(0.01,Math.cos(midY*Math.PI/180));
    const scale=Math.min(680/Math.max((maxX-minX)*ratio,.001),320/Math.max(maxY-minY,.001));
    const project=(x,y)=>[380+(x-midX)*ratio*scale,190-(y-midY)*scale];
    const canvas=svg("svg",{viewBox:"0 0 760 380",role:"img","aria-label":"Sơ đồ tọa độ điểm đến và tuyến đường"});
    const title=svg("title");title.textContent="Sơ đồ tuyến dựa trên tọa độ; không phải bản đồ nền";canvas.append(title);
    routes.forEach(r=>{canvas.append(svg("polyline",{points:r.map(p=>project(p[0],p[1]).join(",")).join(" "),fill:"none",stroke:"#51dded","stroke-width":4,"stroke-linejoin":"round","stroke-linecap":"round"}));});
    points.forEach((p,i)=>{const [x,y]=project(p.lon,p.lat);const dot=svg("circle",{cx:x,cy:y,r:10,fill:"#f4c45c",stroke:"#082b40","stroke-width":2});const label=svg("title");label.textContent=p.name;dot.append(label);canvas.append(dot);const n=svg("text",{x,y:y+4,"text-anchor":"middle",fill:"#082b40","font-size":10,"font-weight":"bold"});n.textContent=String(i+1);canvas.append(n);});
    mapRoot.append(el("p",routes.length ? "Tuyến OSRM có hình học được vẽ theo tọa độ. Sơ đồ không có bản đồ nền." : "Chỉ hiển thị các điểm theo tọa độ; chưa có hình học tuyến đường đã xác minh."));
    mapRoot.append(canvas);
    let zoom=1;
    const controls=el("div");controls.className="map-controls";
    [["Phóng to",()=>Math.min(4,zoom*1.4)],["Thu nhỏ",()=>Math.max(1,zoom/1.4)],["Đặt lại",()=>1]].forEach(([label,fn])=>{const btn=el("button",label);btn.type="button";btn.addEventListener("click",()=>{zoom=fn();const w=760/zoom,h=380/zoom;canvas.setAttribute("viewBox",[(760-w)/2,(380-h)/2,w,h].join(" "));});controls.append(btn);});
    mapRoot.append(controls);
    const key=el("div");key.className="map-key";
    points.forEach((p,i)=>{const link=el("a",(i+1)+". "+p.name);link.href="https://www.openstreetmap.org/?mlat="+encodeURIComponent(p.lat)+"&mlon="+encodeURIComponent(p.lon)+"#map=14/"+encodeURIComponent(p.lat)+"/"+encodeURIComponent(p.lon);link.target="_blank";link.rel="noopener noreferrer";key.append(link);});
    mapRoot.append(key);
  }
  function renderAnalysis(data) {
    analysis.replaceChildren();
    const section=(heading)=>{const node=el("section");node.append(el("h3",heading));analysis.append(node);return node;};
    const weather=section("Thời tiết 7 ngày theo điểm");
    const entries=Object.entries(object(data.weather)).filter(([,rows])=>list(rows).length);
    if(!entries.length)weather.append(el("p","Chưa có dự báo."));
    entries.forEach(([name,rows])=>{
      const details=el("details");details.open=true;details.append(el("summary",name));
      const table=el("table"),head=el("thead"),tr=el("tr");["Ngày","Nhiệt độ","Mưa","Gió"].forEach(x=>tr.append(el("th",x)));head.append(tr);table.append(head);
      const tbody=el("tbody");list(rows).slice(0,7).forEach(w=>{if(!w||typeof w!=="object")return;const tr=el("tr");[text(w.date),text(w.tmax)+"/"+text(w.tmin)+" °C",w.rain==null?"—":text(w.rain)+"%",w.wind==null?"—":text(w.wind)+" km/h"].forEach(x=>tr.append(el("td",x)));tbody.append(tr);});table.append(tbody);details.append(table);weather.append(details);
    });
    const risk=section("Cảnh báo an toàn");const risks=Object.entries(object(data.risk_map));
    if(!risks.length)risk.append(el("p","Chưa có đánh giá rủi ro; không đồng nghĩa với an toàn."));
    risks.forEach(([name,r])=>{const p=el("p",name+" · "+riskLabel(r?.level));risk.append(p);if(r?.reason)risk.append(el("p",r.reason));if(r?.action)risk.append(el("p",r.action));});
    const wind=section("Gió và sóng");const marine=Object.entries(object(object(data.live_data_fusion).destinations));let marineCount=0;
    marine.forEach(([name,d])=>{const m=object(object(d?.marine).summary);if(m.wave_height!=null||m.wind_speed_kmh!=null||m.wind_speed!=null){marineCount++;wind.append(el("p",name+": sóng "+(m.wave_height!=null?text(m.wave_height)+" m":"chưa có")+"; gió "+(m.wind_speed_kmh!=null?text(m.wind_speed_kmh)+" km/h":m.wind_speed!=null?text(m.wind_speed)+" (đơn vị theo nguồn)":"chưa có")));}});if(!marineCount)wind.append(el("p","Chưa có dữ liệu biển. Gió dự báo trên đất liền xem trong bảng thời tiết."));
    const distance=section("Khoảng cách và di chuyển");const days=list(data.days);if(!days.length)distance.append(el("p","Chưa có hành trình."));
    days.forEach(d=>distance.append(el("p","Ngày "+text(d.day)+": "+(d.distance_km==null?"chưa có khoảng cách":text(d.distance_km)+" km")+" · "+(d.estimated_drive_minutes==null?"chưa có thời lượng":text(d.estimated_drive_minutes)+" phút")+" · "+(d.routing_confidence==="LIVE"?"tuyến từ nguồn trực tuyến":"ước tính hoặc chưa xác nhận"))));
    const plan=section("Phương án dự phòng");const plans=list(data.plan_b);if(!plans.length)plan.append(el("p","Chưa có phương án đề xuất."));
    plans.forEach(p=>{plan.append(el("p","Ngày "+text(p.day)+": "+text(p.action)));if(p.plan_c)plan.append(el("p",p.plan_c));});
    const exp=section("Gợi ý trải nghiệm HDV");const contexts=list(data.destination_context).filter(d=>d&&d.best_for);if(!contexts.length)exp.append(el("p","Chưa có gợi ý phù hợp."));
    contexts.forEach(d=>exp.append(el("p",text(d.name)+": "+text(d.best_for))));
  }
  function render(data) { if (!data || typeof data!=="object") return; renderMap(data);renderAnalysis(data); }
  const initial=document.getElementById("workspace-initial-data");
  if(initial){try{render(JSON.parse(initial.textContent));}catch(e){mapRoot.replaceChildren(el("p","Không thể đọc dữ liệu tuyến. Hãy thử lại."));}}
  document.addEventListener("hdvia:workspace-result", e=>{const data=e.detail||{};if(list(data.days).length||list(data.places).length||Object.keys(object(data.weather)).length)render(data);});
})();
