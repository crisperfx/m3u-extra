(function () {
  if (!window.fetch || window.__wp2LicenseAuthHook) return;
  window.__wp2LicenseAuthHook = true;

  const originalFetch = window.fetch.bind(window);
  const SUBMIT_PATTERN = /\/api\/extension\/submit$/;
  const AUTH_KEYS = ["dt-custom-data", "x-dt-custom-data", "x-dt-auth-token"];
  const AMAZON_HOST = /(^|\.)primevideo\.com$|(^|\.)amazon\.[a-z.]+$/i;

  function isAmazonLicenseUrl(url) {
    try {
      const parsed = new URL(url);
      return (
        AMAZON_HOST.test(parsed.hostname) &&
        /license|widevine|getplaybackresources|rightsmanager/i.test(parsed.pathname + parsed.search)
      );
    } catch (error) {
      return false;
    }
  }

  function hasAuth(headers, url) {
    if (!headers) return false;
    if (Boolean(headers.authorization) || AUTH_KEYS.some((name) => Boolean(headers[name]))) {
      return true;
    }
    if (!isAmazonLicenseUrl(url)) return false;
    if (headers.cookie) return true;
    return Object.keys(headers).some((name) => name.startsWith("x-amz-"));
  }

  async function activeTabId() {
    try {
      if (window.chrome && chrome.tabs && chrome.tabs.query) {
        const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
        if (tabs && tabs[0] && tabs[0].id !== undefined) return tabs[0].id;
      }
    } catch (error) {
      /* ignore */
    }
    return null;
  }

  function readAmazonCustomerIdInPage() {
    const direct = window.__crisperfxAmazonCustomerID;
    if (direct) return direct;
    const names = ["grantedByCustomerId", "customerID", "customerId"];
    const seen = new Set();
    function find(value, depth) {
      if (!value || depth > 4) return "";
      if (typeof value === "string") {
        for (const name of names) {
          const pattern = new RegExp(
            '"?' + name + '"?\\s*[:=]\\s*"?([A-Za-z0-9_-]+)'
          );
          const match = value.match(pattern);
          if (match) return match[1];
        }
        return "";
      }
      if (typeof value !== "object") return "";
      if (seen.has(value)) return "";
      seen.add(value);
      if (Array.isArray(value)) {
        for (const item of value) {
          const found = find(item, depth + 1);
          if (found) return found;
        }
        return "";
      }
      for (const name of names) {
        if (typeof value[name] === "string" && value[name]) return value[name];
      }
      for (const item of Object.values(value)) {
        const found = find(item, depth + 1);
        if (found) return found;
      }
      return "";
    }
    try {
      for (const storage of [window.localStorage, window.sessionStorage]) {
        for (let index = 0; index < storage.length; index += 1) {
          const found = find(storage.getItem(storage.key(index)), 0);
          if (found) return found;
        }
      }
    } catch (error) {
      /* ignore storage access errors */
    }
    try {
      for (const key of Object.keys(window)) {
        if (!/amazon|prime|player|resource|customer|video|drm/i.test(key)) {
          continue;
        }
        try {
          const found = find(window[key], 0);
          if (found) return found;
        } catch (error) {
          /* ignore inaccessible objects */
        }
      }
    } catch (error) {
      /* ignore window access errors */
    }
    try {
      const html = document.documentElement.innerHTML;
      const match =
        html.match(
          /"(?:grantedByCustomerId|customerID|customerId)"\s*:\s*"([^"]+)"/i
        ) ||
        html.match(/[?&](?:customerID|customerId)=([A-Za-z0-9_-]+)/);
      if (match) return match[1];
    } catch (error) {
      /* ignore document access errors */
    }
    return "";
  }

  async function pageAmazonCustomerId() {
    const tabId = await activeTabId();
    if (
      tabId === null ||
      !(window.chrome && chrome.scripting && chrome.scripting.executeScript)
    ) {
      return "";
    }
    try {
      const results = await chrome.scripting.executeScript({
        target: { tabId, allFrames: true },
        world: "MAIN",
        func: readAmazonCustomerIdInPage
      });
      for (const item of results || []) {
        if (item && item.result) return item.result;
      }
      return "";
    } catch (error) {
      return "";
    }
  }

  async function latestLicenseAuth() {
    if (!(window.chrome && chrome.storage && chrome.storage.local)) return null;
    let stored;
    try {
      stored = await chrome.storage.local.get("wp2LicenseAuth");
    } catch (error) {
      return null;
    }
    const map = (stored && stored.wp2LicenseAuth) || {};
    const tabId = await activeTabId();
    let entry = tabId !== null ? map["tab:" + tabId] : null;
    if (!entry) entry = map.latest;
    if (!entry || !entry.headers || !hasAuth(entry.headers, entry.url)) return null;
    let bodyEntry = null;
    try {
      const bodyStored = await chrome.storage.local.get("wp2LicenseBody");
      const bodyMap = (bodyStored && bodyStored.wp2LicenseBody) || {};
      bodyEntry = tabId !== null ? bodyMap["tab:" + tabId] : null;
      if (!bodyEntry) bodyEntry = bodyMap.latest;
    } catch (error) {
      bodyEntry = null;
    }
    const auth = {
      url: entry.url || "",
      headers: entry.headers,
      customerID: entry.customerID || "",
      playbackUrl: entry.playbackUrl || "",
      playbackEnvelope: (bodyEntry && bodyEntry.playbackEnvelope) || "",
      sessionHandoffToken: (bodyEntry && bodyEntry.sessionHandoffToken) || "",
      includeHdcpTestKey: bodyEntry ? Boolean(bodyEntry.includeHdcpTestKey) : true,
      capturedAt: entry.updatedAt || null
    };
    if (!auth.customerID && isAmazonLicenseUrl(entry.url)) {
      try {
        const storedID = await chrome.storage.local.get("wp2AmazonCustomerID");
        auth.customerID = (storedID && storedID.wp2AmazonCustomerID) || "";
      } catch (error) {
        auth.customerID = "";
      }
      if (!auth.customerID) {
        auth.customerID = await pageAmazonCustomerId();
      }
    }
    return auth;
  }

  window.fetch = async function (input, init) {
    try {
      const url =
        typeof input === "string" ? input : input && input.url ? input.url : "";
      const method = String((init && init.method) || "GET").toUpperCase();
      if (
        method === "POST" &&
        SUBMIT_PATTERN.test(url.split("?")[0]) &&
        init &&
        typeof init.body === "string"
      ) {
        const payload = JSON.parse(init.body);
        if (payload && !payload.license_auth) {
          const auth = await latestLicenseAuth();
          if (auth) {
            payload.license_auth = auth;
            init = Object.assign({}, init, { body: JSON.stringify(payload) });
          }
        }
      }
    } catch (error) {
      /* never block the original request */
    }
    return originalFetch(input, init);
  };
})();
