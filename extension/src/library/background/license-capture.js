const LICENSE_URL_PATTERNS = [
  "*://*/license*",
  "*://*/License*",
  "*://*/RightsManager*",
  "*://*/licensing*",
  "*://*/*license*",
  "*://*/*License*",
  "*://*/*RightsManager*",
  "*://*/*playready*",
  "*://*/*PlayReady*",
  "*://*/*widevine*",
  "*://*/*Widevine*",
  "*://*/*playbackresources*",
  "*://*/*PlaybackResources*",
  "*://*.netflix.com/msl/*",
  "*://*.netflix.com/*/msl/*",
  "*://*.netflix.com/*playapi*",
  "*://*.netflix.com/*licensedmanifest*",
  "*://*.netflix.com/nq/website/memberapi/*"
];

const LICENSE_AUTH_HEADERS = [
  "dt-custom-data",
  "x-dt-custom-data",
  "x-dt-auth-token",
  "authorization",
  "x-playback-rights-authorization",
  "x-dss-edge-accept",
  "x-application-version",
  "x-bamsdk-client-id",
  "x-bamsdk-platform",
  "x-bamsdk-version",
  "x-request-yp-id",
  "cookie",
  "origin",
  "referer",
  "user-agent",
  "soapaction",
  "content-type",
  "accept"
];

const LICENSE_AUTH_KEYS = ["dt-custom-data", "x-dt-custom-data", "x-dt-auth-token"];
const AMAZON_HOST_RE = /(^|\.)primevideo\.com$|(^|\.)amazon\.[a-z.]+$/i;
const NETFLIX_HOST_RE = /(^|\.)netflix\.com$/i;
const CAPTURE_SKIP_HEADERS = new Set([
  "accept-encoding",
  "connection",
  "content-length",
  "host",
  "transfer-encoding"
]);
const MAX_ENTRIES = 20;

function isAmazonLicenseUrl(url) {
  try {
    const parsed = new URL(url);
    if (!AMAZON_HOST_RE.test(parsed.hostname)) return false;
    return /license|widevine|getplaybackresources|rightsmanager/i.test(
      parsed.pathname + parsed.search
    );
  } catch (error) {
    return false;
  }
}

function isNetflixLicenseUrl(url) {
  try {
    const parsed = new URL(url);
    if (!NETFLIX_HOST_RE.test(parsed.hostname)) return false;
    return /msl|playapi|licensedmanifest|pathEvaluator/i.test(
      parsed.pathname + parsed.search
    );
  } catch (error) {
    return false;
  }
}

function isNetflixPageUrl(url) {
  try {
    return NETFLIX_HOST_RE.test(new URL(url).hostname);
  } catch (error) {
    return false;
  }
}

function netflixAuthCookie(cookieText) {
  const wanted = new Set([
    "NetflixId",
    "SecureNetflixId",
    "nfvdid",
    "gsid",
    "profilesNewSession",
    "flwssn"
  ]);
  const kept = new Map();
  for (const part of String(cookieText || "").split(";")) {
    const index = part.indexOf("=");
    if (index <= 0) continue;
    const name = part.slice(0, index).trim();
    if (!wanted.has(name)) continue;
    kept.set(name, part.slice(index + 1).trim());
  }
  if (!kept.get("NetflixId") || !kept.get("SecureNetflixId")) return "";
  return Array.from(kept, ([name, value]) => name + "=" + value).join("; ");
}

function titleIdFromUrl(url) {
  const text = String(url || "");
  const match =
    text.match(/\/netflix\.com\/(?:title|watch)\/(\d{6,})/i) ||
    text.match(/(?:^|[?&])(?:jbv|movieid|titleId|title_id|v)=(\d{6,})/i) ||
    text.match(/(?:^|[^\d])(\d{8,})(?:[^\d]|$)/);
  return match ? match[1] : "";
}

