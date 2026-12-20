(() => {
  "use strict";
  const form = document.getElementById("hdvia-private-report-form");
  if (!form) return;
  const button = form.querySelector("button[type=submit]");
  const status = form.querySelector("[role=status]");
  const kind = form.elements.kind;
  const components = { RESPONSE:"AI", WRONG_INFORMATION:"AI", IMAGE:"MEDIA",
    JOURNEY:"JOURNEY", PERFORMANCE:"UI", MAP:"MAP", LOGIN:"AUTH", OTHER:"OTHER" };
  let pending = null;
  let sending = false;
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (sending) return;
    if (!window.crypto || typeof window.crypto.randomUUID !== "function") {
      status.textContent = "Trình duyệt chưa hỗ trợ gửi báo lỗi an toàn.";
      return;
    }
    const selected = kind.value;
    if (!Object.prototype.hasOwnProperty.call(components, selected)) return;
    if (!pending || pending.kind !== selected) {
      pending = {kind:selected, component:components[selected], request_id:crypto.randomUUID()};
    }
    sending = true;
    button.disabled = true;
    kind.disabled = true;
    status.textContent = "Đang gửi…";
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(form.dataset.endpoint, {
        method:"POST", credentials:"same-origin",
        headers:{"Content-Type":"application/json", "X-CSRF-Token":form.dataset.csrf},
        body:JSON.stringify(pending), signal:controller.signal
      });
      const data = await response.json();
      if (response.ok && data.ok === true && data.state === "RECEIVED") {
        pending = null;
        status.textContent = "Đã tiếp nhận báo lỗi.";
      } else if (response.status === 401) {
        status.textContent = "Chưa gửi được. Vui lòng đăng nhập lại.";
      } else if (response.status === 429) {
        status.textContent = "Chưa tiếp nhận thêm báo lỗi. Vui lòng thử lại sau.";
      } else if (response.status === 409) {
        pending = null;
        status.textContent = "Yêu cầu bị trùng mã. Vui lòng thử lại.";
      } else {
        status.textContent = "Chưa xác nhận tiếp nhận. Vui lòng thử lại.";
      }
    } catch (_) {
      status.textContent = "Chưa xác nhận tiếp nhận. Kiểm tra kết nối và thử lại.";
    } finally {
      clearTimeout(timer);
      sending = false;
      button.disabled = false;
      kind.disabled = false;
    }
  });
})();