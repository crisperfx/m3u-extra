const LIVE_UI_BASES = [
  "https://raw.githubusercontent.com/crisperfx/m3u-extra/main/extension/src/",
  "https://cdn.jsdelivr.net/gh/crisperfx/m3u-extra@main/extension/src/",
  "https://github.com/crisperfx/m3u-extra/raw/refs/heads/main/extension/src/"
];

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

async function fetchText(base, path) {
  const response = await fetch(base + path, { cache: "no-store" });
  if (!response.ok) throw new Error("HTTP " + response.status + " voor " + path);
  return response.text();
}

async function loadLiveUi() {
  let lastError = null;
  const installed = chrome.runtime.getManifest().version;
  for (const base of LIVE_UI_BASES) {
    try {
      const manifest = JSON.parse(await fetchText(base, "manifest.json"));
      const version = String(manifest.version || "");
      if (!version) throw new Error("Geen versie in manifest");
      if (compareVersions(version, installed) <= 0) return null;
      const [html, css, js, i18n] = await Promise.all([
        fetchText(base, "ui/options.html"),
        fetchText(base, "ui/options.css"),
        fetchText(base, "ui/options.js"),
        fetchText(base, "ui/i18n.js").catch(() => "")
      ]);
      if (!html || !css || !js) throw new Error("Onvolledige opties");
      return { version, html, css, js, i18n, updatedAt: Date.now() };
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError || new Error("Opties niet beschikbaar");
}

async function refreshLiveUi() {
  const data = await loadLiveUi();
  if (!data) return null;
  await chrome.storage.local.set({ wp2LiveUi: data });
  return data;
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message && message.type === "LIVE_UPDATE") {
    refreshLiveUi().catch(() => {});
  }
  if (message && message.type === "LIVE_UPDATE_UI") {
    refreshLiveUi()
      .then((data) => {
        sendResponse({ data: data ? { version: data.version, updatedAt: data.updatedAt } : null });
      })
      .catch((error) => {
        sendResponse({ error: String((error && error.message) || error) });
      });
    return true;
  }
  if (message && message.type === "LIVE_UI_STATUS") {
    chrome.storage.local
      .get("wp2LiveUi")
      .then((result) => {
        const live = result.wp2LiveUi;
        sendResponse({ data: live ? { version: live.version, updatedAt: live.updatedAt } : null });
      })
      .catch((error) => {
        sendResponse({ error: String((error && error.message) || error) });
      });
    return true;
  }
});