function netflixPageMeta(tabId, initiator) {
  const fallback = String(initiator || "");
  const base = {
    pageUrl: fallback,
    titleId: titleIdFromUrl(fallback)
  };
  if (
    tabId === undefined ||
    tabId === null ||
    tabId < 0 ||
    !(typeof chrome !== "undefined" && chrome.tabs && chrome.tabs.get)
  ) {
    return Promise.resolve(base);
  }
  return chrome.tabs
    .get(tabId)
    .then((tab) => {
      const pageUrl = String((tab && tab.url) || fallback);
      return { pageUrl, titleId: titleIdFromUrl(pageUrl) || base.titleId };
    })
    .catch(() => base);
}

function captureHeaders(requestHeaders, captureAll) {
  const result = {};
  for (const header of requestHeaders || []) {
    if (!header || !header.name) continue;
    const name = header.name.toLowerCase();
    if (CAPTURE_SKIP_HEADERS.has(name)) continue;
    if (!captureAll && LICENSE_AUTH_HEADERS.indexOf(name) === -1) continue;
    if (header.value == null) continue;
    const value = String(header.value);
    if (Object.prototype.hasOwnProperty.call(result, name)) {
      result[name] += (name === "cookie" ? "; " : ", ") + value;
    } else {
      result[name] = value;
    }
  }
  return result;
}

function hostOf(url) {
  try {
    return new URL(url).host;
  } catch (error) {
    return "";
  }
}

function customerIdOf(url) {
  try {
    const parsed = new URL(url);
    return (
      parsed.searchParams.get("customerID") ||
      parsed.searchParams.get("customerId") ||
      ""
    );
  } catch (error) {
    return "";
  }
}

function hasLicenseAuth(headers, url) {
  if (Boolean(headers.authorization) || LICENSE_AUTH_KEYS.some((name) => Boolean(headers[name]))) {
    return true;
  }
  if (isNetflixLicenseUrl(url)) {
    return Boolean(headers.cookie || headers["x-netflix-client-ftl-esn"]);
  }
  if (!isAmazonLicenseUrl(url)) return false;
  if (headers.cookie) return true;
  return Object.keys(headers).some((name) => name.startsWith("x-amz-"));
}

function licenseRank(url) {
  if (isNetflixLicenseUrl(url)) return 3;
  try {
    const parsed = new URL(url);
    const desired = (parsed.searchParams.get("desiredResources") || "").toLowerCase();
    const path = parsed.pathname;
    if (desired.includes("widevine") || /widevine/i.test(path)) return 3;
    if (/license|playready/.test(desired)) return 2;
    if (/license|playready|rightsmanager/i.test(path)) return 2;
    if (/getplaybackresources/i.test(path)) return 1;
    return 0;
  } catch (error) {
    return 0;
  }
}

function addAmazonCookies(url, headers) {
  if (!isAmazonLicenseUrl(url)) return Promise.resolve(headers);
  if (!(typeof chrome !== "undefined" && chrome.cookies && chrome.cookies.getAll)) {
    return Promise.resolve(headers);
  }
  return chrome.cookies
    .getAll({ url })
    .then((cookies) => {
      if (!cookies || !cookies.length) return headers;
      const merged = {};
      for (const part of String(headers.cookie || "").split(";")) {
        const index = part.indexOf("=");
        if (index > 0) {
          merged[part.slice(0, index).trim()] = part.slice(index + 1).trim();
        }
      }
      for (const cookie of cookies) {
        merged[cookie.name] = cookie.value;
      }
      headers.cookie = Object.entries(merged)
        .map(([name, value]) => name + "=" + value)
        .join("; ");
      return headers;
    })
    .catch(() => headers);
}

