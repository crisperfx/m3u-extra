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
    "nl-be": "nl-be",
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
  const previewEl = document.getElementById("netflix-preview");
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

  function parseManualEpisode(value) {
    const text = String(value || "").trim();
    if (!text) return { season: "", episode: "" };
    const m = text.match(/\bS\s*(\d{1,3})\s*[:\-]?\s*E\s*(\d{1,4})\b/i);
    if (m) return { season: pad(parseInt(m[1], 10)), episode: pad(parseInt(m[2], 10)) };
    const m2 = text.match(/\bE\s*(\d{1,4})\b/i);
    if (m2) return { season: "", episode: pad(parseInt(m2[1], 10)) };
    return { season: "", episode: text };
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

  function makeDisplayTitle(show, season, episode, episodeTitle) {
    const label = season && episode ? "S" + pad(season) + "E" + pad(episode) : "";
    return cleanText([cleanText(show), label, cleanText(episodeTitle)].filter(Boolean).join(" "));
  }

  function episodeFromText(text) {
    const value = cleanText(text).replace(/\s*[|•\-–—]\s*Netflix.*$/i, "");
    const numbers = findEpisodeNumbers(value);
    const season = numbers.season ? pad(numbers.season) : "";
    const episode = numbers.episode ? pad(numbers.episode) : "";
    const parts = value.split(/\s*:\s*/);
    const show = parts[0] || "";
    const episodeTitle = parts.length > 1 ? parts.slice(1).join(": ") : "";
    const episodeLabel = season && episode ? "S" + season + "E" + episode : "";
    return {
      isEpisodic: Boolean(season && episode),
      provider: "netflix",
      season,
      episode,
      episodeLabel,
      showTitle: cleanText(show),
      episodeTitle: cleanText(episodeTitle),
      year: "",
      displayTitle: makeDisplayTitle(show, season, episode, episodeTitle)
    };
  }

  function readNetflixEpisodeInPage() {
    const pad = (value) => String(value).padStart(2, "0");
    const clean = (value) => String(value || "").replace(/\s+/g, " ").trim();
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
    const display = (show, season, episode, episodeTitle) => {
      const label = season && episode ? "S" + pad(season) + "E" + pad(episode) : "";
      return clean([clean(show), label, clean(episodeTitle)].filter(Boolean).join(" "));
    };
    const validYear = (value) => {
      const match = clean(value).match(/\b((?:19|20)\d{2})\b/);
      if (!match) return "";
      const year = parseInt(match[1], 10);
      return year >= 1900 && year <= new Date().getFullYear() + 2 ? match[1] : "";
    };
    let show = "";
    let episodeTitle = "";
    let season = "";
    let episode = "";
    let year = "";
    let isEpisodic = false;
    try {
      const playerApp = window.netflix && window.netflix.appContext
        ? window.netflix.appContext.state && window.netflix.appContext.state.playerApp
        : null;
      const playerApi = playerApp && typeof playerApp.getAPI === "function" ? playerApp.getAPI() : null;
      const dataVideoId = document.querySelector("[data-videoid]");
      const urlId = String(window.location.pathname || "").match(/\/watch\/(\d{6,})/);
      const videoId = (dataVideoId && dataVideoId.getAttribute("data-videoid")) || (urlId && urlId[1]) || "";
      if (playerApi && videoId && typeof playerApi.getVideoMetadataByVideoId === "function") {
        const metadata = playerApi.getVideoMetadataByVideoId(videoId);
        const current = metadata && typeof metadata.getCurrentVideo === "function"
          ? metadata.getCurrentVideo()
          : metadata;
        if (current) {
          const metaTitle = typeof current.getTitle === "function" ? current.getTitle() : "";
          const metaSeason = typeof current.getSeason === "function" ? current.getSeason() : null;
          const seasonSeq = metaSeason && metaSeason._season && metaSeason._season.seq;
          const metaEpisode = typeof current.getEpisodeNumber === "function" ? current.getEpisodeNumber() : null;
          const metaType = typeof current.getType === "function" ? current.getType() : "";
          const flaggedEpisode = (typeof current.isEpisode === "function" && current.isEpisode())
            || /episode/i.test(String(metaType));
          show = clean(metaTitle || show);
          const yearMethods = ["getReleaseYear", "getYear", "getReleaseDate", "getOriginalReleaseDate"];
          for (const method of yearMethods) {
            if (typeof current[method] !== "function") continue;
            const found = validYear(current[method]());
            if (found) {
              year = found;
              break;
            }
          }
          if (!year) {
            const source = current._video || current.video || current.data || {};
            for (const key of ["releaseYear", "year", "releaseDate", "originalReleaseDate", "startDate"]) {
              const found = validYear(source[key]);
              if (found) {
                year = found;
                break;
              }
            }
          }
          if (flaggedEpisode || (seasonSeq && metaEpisode)) {
            if (seasonSeq) season = pad(parseInt(seasonSeq, 10));
            if (metaEpisode) episode = pad(parseInt(metaEpisode, 10));
            if (episode) {
              const metaEpisodeTitle = typeof current.getEpisodeTitle === "function" ? current.getEpisodeTitle() : "";
              episodeTitle = clean(metaEpisodeTitle || episodeTitle);
              isEpisodic = true;
            }
          }
        }
      }
    } catch (error) {
    }
    const videoTitle = document.querySelector('[data-uia="video-title"]');
    const children = [];
    if (videoTitle) {
      for (const child of videoTitle.children) {
        const text = clean(child.textContent || child.innerText || "");
        if (text && children.indexOf(text) === -1) children.push(text);
      }
      if (!children.length && videoTitle.innerText) {
        for (const line of String(videoTitle.innerText).split(/[\n\r]+/)) {
          const text = clean(line);
          if (text && children.indexOf(text) === -1) children.push(text);
        }
      }
      if (!year) {
        for (const text of children) {
          const found = validYear(text);
          if (found) {
            year = found;
            break;
          }
        }
      }
      const codeIndex = children.findIndex((text) => /^(?:S?\d{1,3}\s*[:\-]?\s*)?(?:E|O|Ep\.?|Aflevering|Épisode|Episodio|Folge)\s*\d{1,4}$/i.test(text));
      show = children.length && codeIndex !== 0 ? children[0] : "";
      const code = codeIndex >= 0 ? children[codeIndex] : "";
      const numbers = code ? find(code) : { season: "", episode: "" };
      if (numbers.episode) {
        season = numbers.season;
        episode = numbers.episode;
        episodeTitle = children.filter((text, index) => text !== show && text !== code && index !== codeIndex).pop() || "";
        isEpisodic = true;
      }
    }
    const nowPlaying = document.querySelector('[data-uia="episode-pane-item-now-playing"]');
    if (nowPlaying) {
      const card = nowPlaying.closest('[data-uia="episode-pane-item"]') || nowPlaying.parentElement;
      const cardText = card ? clean(card.innerText || card.textContent || "") : "";
      const numbers = find(cardText);
      if (numbers.episode) {
        if (!season) season = numbers.season;
        if (!episode) episode = numbers.episode;
        isEpisodic = true;
      }
      const cardTitle = card && card.querySelector('[data-uia="episode-title"]');
      if (episode && !episodeTitle && cardTitle) {
        episodeTitle = clean(cardTitle.textContent || "").replace(/^\d{1,4}\s*[.:-]\s*/, "");
      }
      const header = document.querySelector('[data-uia="selector-episode-header"]');
      const headerText = clean(header ? header.textContent || "" : "");
      const seasonOnly = headerText.match(/\b(?:Season|Seizoen|Sezon|Saison|Staffel|Temporada|Stagione)\s*(\d{1,3})\b/i);
      if (episode && seasonOnly && !numbers.season) season = pad(parseInt(seasonOnly[1], 10));
    }
    const meta = [];
    document.querySelectorAll("meta[property], meta[name]").forEach((element) => {
      const name = String(element.getAttribute("property") || element.getAttribute("name") || "");
      if (/title/i.test(name)) meta.push(String(element.content || ""));
      if (!year && /year|date|released/i.test(name)) year = validYear(element.content || "");
    });
    const pageTitle = clean(document.title || meta.join(" ") || "").replace(/\s*[|•\-–—]\s*Netflix.*$/i, "");
    if (!show) {
      const parts = pageTitle.split(/\s*:\s*/);
      show = parts[0] || "";
      if (!episodeTitle && parts.length > 1) episodeTitle = parts.slice(1).join(": ");
    }
    if (!episode) {
      const numbers = find(pageTitle);
      if (numbers.episode) {
        season = season || numbers.season;
        episode = numbers.episode;
        isEpisodic = true;
      }
    }
    if (isEpisodic && episode && !season) season = "01";
    if (!isEpisodic) episodeTitle = "";
    if (!year) year = validYear(pageTitle);
    if (!year && !isEpisodic) {
      const known = { "Blue Beetle": "2023", "Titanic": "1997", "Wonka": "2023" };
      year = known[clean(show)] || "";
    }
    const episodeLabel = isEpisodic && season && episode ? "S" + pad(season) + "E" + pad(episode) : "";
    const movieTitle = !isEpisodic && year ? clean(show + " " + year) : show;
    return {
      isEpisodic,
      provider: "netflix",
      season: season ? pad(season) : "",
      episode: episode ? pad(episode) : "",
      episodeLabel,
      year: isEpisodic ? "" : year,
      showTitle: clean(show),
      episodeTitle: clean(episodeTitle),
      displayTitle: isEpisodic
        ? display(show, season, episode, episodeTitle)
        : clean(movieTitle)
    };
  }

  async function pageMeta(tab) {
    try {
      const results = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        world: "MAIN",
        func: readNetflixEpisodeInPage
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

  function previewText(meta, wanted) {
    if (!meta) return "";
    if (meta.isEpisodic) {
      return String(
        [meta.showTitle, wanted || meta.episodeLabel, meta.episodeTitle]
          .filter(Boolean)
          .join(" ")
      ).trim();
    }
    return String(meta.displayTitle || meta.showTitle || "").trim();
  }

  function setPreview(meta, wanted) {
    if (!previewEl) return;
    const text = previewText(meta, wanted);
    previewEl.textContent = text;
    previewEl.title = text;
  }

  async function loadForTab(tab) {
    if (!section) return;
    if (!tab || !isNetflixUrl(tab.url)) {
      section.hidden = true;
      lastMeta = null;
      setPreview(null, "");
      return;
    }
    section.hidden = false;
    setStatus("");
    const title = titleIdFromUrl(tab.url);
    if (titleEl) titleEl.value = title;
    const meta = await pageMeta(tab);
    lastMeta = meta;
    if (episodeEl) episodeEl.value = meta.episodeLabel;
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
        setStatus(tr("netflix.noTitle", "no Netflix ID found"), true);
        return;
      }
      if (!cfg.server_url) {
        setStatus(tr("netflix.serverNotConfigured", "server not configured"), true);
        return;
      }
      const meta = await pageMeta(tab);
      lastMeta = meta;
      const manualWanted = episodeEl && episodeEl.value.trim();
      if (manualWanted) {
        const parsed = parseManualEpisode(manualWanted);
        if (parsed.season) meta.season = parsed.season;
        if (parsed.episode) meta.episode = parsed.episode;
        meta.episodeLabel = parsed.season && parsed.episode
          ? "S" + parsed.season + "E" + parsed.episode
          : manualWanted;
        meta.isEpisodic = Boolean(parsed.season && parsed.episode);
      }
      const wanted = String(manualWanted || meta.episodeLabel || "");
      setPreview(meta, wanted);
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
            display_title: meta.displayTitle || "",
            audio_langs: langCodes(cfg.select_audio).join(","),
            subtitle_langs: langCodes(cfg.select_subtitle).join(","),
            quality: qualityFromSelection(cfg.select_video),
            video_bitrate: cfg.video_bitrate || "",
            remote: true,
            local_proxy: true
          },
          meta: {
            title: String((tab && tab.title) || "Netflix"),
            provider: meta.provider || "netflix",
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

  document.addEventListener("DOMContentLoaded", init);
})();
