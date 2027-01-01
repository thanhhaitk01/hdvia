(function () {
  "use strict";
  function forecastCredit() {
    const link = document.createElement("a");
    link.href = "https://www.visualcrossing.com/";
    link.rel = "noopener noreferrer";
    link.target = "_blank";
    link.textContent = "Dữ liệu thời tiết từ Visual Crossing Weather";
    return link;
  }
  const form = document.getElementById("journey-chat-form");
  const input = document.getElementById("query");
  const log = document.getElementById("hdvia-chat-log");
  const submit = form && form.querySelector('button[type="submit"]');
  const MAX_IMAGE_REQUESTS = 3;
  const imageQueue = [];
  const imageRequests = new Map();
  let activeImageRequests = 0;
  let imageObserver = null;
  let busy = false;
  let stagedFile = null;
  // Tab-local signed context; new workspace starts without prior chat state.
  let contextToken = "";
  let retryRequest = null;
  let hasActiveJourney = false;
  try {
    const initial = JSON.parse(document.getElementById("workspace-initial-data")?.textContent || "{}");
    hasActiveJourney = Boolean(initial.days?.length && initial.places?.length);
    if (typeof initial.context_token === "string") contextToken = initial.context_token;
  } catch (_) {}

  function secureUUID() {
    const crypto = window.crypto;
    if (typeof crypto?.randomUUID === "function") return crypto.randomUUID();
    // Older WebViews have Web Crypto but lack the UUID convenience method.
    // Keep version 4 and the RFC 4122 variant for server-side validation.
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
    return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
  }

  function workspaceUrl() {
    const url = new URL(window.location.href);
    url.pathname = new URL(form.action).pathname;
    if (form.dataset.workspaceView) url.searchParams.delete("view");
    return url;
  }

  let voiceSession = null;
  const voice = document.getElementById("journey-voice");
  const voiceStatus = document.getElementById("journey-voice-status");
  function voiceMessage(message) {
    if (!voiceStatus) return;
    voiceStatus.textContent = message;
    voiceStatus.hidden = !message;
  }
  function stopVoice() {
    if (voiceSession) {
      const session = voiceSession;
      voiceSession = null;
      try { session.abort(); } catch (_) {}
    }
    if (voice) voice.setAttribute("aria-pressed", "false");
  }
  function updateSend() {
    if (!submit || !input) return;
    const hasMessage = Boolean(input.value.trim() || stagedFile);
    input.readOnly = busy;
    submit.disabled = busy || !hasMessage;
    submit.hidden = !hasMessage && !busy;
    if (voice) voice.hidden = hasMessage || busy;
    const plus = document.getElementById("journey-attachment-plus");
    if (plus) plus.disabled = busy;
    submit.setAttribute("aria-busy", String(busy));
    form.setAttribute("aria-busy", String(busy));
    submit.setAttribute("aria-label", busy ? labelFor("HDVIA đang xử lý", "Processing") : labelFor("Gửi câu hỏi", "Send message"));
    submit.title = busy ? labelFor("HDVIA đang xử lý", "Processing") : labelFor("Gửi câu hỏi", "Send message");
  }

  function make(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined && value !== null) node.textContent = String(value);
    return node;
  }
  function presentGuideAnswer(node, data, text) {
    const ticket = "https://eticket.hueworldheritage.org.vn/chon-ve";
    const operator = "https://sunworld.vn/banahills";
    const sources = data.result?.guide_sources;
    node.textContent = text;
    if (!Array.isArray(sources)) return;
    const linkTo = (href, label) => {
      const a = make("a", "", label);
      a.href = href;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      return a;
    };
    if (data.result.field_task === "FIELD_REFERENCE") {
      if (data.result.data_status === "REFERENCE" && sources.length === 1 && typeof sources[0] === "string" &&
          /^https:\/\/(?:bacninh\.nssc|bvhttdl|csdl\.vietnamtourism|phandinhphung\.thainguyen)\.gov\.vn\//.test(sources[0])) {
        node.append(make("br"), linkTo(sources[0], "Nguồn · " + (data.result.guide_source_label || "Xem tài liệu")));
      }
    } else if (sources.includes(ticket) && text.includes(ticket)) {
      const [before, ...rest] = text.split(ticket);
      node.textContent = before;
      node.append(linkTo(ticket, "trang vé chính thức"), make("span", "", rest.join(ticket)));
    } else if (sources.includes(operator)) {
      node.append(make("span", "", " "), linkTo(operator, "Xem trang Bà Nà Hills"));
    }
  }
  const labelFor = (vi, en) => document.documentElement?.dataset?.language === "en" ? en : vi;
  function norm(value) {
    return String(value || "").trim().toLocaleLowerCase("vi").replace(/\s+/g, " ");
  }
  let imageCreditSequence = 0;
  function revealIcon(node) {
    const img = node.querySelector("img");
    const icon = node.querySelector(".journey-place-icon");
    const source = node.querySelector(".journey-image-source");
    const imageLink = node.querySelector(".journey-image-link");
    if (img) img.hidden = true;
    if (icon) icon.hidden = false;
    if (imageLink) {
      imageLink.hidden = true;
      imageLink.removeAttribute("href");
      imageLink.removeAttribute("aria-describedby");
    }
    if (source) {
      source.textContent = "";
      source.hidden = true;
    }
  }
  function httpsUrl(value) {
    try {
      const url = new URL(value);
      return url.protocol === "https:" ? url : null;
    } catch (_) {
      return null;
    }
  }
  function appendVerifiedSources(parent, basis) {
    if (!["VERIFIED", "PARTIAL"].includes(basis?.data_status) ||
        !Array.isArray(basis.verified_sources)) return;
    const group = make("div", "guide-records");
    const seen = new Set();
    for (const value of basis.verified_sources.slice(0, 8)) {
      const url = typeof value === "string" && httpsUrl(value);
      if (!url || url.username || url.password || seen.has(url.href)) continue;
      seen.add(url.href);
      const link = make("a", "", "Nguồn " + seen.size + " · " + url.hostname);
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const line = make("p", "");
      line.append(link);
      group.append(line);
    }
    if (seen.size) parent.append(group);
  }

  // A reviewed answer photo is scoped to this reply. A place-name lookup
  // cannot replace a missing, rejected, stale or unreadable illustration.
  function allowProfilePhoto(data) {
    const result = data.result;
    return data.answer_illustrations === undefined && result?.intent !== "MEDIA" &&
      !result?.media_evidence && !result?.pending_clarification &&
      result?.scope_resolution?.state !== "UNRESOLVED_IDENTITY" &&
      data.adaptive_content?.state !== "ARCHIVED" && !data.error;
  }
  async function loadAnswerPhoto(image, photo) {
    if (!window.crypto?.subtle) {
      // Legacy WebViews still use the exact reviewed, same-origin asset.
      image.src = photo.url;
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(photo.url, {
        // Only a protected preview needs its own access cookie. Asset URLs
        // are exact same-origin digest paths, and redirects remain forbidden.
        mode: "same-origin", credentials: log?.dataset?.hdviaTrial === "1" ? "same-origin" : "omit",
        redirect: "error", signal: controller.signal
      });
      const maxBytes = 512 * 1024;
      if (!response.ok || response.redirected ||
          !/^image\/jpeg(?:;|$)/i.test(response.headers.get("Content-Type") || "") ||
          Number(response.headers.get("Content-Length")) > maxBytes) throw new Error("Invalid photo response");
      const bytes = await response.arrayBuffer();
      if (!bytes.byteLength || bytes.byteLength > maxBytes) throw new Error("Invalid photo size");
      const digest = new Uint8Array(await window.crypto.subtle.digest("SHA-256", bytes));
      const hex = Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
      if (hex !== photo.asset_sha256) throw new Error("Photo revision changed");
      // Decode exactly the checked bytes. The app CSP permits data: images,
      // and a second URL lookup could return a different revision.
      const reader = new FileReader();
      image.src = await new Promise((resolve, reject) => {
        reader.onload = () => resolve(reader.result);
        reader.onerror = reader.onabort = reject;
        reader.readAsDataURL(new Blob([bytes], {type: "image/jpeg"}));
      });
    } finally {
      clearTimeout(timer);
    }
  }
  function appendAnswerPhoto(parent, data) {
    const result = data.result;
    const photo = Array.isArray(data.answer_illustrations) && data.answer_illustrations[0];
    if (!photo || !result || data.ok !== true || data.error || result.pending_clarification ||
        result.scope_resolution?.state === "UNRESOLVED_IDENTITY" ||
        data.adaptive_content?.state === "ARCHIVED" || photo.status !== "REVIEWED_PHOTO" ||
        photo.publication_authorized === false) return;
    const text = value => typeof value === "string" && value.trim() && value.length <= 500;
    if (![photo.entity_id, photo.entity_name, photo.caption, photo.artist].every(text) ||
        !Number.isInteger(photo.year) || photo.year < 1800 || photo.year > new Date().getFullYear() ||
        typeof photo.asset_sha256 !== "string" || !/^[0-9a-f]{64}$/.test(photo.asset_sha256) ||
        photo.url !== "/static/answer-photos/" + photo.asset_sha256 + ".jpg") return;
    const groups = [result.subjects, result.places].filter(rows => rows != null && rows.length !== 0);
    if (!groups.length || !groups.every(rows => Array.isArray(rows) && rows.length === 1 &&
        rows[0]?.entity_id === photo.entity_id && typeof rows[0].name === "string" &&
        norm(rows[0].name).normalize("NFC") === norm(photo.entity_name).normalize("NFC"))) return;
    const source = typeof photo.source_url === "string" && httpsUrl(photo.source_url);
    if (!source || source.username || source.password || source.search || source.hash) return;
    let provider, creditUrl, dateLabel = "Chụp năm " + photo.year;
    if (source.origin === "https://commons.wikimedia.org" && /^\/wiki\/File:.+/u.test(source.pathname)) {
      provider = "Wikimedia Commons";
      const license = typeof photo.license === "string" && /^CC (BY(?:-SA)?) ([234]\.0)$/.exec(photo.license);
      creditUrl = photo.license === "CC0 1.0" ? "https://creativecommons.org/publicdomain/zero/1.0/"
        : license && "https://creativecommons.org/licenses/" + license[1].toLowerCase() + "/" + license[2] + "/";
      if ((photo.date_type !== undefined && photo.date_type !== "captured") || photo.taken_on || photo.published_on) return;
    } else {
      if (/^https:\/\/www\.pexels\.com\/photo\/(?:[a-z0-9-]+-)?[1-9][0-9]{2,15}\/?$/.test(photo.source_url)) {
        provider = "Pexels";
        creditUrl = "https://www.pexels.com/license/";
      } else if (/^https:\/\/unsplash\.com\/photos\/(?:[a-z0-9-]+-)?[a-zA-Z0-9_-]{11}\/?$/.test(photo.source_url)) {
        provider = "Unsplash";
        creditUrl = "https://unsplash.com/license";
      } else return;
      if (photo.license !== provider + " License") return;
      const valid = d => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d) &&
        Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0, 10) === d;
      if (!valid(photo.published_on) || photo.published_on > new Date().toISOString().slice(0, 10)) return;
      if (photo.date_type === "published" && photo.taken_on === "" && photo.published_on.startsWith(photo.year + "-")) {
        dateLabel = "Đăng năm " + photo.year + ", chưa xác nhận năm chụp";
      } else if (photo.date_type === "captured" && valid(photo.taken_on) && photo.taken_on <= photo.published_on &&
                 photo.taken_on.startsWith(photo.year + "-")) {
        dateLabel = "Chụp ngày " + photo.taken_on.split("-").reverse().join("/");
      } else return;
    }
    if (!creditUrl || photo.license_url !== creditUrl) return;

    const link = (url, label) => {
      const a = make("a", "", label);
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      return a;
    };
    const figure = make("figure", "hdvia-answer-photo");
    const original = link(source.href);
    original.setAttribute("aria-label", photo.caption + " — mở nguồn ảnh");
    const image = make("img");
    image.alt = photo.caption;
    image.decoding = "async";
    image.referrerPolicy = "no-referrer";
    figure.hidden = true;
    image.addEventListener("load", () => { figure.hidden = false; }, { once: true });
    image.addEventListener("error", () => figure.remove(), { once: true });
    original.append(image);
    const caption = make("figcaption");
    caption.append(make("span", "", photo.caption + " · " + dateLabel),
      photo.artist + " · ", link(source.href, provider), " · ", link(photo.license_url, photo.license));
    figure.append(original, caption);
    parent.append(figure);
    return loadAnswerPhoto(image, photo).catch(() => figure.remove());
  }

  // Saved profiles can predate the server's city image filter. Only consider
  // explicit transport subjects in titles or filenames, never host/query text.
  function transportPhotoOnCityCard(node, title, image, source) {
    function words(value) {
      return norm(value).normalize("NFC")
        .replace(/(^|[^\p{L}\p{N}])ga(?=$|[^\p{L}\p{N}])/gu, "$1station")
        .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
        .replace(/đ/g, "d").replace(/[^a-z0-9]+/g, " ").trim();
    }
    const name = words(node.dataset.placeImage);
    const transport = /\b(?:airport|station|terminal|san bay|nha ga|cang hang khong|ben xe)\b/;
    if (transport.test(name)) return false;
    const city = /^(?:tp |thanh pho |da nang$|danang$)/.test(name) ||
      /\b(?:do thi|thanh pho|city)\b/.test(words(node.dataset.placeType));
    if (!city) return false;
    const filename = url => {
      const last = url.pathname.split("/").pop();
      try { return decodeURIComponent(last); } catch (_) { return last; }
    };
    return [title, filename(image), filename(source)].some(value => transport.test(words(value)));
  }
  async function applyImage(node, data) {
    const url = httpsUrl(data && data.image_url);
    const link = httpsUrl(data && data.source_url);
    const license = data && (data.provenance || {}).license;
    const img = node.querySelector("img");
    const source = node.querySelector(".journey-image-source");
    if (!url || !link || url.username || url.password || link.username || link.password ||
        !license || !img || !source || transportPhotoOnCityCard(node, data.title, url, link)) return false;

    revealIcon(node);
    // Load eagerly once the viewport queue picks this card up.
    img.loading = "eager";
    img.src = url.href;
    let timer;
    try {
      await Promise.race([
        img.decode(),
        new Promise((_, reject) => { timer = setTimeout(reject, 8000); })
      ]);
    } catch (_) {
      img.removeAttribute("src");
      return false;
    } finally {
      clearTimeout(timer);
    }
    if (!node.isConnected) return false;
    const icon = node.querySelector(".journey-place-icon");
    // The image itself is the source link. Do not consume chat space with
    // captions or icons; retain attribution for assistive technology and
    // let a tap/click on the image open the original source and license.
    let imageLink = node.querySelector(".journey-image-link");
    if (!imageLink) {
      imageLink = make("a", "journey-image-link");
      node.insertBefore(imageLink, img);
      imageLink.append(img);
    }
    source.id = source.id || "journey-image-credit-" + (++imageCreditSequence);
    source.textContent = ["Ảnh: " + (data.source || link.hostname), data.artist, license]
      .filter(Boolean).join(" · ");
    source.hidden = true;
    imageLink.href = link.href;
    imageLink.target = "_blank";
    imageLink.rel = "noopener noreferrer";
    imageLink.setAttribute("aria-label", (img.alt || "Ảnh điểm đến") + " — mở nguồn ảnh");
    imageLink.setAttribute("aria-describedby", source.id);
    imageLink.hidden = false;
    img.hidden = false;
    if (icon) icon.hidden = true;
    return true;
  }
  function fetchImageData(node, query) {
    const params = new URLSearchParams({ name: query });
    const { lat, lon } = node.dataset;
    if (lat && lon && Number.isFinite(Number(lat)) && Number.isFinite(Number(lon))) {
      params.set("lat", lat);
      params.set("lon", lon);
    }
    const key = JSON.stringify([norm(query), params.get("lat"), params.get("lon")]);
    const previous = imageRequests.get(key);
    if (previous && previous.until > Date.now()) return previous;
    if (imageRequests.size >= 128) {
      const evictable = [...imageRequests].find(([, value]) => value.until !== Infinity);
      if (evictable) imageRequests.delete(evictable[0]);
    }
    const entry = { until: Infinity };
    entry.result = (async function () {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 8000);
      try {
        const response = await fetch("/api/v1/place-image?" + params, {
          headers: { Accept: "application/json" }, credentials: "same-origin", signal: controller.signal
        });
        const data = response.ok ? await response.json() : null;
        if (data && data.ok === true) {
          entry.until = Date.now() + 300000;
          return data;
        }
        entry.until = Date.now() + (response.status === 404 ? 60000 : 5000);
        return null;
      } catch (_) {
        entry.until = Date.now() + 5000;
        return null;
      } finally {
        clearTimeout(timer);
      }
    })();
    imageRequests.set(key, entry);
    return entry;
  }
  async function resolveImage(node) {
    const query = String(node.dataset.placeImage || "").trim();
    if (!query) return;
    const rejected = ["IMAGE_TRUTH_REJECTED", "LICENSE_REJECTED", "ATTRIBUTION_REQUIRED"];
    if (rejected.includes(node.dataset.imageStatus)) return;
    if (await applyImage(node, {
      image_url: node.dataset.imageUrl, artist: node.dataset.imageArtist, title: node.dataset.imageTitle,
      source_url: node.dataset.imageSource, provenance: { license: node.dataset.imageLicense }
    })) {
      node.dataset.imageResolved = "1";
      return;
    }
    if (!node.isConnected) return;
    const entry = fetchImageData(node, query);
    const data = await entry.result;
    if (await applyImage(node, data)) node.dataset.imageResolved = "1";
    else if (data) entry.until = Math.min(entry.until, Date.now() + 5000);
  }
  function pumpImageQueue() {
    while (activeImageRequests < MAX_IMAGE_REQUESTS && imageQueue.length) {
      const node = imageQueue.shift();
      if (!node.isConnected) {
        delete node.dataset.imageQueued;
        continue;
      }
      activeImageRequests += 1;
      resolveImage(node).finally(function () {
        delete node.dataset.imageQueued;
        activeImageRequests -= 1;
        pumpImageQueue();
      });
    }
  }
  function enqueueImage(node) {
    if (node.dataset.imageQueued === "1" || node.dataset.imageResolved === "1") return;
    node.dataset.imageQueued = "1";
    imageQueue.push(node);
    pumpImageQueue();
  }
  function registerImages(scope) {
    const root = scope || document;
    root.querySelectorAll("[data-place-image]").forEach(function (node) {
      if (imageObserver) imageObserver.observe(node);
      else enqueueImage(node);
    });
  }
  function imageMetadata(node, name, info, point = info) {
    node.dataset.placeImage = name;
    for (const [key, value] of Object.entries({
      lat: point.lat, lon: point.lon, placeType: info.type, imageTitle: info.image_title,
      imageStatus: info.image_status, imageUrl: info.image_url,
      imageLicense: info.image_license, imageArtist: info.image_artist, imageSource: info.image_source_url
    })) {
      if (value != null && value !== "") node.dataset[key] = value;
    }
  }
  if ("IntersectionObserver" in window) {
    imageObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          imageObserver.unobserve(entry.target);
          enqueueImage(entry.target);
        }
      });
    }, { rootMargin: "450px 0px", threshold: 0.01 });
  }

  function addFact(grid, label, value) {
    if (value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length)) return;
    const item = make("div");
    item.append(make("b", "", label), make("span", "", Array.isArray(value) ? value.join(" · ") : value));
    grid.appendChild(item);
  }
  function renderKnowledge(result, root, includePhoto = true) {
    const destinations = Array.isArray(result.destination_context) ? result.destination_context : [];
    if (!destinations.length) return;
    const grid = make("div", "ai-knowledge-results");
    destinations.forEach(function (d) {
      if (!d?.name || !(d.overview || d.highlights?.length || d.culture || d.history || d.food || (includePhoto && d.image_url))) return;
      const card = make("article", "ai-knowledge-item");
      card.appendChild(make("div", "ai-knowledge-item-title", "📍 " + (d.name || "Điểm đến")));
      if (d.region) card.appendChild(make("span", "ai-knowledge-region", d.region));
      if (d.overview) card.appendChild(make("p", "", d.overview));
      if (d.highlights && d.highlights.length) {
        const row = make("div");
        row.append(make("b", "", "Điểm nổi bật: "), document.createTextNode(d.highlights.join(" · ")));
        card.appendChild(row);
      }
      if (d.culture) card.appendChild(make("p", "", "Văn hóa: " + d.culture));
      if (d.history) card.appendChild(make("p", "", "Lịch sử: " + d.history));
      if (d.food) card.appendChild(make("p", "", "Ẩm thực: " + d.food));
      grid.appendChild(card);
      if (!includePhoto) return;
      const imageWrap = make("div", "ai-knowledge-image-wrap");
      imageMetadata(imageWrap, d.name || "", d);
      const image = make("img");
      image.className = "journey-destination-image";
      image.alt = "Ảnh " + (d.name || "điểm đến");
      image.loading = "lazy";
      image.hidden = true;
      const icon = make("div", "journey-place-icon", "📍");
      const source = make("small", "journey-image-source");
      source.hidden = true;
      imageWrap.append(icon, image, source);
      card.appendChild(imageWrap);
    });
    if (grid.childElementCount) root.appendChild(grid);
  }
  function renderItinerary(result, root) {
    const supplied = result.operations && result.operations.kind === "SUPPLIED_TOUR";
    const days = Array.isArray(result.days) ? result.days : [];
    const places = Array.isArray(result.places) ? result.places : [];
    const weather = result.weather && typeof result.weather === "object" ? result.weather : {};
    const riskMap = result.risk_map && typeof result.risk_map === "object" ? result.risk_map : {};
    const contexts = Array.isArray(result.destination_context) ? result.destination_context : [];
    const card = make("div", "journey-overview-card");
    const head = make("div", "journey-overview-head");
    const copy = make("div");
    copy.append(make("div", "eyebrow cyan", labelFor("✦ HÀNH TRÌNH AI", "✦ ITINERARY")), make("h3", "", result.title || labelFor("Hành trình của bạn", "Your trip")));
    if (result.itinerary && !supplied) copy.appendChild(make("p", "", result.itinerary));
    const metrics = make("div", "journey-summary-metrics");
    const duration = make("div");
    duration.append(make("span", "", labelFor("Thời gian", "Duration")), make("b", "", days.length + labelFor(" ngày", days.length === 1 ? " day" : " days")));
    const routeMetric = make("div");
    routeMetric.append(make("span", "", supplied ? labelFor("Điểm đã nhận diện (không phải tuyến)", "Identified stops (route unconfirmed)") : labelFor("Tuyến", "Route")), make("b", "", places.map(function (p) { return p.name || ""; }).filter(Boolean).join(supplied ? " · " : " → ") || "Đang xác định"));
    metrics.append(duration, routeMetric);
    head.append(copy, metrics);
    card.appendChild(head);

    const timeline = make("div", "journey-timeline");
    days.forEach(function (day) {
      const dayNode = make("article", "journey-day-intel");
      const dayNumber = day.day === undefined ? "—" : day.day;
      const marker = make("div", "journey-day-marker");
      marker.appendChild(make("span", "", labelFor("Ngày ", "Day ") + dayNumber));
      const opsDay = supplied ? (result.operations.days || []).find(d => String(d.day) === String(dayNumber)) : null;
      const exactDate = supplied ? opsDay?.date : day.visit_date;
      if (exactDate) marker.appendChild(make("small", "", exactDate));
      const body = make("div", "journey-day-body");
      const dayPlaces = Array.isArray(day.places) ? day.places : [];
      const route = make("div", "journey-day-route");
      route.appendChild(make("strong", "", (supplied ? opsDay?.source_heading : day.text) || dayPlaces.join(supplied ? " · " : " → ") || "Nội dung trong ngày"));
      const meta = [
        day.interday_transfer_from ? "Chặng đường bộ đề xuất từ " + day.interday_transfer_from : "",
        day.interday_transfer_unknown ? "Chặng nối cần xác nhận phương tiện/thời lượng" : "",
        day.distance_km != null ? day.distance_km + " km" : "",
        day.estimated_drive_minutes != null ? day.estimated_drive_minutes + labelFor(" phút di chuyển", " min travel") : "",
        day.recommended_buffer_minutes ? "+" + day.recommended_buffer_minutes + labelFor(" phút dự phòng", " min buffer") : ""
      ].filter(Boolean).join(" · ");
      if (meta) route.appendChild(make("span", "", meta));
      body.appendChild(route);

      dayPlaces.forEach(function (placeName) {
        const matching = contexts.filter(item => item && item.name === placeName);
        const points = places.filter(item => item && item.name === placeName);
        const info = matching.length === 1 ? matching[0] : {};
        if (supplied && !matching.length && points.some(point => point.resolution_status === "UNRESOLVED")) {
          body.appendChild(make("p", "journey-place-overview", placeName + " · Chưa xác định tọa độ"));
          return;
        }
        const row = make("div", "journey-place-intel");
        const visual = make("div", "journey-place-visual journey-place-image-wrap");
        if (points.length <= 1 && matching.length <= 1) {
          imageMetadata(visual, placeName, info, points[0] || info);
        }
        const icon = make("div", "journey-place-icon", "📍");
        const img = make("img");
        img.className = "journey-place-image";
        img.alt = "Ảnh " + placeName;
        img.loading = "lazy";
        img.hidden = true;
        const source = make("small", "journey-image-source");
        source.hidden = true;
        visual.append(icon, img, source);
        const content = make("div", "journey-place-main");
        if (info.region) content.appendChild(make("span", "ai-knowledge-region", info.region));
        if (info.overview) content.appendChild(make("p", "journey-place-overview", info.overview));
        const facts = make("div", "journey-fact-grid");
        addFact(facts, "★ Điểm nổi bật", info.highlights);
        addFact(facts, "◉ Văn hóa", info.culture);
        addFact(facts, "▣ Lịch sử", info.history);
        addFact(facts, "🍜 Ẩm thực", info.food);
        addFact(facts, "✓ Kinh nghiệm HDV", info.best_for);
        if (facts.childNodes.length) content.appendChild(facts);

        const live = (((result.live_data_fusion || {}).destinations || {})[placeName]) || {};
        const aq = (live.air_quality || {}).summary || {};
        const sun = (live.sun || {}).summary || {};
        const marine = (live.marine || {}).summary || {};
        const strip = make("div", "journey-live-strip");
        if (aq.value !== undefined) strip.appendChild(make("span", "", "🌫 Chất lượng không khí: " + aq.value));
        if (sun.sunrise || sun.sunset) strip.appendChild(make("span", "", "☀ " + (sun.sunrise || "—") + " → " + (sun.sunset || "—")));
        if (marine.wave_height != null) strip.appendChild(make("span", "", "🌊 Sóng " + marine.wave_height + " m"));
        if (strip.childNodes.length) content.appendChild(strip);
        // A name-only record is already listed in the day heading. Retain
        // forecast and risk rendering even if there is no useful profile.
        if (!supplied || content.childElementCount || info.image_url) {
          content.prepend(make("strong", "journey-place-name", placeName));
          row.append(visual, content);
          body.appendChild(row);
        } else if (!opsDay?.source_heading?.includes(placeName)) {
          body.appendChild(make("p", "journey-place-overview", placeName));
        }

        const forecast = weather[placeName];
        if (Array.isArray(forecast) && forecast.length) {
          const index = Number(dayNumber) - 1;
          const item = supplied || result.start_date
            ? forecast.find(w => exactDate && w && w.date === exactDate)
            : (Number.isInteger(index) && index >= 0 ? forecast[index] : null);
          if (item) {
          const section = make("div", "journey-integrated-section");
          section.appendChild(make("div", "eyebrow cyan", labelFor("☁ Thời tiết", "☁ Weather")));
          const list = make("div", "weather-destination-list");
          const weatherCard = make("div", "weather-destination-card");
          const weatherHead = make("div", "weather-place-head");
          weatherHead.append(make("strong", "", placeName), make("span", "", (item.condition || "Chưa có dữ liệu") + " · " + (item.tmax ?? "—") + "°/" + (item.tmin ?? "—") + "° · mưa " + (item.rain ?? "—") + labelFor("% · gió ", "% · wind ") + (item.wind ?? "—") + " km/h"));
          weatherCard.appendChild(weatherHead);
          if (item.source_url === "https://www.visualcrossing.com/") weatherCard.appendChild(forecastCredit());
          list.appendChild(weatherCard);
          section.appendChild(list);
          body.appendChild(section);
          }
        }
        const risk = riskMap[placeName];
        if (risk && !supplied) {
          const section = make("div", "journey-risk-list");
          const riskCard = make("article", "journey-risk-card risk-" + String(risk.level || "LOW").toLowerCase());
          const riskContent = make("div", "risk-content");
          riskContent.appendChild(make("strong", "", "⚠ " + placeName + (risk.level ? " · " + risk.level : "")));
          if (risk.reason) riskContent.appendChild(make("p", "", risk.reason));
          if (risk.action) riskContent.appendChild(make("small", "", labelFor("Khuyến nghị: ", "Advice — ") + risk.action));
          riskCard.appendChild(riskContent);
          section.appendChild(riskCard);
          body.appendChild(section);
        }
      });

      (Array.isArray(result.plan_b) ? result.plan_b : []).filter(function (plan) {
        return String(plan.day) === String(dayNumber);
      }).forEach(function (plan) {
        if (!plan.action && !plan.plan_c) return;
        const section = make("div", "journey-backup-list");
        const backup = make("article", "journey-backup-card");
        const copy = make("div");
        copy.appendChild(make("strong", "", labelFor("🛡 Phương án dự phòng", "🛡 Backup plan")));
        if (plan.action) copy.appendChild(make("p", "", plan.action));
        if (plan.plan_c) copy.appendChild(make("p", "", plan.plan_c));
        backup.appendChild(copy);
        section.appendChild(backup);
        body.appendChild(section);
      });
      (Array.isArray(result.briefing) && !supplied ? result.briefing : []).filter(function (brief) {
        return String(brief.day) === String(dayNumber);
      }).forEach(function (brief) {
        const section = make("div", "journey-briefing-section");
        section.appendChild(make("div", "eyebrow cyan", "🎙 Thuyết minh"));
        if (Array.isArray(brief.talking_points) && brief.talking_points.length) {
          const list = make("ul");
          brief.talking_points.forEach(function (point) { list.appendChild(make("li", "", point)); });
          section.appendChild(list);
        }
        if (brief.hdv_check) section.appendChild(make("small", "", "✓ " + brief.hdv_check));
        body.appendChild(section);
      });
      dayNode.append(marker, body);
      timeline.appendChild(dayNode);
    });
    card.appendChild(timeline);
    root.appendChild(card);
  }
  const contentLabels = {
    DESTINATION_PROFILE: "Hồ sơ điểm đến", PERSON_PROFILE: "Hồ sơ nhân vật",
    EVENT_PROFILE: "Hồ sơ sự kiện", FOOD_PROFILE: "Ẩm thực", FOOD_HISTORY: "Nguồn gốc món ăn",
    FOOD_PREPARATION: "Chế biến", HISTORY: "Lịch sử", CULTURE: "Văn hóa",
    GUIDE_SCRIPT: "Thuyết minh", COMPARISON: "So sánh", EXPLANATION: "Giải thích",
    WEATHER: "Thời tiết", ROUTE: "Lộ trình", TRANSPORT: "Giao thông", SERVICE: "Dịch vụ",
    RISK: "Cảnh báo", PLAN_B: "Phương án B", JOURNEY_WORKSPACE: "Hành trình", CLARIFICATION: "Cần làm rõ"
  };
  const stateLabels = {
    VERIFIED: "Đã đối chiếu", PARTIAL: "Đối chiếu một phần", REFERENCE: "Tham khảo",
    ESTIMATE: "Ước tính", FORECAST: "Dự báo", STALE: "Dữ liệu cũ", EXPIRED: "Hết hiệu lực",
    ARCHIVED: "Bản lưu", MISSING: "Thiếu dữ liệu", CONFLICT: "Cần đối chiếu", DRAFT: "Bản nháp"
  };

  function renderNarration(root, section, title) {
    const narrative = make("div", "hdvia-narration-text");
    const revisions = [section.paragraphs.join("\n\n")];
    const draftId = secureUUID();
    const versionIds = [secureUUID()];
    let current = 0;
    let notes = false;
    const version = make("select", "", "");
    version.setAttribute("aria-label", "Phiên bản thuyết minh trong phiên này");
    version.append(make("option", "", "Bản nháp từ HDVIA"));
    const update = () => {
      const paragraphs = notes ? section.notes : revisions[current].split("\n\n");
      narrative.textContent = "";
      narrative.append(...paragraphs.map(text => make("p", "", text)));
    };
    version.addEventListener("change", () => { current = version.selectedIndex; notes = false; update(); });
    const actions = make("div", "hdvia-result-actions");
    const button = (label, action) => {
      const control = make("button", "btn", label);
      control.type = "button";
      control.addEventListener("click", action);
      actions.append(control);
      return control;
    };
    button("Bài đầy đủ", () => { notes = false; update(); });
    if (Array.isArray(section.notes) && section.notes.length) {
      button("Ghi nhớ nhanh", () => { notes = true; update(); });
    }
    button("Chế độ đọc", () => {
      const dialog = make("dialog", "hdvia-reading-dialog");
      const close = make("button", "btn", "Thoát chế độ đọc");
      close.addEventListener("click", () => dialog.close());
      dialog.addEventListener("close", () => dialog.remove(), {once: true});
      dialog.append(close, make("h2", "", title), narrative.cloneNode(true));
      document.body.append(dialog);
      dialog.showModal();
    });
    const feedback = make("p", "", "");
    feedback.setAttribute("role", "status");
    button("Sao chép", async () => {
      try {
        await navigator.clipboard.writeText(notes ? section.notes.join("\n") : revisions[current]);
        feedback.textContent = "Đã sao chép.";
      } catch (_) { feedback.textContent = "Chưa sao chép được. Bạn có thể chọn văn bản để sao chép."; }
    });
    button("Lưu vào Kho nghề", async event => {
      const save = event.currentTarget;
      const versionIndex = current;
      save.disabled = true;
      feedback.textContent = "Đang lưu phiên bản…";
      try {
        const response = await fetch("/api/v1/narration/drafts", {
          method: "POST", credentials: "same-origin",
          headers: {"Content-Type": "application/json", "X-CSRF-Token": form.querySelector('[name="csrf_token"]').value},
          body: JSON.stringify({
            title: title.slice(0, 250), body: revisions[versionIndex],
            draft_id: draftId, version_id: versionIds[versionIndex]
          })
        });
        if (!response.ok || !(await response.json()).ok) throw new Error("Save failed");
        feedback.textContent = "Đã lưu phiên bản cá nhân.";
      } catch (_) {
        feedback.textContent = "Chưa lưu được phiên bản. Nội dung vẫn còn mở để thử lại.";
      } finally {
        save.disabled = false;
      }
    });
    button("Tải văn bản", () => {
      const url = URL.createObjectURL(new Blob([revisions[current]], {type: "text/plain;charset=utf-8"}));
      const link = make("a", "", "");
      link.href = url;
      link.download = "thuyet-minh-hdvia.txt";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    button("Biên tập", () => {
      const editor = make("dialog", "hdvia-reading-dialog");
      const text = make("textarea", "", "");
      text.value = revisions[current];
      text.maxLength = 50000;
      text.setAttribute("aria-label", "Nội dung thuyết minh");
      const save = make("button", "btn primary", "Lưu phiên bản trong phiên này");
      const close = make("button", "btn", "Hủy");
      save.addEventListener("click", () => {
        if (!text.value.trim()) { text.focus(); return; }
        if (text.value !== revisions[current]) {
          revisions.push(text.value);
          versionIds.push(secureUUID());
          current = revisions.length - 1;
          version.append(make("option", "", "Bản tự sửa " + current));
          version.selectedIndex = current;
          notes = false;
          update();
        }
        editor.close();
      });
      close.addEventListener("click", () => editor.close());
      editor.addEventListener("close", () => editor.remove(), {once: true});
      editor.append(make("h2", "", "Biên tập thuyết minh"), text, save, close);
      document.body.append(editor);
      editor.showModal();
    });
    root.append(actions, version, feedback, narrative);
    update();
  }

  // Match only whole statements, including the labelled bullets used for
  // profiles. Never treat a substring of a negation or a longer number as proof.
  function displayedFactEnd(answer, fact) {
    const value = String(fact || "").trim().normalize("NFC");
    if (!value) return -1;
    for (let i = answer.indexOf(value); i >= 0; i = answer.indexOf(value, i + 1)) {
      const end = i + value.length;
      if (/(?:^|[\n•:!?…]|\.\s)\s*$/u.test(answer.slice(0, i)) &&
          (/^[.!?…]$/u.test(value.slice(-1)) || /^[ \t]*(?:$|\n|[.!?…](?:\s|$))/u.test(answer.slice(end)))) {
        return end;
      }
    }
    return -1;
  }
  function renderAdaptive(content, pending, answer) {
    if (content?.schema_version !== 1 || !contentLabels[content.kind]) return;
    pending.dataset.contentKind = content.kind;
    const title = (content.subjects || []).map(subject => subject.label).join(" · ") || contentLabels[content.kind];
    const heading = pending.querySelector(".hdvia-chat-speaker");
    heading.textContent = title;
    const duplicateNotice = content.kind === "JOURNEY_WORKSPACE" && content.state === "MISSING"
      && pending.querySelector(".ai-reliability-notice");
    if (content.state && stateLabels[content.state] && !duplicateNotice) {
      const state = make("small", "hdvia-data-state", stateLabels[content.state]);
      heading.after(state);
    }
    // Keep hand-built guide links, other subjects and collapsed analyses intact.
    const visible = answer?.childElementCount === 0 && (content.subjects || []).length <= 1
      ? answer.textContent.normalize("NFC") : "";
    const citations = new Map();
    for (const section of content.sections || []) {
      if (section.kind === "GUIDE_SCRIPT" && section.state === "DRAFT" && section.paragraphs?.length) {
        const details = make("details", "hdvia-adaptive-section");
        details.open = true;
        details.append(make("summary", "", "Bài thuyết minh · Bản nháp"));
        renderNarration(details, section, title);
        if (narrationControls) {
          const options = make("button", "btn", "Tùy chọn soạn thuyết minh");
          options.type = "button";
          options.setAttribute("aria-controls", narrationControls.id);
          options.addEventListener("click", () => {
            narrationControls.hidden = false;
            narrationControls.open = true;
            narrationControls.querySelector("summary")?.focus();
          });
          details.append(options);
        }
        pending.append(details);
        continue;
      }
      if (section.kind !== "FACTS") {
        if (section.kind !== content.kind && stateLabels[section.state] && contentLabels[section.kind]) {
          pending.append(make("p", "hdvia-data-state", contentLabels[section.kind] + " · " + stateLabels[section.state]));
        }
        continue;
      }
      const subject = content.subjects?.[section.subject_ref]?.label;
      const summary = [subject, section.title, stateLabels[section.state]].filter(Boolean).join(" · ");
      const details = make("details", "hdvia-adaptive-section");
      details.open = content.kind === "DESTINATION_PROFILE";
      details.append(make("summary", "", summary));
      for (const fact of section.facts || []) {
        const end = section.state === "VERIFIED" ? displayedFactEnd(visible, fact.text) : -1;
        const links = [];
        for (const ref of fact.source_refs || []) {
          const url = httpsUrl(content.sources?.[ref]?.url);
          if (!url || url.username || url.password || !Number.isInteger(ref)) continue;
          const link = make("a", "", " [" + (ref + 1) + "]");
          link.href = url.href;
          link.setAttribute("aria-label", "Nguồn " + (ref + 1) + " · " + url.hostname);
          link.rel = "noopener noreferrer";
          link.target = "_blank";
          links.push(link);
        }
        if (end >= 0 && links.length) {
          if (!citations.has(end)) citations.set(end, new Map());
          for (const link of links) citations.get(end).set(link.href, link);
          continue;
        }
        const text = make("p", "", fact.text);
        text.append(...links);
        details.append(text);
      }
      if (details.childElementCount > 1) pending.append(details);
      else if (section.state !== content.state) pending.append(make("p", "hdvia-data-state", summary));
    }
    if (citations.size) {
      let start = 0;
      answer.textContent = "";
      for (const end of [...citations.keys()].sort((a, b) => a - b)) {
        answer.append(visible.slice(start, end), ...citations.get(end).values());
        start = end;
      }
      answer.append(visible.slice(start));
    }
  }

  function renderStructuredResult(result) {
    if (!result || typeof result !== "object") return null;
    const days = Array.isArray(result.days) ? result.days : [];
    const destinations = Array.isArray(result.destination_context) ? result.destination_context : [];
    if (!days.length && !destinations.length) return null;
    const root = make("section", "hdvia-chat-structured-result");
    if (days.length) {
      root.classList.add("analysis-result", "ai-itinerary-details", "ai-conversation-context");
      renderItinerary(result, root);
    } else renderKnowledge(result, root, result.includeProfilePhoto !== false);
    return root.childElementCount ? root : null;
  }

  // Omit an already visible introduction only in the one-place chat card.
  // The workspace uses the original result, including its complete overview.
  function profileForChat(result, answer) {
    const places = result?.destination_context;
    if (!Array.isArray(places) || places.length !== 1 || result.days?.length ||
        answer?.childElementCount !== 0 || answer.hidden) return result;
    const place = places[0];
    if (!place?.overview || displayedFactEnd(answer.textContent.normalize("NFC"), place.overview) < 0) return result;
    return { ...result, destination_context: [{ ...place, overview: "" }] };
  }

  function urgentTour(result) {
    const urgent = value => ["HIGH", "VERY_HIGH", "CRITICAL"].includes(String(value || "").toUpperCase());
    const risk = row => urgent(row?.level) || row?.official_alerts?.length || row?.official_messages?.length;
    return (result?.operations?.issues || []).some(issue => urgent(issue.severity)) ||
      (result?.weather_impact || []).some(risk) || (result?.plan_b || []).some(risk) ||
      Object.values(result?.risk_map || {}).some(risk);
  }

  function collapseSentSchedule(article, days) {
    const copy = article.querySelector("p");
    if (!copy || (copy.textContent.length < 320 && copy.textContent.split("\n").length < 6)) return;
    const original = make("details", "guide-sent-schedule");
    original.append(make("summary", "", "Lịch trình đã gửi" + (days ? " · " + days + " ngày" : "")));
    copy.replaceWith(original);
    original.append(copy);
  }

  function dossierForTurn(data, replaceWorkspace) {
    // Follow-ups carry the saved schedule for context. Only present a
    // second dossier if the itinerary changed or requires confirmation.
    if (!(replaceWorkspace || data.departure_proposal || data.change_proposal)) return null;
    return renderOperations(data.result, urgentTour(data.result));
  }

  function renderOperations(result, expanded) {
    const ops = result && result.operations;
    if (!ops || ops.kind !== "SUPPLIED_TOUR") return null;
    const root = make("details", "hdvia-operations guide-records");
    root.open = expanded;
    root.append(make("summary", "", labelFor("Hồ sơ tác nghiệp HDV", "Guide briefing") + (ops.start_date ? " · " + ops.start_date : "")));
    if (ops.note) root.append(make("p", "", ops.note));
    function group(title) {
      const d = make("details", "hdvia-operations-group");
      d.append(make("summary", "", title)); root.append(d); return d;
    }
    const warnings = group(labelFor("Vấn đề cần xác nhận (", "Items to confirm (") + (ops.issues || []).length + ")");
    warnings.open = expanded;
    (ops.issues || []).forEach(x => warnings.append(make("p", "", (x.day ? labelFor("Ngày ", "Day ") + x.day + " · " : "") + x.message)));
    const schedule = group(labelFor("Hoạt động và khung giờ", "Activities and times"));
    const stops = [];
    (ops.days || []).forEach(day => {
      const d = make("details", "");
      d.append(make("summary", "", labelFor("Ngày ", "Day ") + day.day + (day.date ? " · " + day.date : "")));
      (day.events || []).forEach(ev => {
        const stop = make("button", "hdvia-operation-stop", [ev.start ? ev.start + (ev.end ? "–" + ev.end : "") : ev.part, ev.text,
          ev.choice ? "Có lựa chọn: cần xác nhận." : "", ev.extra ? "Có dịch vụ tự túc/tùy chọn." : ""].filter(Boolean).join("\n"));
        stop.type = "button";
        stop.setAttribute("aria-pressed", "false");
        stop.addEventListener("click", () => {
          for (const other of stops) other.setAttribute("aria-pressed", String(other === stop));
        });
        stops.push(stop);
        d.append(stop);
      });
      const pending = (day.events || []).flatMap(ev => ev.unresolved_mentions || []);
      if (pending.length) d.append(make("p", "", "Cần xác nhận địa điểm: " + [...new Set(pending)].join(", ")));
      if (d.childElementCount > 1) schedule.append(d);
    });
    const route = group(labelFor("Bản đồ và di chuyển", "Map and travel"));
    route.append(make("p", "", labelFor("Khung giờ theo chương trình gốc; số km và phút đường bộ là ước tính định tuyến, không phải giao thông trực tiếp. Chặng khác phương tiện cần xác nhận riêng.", "Times are from the supplied itinerary. Distances and travel times are estimates without live traffic. Confirm other modes separately.")));
    (ops.days || []).forEach(d => {
      const section = make("details", "");
      section.append(make("summary", "", labelFor("Ngày ", "Day ") + d.day + " · " + (d.transfer_segments || []).length + labelFor(" chặng nhận diện", " identified legs")));
      (d.transfer_segments || []).forEach(leg => {
        const time = leg.start ? leg.start + (leg.end ? "–" + leg.end : "") : (leg.part || labelFor("Chưa có giờ", "Time unknown"));
        const endpoints = leg.origin && leg.destination ? leg.origin + " → " + leg.destination : labelFor("Cần xác nhận điểm đầu/cuối", "Confirm both endpoints");
        const estimates = leg.distance_km != null && leg.duration_minutes != null ? leg.distance_km + " km · " + leg.duration_minutes + labelFor(" phút (ước tính)", " min (estimate)") : labelFor("Chưa có khoảng cách/thời lượng xác nhận", "Distance and duration unconfirmed");
        section.append(make("p", "", [time,leg.mode_label,endpoints,estimates,leg.choice ? labelFor("Dịch vụ/lựa chọn chưa chốt", "Optional service, awaiting confirmation") : "",leg.source_text].filter(Boolean).join("\n")));
      });
      if (!(d.transfer_segments || []).length) section.append(make("p", "", "Chưa tách được chặng di chuyển rõ ràng; đối chiếu chương trình gốc."));
      route.append(section);
    });
    const weather = group(labelFor("Thời tiết và cảnh báo theo ngày", "Daily weather and alerts"));
    weather.open = expanded;
    if (Object.values(result.weather || {}).some(rows => Array.isArray(rows) &&
        rows.some(row => row?.source_url === "https://www.visualcrossing.com/"))) weather.append(forecastCredit());
    if (!ops.start_date) weather.append(make("p", "", "Cần ngày khởi hành để đối chiếu dự báo."));
    (ops.days || []).forEach(day => {
      const impact = (result.weather_impact || []).find(row => row.day === day.day);
      const heading = labelFor("Ngày ", "Day ") + day.day + (day.date ? " · " + day.date : "");
      const official = impact?.official_messages || [];
      official.forEach(message => weather.append(make("p", "", heading + " · " + message)));
      if (!official.length && impact?.official_alerts?.length) {
        weather.append(make("p", "", heading + " · Kiểm tra cảnh báo chính thức trước khi tiếp tục."));
      }
      if (!day.date) return;
      const dates = impact?.forecast_dates;
      const aligned = Array.isArray(dates) && dates.length && dates.every(date => date === day.date);
      if (!aligned) {
        weather.append(make("p", "", heading + " · Chưa có dự báo đúng ngày tham quan."));
        return;
      }
      const partial = impact.forecast_status === "PARTIAL" || impact.forecast_missing_places?.length ||
        impact.incomplete_metric_places?.length;
      const status = partial ? "Dự báo còn thiếu" : "Dự báo trong hồ sơ";
      const stamp = new Date(impact.forecast_updated_at || "");
      const fetched = Number.isNaN(stamp.getTime()) ? "" : " · Lấy lúc " + stamp.toLocaleString("vi-VN", {
        timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short", timeStyle: "short"
      });
      const forecastAction = official.length || impact.official_alerts?.length ? "" : impact.action;
      weather.append(make("p", "", heading + " · " + status + fetched + (forecastAction ? " · " + forecastAction : "")));
    });
    const topics = group("Thuyết minh trên tuyến và tại điểm");
    (ops.days || []).forEach(d => {
      const parts = [(d.route_topics || []).join(" · "), (d.site_topics || []).join(", ")].filter(Boolean);
      if (parts.length) topics.append(make("p", "", labelFor("Ngày ", "Day ") + d.day + " · " + parts.join(" • ")));
    });
    (ops.days || []).forEach(d => {
      const b = d.guide_briefing;
      if (!b || !(b.sites?.length || b.routes?.length || b.note || b.corridor_note)) return;
      const day = make("details", "");
      day.append(make("summary", "", labelFor("Ngày ", "Day ") + d.day + " · Tư liệu thuyết minh"));
      if (b.note) day.append(make("p", "", b.note));
      (b.sites || []).forEach(s => {
        day.append(make("strong", "", s.name));
        if (!(s.topics || []).length) day.append(make("p", "", "Chưa đủ tư liệu đúng điểm; cần bổ sung."));
        (s.topics || []).forEach(t => day.append(make("p", "", t.topic + ": " + t.text)));
      });
      if (b.corridor_note) day.append(make("p", "", b.corridor_note));
      function appendRouteSource(line, source) {
        const url = httpsUrl(source?.url);
        if (!url || !source.license || !source.attribution) return;
        const link = make("a", "", source.attribution);
        link.href = url.href;
        line.append(" · Nguồn ", link, " · " + source.license);
      }
      (b.routes || []).forEach(r => {
        day.append(make("p", "", (r.mode || "Chặng") + " · " + (r.origin || "?") + " → " + (r.destination || "?")));
        const review = r.route_evidence;
        if (r.corridor_status === "VERIFIED_ADMIN_CROSSINGS" && review?.crossings?.length) {
          const level = review.admin_level === "commune" ? "cấp xã" : "cấp tỉnh";
          const line = make("p", "", "Địa giới " + level + " theo chặng đã đối chiếu: " + review.crossings.map(x => x.name).join(" → "));
          appendRouteSource(line, review.crossing_source);
          day.append(line);
        }
        (review?.notices || []).forEach(notice => {
          const line = make("p", "", notice.detail + " · Hiệu lực đến " + notice.valid_until);
          appendRouteSource(line, notice.source);
          day.append(line);
        });
        (r.endpoint_topics || []).forEach(s => day.append(make("p", "", s.name + ": " + s.topics.map(t => t.text).join(" "))));
      });
      topics.append(day);
    });
    const services = group("Thông tin dịch vụ và tác nghiệp");
    services.append(make("p", "", "Cần xác nhận giờ hoạt động, vé, đặt chỗ và đầu mối liên hệ. Giờ ghi trong chương trình chưa phải thông tin vận hành đã kiểm chứng."));
    const backup = group("Phương án dự phòng");
    (ops.days || []).forEach(d => {
      const p = d.operational_profile || {};
      const serviceDay = make("details", "");
      serviceDay.append(make("summary", "", labelFor("Ngày ", "Day ") + d.day + " · Dịch vụ cần xác nhận"));
      (p.services || []).forEach(s => serviceDay.append(make("p", "", [
        s.time, s.category, s.optional ? "Tùy chọn/chưa chốt" : "", s.task
      ].filter(Boolean).join(" · "))));
      (p.missing || []).forEach(m => serviceDay.append(make("p", "", "Còn thiếu: " + m)));
      if (serviceDay.childElementCount > 1) services.append(serviceDay);
      (d.guide_briefing?.handoff?.conditional_backup || []).forEach(action => {
        backup.append(make("p", "", labelFor("Ngày ", "Day ") + d.day + " · " + action));
      });
    });
    const handoff = group("Bàn giao nghiệp vụ HDV theo ngày");
    (ops.days || []).forEach(d => {
      const h = d.guide_briefing?.handoff;
      if (!h) return;
      const detail = make("details", "");
      detail.append(make("summary", "", labelFor("Ngày ", "Day ") + d.day + " · Trước, trong và sau tour"));
      if (h.note) detail.append(make("p", "", h.note));
      [["Ưu tiên kiểm tra", h.priority_checks], ["Trước khi đón đoàn", h.before],
       ["Trong ngày", h.during], ["Dự phòng có điều kiện", h.conditional_backup],
       ["Cuối ngày", h.after]].forEach(([label, values]) => {
        if (!(values || []).length) return;
        detail.append(make("strong", "", label));
        values.forEach(value => detail.append(make("p", "", value)));
      });
      if (detail.childElementCount > 1) handoff.append(detail);
    });
    const tasks = group("Công việc trước tour");
    (ops.tasks || []).forEach(t => tasks.append(make("p", "", t)));
    for (const section of [warnings, schedule, route, weather, topics, services, backup, handoff, tasks]) {
      if (section.childElementCount < 2) section.remove();
    }
    return root;
  }
  function bubble(role, text) {
    const welcome = document.querySelector(".guide-welcome");
    if (welcome) welcome.hidden = true;
    const item = make("article", "hdvia-chat-message " + (role === "user" ? "is-user" : "is-assistant"));
    item.setAttribute("aria-label", role === "user" ? labelFor("Tin nhắn của bạn", "Your message") : labelFor("Trả lời từ HDVIA", "Response from HDVIA"));
    item.append(make("strong", "hdvia-chat-speaker", labelFor(role === "user" ? "Bạn" : "HDVIA", role === "user" ? "You" : "HDVIA")), make("p", "", text || ""));
    log.appendChild(item);
    item.scrollIntoView({ block: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    return item;
  }
  // Preview only. The copy action reads just these controls, never the chat.
  function appendTrialFeedback(reply) {
    if (log?.dataset?.hdviaTrial !== "1" || !reply) return;
    const details = make("details", "guide-records hdvia-trial-note");
    const panel = make("div", "hdvia-trial-panel");
    const fields = make("div");
    const choose = (caption, options) => {
      const label = make("label", "", caption);
      const select = make("select");
      select.autocomplete = "off";
      for (const [value, text] of options) {
        const option = make("option", "", text);
        option.value = value;
        select.append(option);
      }
      label.append(select);
      fields.append(label);
      return select;
    };
    const kind = choose("Loại góp ý", [["", "Chọn nội dung"],
      ...["Thông tin và nguồn", "Hình ảnh", "Hành trình và cảnh báo", "Cách diễn đạt",
          "Tốc độ hoặc lỗi", "Đề xuất khác"].map(value => [value, value])]);
    const score = choose("Mức độ hữu ích", [["", "Chọn điểm"], ["1", "1 · Chưa hữu ích"],
      ["2", "2"], ["3", "3"], ["4", "4"], ["5", "5 · Rất hữu ích"]]);
    const label = make("label", "", "Nhận xét (tùy chọn)");
    const note = make("textarea");
    note.autocomplete = "off";
    note.maxLength = 1000;
    note.rows = 3;
    note.placeholder = "Bạn đã hỏi về điểm nào? Phần nào hữu ích hoặc cần sửa?";
    label.append(note);
    const copy = make("button", "btn primary", "Sao chép góp ý");
    copy.type = "button";
    const status = make("span");
    status.setAttribute("role", "status");
    const manual = make("textarea");
    manual.setAttribute("aria-label", "Nội dung để sao chép thủ công");
    manual.readOnly = true;
    manual.rows = 5;
    manual.hidden = true;
    function clearReceipt() {
      status.textContent = "";
      manual.hidden = true;
      manual.value = "";
    }
    panel.addEventListener("input", clearReceipt);
    copy.addEventListener("click", async () => {
      clearReceipt();
      if (!kind.value || !score.value) {
        status.textContent = "Hãy chọn loại góp ý và số điểm trước khi sao chép.";
        (kind.value ? score : kind).focus();
        return;
      }
      const content = ["HDVIA · Góp ý bản thử", kind.value, "Mức độ hữu ích " + score.value + "/5",
                       note.value.trim()].filter(Boolean).join("\n");
      copy.disabled = true;
      try {
        await navigator.clipboard.writeText(content);
        status.textContent = "Đã sao chép. Hãy dán vào tin nhắn riêng cho Hải và kiểm tra trước khi gửi.";
      } catch (_) {
        status.textContent = "Hãy sao chép phần bên dưới rồi dán vào tin nhắn riêng cho Hải.";
        manual.value = content;
        manual.hidden = false;
        manual.focus();
        manual.select();
      } finally {
        copy.disabled = false;
      }
    });
    panel.append(make("span", "", "HDVIA không tự gửi góp ý hay đính kèm hội thoại. Vui lòng bỏ thông tin cá nhân và thông tin của khách."),
                 fields, label, copy, status, manual);
    details.append(make("summary", "", "Góp ý bản thử"), panel);
    reply.append(details);
  }
  if (log?.dataset?.hdviaTrial === "1") {
    appendTrialFeedback(document.querySelector("#journey-assistant > .ai-live-answer"));
    appendTrialFeedback(document.querySelector("#journey-assistant > .alert.danger"));
  }
  function showSuggestions(items, collapsed = false) {
    log.querySelectorAll(".guide-suggestions").forEach(node => node.remove());
    log.querySelectorAll(".hdvia-chat-followups").forEach(node => node.remove());
    if (!Array.isArray(items) || !items.length) return;
    const wrap = make("div", "hdvia-chat-followups");
    wrap.setAttribute("aria-label", "Câu hỏi tiếp theo");
    items.slice(0, 4).forEach(function (value) {
      const button = make("button", "ai-predicted-question", String(value));
      button.type = "button";
      button.addEventListener("click", function () {
        if (busy) return;
        input.value = String(value);
        input.focus();
        input.dispatchEvent(new Event("input"));
      });
      wrap.appendChild(button);
    });
    if (collapsed) {
      const disclosure = make("details", "guide-suggestions");
      disclosure.append(make("summary", "", "Gợi ý hỏi tiếp"), wrap);
      log.appendChild(disclosure);
    } else {
      log.appendChild(wrap);
    }
  }

  let departureConfirmation = null;
  let changeConfirmation = null;
  const narrationRequest = document.getElementById("hdvia-narration-request");
  const narrationControls = document.getElementById("hdvia-narration-controls");
  const composerStatus = document.getElementById("journey-request-status");
  function requestStatus(message) {
    if (!composerStatus) return;
    composerStatus.textContent = message;
    composerStatus.hidden = !message;
  }
  const viewport = window.visualViewport;
  if (form && viewport) {
    const positionComposer = () => {
      // iOS and Android can shrink the visible viewport without resizing layout.
      const keyboardInset = viewport.scale === 1 && form.contains(document.activeElement)
        ? Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop) : 0;
      form.style.setProperty("--hdvia-composer-inset", keyboardInset + "px");
    };
    viewport.addEventListener("resize", positionComposer);
    viewport.addEventListener("scroll", positionComposer);
    form.addEventListener("focusin", positionComposer);
    form.addEventListener("focusout", () => requestAnimationFrame(positionComposer));
  }
  for (const button of document.querySelectorAll?.("[data-fill-example]") || []) {
    button.addEventListener("click", () => {
      if (!input || busy) return;
      if (!input.value.trim() && !stagedFile) {
        input.value = button.textContent.trim();
        input.dispatchEvent(new Event("input", {bubbles: true}));
      }
      input.focus();
    });
  }
  const assistantLink = document.querySelector(".hdvia-reference-nav [data-resume-operations]");
  assistantLink?.addEventListener("click", event => {
    if (!input || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    input.focus();
    input.scrollIntoView({block: "nearest"});
  });
  narrationRequest?.addEventListener("submit", event => {
    event.preventDefault();
    if (!form || !input || busy) return;
    const values = new FormData(narrationRequest);
    const message = "Soạn thuyết minh " + values.get("mode") + " về " + values.get("topic") +
      " trong " + values.get("duration") + " cho " + values.get("audience") +
      ", bằng " + values.get("language") + ", phong cách " + values.get("style") + ".";
    const status = document.getElementById("narration-request-status");
    if (stagedFile || (input.value.trim() && input.value !== message)) {
      if (status) {
        status.textContent = "Hãy gửi hoặc xoá nội dung đang soạn trong ô hội thoại trước khi soạn bản thuyết minh.";
        status.hidden = false;
      }
      return;
    }
    if (status) status.hidden = true;
    input.value = message;
    input.dispatchEvent(new Event("input"));
    form.requestSubmit();
  });

  if (form && input && log) {
    const token = form.querySelector('input[name="csrf_token"]')?.value || "";
    const documentButton = document.getElementById("journey-document-button");
    const documentFile = document.getElementById("journey-document-file");
    const documentStatus = document.getElementById("journey-document-status");
    const attachmentPlus = document.getElementById("journey-attachment-plus");
    const attachmentOptions = document.getElementById("journey-attachment-options");
    const cameraButton = document.getElementById("journey-camera-button");
    const photoButton = document.getElementById("journey-photo-button");
    const cameraFile = document.getElementById("journey-camera-file");
    const photoFile = document.getElementById("journey-photo-file");
    const photoPreview = document.getElementById("journey-photo-preview");
    const photoImage = document.getElementById("journey-photo-image");
    const photoRemove = document.getElementById("journey-photo-remove");
    const attachmentName = document.getElementById("journey-attachment-name");
    let photoGeneration = 0;
    function showDocumentStatus(message) {
      if (!documentStatus) return;
      documentStatus.textContent = message;
      documentStatus.hidden = !message;
    }
    function closeAttachmentOptions(returnFocus) {
      if (!attachmentPlus || !attachmentOptions) return;
      attachmentOptions.hidden = true;
      attachmentPlus.setAttribute("aria-expanded", "false");
      if (returnFocus) attachmentPlus.focus();
    }
    function chooseAttachment(picker) {
      if (busy || !picker) return;
      closeAttachmentOptions(false);
      picker.click();
    }
    function clearPhotoPreview() {
      photoGeneration++;
      stagedFile = null;
      if (photoImage) {
        photoImage.removeAttribute("src");
        photoImage.hidden = true;
      }
      if (attachmentName) attachmentName.textContent = "";
      if (photoPreview) photoPreview.hidden = true;
      updateSend();
    }
    if (attachmentPlus && attachmentOptions) {
      attachmentPlus.addEventListener("click", () => {
        if (busy) return;
        const open = attachmentOptions.hidden;
        attachmentOptions.hidden = !open;
        attachmentPlus.setAttribute("aria-expanded", String(open));
        if (open) attachmentOptions.querySelector("button")?.focus();
      });
      document.addEventListener("pointerdown", event => {
        if (!attachmentOptions.hidden && !attachmentOptions.contains(event.target) &&
            !attachmentPlus.contains(event.target)) closeAttachmentOptions(false);
      });
      document.addEventListener("keydown", event => {
        if (event.key === "Escape" && !attachmentOptions.hidden) {
          event.preventDefault(); closeAttachmentOptions(true);
        }
      });
    }
    if (cameraButton && cameraFile) cameraButton.addEventListener("click", () => chooseAttachment(cameraFile));
    if (photoButton && photoFile) photoButton.addEventListener("click", () => chooseAttachment(photoFile));
    if (documentButton && documentFile) documentButton.addEventListener("click", () => chooseAttachment(documentFile));
    function stageAttachment(file) {
      if (!file || busy) return;
      if (!file.size || file.size > 4 * 1024 * 1024) {
        showDocumentStatus("Tệp rỗng hoặc vượt 4 MB."); return;
      }
      const image = ["image/jpeg","image/png","image/webp"].includes(file.type);
      if (!image && !/\.(pdf|docx|xlsx|pptx|txt|csv)$/i.test(file.name)) {
        showDocumentStatus("Chưa hỗ trợ định dạng này. Vui lòng chọn ảnh hoặc tài liệu được hỗ trợ."); return;
      }
      clearPhotoPreview();
      stagedFile = file;
      if (attachmentName) attachmentName.textContent = file.name || "Ảnh đính kèm";
      if (photoPreview) photoPreview.hidden = false;
      showDocumentStatus("");
      if (image && photoImage) {
        const generation = photoGeneration;
        const reader = new FileReader();
        reader.onload = () => {
          if (generation !== photoGeneration) return;
          photoImage.src = String(reader.result);
          photoImage.hidden = false;
        };
        reader.onerror = () => { if(generation===photoGeneration) photoImage.hidden=true; };
        reader.readAsDataURL(file); // preview only; ảnh không được tải lên máy chủ
      }
      updateSend();
    }
    [cameraFile, photoFile, documentFile].filter(Boolean).forEach(picker =>
      picker.addEventListener("change", () => {
        const file = picker.files && picker.files[0];
        picker.value = "";
        stageAttachment(file);
      }));
    if (photoRemove) photoRemove.addEventListener("click", () => {
      if (busy) return;
      clearPhotoPreview(); showDocumentStatus(""); attachmentPlus?.focus();
    });
    async function readAttachment(file) {
      if (["image/jpeg","image/png","image/webp"].includes(file.type)) {
        if (!window.HDVIAOCR) throw new Error("Chưa đọc được ảnh. Vui lòng thử lại.");
        return { ...(await window.HDVIAOCR.readImage(file)), ocr: true };
      }
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 20000);
      let response, data;
      try {
        const body = new FormData();
        body.append("document", file);
        response = await fetch("/api/v1/journey/document", {
          method:"POST", credentials:"same-origin", signal:controller.signal,
          headers:{Accept:"application/json","X-CSRF-Token":token},body
        });
        if (response.status === 401) throw new Error("Phiên đăng nhập đã hết hạn.");
        data = await response.json();
      } finally { clearTimeout(timeout); }
      if (response.status === 422 && /\.pdf$/i.test(file.name) &&
          typeof data.error === "string" && data.error.includes("cần bản PDF có văn bản hoặc OCR") &&
          window.HDVIAOCR) {
        return { ...(await window.HDVIAOCR.readPdf(file)), ocr: true };
      }
      if (!response.ok || !data.ok || typeof data.text !== "string") throw new Error(data.error || "Không đọc được tài liệu.");
      return { text: data.text, ocr: false };
    }
    // Keep normal wrapping and multiline paste; only a plain Enter submits.
    let composingText = false;
    input.addEventListener("input", function (event) {
      if (event.isTrusted) retryRequest = null;
    });
    input.addEventListener("compositionstart", () => { composingText = true; });
    input.addEventListener("compositionend", () => { composingText = false; });
    input.addEventListener("keydown", event => {
      if (event.key !== "Enter" || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey ||
          event.isComposing || composingText || event.keyCode === 229) return;
      event.preventDefault();
      if (busy || event.repeat || !(input.value.trim() || stagedFile)) return;
      if (typeof form.requestSubmit === "function") form.requestSubmit();
      else submit?.click();
    });
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (busy) return;
      closeAttachmentOptions(false);
      const typedMessage = input.value;
      const file = stagedFile;
      const confirmation = departureConfirmation || (retryRequest?.message === typedMessage ? retryRequest.confirmation : null);
      departureConfirmation = null;
      const change = changeConfirmation || (retryRequest?.message === typedMessage ? retryRequest.change : null);
      changeConfirmation = null;
      if (!typedMessage.trim() && !file) return;
      if (navigator.onLine === false) {
        requestStatus("Mất kết nối. Nội dung được giữ lại. Hãy kết nối lại rồi gửi lại.");
        return;
      }
      if (!window.crypto?.randomUUID && !window.crypto?.getRandomValues) {
        requestStatus("Trình duyệt chưa hỗ trợ tạo mã yêu cầu an toàn. Hãy cập nhật trình duyệt rồi gửi lại.");
        return;
      }
      busy = true;
      requestStatus("");
      stopVoice();
      voiceMessage("");
      updateSend();
      let message = typedMessage;
      let ocrNotice = "";
      if (file) {
        showDocumentStatus("Đang xử lý tệp…");
        if (photoRemove) photoRemove.disabled = true;
        try {
          const attachment = await readAttachment(file);
          const extracted = attachment.text;
          if (attachment.ocr) {
            const score = attachment.confidence;
            ocrNotice = (!Number.isFinite(score) || score < 70)
              ? "Ảnh hoặc PDF scan có chữ khó nhận diện. Vui lòng đối chiếu nội dung, số ngày, giờ và mã chuyến với tài liệu gốc trước khi sử dụng."
              : "Nội dung được đọc từ ảnh hoặc PDF scan. Vui lòng đối chiếu ngày, giờ và mã chuyến với tài liệu gốc trước khi sử dụng.";
          }
          if (typeof extracted !== "string" || !extracted.trim()) throw new Error("Không tìm thấy chữ trong tệp.");
          message = (typedMessage || "Hãy tóm tắt và giải thích nội dung tài liệu này.") + "\n\n" + extracted;
          if (message.length > 20000) throw new Error("Nội dung quá dài. Hãy chia nhỏ tài liệu.");
        } catch (_) {
          showDocumentStatus("Chưa xử lý được tệp. Ảnh và câu hỏi vẫn được giữ lại để bạn gửi lại.");
          busy = false; if (photoRemove) photoRemove.disabled = false; updateSend(); return;
        }
        if (photoRemove) photoRemove.disabled = false;
      }
      // A new document is parsed on its own. Keep the open tour until the
      // server confirms that the document produced a replacement.
      const requestContext = file ? "" : contextToken;
      const requestKey = retryRequest && retryRequest.message === message &&
        retryRequest.context === requestContext && retryRequest.file === file && retryRequest.confirmation === confirmation && retryRequest.change === change
        ? retryRequest.key : secureUUID();
      retryRequest = null;
      // Do not leave a prior answer’s suggestions visible during a new request or failure.
      showSuggestions([]);
      const userBubble = bubble("user", file ? ((typedMessage ? typedMessage + "\n" : "") + "📎 " + file.name) : message);
      if (file && photoImage && !photoImage.hidden && photoImage.src.startsWith("data:image/")) {
        const preview = make("img", "hdvia-chat-attachment-image"); preview.src = photoImage.src; preview.alt = "Ảnh đính kèm"; userBubble.appendChild(preview);
      }
      if(file){clearPhotoPreview();showDocumentStatus("");}
      input.value = "";
      input.dispatchEvent(new Event("input"));
      const pending = bubble("assistant", labelFor("HDVIA đang phân tích yêu cầu của bạn…", "HDVIA is reviewing your request…"));
      const controller = new AbortController();
      const timeout = setTimeout(function () { controller.abort(); }, 35000);
      try {
        const response = await fetch("/api/v1/conversation", {
          method: "POST", credentials: "same-origin", signal: controller.signal,
          headers: { "Content-Type": "application/json", Accept: "application/json", "X-CSRF-Token": token },
          body: JSON.stringify({
            message, context_token: requestContext, request_id: requestKey,
            response_language: labelFor("vi", "en"),
            ...(confirmation ? {departure_confirmation: confirmation} : {}),
            ...(change ? {change_confirmation: change} : {})
          })
        });
        if (response.status === 401) { const expired = new Error("Phiên đăng nhập đã hết hiệu lực."); expired.name = "SessionExpired"; throw expired; }
        const data = await response.json();
        if (!response.ok || !data.ok) throw new Error(data.error || "Không thể nhận phản hồi từ HDVIA.");
        const replaceWorkspace = data.replace_workspace === true && !data.error;
        const retainTourContext = file && hasActiveJourney && !replaceWorkspace;
        if (!retainTourContext && typeof data.context_token === "string" &&
            (replaceWorkspace || !hasActiveJourney || data.context_token)) {
          contextToken = data.context_token;
        }
        const answer = pending.querySelector("p");
        const fullAnswer = String(data.answer || "Chưa có câu trả lời cho yêu cầu này.").replace(/\*\*([^*\n]+)\*\*/g, "$1");
        const summary = data.response_language === "en" && typeof data.english_summary === "string"
          && data.original_itinerary && data.field_brief && !data.result?.pending_clarification
          && data.answer.startsWith(data.english_summary + "\n\n") ? data.english_summary : "";
        if (answer) presentGuideAnswer(answer, data, summary || data.field_brief || fullAnswer);
        if (answer && summary) {
          const original = make("details", "guide-records");
          original.open = true;
          original.append(make("summary", "", "Original analysis and notices"),
            make("p", "", data.answer.slice(summary.length + 2)));
          pending.append(original);
        } else if (answer && data.field_brief) {
          const full = make("details", "guide-records");
          full.append(make("summary", "", labelFor("Xem phân tích đầy đủ theo ngày", "Full daily analysis")), make("p", "", fullAnswer));
          pending.append(full);
        }
        if (typeof data.reliability_notice === "string" && data.reliability_notice.trim()) {
          const notice = make("p", "ai-reliability-notice", data.reliability_notice);
          notice.setAttribute("role", "note");
          pending.appendChild(notice);
        }
        appendAnswerPhoto(pending, data);
        appendVerifiedSources(pending, data.answer_basis);
        for (const reference of (data.answer_basis?.research_references || []).slice(0, 1)) {
          if (reference.verified !== false || reference.status !== "REVIEW_REQUIRED" ||
              !/^https:\/\/vi\.wikipedia\.org\/w\/index\.php\?oldid=[1-9]\d{0,15}$/.test(reference.source_url)) continue;
          const link = make("a", "", "Tài liệu chờ kiểm chứng · " + reference.title);
          link.href = reference.source_url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          pending.appendChild(link);
        }
        renderAdaptive(data.adaptive_content, pending, answer);
        if (data.departure_proposal?.token && data.departure_proposal?.date) {
          const confirm = make("button", "btn primary", "Xác nhận ngày khởi hành " + data.departure_proposal.date);
          confirm.type = "button";
          confirm.addEventListener("click", () => {
            if (busy || stagedFile || input.value.trim()) {
              confirm.focus();
              return;
            }
            departureConfirmation = data.departure_proposal.token;
            input.value = "Xác nhận khởi hành " + data.departure_proposal.date;
            form.requestSubmit();
          });
          pending.append(confirm);
        }
        if (data.change_proposal?.token && data.change_proposal?.message) {
          const confirm = make("button", "btn primary", "Xác nhận phương án điều chỉnh");
          confirm.type = "button";
          confirm.addEventListener("click", () => {
            if (busy || stagedFile || input.value.trim()) {
              confirm.focus();
              return;
            }
            changeConfirmation = data.change_proposal.token;
            input.value = data.change_proposal.message;
            input.dispatchEvent(new Event("input"));
            form.requestSubmit();
          });
          pending.append(confirm);
        }
        if (ocrNotice) pending.appendChild(make("p", "", ocrNotice));
        const supplied = replaceWorkspace && data.result?.operations?.kind === "SUPPLIED_TOUR";
        const operations = dossierForTurn(data, replaceWorkspace);
        const urgent = operations?.open === true;
        if (supplied && !file) collapseSentSchedule(userBubble, data.result.operations.days?.length);
        if (operations) pending.appendChild(operations);
        if (supplied && data.delay_cards?.length && window.hdviaDelayCards) {
          window.hdviaDelayCards(pending, data.delay_cards, 0);
        }
        // Paint the answer before building the larger itinerary/knowledge DOM.
        await new Promise(function (resolve) { requestAnimationFrame(function () { setTimeout(resolve, 0); }); });
        const contentKind = data.adaptive_content?.kind;
        const destinationResult = contentKind === "DESTINATION_PROFILE";
        const chatAnswer = !replaceWorkspace && data.adaptive_content?.subjects?.length === 1 ? answer : null;
        const structured = replaceWorkspace || destinationResult
          ? renderStructuredResult({
              ...profileForChat(data.result, chatAnswer),
              includeProfilePhoto: allowProfilePhoto(data),
            }) : null;
        const itinerary = document.getElementById("workspace-itinerary-content");
        const knowledge = document.getElementById("workspace-knowledge-content");
        if (replaceWorkspace) {
          hasActiveJourney = true;
          if (Number.isSafeInteger(data.workspace?.journey_id)) {
            const path = workspaceUrl();
            path.searchParams.set("saved", data.workspace.journey_id);
            path.searchParams.delete("q");
            window.history.replaceState(null, "", path);
            const reopen = document.getElementById("assistant-reopen-saved");
            if (reopen) {
              const savedUrl = new URL(assistantLink?.href || path.href);
              savedUrl.searchParams.set("saved", data.workspace.journey_id);
              savedUrl.hash = "hdvia-original-itinerary";
              reopen.href = savedUrl.href;
              reopen.hidden = false;
            }
            for (const link of document.querySelectorAll("[data-resume-operations]")) {
              const destination = new URL(link.href);
              destination.searchParams.set("saved", data.workspace.journey_id);
              link.href = destination.href;
            }
          }
          const original = document.getElementById("hdvia-original-itinerary");
          if (original) {
            original.hidden = typeof data.original_itinerary !== "string";
            original.querySelector("pre").textContent = data.original_itinerary || "";
          }
          if (itinerary) {
            itinerary.textContent = "";
            if (structured && supplied && !urgent) {
              const dayList = make("details", "guide-records guide-day-list");
              dayList.append(make("summary", "", "Xem chi tiết từng ngày"), structured);
              itinerary.append(dayList);
            } else if (structured) {
              itinerary.append(structured);
            }
          }
          if (knowledge) {
            knowledge.textContent = "";
            renderKnowledge(data.result, knowledge, allowProfilePhoto(data));
            registerImages(knowledge);
          }
          document.dispatchEvent(new CustomEvent("hdvia:workspace-result", {detail: data.workspace || {}}));
          const panel = document.getElementById("journey-tools");
          if (panel && supplied && !location.hash) panel.open = urgent;
          if (supplied && !input.value) pending.scrollIntoView({ block: "start", behavior: "instant" });
        } else if (structured) {
          pending.appendChild(structured);
        }
        if (!replaceWorkspace && !hasActiveJourney && !data.error) {
          const contextualKinds = ["DESTINATION_PROFILE", "WEATHER", "ROUTE", "TRANSPORT", "SERVICE", "RISK", "PLAN_B"];
          document.dispatchEvent(new CustomEvent("hdvia:workspace-result", {
            detail: contextualKinds.includes(contentKind) ? data.workspace || {} : {}
          }));
        }
        if (structured) registerImages(structured);
        showSuggestions(data.predicted_questions, supplied || data.predicted_questions?.length > 2);
      } catch (error) {
        retryRequest = { key: requestKey, message, context: requestContext, file, confirmation, change };
        const answer = pending.querySelector("p");
        if (answer) answer.textContent = error.name === "AbortError"
          ? "HDVIA phản hồi quá thời gian chờ. Nội dung câu hỏi được giữ lại; yêu cầu trước có thể vẫn đang xử lý. Bạn có thể kiểm tra và gửi lại nếu cần."
          : error.name === "SessionExpired"
            ? "Phiên đăng nhập đã hết hiệu lực. Câu hỏi vẫn còn trong ô nhập; vui lòng đăng nhập lại trước khi gửi."
            : error instanceof TypeError
              ? "Mất kết nối với HDVIA. Nội dung được giữ lại. Hãy kết nối lại rồi gửi lại."
              : "Chưa nhận được kết quả từ HDVIA. Câu hỏi được giữ lại để bạn có thể thử lại.";
        if (!input.value) { if(file){input.value=typedMessage;busy=false;stageAttachment(file);} else {input.value = message;} input.dispatchEvent(new Event("input")); }
      } finally {
        clearTimeout(timeout);
        busy = false;
        updateSend();
        appendTrialFeedback(pending);
      }
    });
    if (form.dataset.initialQuery === "1" && input.value.trim()) {
      // One explicit homepage search; paint the workspace before submitting.
      // Leave the query in the input if this browser cannot submit the form.
      requestAnimationFrame(function () { setTimeout(function () {
        if (!busy && input.value.trim() && typeof form.requestSubmit === "function") {
          const url = workspaceUrl();
          url.searchParams.delete("q");
          window.history.replaceState(window.history.state, "", url);
          form.requestSubmit();
        }
      }, 0); });
    }
  }

  function setJourneyQuery(value) {
    if (!input || busy) return;
    input.value = value;
    input.focus();
    input.dispatchEvent(new Event("input"));
  }
  document.addEventListener("click", function (event) {
    const target = event.target;
    if (!target || !target.closest) return;
    const chip = target.closest("[data-journey-query]");
    if (chip) setJourneyQuery(chip.getAttribute("data-journey-query") || "");
  });
  if (input) {
    const sync = function () {
      input.style.height = "auto";
      const limit = 160;
      const next = Math.min(Math.max(input.scrollHeight, 44), limit);
      input.style.height = next + "px";
      input.style.overflowY = input.scrollHeight > limit ? "auto" : "hidden";
      updateSend();
    };
    input.addEventListener("input", sync);
    sync();
  }
  if (voice && input && form) {
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    updateSend();
    voice.addEventListener("click", function () {
      if (!Speech) {
        voiceMessage("Trình duyệt này chưa hỗ trợ nhận giọng nói trực tiếp. Bạn có thể dùng micro trên bàn phím điện thoại.");
        return;
      }
      if (voiceSession) {
        stopVoice();
        voiceMessage("Đã dừng nghe. Bạn có thể sửa nội dung trước khi gửi.");
        return;
      }
      if (!window.confirm("Nhập giọng nói sử dụng dịch vụ nhận dạng của trình duyệt hoặc thiết bị; âm thanh có thể được gửi tới nhà cung cấp đó. HDVIA không thu hoặc lưu tệp âm thanh. Bạn muốn bật micro?")) return;
      let session;
      try {
        session = new Speech();
        session.lang = "vi-VN";
        session.continuous = false;
        session.interimResults = false;
        voiceSession = session;
        session.onstart = function () {
          if (voiceSession !== session) return;
          voice.setAttribute("aria-pressed", "true");
          voiceMessage("Đang nghe tiếng Việt… Bấm micro để dừng.");
        };
        session.onresult = function (event) {
          if (voiceSession !== session) return;
          const phrases = [];
          for (let i = event.resultIndex; i < event.results.length; i++) {
            if (event.results[i].isFinal) phrases.push(event.results[i][0].transcript);
          }
          const phrase = phrases.join(" ").trim();
          if (phrase) {
            const separator = input.value && !/\s$/.test(input.value) ? " " : "";
            input.value = (input.value + separator + phrase).slice(0, input.maxLength);
            input.dispatchEvent(new Event("input"));
            voiceMessage("Đã nhập giọng nói. Kiểm tra nội dung rồi bấm gửi.");
          }
        };
        session.onerror = function () {
          if (voiceSession !== session) return;
          voiceMessage("Không nhận được giọng nói. Kiểm tra quyền micro hoặc dùng micro bàn phím.");
        };
        session.onend = function () {
          if (voiceSession !== session) return;
          voiceSession = null;
          voice.setAttribute("aria-pressed", "false");
          if (voiceStatus && voiceStatus.textContent.startsWith("Đang nghe")) voiceMessage("Đã dừng nghe.");
        };
        session.start();
        voice.setAttribute("aria-pressed", "true");
        voiceMessage("Đang bật micro…");
      } catch (_) {
        stopVoice();
        voiceMessage("Không thể bật micro. Bạn vẫn có thể nhập bằng bàn phím.");
      }
    });
    window.addEventListener("pagehide", stopVoice);
    document.addEventListener("visibilitychange", function () { if (document.hidden) stopVoice(); });
  }
  registerImages(document);
})();