function netflixCookiesForUrl(url) {
  if (
    !isNetflixPageUrl(url) ||
    !(typeof chrome !== "undefined" && chrome.cookies && chrome.cookies.getAll)
  ) {
    return Promise.resolve("");
  }
  return chrome.cookies
    .getAll({ url })
    .then((cookies) => {
      const cookieText = (cookies || [])
        .map((cookie) => cookie.name + "=" + cookie.value)
        .join("; ");
      const cookie = netflixAuthCookie(cookieText);
      if (cookie) return cookie;
      return chrome.cookies.getAll({}).then((all) =>
        netflixAuthCookie(
          (all || [])
            .filter((item) => /(^|\.)netflix\.com$/i.test(String(item.domain || "")))
            .map((item) => item.name + "=" + item.value)
            .join("; ")
        )
      );
    })
    .catch(() => "");
}

function addNetflixCookies(url, headers) {
  if (!isNetflixPageUrl(url)) return Promise.resolve(headers);
  return netflixCookiesForUrl(url).then((cookie) => {
    if (cookie) headers.cookie = cookie;
    return headers;
  });
}

function pruneEntries(map) {
  const entries = Object.entries(map);
  if (entries.length <= MAX_ENTRIES) return map;
  entries.sort((left, right) => {
    const a = left[1] && left[1].updatedAt ? left[1].updatedAt : 0;
    const b = right[1] && right[1].updatedAt ? right[1].updatedAt : 0;
    return b - a;
  });
  const trimmed = {};
  for (const [key, value] of entries.slice(0, MAX_ENTRIES)) {
    trimmed[key] = value;
  }
  return trimmed;
}

function decodeRequestBody(requestBody) {
  if (!requestBody) return "";
  if (requestBody.raw && requestBody.raw.length) {
    const chunks = requestBody.raw.map((part) => part.bytes).filter(Boolean);
    if (!chunks.length) return "";
    const size = chunks.reduce((total, chunk) => total + chunk.byteLength, 0);
    const merged = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) {
      merged.set(new Uint8Array(chunk), offset);
      offset += chunk.byteLength;
    }
    return new TextDecoder("utf-8").decode(merged);
  }
  if (requestBody.formData) {
    const params = new URLSearchParams();
    for (const [name, values] of Object.entries(requestBody.formData)) {
      for (const value of values || []) params.append(name, value);
    }
    return params.toString();
  }
  return "";
}

function storeLicenseBody(details, text) {
  if (!text || !isAmazonLicenseUrl(details.url)) return;
  let data;
  try {
    data = JSON.parse(text);
  } catch (error) {
    return;
  }
  if (
    !data ||
    (!data.playbackEnvelope &&
      !data.sessionHandoffToken &&
      !data.licenseChallenge)
  ) {
    return;
  }
  const entry = {
    url: details.url,
    tabId: details.tabId,
    playbackEnvelope: data.playbackEnvelope || "",
    sessionHandoffToken: data.sessionHandoffToken || "",
    includeHdcpTestKey: Boolean(data.includeHdcpTestKey),
    updatedAt: Date.now()
  };
  chrome.storage.local.get("wp2LicenseBody").then((stored) => {
    const map = (stored && stored.wp2LicenseBody) || {};
    if (entry.tabId >= 0) map["tab:" + entry.tabId] = entry;
    map.latest = entry;
    chrome.storage.local.set({ wp2LicenseBody: pruneEntries(map) });
  });
}

function storeNetflixDisplayEntry(entry, meta, previous) {
  if (!isNetflixPageUrl(entry.url) && !isNetflixLicenseUrl(entry.url)) return;
  const headers = {
    ...((previous && previous.headers) || {}),
    ...(entry.headers || {})
  };
  const cookie = netflixAuthCookie(headers.cookie);
  if (!cookie) return;
  const pageUrl =
    (meta && meta.pageUrl) ||
    entry.pageUrl ||
    (previous && previous.pageUrl) ||
    entry.url;
  const titleId =
    (meta && meta.titleId) ||
    entry.titleId ||
    (previous && previous.titleId) ||
    titleIdFromUrl(pageUrl);
  const title = titleId ? "Netflix " + titleId : "Netflix";
  const manifestHeaders = { cookie };
  const esn = headers["x-netflix-client-ftl-esn"] || headers["x-netflix.esn"];
  if (esn) manifestHeaders["x-netflix-client-ftl-esn"] = esn;
  chrome.storage.local.set({
    wp2NetflixEntry: {
      url: pageUrl,
      title,
      meta: { title },
      headers: manifestHeaders,
      manifests: [{ url: pageUrl, type: "page", headers: manifestHeaders }],
      keys: [],
      pssh_data: "",
      timestamp: Date.now()
    }
  });
}

