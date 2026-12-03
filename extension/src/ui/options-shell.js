(function () {
  const frame = document.getElementById("liveOptions");
  const statusEl = document.getElementById("status");
  let liveUi = null;

  function versionParts(value) {
    return String(value || "")
      .split(".")
      .map((part) => parseInt(part, 10) || 0);
  }

  function compareVersions(left, right) {
    const a = versionParts(left);
    const b = versionParts(right);
    for (let index = 0; index < Math.max(a.length, b.length); index += 1) {
      const diff = (a[index] || 0) - (b[index] || 0);
      if (diff) return diff;
    }
    return 0;
  }

  function installedVersion() {
    try {
      return chrome.runtime.getManifest().version;
    } catch (error) {
      return "";
    }
  }

  function storageArea(name) {
    if (name === "local") return chrome.storage.local;
    if (name === "sync") return chrome.storage.sync;
    throw new Error("Onbekende opslag");
  }

  function storageGet(area, keys) {
    return new Promise((resolve, reject) => {
      storageArea(area).get(keys, (data) => {
        const error = chrome.runtime.lastError;
        if (error) reject(new Error(error.message));
        else resolve(data || {});
      });
    });
  }

  function storageSet(area, values) {
    return new Promise((resolve, reject) => {
      storageArea(area).set(values, () => {
        const error = chrome.runtime.lastError;
        if (error) reject(new Error(error.message));
        else resolve({});
      });
    });
  }

  function storageRemove(area, keys) {
    return new Promise((resolve, reject) => {
      storageArea(area).remove(keys, () => {
        const error = chrome.runtime.lastError;
        if (error) reject(new Error(error.message));
        else resolve({});
      });
    });
  }

  function requestPermissions(details) {
    return new Promise((resolve) => {
      if (!chrome.permissions || !chrome.permissions.request) {
        resolve(true);
        return;
      }
      chrome.permissions.request(details || {}, (granted) => {
        const error = chrome.runtime.lastError;
        resolve(error ? true : Boolean(granted));
      });
    });
  }

  function reply(message) {
    if (frame && frame.contentWindow) frame.contentWindow.postMessage(message, "*");
  }

  function fail(id, error) {
    reply({ type: "LIVE_OPTIONS_RESULT", id, error: String((error && error.message) || error) });
  }

  async function handle(message) {
    if (!message || !message.type) return;
    if (message.type === "LIVE_OPTIONS_READY") {
      reply({
        type: "LIVE_OPTIONS_ASSETS",
        assets: {
          ...liveUi,
          installedVersion: installedVersion(),
          extensionBase: chrome.runtime.getURL("")
        }
      });
      if (statusEl) statusEl.hidden = true;
      if (frame) frame.hidden = false;
      return;
    }
    if (message.type === "LIVE_OPTIONS_GET") {
      const data = await storageGet(message.area, message.keys);
      reply({ type: "LIVE_OPTIONS_RESULT", id: message.id, data });
      return;
    }
    if (message.type === "LIVE_OPTIONS_SET") {
      await storageSet(message.area, message.values || {});
      reply({ type: "LIVE_OPTIONS_RESULT", id: message.id, data: {} });
      return;
    }
    if (message.type === "LIVE_OPTIONS_REMOVE") {
      await storageRemove(message.area, message.keys);
      reply({ type: "LIVE_OPTIONS_RESULT", id: message.id, data: {} });
      return;
    }
    if (message.type === "LIVE_OPTIONS_PERMISSIONS") {
      const granted = await requestPermissions(message.details);
      reply({ type: "LIVE_OPTIONS_RESULT", id: message.id, data: granted });
      return;
    }
    if (message.type === "LIVE_OPTIONS_FETCH") {
      const url = String(message.url || "");
      if (!/^https?:\/\//i.test(url)) throw new Error("Ongeldige URL");
      const init = message.init || {};
      const response = await fetch(url, {
        method: init.method || "GET",
        headers: init.headers || {},
        body: init.body || undefined,
        cache: "no-store"
      });
      const headers = {};
      response.headers.forEach((value, key) => {
        headers[key] = value;
      });
      const text = await response.text();
      reply({
        type: "LIVE_OPTIONS_RESULT",
        id: message.id,
        data: {
          ok: response.ok,
          status: response.status,
          statusText: response.statusText,
          headers,
          text
        }
      });
      return;
    }
    if (message.type === "LIVE_OPTIONS_RUNTIME_MESSAGE") {
      chrome.runtime.sendMessage(message.message, (response) => {
        const error = chrome.runtime.lastError;
        if (error) fail(message.id, new Error(error.message));
        else reply({ type: "LIVE_OPTIONS_RESULT", id: message.id, data: response });
      });
    }
  }

  window.addEventListener("message", (event) => {
    if (!frame || event.source !== frame.contentWindow) return;
    handle(event.data).catch((error) => {
      if (event.data && event.data.id) fail(event.data.id, error);
    });
  });

  (async () => {
    const stored = await chrome.storage.local.get("wp2LiveUi");
    liveUi = stored.wp2LiveUi;
    if (
      !liveUi ||
      !liveUi.html ||
      !liveUi.css ||
      !liveUi.js ||
      compareVersions(liveUi.version, installedVersion()) <= 0
    ) {
      location.replace(chrome.runtime.getURL("ui/options.html"));
      return;
    }
    frame.src = chrome.runtime.getURL("ui/options-live.html");
  })();
})();
