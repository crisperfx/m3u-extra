(function () {
  if (!window.fetch || window.__wp2LicenseAuthHook) return;
  window.__wp2LicenseAuthHook = true;

  const originalFetch = window.fetch.bind(window);
  const SUBMIT_PATTERN = /\/api\/extension\/submit$/;
  const AUTH_KEYS = ["dt-custom-data", "x-dt-custom-data", "x-dt-auth-token"];
  const AMAZON_HOST = /(^|\.)primevideo\.com$|(^|\.)amazon\.[a-z.]+$/i;
  const NETFLIX_HOST = /(^|\.)netflix\.com$/i;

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

  function isNetflixPageUrl(url) {
    try {
      return NETFLIX_HOST.test(new URL(url).hostname);
    } catch (error) {
      return false;
    }
  }

  function titleIdFromUrl(url) {
    const text = String(url || "");
    const match =
      text.match(/\/netflix\.com\/(?:title|watch)\/(\d{6,})/i) ||
      text.match(/(?:^|[?&])(?:jbv|movieid|titleId|title_id|v)=(\d{6,})/i) ||
      text.match(/(?:^|[^\d])(\d{8,})(?:[^\d]|$)/);
    return match ? match[1] : "";
  }

  function hasAuth(headers, url) {
    if (!headers) return false;
    if (Boolean(headers.authorization) || AUTH_KEYS.some((name) => Boolean(headers[name]))) {
      return true;
    }
    if (isNetflixPageUrl(url)) {
      return Boolean(headers.cookie || headers["x-netflix-client-ftl-esn"]);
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

  function readNetflixPageMetaInPage() {
    const url = String(window.location.href || "");
    const match =
      url.match(/\/netflix\.com\/(?:title|watch)\/(\d{6,})/i) ||
      url.match(/(?:^|[?&])(?:jbv|movieid|titleId|title_id|v)=(\d{6,})/i) ||
      url.match(/(?:^|[^\d])(\d{8,})(?:[^\d]|$)/);
    return { pageUrl: url, titleId: match ? match[1] : "" };
  }

  async function pageNetflixMeta() {
    const tabId = await activeTabId();
    if (
      tabId === null ||
      !(window.chrome && chrome.scripting && chrome.scripting.executeScript)
    ) {
      return null;
    }
    try {
      const results = await chrome.scripting.executeScript({
        target: { tabId, allFrames: false },
        world: "MAIN",
        func: readNetflixPageMetaInPage
      });
      for (const item of results || []) {
        if (item && item.result && item.result.pageUrl) return item.result;
      }
    } catch (error) {
      return null;
    }
    return null;
  }

  async function netflixCookiePair(url) {
    if (!(chrome.cookies && chrome.cookies.getAll) || !isNetflixPageUrl(url)) {
      return "";
    }
    let cookies;
    try {
      cookies = await chrome.cookies.getAll({ url });
    } catch (error) {
      return "";
    }
    const wanted = new Set([
      "NetflixId",
      "SecureNetflixId",
      "nfvdid",
      "gsid",
      "profilesNewSession",
      "flwssn"
    ]);
    const found = new Map(
      (cookies || [])
        .filter((item) => wanted.has(item.name))
        .map((item) => [item.name, item.value])
    );
    if (!found.get("NetflixId") || !found.get("SecureNetflixId")) {
      try {
        const all = await chrome.cookies.getAll({});
        for (const item of all || []) {
          if (!wanted.has(item.name)) continue;
          if (!/(^|\.)netflix\.com$/i.test(String(item.domain || ""))) continue;
          found.set(item.name, item.value);
        }
      } catch (error) {
      }
    }
    if (!found.get("NetflixId") || !found.get("SecureNetflixId")) return "";
    return Array.from(found, ([name, value]) => name + "=" + value).join("; ");
  }

  async function activeNetflixAuth() {
    if (!(window.chrome && chrome.tabs && chrome.tabs.query)) return null;
    let tab;
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      tab = tabs && tabs[0];
    } catch (error) {
      return null;
    }
    if (!tab || !tab.url || !isNetflixPageUrl(tab.url)) return null;
    const cookie = await netflixCookiePair(tab.url);
    if (!cookie) return null;
    return {
      url: tab.url,
      headers: { cookie },
      pageUrl: tab.url,
      titleId: titleIdFromUrl(tab.url),
      drmSystem: "widevine",
      service: "netflix",
      capturedAt: Date.now()
    };
  }

  async function latestLicenseAuth() {
    const active = await activeNetflixAuth();
    if (active) return active;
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
    if (!entry) return null;
    const cookieUrl = entry.url || entry.pageUrl || "";
    if (isNetflixPageUrl(cookieUrl) || isNetflixPageUrl(entry.pageUrl)) {
      const currentCookie = String((entry.headers && entry.headers.cookie) || "");
      const complete =
        /(?:^|;\s*)NetflixId=/.test(currentCookie) &&
        /(?:^|;\s*)SecureNetflixId=/.test(currentCookie);
      if (!complete) {
        const cookie = await netflixCookiePair(cookieUrl || entry.pageUrl);
        if (cookie) {
          entry = {
            ...entry,
            headers: { ...(entry.headers || {}), cookie }
          };
        }
      }
    }
    if (!entry.headers || !hasAuth(entry.headers, entry.url)) return null;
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
      capturedAt: entry.updatedAt || null,
      pageUrl: entry.pageUrl || "",
      titleId: entry.titleId || "",
      drmSystem: entry.drmSystem || ""
    };
    if (isNetflixPageUrl(entry.url)) {
      auth.service = "netflix";
      if (!auth.titleId || !auth.pageUrl) {
        const meta = await pageNetflixMeta();
        if (meta) {
          auth.pageUrl = auth.pageUrl || meta.pageUrl || "";
          auth.titleId = auth.titleId || meta.titleId || "";
        }
      }
      if (!auth.titleId) auth.titleId = titleIdFromUrl(auth.url);
      if (!auth.drmSystem) {
        auth.drmSystem = /playready/i.test(entry.url) ? "playready" : "widevine";
      }
    }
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

  function netflixUrlFromCommand(command) {
    const match = String(command || "").match(
      /https?:\/\/[^\s"'\\]*netflix\.com[^\s"'\\]*/i
    );
    return match ? match[0].replace(/[),]+$/, "") : "";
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
        if (payload) {
          let auth = payload.license_auth || (await latestLicenseAuth());
          const netflixUrl = netflixUrlFromCommand(payload.command);
          if (netflixUrl) {
            const cookie = await netflixCookiePair(netflixUrl);
            if (cookie) {
              auth = Object.assign({}, auth || {}, {
                url: (auth && auth.url) || netflixUrl,
                headers: Object.assign({}, (auth && auth.headers) || {}, {
                  cookie
                }),
                pageUrl: netflixUrl,
                titleId: titleIdFromUrl(netflixUrl) || (auth && auth.titleId) || "",
                drmSystem: (auth && auth.drmSystem) || "widevine",
                service: "netflix",
                capturedAt: Date.now()
              });
            }
          }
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