function storeLicenseAuth(entry, meta) {
  chrome.storage.local.get("wp2LicenseAuth").then((stored) => {
    const map = (stored && stored.wp2LicenseAuth) || {};
    const keys = [];
    if (entry.tabId >= 0) keys.push("tab:" + entry.tabId);
    keys.push("latest");
    const primary = map[keys[0]] || map.latest;
    storeNetflixDisplayEntry(entry, meta, primary);
    let changed = false;
    const rank = licenseRank(entry.url);
    for (const key of keys) {
      const previous = map[key];
      const customerID =
        customerIdOf(entry.url) || (previous && previous.customerID) || "";
      const playbackUrl = /getplaybackresources/i.test(entry.url)
        ? entry.url
        : (previous && previous.playbackUrl) || "";
      const mergedHeaders = {
        ...((previous && previous.headers) || {}),
        ...(entry.headers || {})
      };
      const next = { ...entry, headers: mergedHeaders };
      if (customerID) next.customerID = customerID;
      if (playbackUrl) next.playbackUrl = playbackUrl;
      const pageUrl =
        (meta && meta.pageUrl) || entry.pageUrl || (previous && previous.pageUrl) || "";
      const titleId =
        (meta && meta.titleId) || entry.titleId || (previous && previous.titleId) || "";
      if (pageUrl) next.pageUrl = pageUrl;
      if (titleId) next.titleId = titleId;
      if (
        previous &&
        previous.url === next.url &&
        JSON.stringify(previous.headers) === JSON.stringify(next.headers) &&
        previous.customerID === next.customerID &&
        previous.playbackUrl === next.playbackUrl &&
        previous.pageUrl === next.pageUrl &&
        previous.titleId === next.titleId
      ) {
        continue;
      }
      if (previous && licenseRank(previous.url) > rank) {
        let touched = false;
        if (customerID && previous.customerID !== customerID) {
          previous.customerID = customerID;
          touched = true;
        }
        if (playbackUrl && previous.playbackUrl !== playbackUrl) {
          previous.playbackUrl = playbackUrl;
          touched = true;
        }
        if (pageUrl && previous.pageUrl !== pageUrl) {
          previous.pageUrl = pageUrl;
          touched = true;
        }
        if (titleId && previous.titleId !== titleId) {
          previous.titleId = titleId;
          touched = true;
        }
        if (touched) {
          map[key] = previous;
          changed = true;
        }
        continue;
      }
      map[key] = next;
      changed = true;
    }
    if (!changed) return;
    chrome.storage.local.set({ wp2LicenseAuth: pruneEntries(map) });
  });
}

function readNetflixEsnInPage() {
  const pattern = /NF(?:CDIE-\d{2}|CDCH-\d{2}|ANDROID\d+-[A-Z0-9-]+)-[A-Z0-9-]{10,}/;
  const seen = new Set();
  let found = "";
  const scan = (value, depth) => {
    if (found || value == null || depth > 6) return;
    if (typeof value === "string") {
      const match = value.match(pattern);
      if (match) found = match[0];
      return;
    }
    if (typeof value !== "object") return;
    if (seen.has(value) || seen.size > 4000) return;
    seen.add(value);
    let keys = [];
    try {
      keys = Object.keys(value).slice(0, 200);
    } catch (error) {
      return;
    }
    for (const key of keys) {
      try {
        scan(value[key], depth + 1);
      } catch (error) {
      }
      if (found) return;
    }
  };
  try {
    scan(window.netflix, 0);
  } catch (error) {
  }
  for (const storageName of ["localStorage", "sessionStorage"]) {
    try {
      const storage = window[storageName];
      for (let index = 0; index < storage.length && !found; index += 1) {
        scan(storage.getItem(storage.key(index)), 0);
      }
    } catch (error) {
    }
  }
  return found;
}

