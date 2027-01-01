(function () {
  const HOST_RE = {
    NF: /(^|\.)(?:[a-z0-9-]+\.)*netflix\.com$/i,
    AMZN: /(^|\.)(?:[a-z0-9-]+\.)*(?:primevideo\.com|amazon\.[a-z.]+)$/i,
    VRT: /(^|\.)(?:[a-z0-9-]+\.)*vrt\.be$/i,
    VTMGO: /(^|\.)(?:[a-z0-9-]+\.)*vtmgo\.be$/i,
    STRMZ: /(^|\.)(?:[a-z0-9-]+\.)*streamz\.be$/i
  };
  const KEYS = ["server_url", "ext_token"];

  function tr(key, fallback, vars) {
    if (window.ssI18n) return window.ssI18n.t(key, vars);
    let text = fallback || key;
    if (vars) {
      Object.keys(vars).forEach((name) => {
        text = text.split("{" + name + "}").join(vars[name]);
      });
    }
    return text;
  }

  function endpoint(server) {
    const value = String(server || "").replace(/\/+$/, "");
    return /\/api\/extension\/cookies$/.test(value)
      ? value
      : value + "/api/extension/cookies";
  }

  function config() {
    return new Promise((resolve) => {
      try {
        chrome.storage.sync.get(KEYS, (values) => {
          resolve({
            server_url: String(values.server_url || "").replace(/\/+$/, ""),
            ext_token: values.ext_token || ""
          });
        });
      } catch (error) {
        resolve({ server_url: "", ext_token: "" });
      }
    });
  }

  function setStatus(el, text, isError) {
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("error", Boolean(isError));
  }

  function cleanField(value) {
    return String(value == null ? "" : value)
      .replace(/[\r\n\t]+/g, " ")
      .trim();
  }

  function toNetscape(cookies) {
    const lines = ["# Netscape HTTP Cookie File"];
    for (const cookie of cookies) {
      const domain = cleanField(cookie.domain);
      const name = cleanField(cookie.name);
      if (!domain || !name) continue;
      const flag = domain.startsWith(".") ? "TRUE" : "FALSE";
      const path = cleanField(cookie.path) || "/";
      const secure = cookie.secure ? "TRUE" : "FALSE";
      const expiry =
        typeof cookie.expirationDate === "number" && isFinite(cookie.expirationDate)
          ? String(Math.max(0, Math.floor(cookie.expirationDate)))
          : "0";
      const value = cleanField(cookie.value);
      lines.push([domain, flag, path, secure, expiry, name, value].join("\t"));
    }
    return lines.length > 1 ? lines.join("\n") + "\n" : "";
  }

  async function save(service, button, statusEl) {
    const hostRe = HOST_RE[service];
    if (!hostRe || !button) return;
    setStatus(statusEl, "", false);
    button.disabled = true;
    try {
      const cfg = await config();
      if (!cfg.server_url) {
        setStatus(statusEl, tr("cookies.serverNotConfigured", "server niet ingesteld"), true);
        return;
      }
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const tab = tabs && tabs[0];
      let hostname = "";
      try {
        hostname = new URL((tab && tab.url) || "").hostname;
      } catch (error) {
        hostname = "";
      }
      if (!hostRe.test(hostname)) {
        setStatus(statusEl, tr("cookies.wrongSite", "open de juiste site"), true);
        return;
      }
      const all = await chrome.cookies.getAll({});
      const matched = (all || []).filter((cookie) => hostRe.test(cleanField(cookie.domain)));
      const text = toNetscape(matched);
      if (!text) {
        setStatus(statusEl, tr("cookies.empty", "geen cookies gevonden"), true);
        return;
      }
      const response = await fetch(endpoint(cfg.server_url), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token: cfg.ext_token,
          service,
          cookies: text
        })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) {
        setStatus(
          statusEl,
          tr("cookies.errorPrefix", "fout: {error}", {
            error: result.error || "HTTP " + response.status
          }),
          true
        );
        return;
      }
      setStatus(
        statusEl,
        tr("cookies.saved", "cookies opgeslagen ({count})", { count: result.count }),
        false
      );
    } catch (error) {
      setStatus(
        statusEl,
        tr("cookies.offlinePermission", "offline of geen toestemming: {error}", {
          error: (error && error.message) || error
        }),
        true
      );
    } finally {
      button.disabled = false;
    }
  }

  function init() {
    const pairs = [
      ["NF", "netflix-save-cookies", "netflix-status"],
      ["AMZN", "prime-save-cookies", "prime-status"],
      ["VRT", "vrt-save-cookies", "vrt-status"],
      ["VTMGO", "vtmgo-save-cookies", "vtmgo-status"],
      ["STRMZ", "strmz-save-cookies", "strmz-status"]
    ];
    for (const [service, buttonId, statusId] of pairs) {
      const button = document.getElementById(buttonId);
      if (!button) continue;
      const statusEl = document.getElementById(statusId);
      button.addEventListener("click", () => save(service, button, statusEl));
    }
  }

  window.__crisperfxCookies = { save, toNetscape, HOST_RE };
  document.addEventListener("DOMContentLoaded", init);
})();
