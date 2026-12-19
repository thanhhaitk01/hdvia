// Shared by the reader and the service worker. One encrypted vault per browser.
self.HDVIAOffline = (() => {
  const ttl = 7 * 24 * 60 * 60 * 1000;
  const encoder = new TextEncoder();
  const decoder = new TextDecoder();

  function access(update) {
    return new Promise((resolve, reject) => {
      const open = indexedDB.open("hdvia-offline-library", 1);
      open.onupgradeneeded = () => open.result.createObjectStore("library");
      open.onerror = () => reject(open.error);
      open.onsuccess = () => {
        const db = open.result;
        const tx = db.transaction("library", "readwrite");
        const store = tx.objectStore("library");
        const read = store.get("state");
        let output;
        let failure;
        read.onsuccess = () => {
          try {
            let current = read.result || {};
            const vault = current.vault;
            const now = Date.now();
            if (vault && (vault.expires <= now || vault.created > now || vault.expires !== vault.created + ttl)) {
              current = replace(store);
            }
            output = update(current, store);
          } catch (error) {
            failure = error;
            tx.abort();
          }
        };
        tx.oncomplete = () => { db.close(); resolve(output); };
        tx.onabort = () => { db.close(); reject(failure || tx.error); };
      };
    });
  }

  function replace(store, vault, owner = vault?.owner) {
    const state = {revision: crypto.randomUUID(), vault, owner};
    store.put(state, "state");
    return state;
  }

  function read(owner, track = false) {
    return access((current, store) => {
      if (owner !== undefined && (track || current.owner !== undefined) && current.owner !== owner) {
        return replace(store, undefined, owner);
      }
      return current;
    });
  }

  function write(previous, vault) {
    return access((current, store) => {
      if (current.revision !== previous.revision) {
        throw new Error("Kho đã thay đổi. Vui lòng mở lại kho.");
      }
      return replace(store, vault);
    });
  }

  function clear() {
    return access((_, store) => replace(store));
  }

  async function owner(signal) {
    const response = await fetch("/api/v1/offline/owner", {cache: "no-store", redirect: "error", signal});
    if (response.status === 401) return "";
    if (!response.ok) throw new Error("Chưa xác minh được phiên.");
    return (await response.json()).owner;
  }

  async function key(password, salt) {
    const input = await crypto.subtle.importKey("raw", encoder.encode(password), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey(
      {name: "PBKDF2", salt, iterations: 600000, hash: "SHA-256"}, input,
      {name: "AES-GCM", length: 256}, false, ["encrypt", "decrypt"]
    );
  }

  const parameters = vault => ({
    name: "AES-GCM", iv: vault.iv,
    additionalData: encoder.encode(JSON.stringify([1, vault.owner, vault.created, vault.expires]))
  });

  async function open(vault, password) {
    const secret = await key(password, vault.salt);
    try {
      const bytes = await crypto.subtle.decrypt(parameters(vault), secret, vault.bytes);
      return {secret, documents: JSON.parse(decoder.decode(bytes))};
    } catch (_) {
      throw new Error("Sai mật khẩu mở kho hoặc bản lưu đã hỏng.");
    }
  }

  async function seal(vault, secret, documents) {
    const fresh = {...vault, iv: crypto.getRandomValues(new Uint8Array(12))};
    fresh.bytes = await crypto.subtle.encrypt(parameters(fresh), secret, encoder.encode(JSON.stringify(documents)));
    return fresh;
  }

  function create(account) {
    const created = Date.now();
    return {owner: account, salt: crypto.getRandomValues(new Uint8Array(16)), created, expires: created + ttl};
  }

  return {read, write, clear, owner, open, seal, create, key};
})();
