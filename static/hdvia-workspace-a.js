(function () {
  "use strict";
  const mapRoot = document.getElementById("workspace-map-content");
  const analysis = document.getElementById("workspace-analysis-content");
  if (!mapRoot || !analysis) return;
  const list = value => Array.isArray(value) ? value : [];
  const object = value => value && typeof value === "object" && !Array.isArray(value) ? value : {};
  const text = value => value == null || value === "" ? "—" : String(value);
  const el = (tag, value) => { const node = document.createElement(tag); if (value != null) node.textContent = String(value); return node; };
  const ui = (vi, en) => document.documentElement?.dataset?.language === "en" ? en : vi;
  const riskLabel = level => ({LOW:ui("Thấp", "Low"),MEDIUM:ui("Trung bình", "Moderate"),HIGH:ui("Cao", "High"),CRITICAL:ui("Rất cao", "Critical"),VERY_HIGH:ui("Rất cao", "Very high"),UNKNOWN:ui("Chưa xác định", "Unknown")}[String(level||"").toUpperCase()] || ui("Chưa xác định", "Unknown"));
  const headings = {
    "thoi-tiet": "Seven-day weather by place",
    "canh-bao": "Safety alerts",
    "gio-song": "Wind and waves",
    "lo-trinh": "Distance and travel time",
    "du-phong": "Backup plan",
    "kinh-nghiem-hdv": "Guide tips"
  };
  function renderAnalysis(data) {
    const section=(id,heading)=>{const node=document.getElementById(id);node.textContent="";node.append(el("h3",ui(heading, headings[id] || heading)));return node;};
    const weather=section("thoi-tiet","Thời tiết 7 ngày theo điểm");
    const entries=Object.entries(object(data.weather)).filter(([,rows])=>list(rows).length);
    if(!entries.length)weather.append(el("p",ui("Chưa có dự báo.", "No forecast available.")));
    entries.forEach(([name,rows])=>{
      const details=el("details");details.open=!window.matchMedia("(max-width: 800px)").matches;details.append(el("summary",name+" · "+Math.min(list(rows).length,7)+ui(" ngày", " days")));
      const table=el("table"),head=el("thead"),tr=el("tr");[ui("Ngày", "Date"),ui("Nhiệt độ", "Temperature"),ui("Mưa", "Rain"),ui("Gió", "Wind")].forEach(x=>tr.append(el("th",x)));head.append(tr);table.append(head);
      const tbody=el("tbody");list(rows).slice(0,7).forEach(w=>{if(!w||typeof w!=="object")return;const tr=el("tr");[text(w.date),text(w.tmax)+"/"+text(w.tmin)+" °C",w.rain==null?"—":text(w.rain)+"%",w.wind==null?"—":text(w.wind)+" km/h"].forEach(x=>tr.append(el("td",x)));tbody.append(tr);});table.append(tbody);details.append(table);weather.append(details);
    });
    const risk=section("canh-bao","Cảnh báo an toàn");const risks=Object.entries(object(data.risk_map));
    if(!risks.length)risk.append(el("p",ui("Chưa có đánh giá rủi ro; không đồng nghĩa với an toàn.", "Risk has not been assessed. Conditions may be unsafe.")));
    risks.forEach(([name,r])=>{const p=el("p",name+" · "+riskLabel(r?.level));risk.append(p);if(r?.reason)risk.append(el("p",r.reason));if(r?.action)risk.append(el("p",r.action));});
    const wind=section("gio-song","Gió và sóng");const marine=Object.entries(object(object(data.live_data_fusion).destinations));let marineCount=0;
    marine.forEach(([name,d])=>{const m=object(object(d?.marine).summary);if(m.wave_height!=null||m.wind_speed_kmh!=null||m.wind_speed!=null){marineCount++;wind.append(el("p",name+ui(": sóng ", " · waves ")+(m.wave_height!=null?text(m.wave_height)+" m":ui("chưa có", "unavailable"))+ui("; gió ", " · wind ")+(m.wind_speed_kmh!=null?text(m.wind_speed_kmh)+" km/h":m.wind_speed!=null?text(m.wind_speed)+ui(" (đơn vị theo nguồn)", " (source units)"):ui("chưa có", "unavailable"))));}});if(!marineCount)wind.append(el("p",ui("Chưa có dữ liệu biển. Gió dự báo trên đất liền xem trong bảng thời tiết.", "Marine data unavailable. See the weather table for onshore wind.")));
    const distance=section("lo-trinh","Khoảng cách và di chuyển");const days=list(data.days);if(!days.length)distance.append(el("p",ui("Chưa có hành trình.", "No itinerary yet.")));
    days.forEach(d=>distance.append(el("p",ui("Ngày ", "Day ")+text(d.day)+": "+(d.interday_transfer_from?ui("chặng đường bộ đề xuất từ ", "proposed transfer from ")+text(d.interday_transfer_from)+" · ":"")+(d.interday_transfer_unknown?ui("chặng nối cần xác nhận phương tiện/thời lượng · ", "confirm connecting transport and duration · "):"")+(d.distance_km==null?ui("chưa có khoảng cách", "distance unavailable"):text(d.distance_km)+" km")+" · "+(d.estimated_drive_minutes==null?ui("chưa có thời lượng", "duration unavailable"):text(d.estimated_drive_minutes)+ui(" phút", " min"))+" · "+(d.routing_confidence==="LIVE"?ui("tuyến từ nguồn trực tuyến", "live route estimate"):(d.routing_confidence==="CACHE"?ui("tuyến từ dữ liệu đã lưu", "cached route estimate"):ui("ước tính hoặc chưa xác nhận", "estimated or unconfirmed"))))));
    const plan=section("du-phong","Phương án dự phòng");const plans=list(data.plan_b);if(!plans.length)plan.append(el("p",ui("Chưa có phương án đề xuất.", "No alternative proposed.")));
    plans.forEach(p=>{plan.append(el("p",ui("Ngày ", "Day ")+text(p.day)+": "+text(p.action)));if(p.plan_c)plan.append(el("p",p.plan_c));});
    const exp=section("kinh-nghiem-hdv","Kinh nghiệm HDV");const contexts=list(data.destination_context).filter(d=>d&&d.best_for);if(!contexts.length)exp.append(el("p",ui("Chưa có gợi ý phù hợp.", "No tips available.")));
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
    if(!availablePanels.has("canh-bao")){node.hidden=true;node.textContent="";return;}
    const risks=Object.entries(object(data.risk_map));
    const serious=risks.filter(([,r])=>["HIGH","CRITICAL","VERY_HIGH"].includes(String(r?.level||"").toUpperCase()));
    const official=risks.some(([,r])=>list(r?.official_alerts).length)||list(data.plan_b).some(p=>list(p?.official_alerts).length);
    const unknown=!risks.length||risks.some(([,r])=>!["LOW","MEDIUM","HIGH","CRITICAL","VERY_HIGH"].includes(String(r?.level||"").toUpperCase()));
    node.textContent="";
    if(!serious.length&&!official&&!unknown){node.hidden=true;return;}
    const messages=[];
    if(serious.length)messages.push(ui("Cảnh báo mức cao: ", "High risk at ")+serious.map(([name])=>name).join(", ")+".");
    if(official)messages.push(ui("Có thông báo an toàn cần xem.", "Check the official safety notice."));
    if(unknown)messages.push(ui("Thông tin an toàn chưa đầy đủ.", "Safety information is incomplete."));
    node.append(el("span",messages.join(" ")));
    const button=el("button",ui("Xem cảnh báo", "View alerts"));button.type="button";button.dataset.mobileTarget="canh-bao";button.setAttribute("aria-controls","canh-bao");node.append(button);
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
  let mapSession=null;
  let currentWorkspace = null;
  document.addEventListener("hdvia:language", () => {
    if (!currentWorkspace) return;
    renderAnalysis(currentWorkspace);
    updateMobileRisk(currentWorkspace);
    contextPanel.querySelector("summary").textContent = list(currentWorkspace.days).length
      ? ui("Thông tin hành trình", "Itinerary details") : ui("Thông tin thực địa", "Field information");
  });
  function render(data) {
    if (!data || typeof data!=="object") return;
    currentWorkspace = data;
    mapSession?.dispose();
    mapSession=window.HDVIAJourneyMap?.mount(mapRoot,data,riskLabel);
    const analysisVisibility = renderAnalysis(data);
    feedbackJourney=Number.isSafeInteger(data.journey_id)&&data.journey_id>0?data.journey_id:null;
    const visibility = {
      ...analysisVisibility,
      "journey-itinerary": list(data.days).length > 0,
      "journey-map": Boolean(mapSession?.available),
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
      ? ui("Thông tin hành trình", "Itinerary details") : ui("Thông tin thực địa", "Field information");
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
  if(initial){try{render(JSON.parse(initial.textContent));}catch(e){mapRoot.textContent="";mapRoot.append(el("p","Không thể đọc dữ liệu tuyến. Hãy thử lại."));}}
  document.addEventListener("hdvia:workspace-result", e=>render(e.detail||{}));
})();
