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
    return {
      url: entry.url || "",
      headers: entry.headers,
      capturedAt: entry.updatedAt || null
    };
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
