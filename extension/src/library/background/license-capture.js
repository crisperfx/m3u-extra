const LICENSE_URL_PATTERNS = [
  "*://*/license*",
  "*://*/RightsManager*",
  "*://*/licensing*",
  "*://*/*license*",
  "*://*/*RightsManager*",
  "*://*/*playready*",
  "*://*/*widevine*"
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
const MAX_ENTRIES = 20;

function captureHeaders(requestHeaders) {
  const result = {};
  for (const header of requestHeaders || []) {
    if (!header || !header.name) continue;
    const name = header.name.toLowerCase();
    if (LICENSE_AUTH_HEADERS.indexOf(name) === -1) continue;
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

function hasLicenseAuth(headers) {
  return Boolean(headers.authorization) || LICENSE_AUTH_KEYS.some((name) => Boolean(headers[name]));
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
    for (const key of keys) {
      const previous = map[key];
      if (
        previous &&
        previous.url === entry.url &&
        JSON.stringify(previous.headers) === JSON.stringify(entry.headers)
      ) {
        continue;
      }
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
      let headers;
      try {
        headers = captureHeaders(details.requestHeaders);
      } catch (error) {
        return;
      }
      if (!hasLicenseAuth(headers)) return;
      storeLicenseAuth({
        url: details.url,
        host: hostOf(details.url),
        tabId: details.tabId,
        method: details.method || "",
        headers: headers,
        updatedAt: Date.now()
      });
    },
    { urls: LICENSE_URL_PATTERNS },
    ["requestHeaders", "extraHeaders"]
  );
}
