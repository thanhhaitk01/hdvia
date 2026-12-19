(function () {
  const settings = {
    theme: ["system", "light", "dark"],
    reading: ["normal", "large", "largest"]
  };
  for (const [key, values] of Object.entries(settings)) {
    const storageKey = "hdvia-display-" + key;
    let value = values[0];
    try {
      const saved = localStorage.getItem(storageKey);
      if (values.includes(saved)) value = saved;
    } catch (_) {}
    document.documentElement.dataset[key] = value;
    for (const input of document.querySelectorAll('[data-display-preference="' + key + '"]')) {
      input.value = value;
      input.addEventListener("change", () => {
        if (!values.includes(input.value)) return;
        document.documentElement.dataset[key] = input.value;
        try { localStorage.setItem(storageKey, input.value); } catch (_) {}
      });
    }
  }
})();
