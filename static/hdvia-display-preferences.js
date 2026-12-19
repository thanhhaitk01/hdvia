(function () {
  const settings = {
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

  function bind() {
    for (const [key, values] of Object.entries(settings)) {
      for (const input of document.querySelectorAll('[data-display-preference="' + key + '"]')) {
        input.value = root.dataset[key];
        input.addEventListener("change", () => {
          if (!values.includes(input.value)) return;
          root.dataset[key] = input.value;
          try { localStorage.setItem("hdvia-display-" + key, input.value); } catch (_) {}
        });
      }
    }
  }

  function refresh() {
    for (const [key, values] of Object.entries(settings)) {
      apply(key, values);
      for (const input of document.querySelectorAll('[data-display-preference="' + key + '"]')) {
        input.value = root.dataset[key];
      }
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind, {once: true});
  else bind();
  window.addEventListener("pageshow", (event) => { if (event.persisted) refresh(); });
  window.addEventListener("storage", (event) => {
    if (event.key === null || event.key === "hdvia-display-theme" || event.key === "hdvia-display-reading") refresh();
  });
})();
