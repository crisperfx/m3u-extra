// MAIN world: intercept fetch and XHR to capture play-config AND license response (for Widevine keys)
(function () {
  if (window.__strmzCaptureInstalled) return;
  window.__strmzCaptureInstalled = true;

  const PLAY_CONFIG_RE = /videoplayer-service\.dpgmedia\.net\/play-config\//i;
  const LICENSE_RE = /lic\.drmtoday\.com\/license-proxy-widevine\/cenc\//i;

  let capturedPlayConfig = null;
  let capturedKeys = null; // array of {kid: hex, key: hex}

  function uuidFromUrl(url) {
    const m = String(url || "").match(/play-config\/([0-9a-f-]{36})/i);
    return m ? m[1] : null;
  }

  function emitCapture() {
    if (!capturedPlayConfig) return;
    console.info("[Crisperfx] STRMZ play-config captured", capturedPlayConfig.uuid, "keys:", (capturedKeys || []).length);
    window.postMessage(
      {
        type: "STRMZ_PLAY_CONFIG_CAPTURED",
        payload: {
          uuid: capturedPlayConfig.uuid,
          data: capturedPlayConfig.data,
          keys: capturedKeys || [],
          timestamp: Date.now(),
        },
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
        const uuid = uuidFromUrl(url);
        if (uuid) {
          capturedPlayConfig = { uuid, data };
          emitCapture();
        }
      } catch (e) {}
    } else if (LICENSE_RE.test(url)) {
      // DRMtoday serves a raw Widevine protobuf license; some proxies wrap it as {license: base64}.
      try {
        const clone = response.clone();
        let keys = [];
        try {
          const data = await clone.json();
          if (data && data.license) keys = extractWidevineKeysFromLicense(data.license);
        } catch (e) {
          keys = extractWidevineKeysFromBytes(new Uint8Array(await response.clone().arrayBuffer()));
        }
        if (keys.length > 0) {
          capturedKeys = keys;
          emitCapture();
        }
      } catch (e) {}
    }

    return response;
  };

  // --- XHR patch ---
  const OrigXHR = window.XMLHttpRequest;
  if (OrigXHR && OrigXHR.prototype) {
    const origOpen = OrigXHR.prototype.open;
    OrigXHR.prototype.open = function (method, url, ...rest) {
      try { this.__strmzUrl = String(url || ""); } catch (e) {}
      return origOpen.call(this, method, url, ...rest);
    };
    const origSend = OrigXHR.prototype.send;
    OrigXHR.prototype.send = function (...args) {
      try {
        const url = this.__strmzUrl || "";
        if (PLAY_CONFIG_RE.test(url) || LICENSE_RE.test(url)) {
          this.addEventListener("load", () => {
            try {
              let data = null;
              if (this.responseType === "" || this.responseType === "text") {
                try { data = JSON.parse(this.responseText); } catch (e) { data = this.responseText; }
              } else if (this.responseType === "json") {
                data = this.response;
              } else {
                data = this.response;
              }
              if (!data) return;

              if (PLAY_CONFIG_RE.test(url)) {
                const uuid = uuidFromUrl(url);
                if (uuid) {
                  capturedPlayConfig = { uuid, data };
                  emitCapture();
                }
              } else if (LICENSE_RE.test(url)) {
                let keys = [];
                if (data && data.license) {
                  keys = extractWidevineKeysFromLicense(data.license);
                } else if (this.response instanceof ArrayBuffer) {
                  keys = extractWidevineKeysFromBytes(new Uint8Array(this.response));
                } else if (typeof this.response === "string" && this.response.length) {
                  try { keys = extractWidevineKeysFromLicense(this.response); } catch (e) {}
                }
                if (keys.length > 0) {
                  capturedKeys = keys;
                  emitCapture();
                }
              }
            } catch (e) {}
          });
        }
      } catch (e) {}
      return origSend.apply(this, args);
    };
  }

  // Extract KID:key pairs from Widevine license base64 protobuf
  function extractWidevineKeysFromLicense(base64License) {
    const binary = atob(base64License);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return extractWidevineKeysFromBytes(bytes);
  }

  function extractWidevineKeysFromBytes(bytes) {
    try {
      // Parse protobuf (simple hand-rolled for License message)
      // License message: repeated Key { bytes id, bytes key, ... }
      const keys = [];
      let i = 0;
      while (i < bytes.length) {
        const tag = bytes[i++];
        if (tag === 0x0A) { // Key message (field 1, length-delimited)
          const len = readVarint(bytes, i);
          i += varintLen(bytes, i);
          const keyBytes = bytes.slice(i, i + len);
          i += len;
          const keyInfo = parseKeyMessage(keyBytes);
          if (keyInfo) keys.push(keyInfo);
        } else {
          // Skip unknown field
          const wireType = tag & 0x07;
          if (wireType === 0) { // varint
            while (bytes[i++] & 0x80) {}
          } else if (wireType === 1) { // 64-bit
            i += 8;
          } else if (wireType === 2) { // length-delimited
            const len = readVarint(bytes, i);
            i += varintLen(bytes, i);
            i += len;
          } else if (wireType === 5) { // 32-bit
            i += 4;
          }
        }
      }
      return keys;
    } catch (e) {
      return [];
    }
  }

  function readVarint(bytes, offset) {
    let value = 0, shift = 0, b;
    do {
      b = bytes[offset++];
      value |= (b & 0x7F) << shift;
      shift += 7;
    } while (b & 0x80);
    return value;
  }
  function varintLen(bytes, offset) {
    let len = 0;
    while (bytes[offset++] & 0x80) len++;
    return len;
  }

  function parseKeyMessage(bytes) {
    let i = 0, kid = null, key = null;
    while (i < bytes.length) {
      const tag = bytes[i++];
      if (tag === 0x0A) { // field 1: id (KID)
        const len = readVarint(bytes, i);
        i += varintLen(bytes, i);
        kid = bytes.slice(i, i + len);
        i += len;
      } else if (tag === 0x12) { // field 2: key
        const len = readVarint(bytes, i);
        i += varintLen(bytes, i);
        key = bytes.slice(i, i + len);
        i += len;
      } else {
        const wireType = tag & 0x07;
        if (wireType === 0) { while (bytes[i++] & 0x80) {} }
        else if (wireType === 1) { i += 8; }
        else if (wireType === 2) { const len = readVarint(bytes, i); i += varintLen(bytes, i); i += len; }
        else if (wireType === 5) { i += 4; }
      }
    }
    if (kid && key) {
      return {
        kid: Array.from(kid).map(b => b.toString(16).padStart(2, "0")).join(""),
        key: Array.from(key).map(b => b.toString(16).padStart(2, "0")).join(""),
      };
    }
    return null;
  }
})();