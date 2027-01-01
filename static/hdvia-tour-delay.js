/* Use only the screened time cases. No calls, saved state or itinerary edits. */
(() => {
  "use strict";
  const records = new WeakMap();
  const tr = (vi, en) => document.documentElement.dataset.language === "en" ? en : vi;
  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }
  function paint(section) {
    const state = records.get(section);
    if (!state) return;
    const {card, selected} = state;
    const current = card.cases.find(c => c.delay === selected);
    const rows = current.legs;
    const final = rows[rows.length - 1];
    const delay = Math.max(...rows.map(r => r.overrun));
    const hadFocus = section.contains(document.activeElement);
    const label = tr("Ngày ", "Day ") + card.day + tr(" · Thời gian nối chặng", " · Transfer times");
    const body = document.createDocumentFragment();
    section.lang = document.documentElement.dataset.language || "vi";
    section.setAttribute("aria-label", label);
    body.append(element("h3", "delay-title", label));
    const names = [rows[0].origin, ...rows.map(r => r.destination)];
    body.append(element("div", "delay-path", names.join(" → ")));
    body.append(element("p", "delay-question", tr("Chặng đầu đi lâu hơn bao nhiêu phút?", "How much longer does the first drive take?")));
    const chooser = element("div", "delay-options");
    chooser.setAttribute("role", "group");
    chooser.setAttribute("aria-label", tr("Thời gian tăng thêm", "Added time"));
    for (const option of card.cases) {
      const button = element("button", "", option.delay ? "+" + option.delay + tr(" phút", " min") : tr("Như dự tính", "As estimated"));
      button.type = "button";
      button.dataset.minutes = String(option.delay);
      button.setAttribute("aria-pressed", String(option.delay === selected));
      button.addEventListener("click", () => {
        if (state.selected === option.delay) return;
        state.selected = option.delay;
        paint(section);
      });
      chooser.append(button);
    }
    body.append(chooser);
    const result = element("div", "delay-result" + (delay ? " has-delay" : ""));
    result.setAttribute("role", "status");
    const suffix = final.overrun > 0
      ? tr(" · Muộn ", " · Late by ") + final.overrun + tr(" phút", " min")
      : tr(" · Trong khung giờ cuối", " · Within final window");
    result.append(element("span", "", tr("Đến điểm cuối", "Final arrival") + suffix),
                  element("strong", "delay-arrival", final.arrival));
    body.append(result);
    const timeline = element("ol", "delay-legs");
    for (const [i, leg] of rows.entries()) {
      const item = element("li", "delay-leg");
      const info = element("div", "");
      info.append(element("strong", "", leg.origin + " → " + leg.destination));
      info.append(element("span", "", leg.start + "–" + leg.end + " · " + leg.minutes + tr(" phút", " min") +
        (!i && selected ? " + " + selected + tr(" phút", " min") : "")));
      if (leg.late_start > 0) info.append(element("span", "delay-warn",
        tr("Xuất phát trễ ", "Starts late by ") + leg.late_start + tr(" phút", " min")));
      const clock = element("div", "delay-clock");
      clock.append(element("strong", "", leg.arrival));
      clock.append(element("span", leg.overrun ? "delay-warn" : "",
        leg.overrun ? tr("Trễ ", "Late by ") + leg.overrun + tr(" phút", " min") : tr("Trong khung", "Within window")));
      item.append(info, clock);
      timeline.append(item);
    }
    body.append(timeline);
    if (delay) {
      body.append(element("p", "delay-guidance", tr("Đối chiếu giờ đón và các dịch vụ đã đặt với điều hành trước khi đổi lịch.", "Check pick-up times and booked services with your operator before changing the itinerary.")));
    }
    body.append(element("p", "delay-note", tr("Giả định có thể dùng hết thời gian trống giữa các chặng. Đây là mô phỏng, chưa xác nhận kịp chuyến. Lịch gốc vẫn giữ nguyên.", "This assumes that all gaps are available. The simulation cannot confirm a connection. Your itinerary is unchanged.")));
    section.replaceChildren(body);
    if (hadFocus) chooser.querySelector('[aria-pressed="true"]').focus({preventScroll: true});
  }
  function mount(parent, cards, initial = 0) {
    if (!Array.isArray(cards)) return;
    const fragment = document.createDocumentFragment();
    for (const card of cards.slice(0, 4)) {
      if (!Array.isArray(card?.cases) || ![0,15,30].every((delay, i) =>
        card.cases[i]?.delay === delay && Array.isArray(card.cases[i].legs) && card.cases[i].legs.length > 1)) continue;
      const section = element("section", "delay-card");
      records.set(section, {card, selected: [0,15,30].includes(initial) ? initial : 0});
      paint(section);
      fragment.append(section);
    }
    if (fragment.childNodes.length) {
      if (parent.id === "tour-delay-root") parent.replaceChildren(fragment);
      else parent.append(fragment);
    }
  }
  window.hdviaDelayCards = mount;
  document.addEventListener("hdvia:language", () => document.querySelectorAll(".delay-card").forEach(paint));
  const root = document.getElementById("tour-delay-root");
  const data = document.getElementById("tour-delay-data");
  if (root && data) mount(root, JSON.parse(data.textContent), Number(root.dataset.delay));
})();
