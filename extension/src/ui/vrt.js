(function () {
  const DEFAULTS = {
    server_url: "",
    ext_token: "",
    button_action: "copy_send",
    select_video: "res=^1280x:for=best",
    select_audio: "for=all",
    select_subtitle: "for=all",
    video_bitrate: ""
  };
  const KEYS = Object.keys(DEFAULTS);
  const VRT_HOST = /(^|\.)vrt\.be$/i;
  const VRT_PATH = /^\/vrtmax\/a-z\/([^/]+)(?:\/(\d+)\/([^/]+))?/i;
  const QUALITY_MAP = Object.freeze({
    3840: "2160",
    1920: "1080",
    1280: "720",
    1024: "576",
    768: "432",
    384: "240"
  });
  const LANG_ALIASES = Object.freeze({
    nl: "nl", nld: "nl", dut: "nl",
    "nl-be": "nl-be",
    en: "en", eng: "en",
    fr: "fr", fra: "fr", fre: "fr",
    de: "de", deu: "de", ger: "de"
  });

  const section = document.getElementById("vrt-section");
  const titleEl = document.getElementById("vrt-title");
  const episodeEl = document.getElementById("vrt-episode");
  const actionEl = document.getElementById("vrt-unshackle");
  const statusEl = document.getElementById("vrt-status");
  const previewEl = document.getElementById("vrt-preview");
  let lastMeta = null;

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

  function vrtParts(url) {
    try {
      const parsed = new URL(String(url || ""));
      if (!VRT_HOST.test(parsed.hostname)) return null;
      const match = parsed.pathname.match(VRT_PATH);
      if (!match) return null;
      return { parsed, slug: match[1], season: match[2] || "", episodeSlug: match[3] || "" };
    } catch (error) {
      return null;
    }
  }

  function isVrtUrl(url) {
    return Boolean(vrtParts(url));
  }

  function titleIdFromUrl(url) {
    const parts = vrtParts(url);
    if (!parts) return "";
    let path = parts.parsed.pathname.replace(/\/+$/, "") + "/";
    return parts.parsed.origin + path;
  }

  function pad(value) {
    return String(value).padStart(2, "0");
  }

  function episodeFromUrl(url) {
    const parts = vrtParts(url);
    if (!parts) return { label: "", season: "", episode: "" };
    const ep = parts.episodeSlug.match(/s(\d+)a(\d+)/i);
    if (ep) {
      const season = pad(parseInt(ep[1], 10));
      const episode = pad(parseInt(ep[2], 10));
      return { label: `S${season}E${episode}`, season, episode };
    }
    if (parts.season) {
      return { label: `S${pad(parseInt(parts.season, 10))}`, season: pad(parseInt(parts.season, 10)), episode: "" };
    }
    return { label: "", season: "", episode: "" };
  }

  function showTitleFromSlug(slug) {
    return String(slug || "")
      .split(/[-_]+/)
      .filter(Boolean)
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(" ");
  }

  function config() {
    return new Promise((resolve) => {
      try {
        chrome.storage.sync.get(KEYS, (values) => {
          resolve({
            server_url: String(values.server_url || "").replace(/\/+$/, ""),
            ext_token: values.ext_token || "",
            button_action: values.button_action || DEFAULTS.button_action,
            select_video: values.select_video === undefined ? DEFAULTS.select_video : values.select_video,
            select_audio: values.select_audio === undefined ? DEFAULTS.select_audio : values.select_audio,
            select_subtitle: values.select_subtitle === undefined ? DEFAULTS.select_subtitle : values.select_subtitle,
            video_bitrate: values.video_bitrate || DEFAULTS.video_bitrate
          });
        });
      } catch (error) {
        resolve({ ...DEFAULTS });
      }
    });
  }

  function endpoint(server) {
    const value = String(server || "").replace(/\/+$/, "");
    return /\/api\/extension\/submit$/.test(value) ? value : value + "/api/extension/submit";
  }

  function setStatus(text, isError) {
    if (!statusEl) return;
    statusEl.textContent = text || "";
    statusEl.classList.toggle("error", Boolean(isError));
  }

  function qualityFromSelection(value) {
    const match = String(value || "").match(/res\s*=\s*\^?(\d{3,4})x/i);
    if (!match) return "";
    return (QUALITY_MAP[match[1]] || match[1]) + "p";
  }

  function tokenToCode(token) {
    const raw = String(token || "")
      .trim()
      .replace(/^\^/, "")
      .replace(/\$$/, "");
    if (!raw) return "";
    if (/^orig$/i.test(raw)) return "orig";
    const exact = raw.match(/^([A-Za-z]{2,3}(?:-[A-Za-z0-9]+)?)$/);
    const prefix = exact || raw.match(/^([A-Za-z]{2,3})/);
    if (!prefix) return "";
    const code = prefix[1].toLowerCase();
    const base = code.split("-")[0];
    return LANG_ALIASES[code] || LANG_ALIASES[base] || base;
  }

  function langCodes(selection) {
    const value = String(selection || "").trim();
    if (!value || value === "for=all" || /(?:^|:)for=all$/i.test(value)) return ["all"];
    const languagePart = value.replace(/^lang=/i, "").split(":")[0];
    const tokens = languagePart.indexOf("|") >= 0 ? languagePart.split("|") : [languagePart];
    const codes = [];
    tokens.forEach((token) => {
      const code = tokenToCode(token);
      if (code && codes.indexOf(code) === -1) codes.push(code);
    });
    return codes;
  }

  function pageMeta(tab) {
    const parts = vrtParts(tab && tab.url);
    const ep = episodeFromUrl(tab && tab.url);
    const showTitle = parts ? showTitleFromSlug(parts.slug) : "";
    return {
      episodeLabel: ep.label,
      displayTitle: [showTitle, ep.label].filter(Boolean).join(" "),
      provider: "vrt",
      is_episodic: Boolean(ep.label),
      showTitle,
      episodeTitle: "",
      year: "",
      season: ep.season,
      episode: ep.episode,
      wanted: ep.label,
      pageUrl: titleIdFromUrl(tab && tab.url)
    };
  }

  function setPreview(meta, wanted) {
    if (!previewEl) return;
    const text = meta
      ? String([meta.showTitle, wanted || meta.episodeLabel, meta.episodeTitle].filter(Boolean).join(" ")).trim()
      : "";
    previewEl.textContent = text;
    previewEl.title = text;
  }

  async function loadForTab(tab) {
    if (!section) return;
    if (!isVrtUrl(tab && tab.url)) {
      section.hidden = true;
      lastMeta = null;
      setPreview(null, "");
      return;
    }
    section.hidden = false;
    setStatus("");
    const title = titleIdFromUrl(tab.url);
    if (titleEl) titleEl.value = title;
    const meta = pageMeta(tab);
    lastMeta = meta;
    if (episodeEl && !episodeEl.value.trim()) episodeEl.value = meta.episodeLabel;
    setPreview(meta, episodeEl && episodeEl.value);
  }

  async function submit() {
    if (!actionEl) return;
    setStatus("");
    actionEl.disabled = true;
    try {
      const cfg = await config();
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const tab = tabs && tabs[0];
      const title = titleIdFromUrl(tab && tab.url);
      if (!title) {
        setStatus(tr("vrt.noTitle", "no VRT MAX URL found"), true);
        return;
      }
      if (!cfg.server_url) {
        setStatus(tr("vrt.serverNotConfigured", "server not configured"), true);
        return;
      }
      const meta = pageMeta(tab);
      lastMeta = meta;
      const wanted = String((episodeEl && episodeEl.value.trim()) || meta.episodeLabel || "");
      setPreview(meta, wanted);
      const response = await fetch(endpoint(cfg.server_url), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token: cfg.ext_token,
          kind: "unshackle",
          unshackle: {
            service: "VRT",
            title,
            wanted,
            display_title: meta.displayTitle || "",
            audio_langs: langCodes(cfg.select_audio).join(","),
            subtitle_langs: langCodes(cfg.select_subtitle).join(","),
            quality: qualityFromSelection(cfg.select_video),
            video_bitrate: cfg.video_bitrate || "",
            remote: false,
            local_proxy: false
          },
          meta: {
            title: String((tab && tab.title) || "VRT MAX"),
            provider: "vrt",
            is_episodic: Boolean(meta.is_episodic),
            show_title: meta.showTitle || "",
            episode_title: meta.episodeTitle || "",
            year: meta.year || "",
            season: meta.season,
            episode: meta.episode,
            wanted,
            pageUrl: title
          }
        })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) {
        setStatus(
          tr("vrt.errorPrefix", "error: {error}", { error: result.error || "HTTP " + response.status }),
          true
        );
        return;
      }
      setStatus(tr("vrt.sent", "sent"), false);
    } catch (error) {
      setStatus(
        tr("vrt.offlinePermission", "offline or no permission: {error}", {
          error: (error && error.message) || error
        }),
        true
      );
    } finally {
      actionEl.disabled = false;
    }
  }

  async function init() {
    if (!section || !actionEl) return;
    actionEl.addEventListener("click", submit);
    if (episodeEl) {
      episodeEl.addEventListener("input", () => {
        setPreview(lastMeta, episodeEl.value);
      });
    }
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      await loadForTab(tabs && tabs[0]);
    } catch (error) {
      section.hidden = true;
    }
  }

  window.__crisperfxVrt = { isVrtUrl, titleIdFromUrl, episodeFromUrl, langCodes, qualityFromSelection };

  document.addEventListener("DOMContentLoaded", init);
})();