function captureNetflixEsn(tabId, tabUrl, cookie) {
  if (!cookie || !(chrome.scripting && chrome.scripting.executeScript)) return;
  chrome.scripting
    .executeScript({
      target: { tabId },
      world: "MAIN",
      func: readNetflixEsnInPage
    })
    .then((results) => {
      const esn = results && results[0] && results[0].result;
      if (!esn) return;
      storeLicenseAuth(
        {
          url: tabUrl,
          host: hostOf(tabUrl),
          tabId,
          method: "GET",
          headers: { cookie, "x-netflix-client-ftl-esn": esn },
          updatedAt: Date.now()
        },
        { pageUrl: tabUrl, titleId: titleIdFromUrl(tabUrl) }
      );
    })
    .catch(() => {});
}

if (
  typeof chrome !== "undefined" &&
  chrome.tabs &&
  chrome.tabs.onUpdated &&
  chrome.cookies &&
  chrome.cookies.getAll
) {
  chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
    if (!tab || !tab.url || !isNetflixPageUrl(tab.url)) return;
    if (changeInfo.status !== "complete" && !changeInfo.url) return;
    netflixCookiesForUrl(tab.url)
      .then((cookie) => {
        if (!cookie) return;
        storeLicenseAuth(
          {
            url: tab.url,
            host: hostOf(tab.url),
            tabId,
            method: "GET",
            headers: { cookie },
            updatedAt: Date.now()
          },
          { pageUrl: tab.url, titleId: titleIdFromUrl(tab.url) }
        );
        captureNetflixEsn(tabId, tab.url, cookie);
      })
      .catch(() => {});
  });
}

if (typeof chrome !== "undefined" && chrome.webRequest && chrome.webRequest.onBeforeSendHeaders) {
  chrome.webRequest.onBeforeSendHeaders.addListener(
    (details) => {
      if (!details || details.tabId === undefined) return;
      const amazon = isAmazonLicenseUrl(details.url);
      const netflix = isNetflixLicenseUrl(details.url);
      let headers;
      try {
        headers = captureHeaders(details.requestHeaders, amazon || netflix);
      } catch (error) {
        return;
      }
      const store = (finalHeaders, meta) => {
        if (!hasLicenseAuth(finalHeaders, details.url)) return;
        storeLicenseAuth(
          {
            url: details.url,
            host: hostOf(details.url),
            tabId: details.tabId,
            method: details.method || "",
            headers: finalHeaders,
            updatedAt: Date.now()
          },
          meta
        );
      };
      if (amazon) {
        addAmazonCookies(details.url, headers).then((finalHeaders) =>
          store(finalHeaders)
        );
        return;
      }
      if (netflix) {
        addNetflixCookies(details.url, headers).then((finalHeaders) =>
          netflixPageMeta(details.tabId, details.initiator).then((meta) =>
            store(finalHeaders, meta)
          )
        );
        return;
      }
      store(headers);
    },
    { urls: LICENSE_URL_PATTERNS },
    ["requestHeaders", "extraHeaders"]
  );
}

if (
  typeof chrome !== "undefined" &&
  chrome.webRequest &&
  chrome.webRequest.onBeforeRequest
) {
  chrome.webRequest.onBeforeRequest.addListener(
    (details) => {
      if (!details || details.tabId === undefined) return;
      const text = decodeRequestBody(details.requestBody);
      if (text) storeLicenseBody(details, text);
    },
    { urls: LICENSE_URL_PATTERNS },
    ["requestBody"]
  );
}

