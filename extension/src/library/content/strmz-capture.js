// MAIN world: intercept fetch and XHR to capture the full play-config response
(function () {
  if (window.__strmzCaptureInstalled) return;
  window.__strmzCaptureInstalled = true;

  const PLAY_CONFIG_RE = /videoplayer-service\.dpgmedia\.net\/play-config\//i;

  function uuidFromUrl(url) {
    const m = String(url || "").match(/play-config\/([0-9a-f-]{36})/i);
    return m ? m[1] : null;
  }

  function emitCapture(url, data) {
    const uuid = uuidFromUrl(url);
    if (!uuid || !data) return;
    console.info("[Crisperfx] STRMZ play-config captured", uuid);
    window.postMessage(
      {
        type: "STRMZ_PLAY_CONFIG_CAPTURED",
        payload: { uuid: uuid, data: data, timestamp: Date.now() },
      },
      "*"
    );
  }

  // --- fetch patch ---
  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const url = (typeof args[0] === "string" ? args[0] : args[0]?.url) || "";
    const response = await origFetch.apply(this, args);
    if (PLAY_CONFIG_RE.test(url)) {
      try {
        const clone = response.clone();
        const data = await clone.json();
        emitCapture(url, data);
      } catch (e) {
        // ignore
      }
    }
    return response;
  };

  // --- XHR patch ---
  const OrigXHR = window.XMLHttpRequest;
  if (OrigXHR && OrigXHR.prototype) {
    const origOpen = OrigXHR.prototype.open;
    OrigXHR.prototype.open = function (method, url, ...rest) {
      try {
        this.__strmzUrl = String(url || "");
      } catch (e) {}
      return origOpen.call(this, method, url, ...rest);
    };
    const origSend = OrigXHR.prototype.send;
    OrigXHR.prototype.send = function (...args) {
      try {
        const url = this.__strmzUrl || "";
        if (PLAY_CONFIG_RE.test(url)) {
          this.addEventListener("load", () => {
            try {
              let data = null;
              if (this.responseType === "" || this.responseType === "text") {
                try {
                  data = JSON.parse(this.responseText);
                } catch (e) {
                  data = this.responseText;
                }
              } else if (this.responseType === "json") {
                data = this.response;
              } else {
                data = this.response;
              }
              if (data) emitCapture(url, data);
            } catch (e) {}
          });
        }
      } catch (e) {}
      return origSend.apply(this, args);
    };
  }
})();
