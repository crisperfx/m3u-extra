(function () {
  const DEFAULTS = {
    server_url: "",
    ext_token: "",
    button_action: "copy_send",
    select_video: "res=^1280x:for=best",
    select_audio: "for=all",
    select_subtitle: "for=all"
  };
  const KEYS = Object.keys(DEFAULTS);
  const NETFLIX_HOST = /(^|\.)netflix\.com$/i;
  const QUALITY_MAP = Object.freeze({
    3840: "2160",
    1920: "1080",
    1280: "720",
    1024: "576",
    768: "432",
    384: "240"
  });
  const LANG_ALIASES = Object.freeze({
    nl: "nl",
    nld: "nl",
    dut: "nl",
    "nl-be": "nl",
    en: "en",
    eng: "en",
    fr: "fr",
    fra: "fr",
    fre: "fr",
    de: "de",
    deu: "de",
    ger: "de",
    es: "es",
    spa: "es",
    it: "it",
    ita: "it",
    pt: "pt",
    por: "pt",
    ja: "ja",
    jpn: "ja",
    ko: "ko",
    kor: "ko",
    zh: "zh",
    zho: "zh",
    chi: "zh",
    ru: "ru",
    rus: "ru",
    ar: "ar",
    ara: "ar",
    hi: "hi",
    hin: "hi"
  });

  const section = document.getElementById("netflix-section");
  const titleEl = document.getElementById("netflix-title");
  const episodeEl = document.getElementById("netflix-episode");
  const actionEl = document.getElementById("netflix-unshackle");
  const statusEl = document.getElementById("netflix-status");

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

  function isNetflixUrl(url) {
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
            select_subtitle: values.select_subtitle === undefined ? DEFAULTS.select_subtitle : values.select_subtitle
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

  function pad(value) {
    return String(value).padStart(2, "0");
  }

  function episodeFromText(text) {
    const value = String(text || "");
    const patterns = [
      /\bS\s*(\d{1,3})\s*[:\-]?\s*E\s*(\d{1,4})\b/i,
      /\bSeason\s*(\d{1,3})[\s\S]{0,80}?\bEpisode\s*(\d{1,4})\b/i,
      /\bSeizoen\s*(\d{1,3})[\s\S]{0,80}?\bAflevering\s*(\d{1,4})\b/i,
      /\bSaison\s*(\d{1,3})[\s\S]{0,80}?\bÉpisode\s*(\d{1,4})\b/i
    ];
    for (const pattern of patterns) {
      const match = value.match(pattern);
      if (match) {
        const season = pad(parseInt(match[1], 10));
        const episode = pad(parseInt(match[2], 10));
        return { season, episode, episodeLabel: "S" + season + "E" + episode };
      }
    }
    return { season: "", episode: "", episodeLabel: "" };
  }

  function readNetflixEpisodeInPage() {
    const pad = (value) => String(value).padStart(2, "0");
    const find = (text) => {
      const value = String(text || "");
      const patterns = [
        /\bS\s*(\d{1,3})\s*[:\-]?\s*E\s*(\d{1,4})\b/i,
        /\bSeason\s*(\d{1,3})[\s\S]{0,80}?\bEpisode\s*(\d{1,4})\b/i,
        /\bSeizoen\s*(\d{1,3})[\s\S]{0,80}?\bAflevering\s*(\d{1,4})\b/i,
        /\bSaison\s*(\d{1,3})[\s\S]{0,80}?\bÉpisode\s*(\d{1,4})\b/i
      ];
      for (const pattern of patterns) {
        const match = value.match(pattern);
        if (match) {
          const season = pad(parseInt(match[1], 10));
          const episode = pad(parseInt(match[2], 10));
          return { season, episode, episodeLabel: "S" + season + "E" + episode };
        }
      }
      return { season: "", episode: "", episodeLabel: "" };
    };
    const meta = [];
    document.querySelectorAll("meta[property], meta[name]").forEach((element) => {
      const name = String(element.getAttribute("property") || element.getAttribute("name") || "");
      if (/title/i.test(name)) meta.push(String(element.content || ""));
    });
    const body = document.body ? String(document.body.innerText || "").slice(0, 20000) : "";
    return find([document.title || "", meta.join(" "), body].join(" "));
  }

  async function pageMeta(tab) {
    try {
      const results = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        world: "MAIN",
        func: readNetflixEpisodeInPage
      });
      for (const item of results || []) {
        if (item && item.result && item.result.episodeLabel) return item.result;
      }
    } catch (error) {
    }
    return episodeFromText(tab.title || "");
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
    if (!tab || !isNetflixUrl(tab.url)) {
      section.hidden = true;
      return;
    }
    section.hidden = false;
    setStatus("");
    const title = titleIdFromUrl(tab.url);
    if (titleEl) titleEl.value = title;
    const meta = await pageMeta(tab);
    if (episodeEl) episodeEl.value = meta.episodeLabel;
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
        setStatus(tr("netflix.noTitle", "no Netflix ID found"), true);
        return;
      }
      if (!cfg.server_url) {
        setStatus(tr("netflix.serverNotConfigured", "server not configured"), true);
        return;
      }
      const meta = await pageMeta(tab);
      const wanted = String((episodeEl && episodeEl.value.trim()) || meta.episodeLabel || "");
      const response = await fetch(endpoint(cfg.server_url), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token: cfg.ext_token,
          kind: "unshackle",
          unshackle: {
            service: "NF",
            title,
            wanted,
            audio_langs: langCodes(cfg.select_audio).join(","),
            subtitle_langs: langCodes(cfg.select_subtitle).join(","),
            quality: qualityFromSelection(cfg.select_video),
            remote: true,
            local_proxy: true
          },
          meta: {
            title: String((tab && tab.title) || "Netflix"),
            season: meta.season,
            episode: meta.episode,
            pageUrl: String((tab && tab.url) || "")
          }
        })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) {
        setStatus(
          tr("netflix.errorPrefix", "error: {error}", { error: result.error || "HTTP " + response.status }),
          true
        );
        return;
      }
      setStatus(tr("netflix.sent", "sent"), false);
    } catch (error) {
      setStatus(
        tr("netflix.offlinePermission", "offline or no permission: {error}", {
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
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      await loadForTab(tabs && tabs[0]);
    } catch (error) {
      section.hidden = true;
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
