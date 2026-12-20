(() => {
  const pageOwner = document.querySelector('meta[name="hdvia-offline-owner"]')?.content;
  if (pageOwner === undefined) return;
  const library = HDVIAOffline;
  library.read(pageOwner).catch(() => {});

  function field(label, name) {
    const wrapper = document.createElement("label");
    const input = document.createElement("input");
    wrapper.textContent = label;
    input.type = "password";
    input.name = name;
    input.required = true;
    input.maxLength = 256;
    wrapper.append(input);
    return wrapper;
  }

  document.addEventListener("click", async event => {
    const button = event.target.closest("[data-offline-save]");
    if (!button || button.disabled) return;
    button.disabled = true;
    const dialog = document.createElement("dialog");
    dialog.className = "hdvia-reading-dialog";
    const heading = document.createElement("h2");
    heading.textContent = "Lưu bản đọc ngoại tuyến";
    const policy = document.createElement("p");
    policy.textContent = "Mật khẩu mở kho chỉ dùng trên thiết bị. Kho hết hạn sau 7 ngày kể từ lần tạo. Đăng xuất hoặc đổi tài khoản sẽ xóa bản lưu trên trình duyệt này.";
    const status = document.createElement("p");
    status.role = "status";
    const form = document.createElement("form");
    const submit = document.createElement("button");
    submit.className = "btn primary";
    submit.textContent = "Lưu bản đọc";
    const close = document.createElement("button");
    close.className = "btn";
    close.textContent = "Đóng";
    close.addEventListener("click", () => dialog.close());
    dialog.append(heading, policy, status, form, close);
    dialog.addEventListener("close", () => { dialog.remove(); button.disabled = false; }, {once: true});
    document.body.append(dialog);
    dialog.showModal();

    try {
      if (!self.isSecureContext || !navigator.serviceWorker || !self.indexedDB || !self.crypto?.subtle) {
        throw new Error("Trình duyệt hiện tại chưa hỗ trợ kho ngoại tuyến.");
      }
      const owner = await library.owner();
      if (!owner || owner !== pageOwner) throw new Error("Phiên đã đổi. Vui lòng mở lại tài liệu.");
      const state = await library.read(owner, true);
      const previous = state.vault;
      if (!dialog.open) return;
      const scope = button.closest("[data-offline-id]");
      const inputLabel = field(previous ? "Mật khẩu mở kho" : "Tạo mật khẩu mở kho riêng (ít nhất 12 ký tự)", "password");
      const input = inputLabel.querySelector("input");
      input.autocomplete = previous ? "off" : "new-password";
      input.minLength = 12;
      form.append(inputLabel);
      if (!previous) {
        const confirmation = field("Nhập lại mật khẩu mở kho", "confirmation");
        confirmation.querySelector("input").autocomplete = "new-password";
        form.append(confirmation);
      }
      form.append(submit);
      input.focus();
      form.addEventListener("submit", async event => {
        event.preventDefault();
        submit.disabled = true;
        try {
          const values = new FormData(form);
          const password = values.get("password");
          if (password.length < 12 || (!previous && values.get("confirmation") !== password)) {
            throw new Error("Nhập mật khẩu mở kho từ 12 ký tự và xác nhận đúng mật khẩu.");
          }
          const next = previous || library.create(owner);
          const unlocked = previous ? await library.open(previous, password)
            : {secret: await library.key(password, next.salt), documents: []};
          const documents = unlocked.documents.filter(doc => doc.id !== scope.dataset.offlineId);
          const original = scope.querySelector("[data-offline-body], pre").textContent;
          const days = scope.querySelector("template[data-offline-days]")?.content.textContent.trim();
          const body = days ? original + "\n\nTóm tắt các điểm đã lưu\n" + days : original;
          if (!body.trim() || body.length > 50000 || documents.length >= 20) {
            throw new Error("Kho hỗ trợ tối đa 20 tài liệu và 50.000 ký tự mỗi tài liệu có nội dung.");
          }
          documents.unshift({id: scope.dataset.offlineId, title: scope.dataset.offlineTitle, body});
          const encrypted = await library.seal(next, unlocked.secret, documents);
          await navigator.serviceWorker.register("/hdvia-offline-worker.js");
          let timeout;
          try {
            await Promise.race([
              navigator.serviceWorker.ready,
              new Promise((_, reject) => {
                timeout = setTimeout(() => reject(new Error("Chưa chuẩn bị được trình đọc. Vui lòng thử lại.")), 8000);
              })
            ]);
          } finally {
            clearTimeout(timeout);
          }
          if (!dialog.open) return;
          if (await library.owner() !== owner) throw new Error("Phiên đã đổi. Vui lòng mở lại tài liệu.");
          if (!dialog.open) return;
          await library.write(state, encrypted);
          form.reset();
          form.hidden = true;
          status.textContent = "Đã lưu trên thiết bị. Mở liên kết Đọc ngoại tuyến để đọc hoặc xóa bản lưu.";
        } catch (error) {
          status.textContent = error.message || "Chưa lưu được bản đọc.";
        } finally {
          submit.disabled = false;
        }
      });
    } catch (error) {
      status.textContent = error.message || "Chưa mở được kho.";
    }
  });
})();
