(function () {
  "use strict";
  const assets = "/static/vendor/maplibre-5.24.2/";
  const styles = {light:["#eef3f4", "#087484", "#fff"], dark:["#172d40", "#65e4f2", "#10243b"]};
  const empty = {type:"FeatureCollection", features:[]};
  const color = {LOW:"#14754b", MEDIUM:"#8b5205", HIGH:"#ab193b", CRITICAL:"#881238", VERY_HIGH:"#881238"};
  let library;
  let nextGeneration = 0;

  function loadMapLibre() {
    if (!library) library = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = assets + "maplibre-gl-csp.js";
      script.onload = () => {
        window.maplibregl.setWorkerUrl(assets + "maplibre-gl-csp-worker.js");
        window.maplibregl.setWorkerCount(2);
        resolve(window.maplibregl);
      };
      script.onerror = () => { script.remove(); library = null; reject(new Error("MapLibre")); };
      document.head.append(script);
    });
    return library;
  }

  const list = value => Array.isArray(value) ? value : [];
  const coordinate = pair => Array.isArray(pair) && pair.length === 2 && pair.every(Number.isFinite)
    && Math.abs(pair[0]) <= 180 && Math.abs(pair[1]) <= 85.05112878;

  function journeyLayers(data) {
    const days = list(data.days);
    const places = list(data.places).filter(place => place && typeof place.name === "string").map((place, index) => ({
      ...place, index:index + 1, days:days.filter(day => list(day?.places).includes(place.name)).map(day => String(day.day)),
      coordinates:coordinate([place.lon,place.lat]) ? [place.lon,place.lat] : null
    }));
    const features = [];
    for (const [rows, statuses] of [
      [days,["LIVE_OSRM_GEOJSON","CACHE_OSRM_GEOJSON"]],
      [list(data.road_segments),["OSRM_LIVE_GEOMETRY","OSRM_CACHE_GEOMETRY"]]
    ]) {
      for (const row of rows) {
        const geometry = row?.route_geometry;
        if (statuses.includes(row?.route_geometry_status) && geometry?.type === "LineString"
          && geometry.coordinates?.length >= 2 && geometry.coordinates.length <= 20000
          && Array.isArray(geometry.coordinates) && geometry.coordinates.every(coordinate)) {
          features.push({type:"Feature", properties:{day:String(row.day)}, geometry});
        }
      }
    }
    return {places, features};
  }

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text) element.textContent = text;
    if (className) element.className = className;
    return element;
  }

  function mount(root, data, riskLabel) {
    root.replaceChildren();
    const {places, features} = journeyLayers(data);
    const available = Boolean(places.length || features.length || list(data.days).length);
    if (!available) return {available, dispose:()=>{}};

    const toolbar = node("div", null, "map-controls map-primary-toolbar");
    toolbar.setAttribute("role", "group");
    toolbar.setAttribute("aria-label", "Điều khiển bản đồ");
    const surface = node("div", null, "hdvia-map-surface");
    surface.hidden = true;
    surface.setAttribute("aria-label", "Bản đồ hành trình");
    const note = node("p", null, "hdvia-map-status");
    note.setAttribute("role", "status");
    const key = node("div", null, "map-key");
    const detail = node("p", null, "hdvia-map-detail");
    detail.setAttribute("aria-live", "polite");
    const retries = node("div", null, "map-controls");
    root.append(toolbar, surface, note, retries, key, detail);

    const events = new AbortController();
    const options = {signal:events.signal};
    const scheme = window.matchMedia("(prefers-color-scheme: dark)");
    const getTheme = () => document.documentElement.dataset.theme === "dark" ||
      (document.documentElement.dataset.theme !== "light" && scheme.matches) ? "dark" : "light";
    const pin = root.dataset.basemapPin || "";
    const endpoint = /^[0-9a-f]{64}$/.test(pin) ? `/api/v1/basemap/${pin}/` : "";
    const unavailable = "Bản đồ nền chưa sẵn sàng. Điểm đến, tuyến đã có dữ liệu và lịch trình vẫn có thể xem.";
    let map, engine, request, monitor, themeObserver, intersection, resize;
    let baseLoaded = false, baseStyle = false, generation = 0, day = "", showRoutes = true, showRisk = true;
    const markers = [];

    function state(message, value) {
      note.textContent = message;
      root.dataset.basemapState = value;
    }

    function button(label, title, action, parent = toolbar) {
      const control = node("button", label);
      control.type = "button";
      control.setAttribute("aria-label", title);
      control.addEventListener("click", action, options);
      parent.append(control);
      return control;
    }

    function featuredRoutes() {
      return {...empty, features:showRoutes ? features.filter(route => !day || route.properties.day === day) : []};
    }

    function fit() {
      if (!map) return;
      const bounds = new engine.LngLatBounds();
      for (const place of places) {
        if (place.coordinates && (!day || place.days.includes(day))) bounds.extend(place.coordinates);
      }
      for (const route of featuredRoutes().features) {
        for (const pair of route.geometry.coordinates) bounds.extend(pair);
      }
      if (bounds.isEmpty()) return;
      const southwest = bounds.getSouthWest(), northeast = bounds.getNorthEast();
      if (southwest.lng === northeast.lng && southwest.lat === northeast.lat) {
        map.jumpTo({center:bounds.getCenter(), zoom:13});
      } else {
        map.fitBounds(bounds, {padding:48, maxZoom:14, duration:0});
      }
    }

    function placeDetail(place) {
      if (map && place.coordinates) map.jumpTo({center:place.coordinates, zoom:Math.max(map.getZoom(), 13)});
      const forecast = list(data.weather?.[place.name])[0];
      const risk = riskLabel(data.risk_map?.[place.name]?.level);
      const location = place.coordinates ? (place.coordinates[1].toFixed(5) + "°, " + place.coordinates[0].toFixed(5) + "°") : "Chưa xác minh tọa độ";
      const forecastDetail = forecast ? (forecast.date + " · Mưa " + (forecast.rain == null ? "chưa có dữ liệu" : String(forecast.rain) + "%")) : "Chưa có dự báo";
      detail.textContent = [place.name, location, "Cảnh báo " + risk, forecastDetail].join(" · ");
    }

    function updateOverlay() {
      map?.getSource("hdvia-journey")?.setData(featuredRoutes());
      for (const {place, element} of markers) {
        element.hidden = Boolean(day && !place.days.includes(day));
        element.style.setProperty("--hdvia-map-pin", showRisk ? color[data.risk_map?.[place.name]?.level] || "#506171" : "#086a78");
      }
    }

    function solidStyle() {
      return {version:8, sources:{}, layers:[{id:"hdvia-surface", type:"background", paint:{"background-color":styles[getTheme()][0]}}]};
    }

    function drawRoutes() {
      if (map.getSource("hdvia-journey")) return;
      const [,line,outline] = styles[getTheme()];
      map.addSource("hdvia-journey", {type:"geojson", data:featuredRoutes()});
      map.addLayer({id:"hdvia-route-casing",type:"line",source:"hdvia-journey",layout:{"line-join":"round","line-cap":"round"},paint:{"line-color":outline,"line-width":7}});
      map.addLayer({id:"hdvia-journey-route",type:"line",source:"hdvia-journey",layout:{"line-join":"round","line-cap":"round"},paint:{"line-color":line,"line-width":4}});
    }

    function removeBase(message) {
      if (request) { request.abort(); request = null; }
      baseLoaded = false;
      if (map && baseStyle) {
        baseStyle = false;
        map.setMaxZoom(16);
        map.setStyle(solidStyle(), {diff:false});
      }
      state(message, "unavailable");
    }

    function visible() { return !document.hidden && surface.isConnected && surface.clientWidth > 0; }

    async function refreshBase(checkOnly = false) {
      if (!map || !endpoint || !visible() || !navigator.onLine || request || (checkOnly && !baseStyle)) return;
      const controller = new AbortController();
      request = controller;
      const timeout = setTimeout(() => controller.abort(), 8000);
      if (!checkOnly) state("Đang kiểm tra bản đồ nền…", "loading");
      try {
        const response = await fetch(endpoint + (checkOnly ? "status" : "style/" + getTheme()), {
          cache:"no-store", credentials:"same-origin", redirect:"error", signal:controller.signal
        });
        if (request !== controller) return;
        if (checkOnly) {
          if (response.status !== 204) removeBase(unavailable);
          return;
        }
        if (!response.ok) throw new Error("Basemap unavailable");
        const config = await response.json();
        if (request !== controller) return;
        if (config.style?.version !== 8 || !Number.isInteger(config.maxzoom) || config.maxzoom < 5 || config.maxzoom > 16) {
          throw new Error("Invalid basemap response");
        }
        baseLoaded = false;
        baseStyle = true;
        generation = ++nextGeneration;
        map.setMaxZoom(config.maxzoom);
        // MapLibre resolves the sprite URL before invoking transformRequest.
        if (config.style.sprite) config.style.sprite = new URL(config.style.sprite, location.origin).href;
        map.setStyle(config.style, {diff:false});
      } catch (_) {
        if (request === controller) removeBase(unavailable);
      } finally {
        clearTimeout(timeout);
        if (request === controller) request = null;
      }
    }

    function onTheme() {
      if (!map) return;
      if (endpoint && visible() && navigator.onLine) {
        removeBase(unavailable);
        refreshBase();
      } else if (!baseStyle) {
        map.setStyle(solidStyle(), {diff:false});
      }
    }

    function suspend(message) {
      if (map && endpoint) removeBase(message);
    }

    async function start() {
      intersection.disconnect();
      try {
        engine = await loadMapLibre();
        if (events.signal.aborted) return;
        map = new engine.Map({container:surface, style:solidStyle(), center:[108,16], zoom:4.5,
          minZoom:2, maxZoom:16, maxPitch:0, renderWorldCopies:false, dragRotate:false,
          pitchWithRotate:false, scrollZoom:false, fadeDuration:0, maxTileCacheSize:48,
          cancelPendingTileRequestsWhileZooming:true, cooperativeGestures:true,
          locale:{"Map.Title":"Bản đồ hành trình", "AttributionControl.ToggleAttribution":"Nguồn bản đồ",
            "CooperativeGesturesHandler.MobileHelpText":"Dùng hai ngón tay để di chuyển bản đồ"},
          transformRequest:url => {
            const parsed = new URL(url, location.origin);
            if (!endpoint || parsed.origin !== location.origin || !parsed.pathname.startsWith(endpoint + "resources/")) {
              throw new Error("Map resource outside approved scope");
            }
            // MapLibre can retain overzoomed tiles by URL even after a style swap.
            // An approved reload must use a fresh entry instead of worker data.
            parsed.searchParams.set("render", String(generation));
            return {url:parsed.href, credentials:"same-origin", cache:"no-store", referrerPolicy:"no-referrer"};
          }});
        map.touchZoomRotate.disableRotation();
        map.on("style.load", drawRoutes);
        map.on("idle", () => {
          if (baseStyle && !baseLoaded) {
            baseLoaded = true;
            state("Bản đồ nền đang hiển thị. Kiểm tra tình trạng tuyến trước khi khởi hành.", "ready");
          }
        });
        map.on("error", () => { if (baseStyle) removeBase(unavailable); });
        for (const place of places) {
          if (!place.coordinates) continue;
          const element = node("button", String(place.index), "hdvia-map-pin");
          element.type = "button";
          element.title = place.name;
          element.setAttribute("aria-label", place.name);
          element.addEventListener("click", event => {event.stopPropagation();placeDetail(place);}, options);
          new engine.Marker({element}).setLngLat(place.coordinates).addTo(map);
          markers.push({element,place});
        }
        updateOverlay();
        fit();
        let wasVisible = visible();
        resize = new ResizeObserver(() => {
          const nowVisible = visible();
          if (nowVisible) {
            map.resize();
            if (!wasVisible) refreshBase();
          } else if (wasVisible) {
            suspend("Đang chờ xác minh lại bản đồ nền.");
          }
          wasVisible = nowVisible;
        });
        resize.observe(surface);
        themeObserver = new MutationObserver(onTheme);
        themeObserver.observe(document.documentElement, {attributes:true, attributeFilter:["data-theme"]});
        scheme.addEventListener("change", onTheme, options);
        window.addEventListener("pagehide", () => suspend("Đang chờ xác minh lại bản đồ nền."), options);
        window.addEventListener("offline", () => suspend("Mất kết nối. Lịch trình vẫn có thể xem."), options);
        window.addEventListener("online", () => refreshBase(), options);
        window.addEventListener("pageshow", event => { if (event.persisted) refreshBase(); }, options);
        document.addEventListener("visibilitychange", () => {
          if (document.hidden) suspend("Đang chờ xác minh lại bản đồ nền.");
          else refreshBase();
        }, options);
        if (endpoint) monitor = setInterval(() => refreshBase(true), 45000);
        refreshBase();
      } catch (_) {
        map?.remove();
        map = null;
        surface.hidden = true;
        toolbar.hidden = true;
        state("Thiết bị chưa mở được bản đồ. Danh sách điểm và lịch trình vẫn có thể xem.", "unavailable");
      }
    }

    for (const place of places) {
      const caption = `${place.index}. ${place.name}`;
      button(caption, caption, () => placeDetail(place), key);
    }
    if (!places.some(place => place.coordinates) && !features.length) {
      toolbar.hidden = true;
      state("Chưa có tọa độ điểm đến hoặc tuyến đã xác minh.", "missing");
      return {available, dispose:() => events.abort()};
    }

    surface.hidden = false;
    state(unavailable, "unavailable");
    button("+", "Phóng to", () => map?.zoomIn({duration:0}));
    button("−", "Thu nhỏ", () => map?.zoomOut({duration:0}));
    button("Vừa vùng", "Về khung hành trình", fit);
    const toggle = button("Tuyến đường", "Tuyến đường", () => {
      showRoutes = !showRoutes;
      toggle.setAttribute("aria-pressed", String(showRoutes));
      updateOverlay();
    });
    toggle.setAttribute("aria-pressed", "true");
    const warnings = button("Màu cảnh báo", "Màu cảnh báo", () => {
      showRisk = !showRisk;
      warnings.setAttribute("aria-pressed", String(showRisk));
      updateOverlay();
    });
    warnings.setAttribute("aria-pressed", "true");
    const dayNumbers = new Set(list(data.days).filter(row => Number.isSafeInteger(row?.day) && row.day > 0).map(row => row.day));
    if (dayNumbers.size > 1) {
      const filter = node("select");
      filter.setAttribute("aria-label", "Chọn tuyến theo ngày");
      filter.add(new Option("Tất cả ngày", ""));
      for (const number of dayNumbers) filter.add(new Option(`Ngày ${number}`, number));
      filter.addEventListener("change", () => { day = filter.value; updateOverlay(); fit(); }, options);
      toolbar.append(filter);
    }
    if (endpoint) button("Tải lại bản đồ", "Tải lại bản đồ", () => {
      removeBase(unavailable);
      refreshBase();
    }, retries);
    intersection = new IntersectionObserver(entries => { if (entries.some(entry => entry.isIntersecting)) start(); });
    intersection.observe(surface);
    return {available, dispose:() => {
      events.abort();
      if (request) { request.abort(); request = null; }
      clearInterval(monitor);
      intersection.disconnect();
      resize?.disconnect();
      themeObserver?.disconnect();
      map?.remove();
    }};
  }

  window.HDVIAJourneyMap = {mount};
})();
