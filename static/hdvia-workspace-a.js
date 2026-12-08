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
  // HDVIA Maps: local coordinate renderer, no external map tiles or navigation links.
  // Geographic background data remains quarantined until reviewed and licensed for publication.
  function renderMap(data) {
    mapRoot.replaceChildren();
    const points = list(data.places).filter(p => p && typeof p.name==="string" && valid(p.lon,p.lat));
    const routes = list(data.days).flatMap(d => {
      const g = object(d.route_geometry), coords = list(g.coordinates);
      return d.route_geometry_status==="LIVE_OSRM_GEOJSON" && g.type==="LineString" && coords.length>=2 && coords.every(p=>Array.isArray(p)&&valid(p[0],p[1])) ? [{day:d.day,coords}] : [];
    });
    if (!points.length && !routes.length) {
      mapRoot.append(el("p","Chưa có tọa độ hoặc hình học tuyến đã nhận diện. Không hiển thị vị trí suy đoán."));
      return;
    }
    const mercator=(x,y)=>{const lat=Math.max(-85.05112878,Math.min(85.05112878,y))*Math.PI/180;return [(x+180)/360,(1-Math.log(Math.tan(lat)+1/Math.cos(lat))/Math.PI)/2];};
    const all = points.map(p=>mercator(p.lon,p.lat)).concat(routes.flatMap(r=>r.coords.map(p=>mercator(p[0],p[1]))));
    let minX=1,maxX=0,minY=1,maxY=0;
    all.forEach(([x,y])=>{minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);});
    const w=760,h=380,tile=256;
    const initial={cx:(minX+maxX)/2,cy:(minY+maxY)/2,z:Math.max(0,Math.min(15,Math.floor(Math.log2(Math.min((w-100)/(tile*Math.max(maxX-minX,1e-8)),(h-80)/(tile*Math.max(maxY-minY,1e-8)))))))};
    let view={...initial},showRoutes=true,showPoints=true,showRisk=false,selectedDay="";
    const weather=object(data.weather), risks=object(data.risk_map);
    const note=el("p","Sơ đồ tuyến theo tọa độ thực tế đã nhận diện. Bản đồ nền địa lý chưa được duyệt; sơ đồ không thể hiện địa giới hay phạm vi chủ quyền.");
    const canvas=svg("svg",{viewBox:"0 0 760 380",role:"img","aria-label":"HDVIA Maps – sơ đồ tuyến theo tọa độ"});
    const status=el("p");status.setAttribute("role","status");
    mapRoot.append(note,canvas,status);
    const draw=()=>{
      canvas.replaceChildren();
      const scale=tile*2**view.z,left=view.cx*scale-w/2,top=view.cy*scale-h/2;
      const project=(x,y)=>{const [a,b]=mercator(x,y);return [a*scale-left,b*scale-top];};
      for(let x=0;x<=w;x+=76)canvas.append(svg("line",{x1:x,x2:x,y1:0,y2:h,stroke:"#214659","stroke-width":1}));
      for(let y=0;y<=h;y+=76)canvas.append(svg("line",{x1:0,x2:w,y1:y,y2:y,stroke:"#214659","stroke-width":1}));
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
    const controls=el("div");controls.className="map-controls";
    const btn=(label,fn)=>{const button=el("button",label);button.type="button";button.addEventListener("click",fn);controls.append(button);return button;};
    const toggle=(label,value,change)=>{const button=btn(label,()=>{value=!value;button.setAttribute("aria-pressed",String(value));change(value);draw();});button.setAttribute("aria-pressed",String(value));};
    toggle("Tuyến đường",true,v=>showRoutes=v);
    toggle("Điểm đến",true,v=>showPoints=v);
    toggle("Màu cảnh báo",false,v=>showRisk=v);
    btn("Phóng to",()=>{view.z=Math.min(17,view.z+1);draw();});
    btn("Thu nhỏ",()=>{view.z=Math.max(0,view.z-1);draw();});
    [["←", -1,0],["→",1,0],["↑",0,-1],["↓",0,1]].forEach(([label,dx,dy])=>btn(label,()=>{const step=120/(tile*2**view.z);view.cx=Math.max(0,Math.min(1,view.cx+dx*step));view.cy=Math.max(0,Math.min(1,view.cy+dy*step));draw();}));
    btn("Đặt lại",()=>{view={...initial};draw();});
    if(routes.length>1){const days=el("select");days.setAttribute("aria-label","Chọn tuyến theo ngày");const option=el("option","Tất cả ngày");option.value="";days.append(option);[...new Set(routes.map(r=>String(r.day)))].forEach(day=>{const o=el("option","Ngày "+day);o.value=day;days.append(o);});days.addEventListener("change",()=>{selectedDay=days.value;draw();});controls.append(days);}
    mapRoot.append(controls,el("p",routes.length?"Đường cyan: tuyến đường từ OSRM.":"Chỉ hiển thị các điểm; chưa có hình học tuyến đường xác minh."),el("p","Màu cảnh báo: xanh – thấp; vàng – trung bình; hồng/đỏ – cao hoặc rất cao; xám – chưa xác định."));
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
    mapRoot.append(key,detail);draw();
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
    days.forEach(d=>distance.append(el("p","Ngày "+text(d.day)+": "+(d.distance_km==null?"chưa có khoảng cách":text(d.distance_km)+" km")+" · "+(d.estimated_drive_minutes==null?"chưa có thời lượng":text(d.estimated_drive_minutes)+" phút")+" · "+(d.routing_confidence==="LIVE"?"tuyến từ nguồn trực tuyến":"ước tính hoặc chưa xác nhận"))));
    const plan=section("du-phong","Phương án dự phòng");const plans=list(data.plan_b);if(!plans.length)plan.append(el("p","Chưa có phương án đề xuất."));
    plans.forEach(p=>{plan.append(el("p","Ngày "+text(p.day)+": "+text(p.action)));if(p.plan_c)plan.append(el("p",p.plan_c));});
    const exp=section("kinh-nghiem-hdv","Gợi ý trải nghiệm HDV");const contexts=list(data.destination_context).filter(d=>d&&d.best_for);if(!contexts.length)exp.append(el("p","Chưa có gợi ý phù hợp."));
    contexts.forEach(d=>exp.append(el("p",text(d.name)+": "+text(d.best_for))));
  }
  const feedback=document.getElementById("journey-feedback"),feedbackForm=document.getElementById("workspace-feedback-form"),feedbackStatus=document.getElementById("workspace-feedback-status");
  let feedbackJourney=null;
  function render(data) {
    if (!data || typeof data!=="object") return;
    renderMap(data);renderAnalysis(data);
    feedbackJourney=Number.isSafeInteger(data.journey_id)&&data.journey_id>0?data.journey_id:null;
    if(feedback&&feedbackForm){feedback.hidden=!feedbackJourney;feedbackForm.reset();feedbackStatus.textContent="";}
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
