(() => {
  const library = HDVIAOffline;
  const status = document.getElementById("status");
  const form = document.getElementById("unlock");
  const erase = document.getElementById("erase");
  const lock = document.getElementById("lock");
  const list = document.getElementById("documents");
  let state;
  let opened;
  let watching;

  function currentOwner() {
    // Fetch rejects with a TypeError when the device cannot reach the site.
    // A response from the server, including a rejection, takes precedence.
    return library.owner(AbortSignal.timeout(3500)).catch(error => {
      if (error instanceof TypeError || error.name === "TimeoutError") return undefined;
      throw error;
    });
  }

  function reset() {
    opened = undefined;
    clearInterval(watching);
    list.replaceChildren();
    lock.hidden = true;
    form.reset();
  }

  async function refresh() {
    reset();
    form.hidden = true;
    erase.hidden = true;
    try {
      // A real session rejection clears the vault. A network failure leaves
      // only the explicit local-password path available.
      const owner = await currentOwner();
      state = await library.read(owner);
      const vault = state.vault;
      form.hidden = erase.hidden = !vault;
      status.textContent = vault
        ? "Mở bằng mật khẩu kho trên thiết bị. Kho hết hạn " + new Date(vault.expires).toLocaleString("vi-VN") + "."
        : "Chưa có bản lưu trên thiết bị hoặc kho đã hết hạn.";
    } catch (_) {
      state = undefined;
      status.textContent = "Chưa mở được kho trên thiết bị.";
    }
  }

  async function checkVault() {
    try {
      const saved = await library.read();
      if (state?.vault && saved.revision === state.revision) return true;
    } catch (_) {}
    await refresh();
    return false;
  }

  function show() {
    form.hidden = true;
    lock.hidden = false;
    list.replaceChildren();
    for (const doc of opened.documents) {
      const item = document.createElement("details");
      const title = document.createElement("summary");
      title.textContent = doc.title;
      const body = document.createElement("pre");
      body.textContent = doc.body;
      const remove = document.createElement("button");
      remove.textContent = "Xóa bản lưu này";
      remove.addEventListener("click", async () => {
        remove.disabled = true;
        try {
          if (!(await checkVault()) || !opened) return;
          const current = state;
          const documents = opened.documents.filter(other => other.id !== doc.id);
          const next = documents.length ? await library.seal(current.vault, opened.secret, documents) : undefined;
          const saved = await library.write(current, next);
          if (!next || !opened || state !== current) {
            await refresh();
          } else {
            state = saved;
            opened.documents = documents;
            show();
          }
        } catch (_) {
          await refresh();
        }
      });
      item.append(title, body, remove);
      list.append(item);
    }
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const candidate = state;
      const owner = await currentOwner();
      if (owner !== undefined && owner !== candidate.vault.owner) {
        await refresh();
        return;
      }
      const result = await library.open(candidate.vault, form.elements.password.value);
      if (document.hidden || candidate !== state || !(await checkVault())) return;
      opened = result;
      form.reset();
      show();
      watching = setInterval(checkVault, 1000);
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  lock.addEventListener("click", refresh);
  erase.addEventListener("click", async () => {
    if (!confirm("Xóa toàn bộ bản lưu ngoại tuyến trên trình duyệt này?")) return;
    try {
      await library.write(state);
      await refresh();
    } catch (_) {
      await refresh();
    }
  });
  window.addEventListener("online", refresh);
  window.addEventListener("pagehide", reset);
  window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) reset();
    else refresh();
  });
  navigator.serviceWorker?.addEventListener("message", event => {
    if (event.data === "offline-vault-cleared") refresh();
  });
  refresh();
})();