function ttmlLanguage(text) {
  const match = String(text || "").match(
    /\b(?:xml:lang|lang)=["']([^"']+)["']/i
  );
  return match ? match[1] : "";
}

if (typeof chrome !== "undefined" && chrome.webRequest && chrome.webRequest.onCompleted) {
  chrome.webRequest.onCompleted.addListener(
    (details) => {
      if (!details || details.tabId === undefined || details.tabId < 0) return;
      const url = String(details.url || "");
      if (!/\.ttml2?(?:$|\?)/i.test(url) && !/timedtext/i.test(url)) return;
      fetch(url, { credentials: "include" })
        .then((response) => response.text())
        .then((text) => {
          const languageCode = ttmlLanguage(text) || "und";
          console.info("[Crisperfx] Prime TTML:", languageCode);
          chrome.storage.local.set({
            wp2AmazonTtml: {
              url,
              languageCode,
              tabId: details.tabId,
              updatedAt: Date.now()
            }
          });
          try {
            chrome.tabs.sendMessage(
              details.tabId,
              { type: "amazonTtmlLanguage", languageCode },
              () => void chrome.runtime.lastError
            );
          } catch (error) {
            /* ignore */
          }
        })
        .catch(() => {});
    },
    { urls: ["*://*.pv-cdn.net/*"] }
  );
}

if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.onMessage) {
  chrome.runtime.onMessage.addListener((message) => {
    if (!message) return;
    if (message.type === "STRMZ_PLAY_CONFIG_CAPTURED") {
      const p = message.payload || {};
      if (!p.uuid || !p.mpdUrl) return;
      chrome.storage.local.set({
        strmzPlayConfig: {
          uuid: String(p.uuid),
          mpdUrl: String(p.mpdUrl).slice(0, 4000),
          authToken: p.authToken ? String(p.authToken).slice(0, 4000) : null,
          showTitle: String(p.showTitle || "").slice(0, 200),
          epTitle: String(p.epTitle || "").slice(0, 200),
          season: parseInt(p.season) || 1,
          number: parseInt(p.number) || 1,
          subtitles: Array.isArray(p.subtitles) ? p.subtitles.slice(0, 50) : [],
          timestamp: Date.now(),
        },
      });
      return;
    }
    if (message.type === "amazonCustomerID") {
      const customerID = String(message.customerID || "").trim();
      if (!customerID) return;
      chrome.storage.local.set({ wp2AmazonCustomerID: customerID });
      return;
    }
    if (message.type === "amazonTtml") {
      const url = String(message.url || "").slice(0, 8000);
      if (!url) return;
      const languageCode = String(message.languageCode || "und").slice(0, 40);
      console.info("[Crisperfx] Prime TTML:", languageCode);
      chrome.storage.local.set({
        wp2AmazonTtml: {
          url,
          languageCode,
          titleId: String(message.titleId || "").trim(),
          updatedAt: Date.now()
        }
      });
      return;
    }
    if (message.type === "amazonSubtitles") {
      const subtitles = (Array.isArray(message.subtitles) ? message.subtitles : [])
        .slice(0, 200)
        .map((item) => ({
          url: String((item && item.url) || "").slice(0, 8000),
          languageCode: String((item && item.languageCode) || "und").slice(0, 40),
          type: String((item && item.type) || "").slice(0, 40)
        }))
        .filter((item) => item.url);
      if (!subtitles.length) return;
      console.info(
        "[Crisperfx] Prime subtitle languages:",
        subtitles
          .map(
            (item) =>
              item.languageCode + (item.type ? ` (${item.type})` : "")
          )
          .join(", ")
      );
      chrome.storage.local.set({
        wp2AmazonSubtitles: {
          titleId: String(message.titleId || "").trim(),
          subtitles,
          updatedAt: Date.now()
        }
      });
    }
  });
}
