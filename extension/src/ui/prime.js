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
  const PRIME_HOST = /(^|\.)primevideo\.com$|(^|\.)amazon\.[a-z.]+$/i;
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

  const section = document.getElementById("prime-section");
  const titleEl = document.getElementById("prime-title");
  const episodeEl = document.getElementById("prime-episode");
  const actionEl = document.getElementById("prime-unshackle");
  const statusEl = document.getElementById("prime-status");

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

  function isPrimeUrl(url) {
    try {
      return PRIME_HOST.test(new URL(url).hostname);
    } catch (error) {
      return false;
    }
  }

  function titleIdFromUrl(url) {
    const text = String(url || "");
    const match =
      text.match(/\/detail\/([A-Za-z0-9]{10,})/i) ||
      text.match(/(?:^|[?&])(?:asin|titleid|title_id|gti)=([A-Za-z0-9]{10,})/i) ||
      text.match(/\/dp\/([A-Za-z0-9]{10,})/i);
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

  function cleanText(value) {
    return String(value || "").replace(/\s+/g, " ").trim();
  }

  function findEpisodeNumbers(text) {
    const value = String(text || "");
    const patterns = [
      /\bS\s*(\d{1,3})\s*[:\-]?\s*E\s*(\d{1,4})\b/i,
      /\bSeason\s*(\d{1,3})[\s\S]{0,300}?\bEpisode\s*(\d{1,4})\b/i,
      /\bSeizoen\s*(\d{1,3})[\s\S]{0,300}?\bAflevering\s*(\d{1,4})\b/i,
      /\bSaison\s*(\d{1,3})[\s\S]{0,300}?\bÉpisode\s*(\d{1,4})\b/i,
      /\bStaffel\s*(\d{1,3})[\s\S]{0,300}?\bFolge\s*(\d{1,4})\b/i,
      /\bTemporada\s*(\d{1,3})[\s\S]{0,300}?\bEpisodio\s*(\d{1,4})\b/i
    ];
    for (const pattern of patterns) {
      const match = value.match(pattern);
      if (match && match[2] != null) {
        return { season: pad(parseInt(match[1], 10)), episode: pad(parseInt(match[2], 10)) };
      }
      if (match) {
        return { season: "", episode: pad(parseInt(match[1], 10)) };
      }
    }
    return { season: "", episode: "" };
  }

  function cleanPrimeTitle(text) {
    return cleanText(text)
      .replace(/\s*[\|•–—-]\s*(?:Prime Video|Amazon Prime Video|Amazon)\s*$/i, "")
      .replace(/^Watch\s+/i, "")
      .trim();
  }

  function episodeFromText(text) {
    const value = cleanPrimeTitle(text);
    const numbers = findEpisodeNumbers(value);
    const season = numbers.season ? pad(numbers.season) : "";
    const episode = numbers.episode ? pad(numbers.episode) : "";
    const episodeLabel = season && episode ? "S" + season + "E" + episode : "";
    const segments = value.split(/\s*[|•–—]\s*/).map(cleanText).filter(Boolean);
    const showTitle = segments.length ? segments[0] : value;
    const episodeTitle = segments.filter((part) => !/\b(?:S\d{1,3}E\d{1,4}|Season|Episode)\b/i.test(part)).slice(1).join(": ");
    return {
      isEpisodic: Boolean(episodeLabel),
      provider: "prime-video",
      season,
      episode,
      episodeLabel,
      showTitle,
      episodeTitle,
      year: "",
      displayTitle: value
    };
  }

  function readPrimeVideoMetaInPage() {
    const pad = (value) => String(value).padStart(2, "0");
    const clean = (value) => String(value || "").replace(/\s+/g, " ").trim();
    const cleanTitle = (value) =>
      clean(value)
        .replace(/\s*[\|•–—-]\s*(?:Prime Video|Amazon Prime Video|Amazon)\s*$/i, "")
        .replace(/^Watch\s+/i, "")
        .trim();
    const find = (text) => {
      const value = String(text || "");
      const patterns = [
        /\bS\s*(\d{1,3})\s*[:\-]?\s*E\s*(\d{1,4})\b/i,
        /\bSeason\s*(\d{1,3})[\s\S]{0,300}?\bEpisode\s*(\d{1,4})\b/i,
        /\bSeizoen\s*(\d{1,3})[\s\S]{0,300}?\bAflevering\s*(\d{1,4})\b/i,
        /\bSaison\s*(\d{1,3})[\s\S]{0,300}?\bÉpisode\s*(\d{1,4})\b/i,
        /\bStaffel\s*(\d{1,3})[\s\S]{0,300}?\bFolge\s*(\d{1,4})\b/i,
        /\bTemporada\s*(\d{1,3})[\s\S]{0,300}?\bEpisodio\s*(\d{1,4})\b/i
      ];
      for (const pattern of patterns) {
        const match = value.match(pattern);
        if (match && match[2] != null) {
          return { season: pad(parseInt(match[1], 10)), episode: pad(parseInt(match[2], 10)) };
        }
        if (match) {
          return { season: "", episode: pad(parseInt(match[1], 10)) };
        }
      }
      return { season: "", episode: "" };
    };
    const validYear = (value) => {
      const match = clean(value).match(/\b((?:19|20)\d{2})\b/);
      if (!match) return "";
      const year = parseInt(match[1], 10);
      return year >= 1900 && year <= new Date().getFullYear() + 2 ? match[1] : "";
    };
    const candidates = [];
    let year = "";
    try {
      const ogTitle = document.querySelector('meta[property="og:title"], meta[name="title"]');
      if (ogTitle) candidates.push(cleanTitle(ogTitle.content));
      document.querySelectorAll('meta[property], meta[name]').forEach((element) => {
        const name = String(element.getAttribute("property") || element.getAttribute("name") || "");
        if (/title/i.test(name)) candidates.push(cleanTitle(element.content));
        if (!year && /year|date|released/i.test(name)) year = validYear(element.content);
      });
      document.querySelectorAll('script[type="application/ld+json"]').forEach((element) => {
        try {
          const data = JSON.parse(element.textContent || "{}");
          const items = Array.isArray(data) ? data : [data];
          for (const item of items) {
            if (!item || typeof item !== "object") continue;
            if (typeof item.name === "string") candidates.push(cleanTitle(item.name));
            if (typeof item.headline === "string") candidates.push(cleanTitle(item.headline));
            if (typeof item.datePublished === "string" && !year) year = validYear(item.datePublished);
          }
        } catch (error) {
        }
      });
    } catch (error) {
    }
    candidates.push(cleanTitle(document.title || ""));
    const pageTitle = candidates.find((text) => text && !/^(?:prime video|amazon prime video|home)$/i.test(text)) || "";
    let season = "";
    let episode = "";
    for (const text of candidates) {
      const numbers = find(text);
      if (numbers.episode) {
        season = numbers.season;
        episode = numbers.episode;
        break;
      }
    }
    if (episode && !season) season = "01";
    if (!year) year = validYear(pageTitle);
    const isEpisodic = Boolean(episode);
    const episodeLabel = isEpisodic && season && episode ? "S" + pad(season) + "E" + pad(episode) : "";
    const segments = pageTitle.split(/\s*[|•–—]\s*/).map(clean).filter(Boolean);
    const showTitle = segments.length ? segments[0] : "";
    const episodeTitle = isEpisodic
      ? segments.filter((part) => !/\b(?:S\d{1,3}E\d{1,4}|Season|Episode)\b/i.test(part)).slice(1).join(": ")
      : "";
    return {
      isEpisodic,
      provider: "prime-video",
      season: season ? pad(season) : "",
      episode: episode ? pad(episode) : "",
      episodeLabel,
      showTitle,
      episodeTitle,
      year: isEpisodic ? "" : year,
      displayTitle: isEpisodic && showTitle && episodeTitle
        ? clean([showTitle, episodeLabel, episodeTitle].join(" "))
        : pageTitle
    };
  }

  async function pageMeta(tab) {
    try {
      const results = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        world: "MAIN",
        func: readPrimeVideoMetaInPage
      });
      for (const item of results || []) {
        if (item && item.result && (item.result.episodeLabel || item.result.displayTitle)) return item.result;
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
    if (!tab || !isPrimeUrl(tab.url)) {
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
        setStatus(tr("prime.noTitle", "no Prime Video ID found"), true);
        return;
      }
      if (!cfg.server_url) {
        setStatus(tr("prime.serverNotConfigured", "server not configured"), true);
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
            service: "AMZN",
            title,
            wanted,
            display_title: meta.displayTitle || "",
            audio_langs: langCodes(cfg.select_audio).join(","),
            subtitle_langs: langCodes(cfg.select_subtitle).join(","),
            quality: qualityFromSelection(cfg.select_video),
            remote: true,
            local_proxy: true
          },
          meta: {
            title: String((tab && tab.title) || "Prime Video"),
            provider: meta.provider || "prime-video",
            is_episodic: Boolean(meta.isEpisodic),
            show_title: meta.showTitle || "",
            episode_title: meta.episodeTitle || "",
            year: meta.year || "",
            season: meta.season,
            episode: meta.episode,
            wanted,
            pageUrl: String((tab && tab.url) || "")
          }
        })
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) {
        setStatus(
          tr("prime.errorPrefix", "error: {error}", { error: result.error || "HTTP " + response.status }),
          true
        );
        return;
      }
      setStatus(tr("prime.sent", "sent"), false);
    } catch (error) {
      setStatus(
        tr("prime.offlinePermission", "offline or no permission: {error}", {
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

  window.__crisperfxPrime = { isPrimeUrl, titleIdFromUrl, langCodes, qualityFromSelection };

  document.addEventListener("DOMContentLoaded", init);
})();
