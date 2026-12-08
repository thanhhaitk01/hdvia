/* Optional Google Maps companion. Separate from HDVIA Maps and never loaded without review. */
(function () {
  "use strict";
  const root = document.getElementById("hdvia-google-companion");
  if (!root || root.dataset.reviewed !== "1") return;
  const select = document.getElementById("hdvia-google-place");
  const actions = document.getElementById("hdvia-google-actions");
  const preview = document.getElementById("hdvia-google-preview");
  let places = [], days = [], consent = false;
  const valid = p => p && typeof p.name === "string" && Number.isFinite(p.lat) && Number.isFinite(p.lon) && Math.abs(p.lat)<=90 && Math.abs(p.lon)<=180;
  const coord = p => p.lat + "," + p.lon;
  function clearPreview() { preview.replaceChildren(); }
  function external(path, params) {
    const url = new URL("https://www.google.com/maps/" + path);
    url.search = new URLSearchParams({api:"1", ...params}).toString();
    return url.toString();
  }
  function permit() {
    if (consent) return true;
    consent = window.confirm("Bạn sắp gửi tọa độ điểm đến đã chọn tới Google Maps. Google có chính sách dữ liệu riêng. Bạn muốn tiếp tục?");
    return consent;
  }
  function open(url) {
    if (permit()) window.open(url, "_blank", "noopener,noreferrer");
  }
  function button(label, handler) {
    const b = document.createElement("button"); b.type="button"; b.textContent=label;
    b.className="btn"; b.addEventListener("click",handler); actions.append(b);
  }
  function render(data) {
    clearPreview(); actions.replaceChildren(); select.replaceChildren();
    places = Array.isArray(data?.places) ? data.places.filter(valid) : [];
    days = Array.isArray(data?.days) ? data.days : [];
    root.hidden = !places.length;
    if (!places.length) return;
    places.forEach((p,i) => { const o=document.createElement("option"); o.value=String(i); o.textContent=p.name; select.append(o); });
    const selected=()=>places[Number(select.value)];
    button("Xem điểm trên Google Maps",()=>{const p=selected();if(p)open(external("search/",{query:coord(p)}));});
    // Do not infer current location or send all itinerary stops; user chooses an endpoint.
    button("Chỉ đường đến điểm",()=>{const p=selected();if(p)open(external("dir/",{destination:coord(p)}));});
    const key = root.dataset.embedKey;
    if (key) {
      function embed(type) {
        const p=selected(); if(!p || !permit()) return;
        clearPreview();
        const url = new URL("https://www.google.com/maps/embed/v1/view");
        url.search = new URLSearchParams({key,center:coord(p),zoom:"13",maptype:type,language:"vi",region:"VN"}).toString();
        const frame = document.createElement("iframe"); frame.title="Bản đồ tham khảo Google Maps";
        frame.width="100%"; frame.height="300"; frame.loading="lazy";
        frame.referrerPolicy="strict-origin-when-cross-origin"; frame.style.border="0";
        frame.src=url.toString(); preview.append(frame);
      }
      button("Bản đồ tham khảo",()=>embed("roadmap"));
      button("Bản đồ vệ tinh",()=>embed("satellite"));
      button("Đóng bản đồ Google",clearPreview);
    }
  }
  select.addEventListener("change",clearPreview);
  document.addEventListener("hdvia:workspace-result",e=>render(e.detail||{}));
  const initial = document.getElementById("workspace-initial-data");
  if(initial) {try{render(JSON.parse(initial.textContent));}catch(_){}}
})();