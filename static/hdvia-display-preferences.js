(function () {
  const settings = {
    language: ["vi", "en"],
    theme: ["system", "light", "dark"],
    reading: ["normal", "large", "largest"]
  };
  const root = document.documentElement;

  function apply(key, values) {
    let value = values[0];
    try {
      const saved = localStorage.getItem("hdvia-display-" + key);
      if (values.includes(saved)) value = saved;
    } catch (_) {}
    root.dataset[key] = value;
  }

  for (const [key, values] of Object.entries(settings)) apply(key, values);

  // Translate only opted-in static controls. Never rewrite a user's itinerary
  // or replace verified answer text, citations, official alerts or place names.
  const originals = new WeakMap();
  const originalAttributes = new WeakMap();
  function showLanguage() {
    const english = root.dataset.language === "en";
    root.lang = root.dataset.language;
    for (const node of document.querySelectorAll("[data-ui-en]")) {
      if (!originals.has(node)) originals.set(node, node.textContent);
      node.textContent = english ? node.dataset.uiEn : originals.get(node);
      node.lang = english ? "en" : "vi";
    }
    for (const [marker, attr] of [["data-placeholder-en","placeholder"],["data-aria-en","aria-label"]]) {
      for (const node of document.querySelectorAll("[" + marker + "]")) {
        if (!originalAttributes.has(node)) originalAttributes.set(node, new Map());
        const attributes = originalAttributes.get(node);
        if (!attributes.has(attr)) attributes.set(attr, node.getAttribute(attr));
        const text = english ? node.getAttribute(marker) : (node.getAttribute(marker.replace(/-en$/, '-vi')) ?? attributes.get(attr));
        if (text == null) node.removeAttribute(attr);
        else node.setAttribute(attr, text);
      }
    }
    const workspaceTitle = document.getElementById("workspace-title");
    if (workspaceTitle && !workspaceTitle.hasAttribute("data-ui-en") && ["Trợ lý Hướng dẫn viên","Guide assistant"].includes(workspaceTitle.textContent)) {
      workspaceTitle.textContent = english ? "Guide assistant" : "Trợ lý Hướng dẫn viên";
    }
    const shortLabel = document.querySelector(".hdvia-reference-nav .hdvia-nav-short");
    if (shortLabel) {
      shortLabel.textContent = english ? "Assistant" : "Trợ lý";
      shortLabel.lang = root.dataset.language;
    }
    const input = document.getElementById("query");
    if (input && document.getElementById("journey-chat-form")) {
      if (!originals.has(input)) originals.set(input, input.placeholder);
      input.placeholder = english ? (input.dataset?.englishPrompt || "Enter your question, destination or itinerary") : originals.get(input);
      const submit = document.querySelector(".journey-chat-submit");
      if (submit) {
        submit.title = english ? "Send message" : "Gửi câu hỏi";
        submit.setAttribute("aria-label", submit.title);
      }
    }
    document.dispatchEvent(new CustomEvent("hdvia:language", {detail: {language: root.dataset.language}}));
  }

  function bind() {
    for (const [key, values] of Object.entries(settings)) {
      for (const input of document.querySelectorAll('[data-display-preference="' + key + '"]')) {
        input.value = root.dataset[key];
        input.addEventListener("change", () => {
          if (!values.includes(input.value)) return;
          root.dataset[key] = input.value;
          if (key === "language") showLanguage();
          try { localStorage.setItem("hdvia-display-" + key, input.value); } catch (_) {}
          for (const other of document.querySelectorAll('[data-display-preference="' + key + '"]')) {
            other.value = input.value;
          }
        });
      }
    }
    const switcher = document.querySelector("[data-switch-language]");
    const language = document.querySelector('select[data-display-preference="language"]');
    if (switcher && language) {
      switcher.addEventListener("click", () => {
        language.value = root.dataset.language === "en" ? "vi" : "en";
        language.dispatchEvent(new Event("change", {bubbles: true}));
      });
    }
    showLanguage();
    const menu = document.getElementById("hdvia-header-menu");
    const toggle = menu?.querySelector("summary");
    if (!menu || !toggle) return;
    const close = () => { menu.open = false; toggle.focus(); };
    menu.addEventListener("click", event => {
      if (event.target.closest("[data-close-menu]")) close();
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && menu.open) { event.preventDefault(); close(); }
    });
    menu.addEventListener("focusout", event => {
      if (event.relatedTarget && !menu.contains(event.relatedTarget)) menu.open = false;
    });
  }

  function refresh() {
    for (const [key, values] of Object.entries(settings)) {
      apply(key, values);
      for (const input of document.querySelectorAll('[data-display-preference="' + key + '"]')) {
        input.value = root.dataset[key];
      }
    }
    showLanguage();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind, {once: true});
  else bind();
  window.addEventListener("pageshow", (event) => { if (event.persisted) refresh(); });
  window.addEventListener("storage", (event) => {
    if (event.key === null || event.key === "hdvia-display-language" || event.key === "hdvia-display-theme" || event.key === "hdvia-display-reading") refresh();
  });
})();
