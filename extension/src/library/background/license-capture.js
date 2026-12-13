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
  "*://*/*PlaybackResources*"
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

function hasLicenseAuth(headers, url) {
  if (Boolean(headers.authorization) || LICENSE_AUTH_KEYS.some((name) => Boolean(headers[name]))) {
    return true;
  }
  if (!isAmazonLicenseUrl(url)) return false;
  if (headers.cookie) return true;
  return Object.keys(headers).some((name) => name.startsWith("x-amz-"));
}

function licenseRank(url) {
  try {
    const parsed = new URL(url);
    const desired = (parsed.searchParams.get("desiredResources") || "").toLowerCase();
    if (/license|widevine|playready/.test(desired)) return 2;
    if (/license|widevine|rightsmanager/i.test(parsed.pathname)) return 2;
    if (/getplaybackresources/i.test(parsed.pathname)) return 1;
    return 0;
  } catch (error) {
    return 0;
  }
}

function addAmazonCookies(url, headers) {
  if (!isAmazonLicenseUrl(url) || headers.cookie) return Promise.resolve(headers);
  if (!(typeof chrome !== "undefined" && chrome.cookies && chrome.cookies.getAll)) {
    return Promise.resolve(headers);
  }
  return chrome.cookies
    .getAll({ url })
    .then((cookies) => {
      if (!cookies || !cookies.length) return headers;
      headers.cookie = cookies
        .map((cookie) => cookie.name + "=" + cookie.value)
        .join("; ");
      return headers;
    })
    .catch(() => headers);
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

function storeLicenseAuth(entry) {
  chrome.storage.local.get("wp2LicenseAuth").then((stored) => {
    const map = (stored && stored.wp2LicenseAuth) || {};
    const keys = [];
    if (entry.tabId >= 0) keys.push("tab:" + entry.tabId);
    keys.push("latest");
    let changed = false;
    const rank = licenseRank(entry.url);
    for (const key of keys) {
      const previous = map[key];
      if (
        previous &&
        previous.url === entry.url &&
        JSON.stringify(previous.headers) === JSON.stringify(entry.headers)
      ) {
        continue;
      }
      if (previous && licenseRank(previous.url) > rank) continue;
      map[key] = entry;
      changed = true;
    }
    if (!changed) return;
    chrome.storage.local.set({ wp2LicenseAuth: pruneEntries(map) });
  });
}

if (typeof chrome !== "undefined" && chrome.webRequest && chrome.webRequest.onBeforeSendHeaders) {
  chrome.webRequest.onBeforeSendHeaders.addListener(
    (details) => {
      if (!details || details.tabId === undefined) return;
      const amazon = isAmazonLicenseUrl(details.url);
      let headers;
      try {
        headers = captureHeaders(details.requestHeaders, amazon);
      } catch (error) {
        return;
      }
      const store = (finalHeaders) => {
        if (!hasLicenseAuth(finalHeaders, details.url)) return;
        storeLicenseAuth({
          url: details.url,
          host: hostOf(details.url),
          tabId: details.tabId,
          method: details.method || "",
          headers: finalHeaders,
          updatedAt: Date.now()
        });
      };
      if (amazon) {
        addAmazonCookies(details.url, headers).then(store);
        return;
      }
      store(headers);
    },
    { urls: LICENSE_URL_PATTERNS },
    ["requestHeaders", "extraHeaders"]
  );
}
