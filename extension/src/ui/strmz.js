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
  const STREAMZ_HOST = /(^|\.)streamz\.be$/i;
  const UUID_RE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;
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

  const section = document.getElementById("strmz-section");
  const titleEl = document.getElementById("strmz-title");
  const actionEl = document.getElementById("strmz-unshackle");
  const statusEl = document.getElementById("strmz-status");
  const previewEl = document.getElementById("strmz-preview");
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

  function isStrmzUrl(url) {
    try {
      return STREAMZ_HOST.test(new URL(String(url || "")).hostname);
    } catch (error) {
      return false;
    }
  }

  function uuidFromUrl(url) {
    try {
      const parsed = new URL(String(url || ""));
      if (!STREAMZ_HOST.test(parsed.hostname)) return "";
      const match = parsed.pathname.match(UUID_RE);
      return match ? match[0].toLowerCase() : "";
    } catch (error) {
      return "";
    }
  }

  function titleIdFromUrl(url) {
    const uuid = uuidFromUrl(url);
    return uuid ? "https://www.streamz.be/streamz/afspelen/" + uuid : "";
  }

  function pad(value) {
    return String(value).padStart(2, "0");
  }

  function pageMeta(tab) {
    const rawTitle = String((tab && tab.title) || "")
      .replace(/\s+[-|–—]\s+Streamz.*$/i, "")
      .trim();
    const epMatch = rawTitle.match(/\bS(\d+)\s*(?:A|E)\s*(\d+)\b/i);
    let showTitle = rawTitle;
    let season = "";
    let episode = "";
    let episodeLabel = "";
    if (epMatch) {
      season = pad(parseInt(epMatch[1], 10));
      episode = pad(parseInt(epMatch[2], 10));
      episodeLabel = "S" + season + "E" + episode;
      showTitle = rawTitle.slice(0, epMatch.index).trim() || rawTitle;
    }
    return {
      showTitle,
      season,
      episode,
      episodeLabel,
      is_episodic: Boolean(epMatch),
      pageUrl: titleIdFromUrl(tab && tab.url)
    };
  }

  function setPreviewText(text) {
    if (!previewEl) return;
    const value = String(text || "").trim();
    previewEl.textContent = value;
    previewEl.title = value;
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

  async function loadForTab(tab) {
    if (!section) return;
    if (!isStrmzUrl(tab && tab.url)) {
      section.hidden = true;
      lastMeta = null;
      setPreviewText("");
      return;
    }
    section.hidden = false;
    setStatus("");
    const title = titleIdFromUrl(tab.url);
    if (titleEl) titleEl.value = title;
    const meta = pageMeta(tab);
    lastMeta = meta;
    if (title) {
      setPreviewText([meta.showTitle, meta.episodeLabel].filter(Boolean).join(" ") || title);
    } else {
      setPreviewText(tr("strmz.openEpisode", "open een aflevering of sla cookies op"));
    }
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
        setStatus(tr("strmz.noTitle", "geen Streamz aflevering-URL gevonden"), true);
        return;
      }

      // Read captured raw play-config from content script (if available)
      let playConfig = null;
      try {
        const stored = await chrome.storage.local.get("strmzPlayConfig");
        const captured = stored && stored.strmzPlayConfig;
        if (captured && captured.uuid && captured.data && Date.now() - (captured.timestamp || 0) < 300000) {
          playConfig = captured.data;
        }
      } catch (e) {}
      if (!cfg.server_url) {
        setStatus(tr("strmz.serverNotConfigured", "server niet ingesteld"), true);
        return;
      }
      const meta = pageMeta(tab);
      lastMeta = meta;
      const displayTitle = meta.is_episodic
        ? [meta.showTitle, meta.episodeLabel].filter(Boolean).join(" ")
        : (meta.showTitle || "Streamz");
      setPreviewText(displayTitle);
      const response = await fetch(endpoint(cfg.server_url), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token: cfg.ext_token,
          kind: "unshackle",
          play_config: playConfig ? {
            uuid: playConfig.uuid,
            mpdUrl: playConfig.mpdUrl,
            authToken: playConfig.authToken,
            showTitle: playConfig.showTitle,
            epTitle: playConfig.epTitle,
            season: playConfig.season,
            number: playConfig.number,
            subtitles: playConfig.subtitles,
          } : null,
          unshackle: {
            service: "STRMZ",
            title,
            wanted: "",
            display_title: displayTitle,
            audio_langs: langCodes(cfg.select_audio).join(","),
            subtitle_langs: langCodes(cfg.select_subtitle).join(","),
            quality: qualityFromSelection(cfg.select_video),
            video_bitrate: cfg.video_bitrate || "",
            remote: false,
            local_proxy: false
          },
          meta: {
            title: String((tab && tab.title) || "Streamz"),
            provider: "streamz",
            is_episodic: Boolean(meta.is_episodic),
            show_title: meta.showTitle || "",
            episode_title: "",
            year: "",
            season: meta.season,
            episode: meta.episode,
            wanted: "",
            pageUrl: title
          }
        })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) {
        setStatus(
          tr("strmz.errorPrefix", "fout: {error}", { error: result.error || "HTTP " + response.status }),
          true
        );
        return;
      }
      setStatus(tr("strmz.sent", "verzonden"), false);
    } catch (error) {
      setStatus(
        tr("strmz.offlinePermission", "offline of geen toestemming: {error}", {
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
    // Ensure strmz.action i18n key resolves
    tr("strmz.action", "Verzend Streamz");
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      await loadForTab(tabs && tabs[0]);
    } catch (error) {
      section.hidden = true;
    }
  }

  window.__crisperfxStrmz = { isStrmzUrl, titleIdFromUrl, langCodes, qualityFromSelection };

  document.addEventListener("DOMContentLoaded", init);
})();
