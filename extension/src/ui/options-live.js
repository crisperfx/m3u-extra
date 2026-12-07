(function () {
  const parent = window.parent;
  const pending = new Map();
  let nextId = 0;
  let installedVersion = "";
  let extensionBase = "";

  function request(type, payload) {
    return new Promise((resolve, reject) => {
      const id = ++nextId;
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error("Time-out"));
      }, 15000);
      pending.set(id, { resolve, reject, timer });
      parent.postMessage({ type, id, ...(payload || {}) }, "*");
    });
  }

  function storageApi(area) {
    return {
      get(keys, callback) {
        request("LIVE_OPTIONS_GET", { area, keys })
          .then((data) => callback && callback(data))
          .catch(() => callback && callback({}));
      },
      set(values, callback) {
        request("LIVE_OPTIONS_SET", { area, values })
          .then(() => callback && callback())
          .catch(() => callback && callback());
      },
      remove(keys, callback) {
        request("LIVE_OPTIONS_REMOVE", { area, keys })
          .then(() => callback && callback())
          .catch(() => callback && callback());
      },
      onChanged: { addListener() {} }
    };
  }

  function requestHeaders(headers) {
    const result = {};
    if (!headers) return result;
    if (typeof headers.forEach === "function") {
      headers.forEach((value, key) => {
        result[key] = value;
      });
    } else {
      Object.assign(result, headers);
    }
    return result;
  }

  async function fetchProxy(input, init) {
    const url = typeof input === "string" ? input : input && input.url;
    const data = await request("LIVE_OPTIONS_FETCH", {
      url,
      init: {
        method: init && init.method,
        headers: requestHeaders(init && init.headers),
        body: init && init.body
      }
    });
    const headers = (data && data.headers) || {};
    return {
      ok: Boolean(data && data.ok),
      status: Number((data && data.status) || 0),
      statusText: String((data && data.statusText) || ""),
      headers: {
        get(name) {
          return headers[String(name).toLowerCase()] || null;
        },
        forEach(callback) {
          Object.keys(headers).forEach((key) => callback(headers[key], key));
        }
      },
      text: async () => String((data && data.text) || ""),
      json: async () => JSON.parse(String((data && data.text) || ""))
    };
  }

  const chromeShim = {
    storage: {
      sync: storageApi("sync"),
      local: storageApi("local"),
      onChanged: { addListener() {} }
    },
    permissions: {
      request(details, callback) {
        request("LIVE_OPTIONS_PERMISSIONS", { details })
          .then((granted) => callback && callback(Boolean(granted)))
          .catch(() => callback && callback(true));
      }
    },
    runtime: {
      lastError: null,
      getManifest() {
        return { version: installedVersion };
      },
      getURL(path) {
        try {
          return new URL(path, extensionBase).href;
        } catch (error) {
          return String(path || "");
        }
      },
      sendMessage(message, callback) {
        request("LIVE_OPTIONS_RUNTIME_MESSAGE", { message })
          .then((data) => callback && callback(data))
          .catch(() => callback && callback(undefined));
      },
      onMessage: { addListener() {} },
      openOptionsPage() {}
    }
  };

  try {
    Object.defineProperty(window, "chrome", {
      value: chromeShim,
      configurable: true,
      writable: true
    });
  } catch (error) {
    try {
      window.chrome = chromeShim;
    } catch (error) {}
  }

  window.fetch = fetchProxy;

  function render(assets) {
    installedVersion = assets.installedVersion || installedVersion;
    extensionBase = assets.extensionBase || extensionBase;
    const doc = new DOMParser().parseFromString(assets.html || "", "text/html");
    document.title = doc.title || document.title;
    document.documentElement.lang = doc.documentElement.lang || "nl";
    const style = document.createElement("style");
    style.textContent = assets.css || "";
    document.head.replaceChildren(style);
    document.body.innerHTML = doc.body ? doc.body.innerHTML : "";
    document.body.querySelectorAll("script").forEach((node) => node.remove());
    const i18nScript = document.createElement("script");
    i18nScript.textContent = assets.i18n || "";
    document.body.append(i18nScript);
    const script = document.createElement("script");
    script.textContent = assets.js || "";
    document.body.append(script);
    document.dispatchEvent(new Event("DOMContentLoaded", { bubbles: true }));
  }

  window.addEventListener("message", (event) => {
    if (event.source !== parent) return;
    const message = event.data || {};
    if (message.type === "LIVE_OPTIONS_ASSETS") {
      render(message.assets || {});
      return;
    }
    if (message.type === "LIVE_OPTIONS_RESULT") {
      const item = pending.get(message.id);
      if (!item) return;
      pending.delete(message.id);
      clearTimeout(item.timer);
      if (message.error) item.reject(new Error(message.error));
      else item.resolve(message.data);
    }
  });

  parent.postMessage({ type: "LIVE_OPTIONS_READY" }, "*");
})();
