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

  const section = document.getElementById("prime-section");
  const titleEl = document.getElementById("prime-title");
  const episodeEl = document.getElementById("prime-episode");
  const actionEl = document.getElementById("prime-unshackle");
  const statusEl = document.getElementById("prime-status");
  const previewEl = document.getElementById("prime-preview");
  let lastMeta = null;
  let lastAssignedWanted = "";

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

  function pad(value) {
    return String(value).padStart(2, "0");
  }

  function cleanText(value) {
    return String(value || "").replace(/\s+/g, " ").trim();
  }

  function findEpisodeNumbers(text) {
    const value = String(text || "");
    const patterns = [
      /\bS\s*(\d{1,3})\s*[:\-\.\s]?\s*(?:E|Ep\.?|AFL\.?|Afl\.?)\s*(\d{1,4})\b/i,
      /\bSeason\s*(\d{1,3})[\s\S]{0,300}?\b(?:Episode|Ep\.?)\s*(\d{1,4})\b/i,
      /\bSeizoen\s*(\d{1,3})[\s\S]{0,300}?\b(?:Aflevering|Afl\.?)\s*(\d{1,4})\b/i,
      /\bSaison\s*(\d{1,3})[\s\S]{0,300}?\b(?:Épisode|Episode)\s*(\d{1,4})\b/i,
      /\bStaffel\s*(\d{1,3})[\s\S]{0,300}?\bFolge\s*(\d{1,4})\b/i,
      /\bTemporada\s*(\d{1,3})[\s\S]{0,300}?\bEpisodio\s*(\d{1,4})\b/i,
      /\bStagione\s*(\d{1,3})[\s\S]{0,300}?\bEpisodio\s*(\d{1,4})\b/i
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
    const value = cleanText(text)
      .replace(/\s*[|·•\-–—]\s*(?:Prime Video|Amazon Prime Video|Amazon)\s*$/i, "")
      .replace(/^(?:Prime Video|Amazon Prime Video|Amazon)\s*[|:·•\-–—]\s*/i, "")
      .replace(/^(?:Watch|Bekijk|Regarder|Ansehen|Ver|Guarda)\s+/i, "")
      .replace(/\s+(?:bekijken|watch|regarder|ansehen|ver|guarda)\s*$/i, "")
      .trim();
    const seasonOnly = value.match(/^(?:Seizoen|Season|Saison|Staffel|Temporada|Stagione)\s+(.+?)\s+(?:bekijken|watch|regarder|ansehen|ver|guarda)\s+(\d{1,3})\s*$/i);
    if (seasonOnly) return cleanText(seasonOnly[1]);
    const titleSeason = value.match(/^(.+?)\s*[:\-–—]\s*(?:Season|Seizoen|Saison|Staffel|Temporada|Stagione)\s+(\d{1,3})\s*$/i);
    if (titleSeason) return cleanText(titleSeason[1]);
    return value;
  }
  function episodeFromText(text) {
    const value = cleanPrimeTitle(text);
    const numbers = findEpisodeNumbers(value);
    const season = numbers.season ? pad(numbers.season) : "";
    const episode = numbers.episode ? pad(numbers.episode) : "";
    const episodeLabel = season && episode ? "S" + season + "E" + episode : (episode ? "E" + episode : "");
    const segments = value.split(/\s*[|·•\-–—]\s*/).map(cleanText).filter(Boolean);
    let showTitle = segments.length ? segments[0] : value;
    showTitle = cleanPrimeTitle(showTitle);
    const episodeTitle = segments
      .filter((part) => !/\b(?:S\d{1,3}\s*E\d{1,4}|Season\s+\d|Episode\s+\d|Seizoen\s+\d|Aflevering\s+\d|Saison\s+\d|Staffel\s+\d|Folge\s+\d|Temporada\s+\d|Episodio\s+\d)\b/i.test(part))
      .slice(1)
      .join(": ");
    const displayTitle = episodeLabel && showTitle
      ? cleanText([showTitle, episodeLabel, episodeTitle].join(" "))
      : showTitle || value;
    return {
      isEpisodic: Boolean(episodeLabel),
      provider: "prime-video",
      season,
      episode,
      episodeLabel,
      showTitle,
      episodeTitle,
      year: "",
      displayTitle
    };
  }
  async function readPrimeVideoMetaInPage(expectedId) {
    const pad = (value) => String(parseInt(value, 10) || "").padStart(2, "0");
    const clean = (value) => String(value || "").replace(/\s+/g, " ").trim();
    const cleanTitle = (value) => {
      const text = clean(value)
        .replace(/\s*[|·•\-–—]\s*(?:Prime Video|Amazon Prime Video|Amazon)\s*$/i, "")
        .replace(/^(?:Prime Video|Amazon Prime Video|Amazon)\s*[|:·•\-–—]\s*/i, "")
        .replace(/^(?:Watch|Bekijk|Regarder|Ansehen|Ver|Guarda)\s+/i, "")
        .replace(/\s+(?:bekijken|watch|regarder|ansehen|ver|guarda)\s*$/i, "")
        .trim();
      const seasonOnly = text.match(/^(?:Seizoen|Season|Saison|Staffel|Temporada|Stagione)\s+(.+?)\s+(?:bekijken|watch|regarder|ansehen|ver|guarda)\s+(\d{1,3})\s*$/i);
      if (seasonOnly) return clean(seasonOnly[1]);
      const titleSeason = text.match(/^(.+?)\s*[:\-–—]\s*(?:Season|Seizoen|Saison|Staffel|Temporada|Stagione)\s+(\d{1,3})\s*$/i);
      if (titleSeason) return clean(titleSeason[1]);
      return text;
    };
    const textFrom = (el) => clean(el && (el.textContent || el.innerText || (el.getAttribute && el.getAttribute("content")) || ""));
    const validYear = (value) => {
      const match = clean(value).match(/\b((?:19|20)\d{2})\b/);
      if (!match) return "";
      const year = parseInt(match[1], 10);
      return year >= 1900 && year <= new Date().getFullYear() + 2 ? match[1] : "";
    };
    const findNumbers = (text) => {
      const value = String(text || "");
      const patterns = [
        /\bS\s*(\d{1,3})\s*[:.\-\s]?\s*(?:E|AFL\.?|Afl\.?|Ep\.?)\s*(\d{1,4})(?!\d)/i,
        /\b(?:Season|Seizoen|Saison|Staffel|Temporada|Stagione)\s*(\d{1,3})[\s\S]{0,220}?\b(?:Episode|Aflevering|Afl\.?|Ep\.?|Épisode|Folge|Episodio)\s*(\d{1,4})(?!\d)/i,
        /\b(?:Episode|Aflevering|AFL\.?|Afl\.?|Ep\.?)\s*(\d{1,4})(?!\d)/i
      ];
      for (const pattern of patterns) {
        const match = value.match(pattern);
        if (match && match[2] != null) {
          return { season: pad(parseInt(match[1], 10)), episode: pad(parseInt(match[2], 10)) };
        }
        if (match && patterns.indexOf(pattern) < 2) {
          return { season: "", episode: pad(parseInt(match[1], 10)) };
        }
      }
      return { season: "", episode: "" };
    };
    const findSeasonOnly = (text) => {
      const match = String(text || "").match(/\b(?:Season|Seizoen|Saison|Staffel|Temporada|Stagione)\s*(\d{1,3})\b/i);
      return match ? pad(parseInt(match[1], 10)) : "";
    };
    const baseOf = (gti) => {
      const value = clean(gti);
      const match = value.match(/^amzn1\.dv\.gti\.([a-z0-9-]+)$/i);
      return (match ? match[1] : value.replace(/[^A-Za-z0-9]/g, "")).toUpperCase();
    };
    const labelEpisode = (label) => {
      const found = findNumbers(label);
      return found.episode || "";
    };
    const episodeName = (title, show) => {
      const value = clean(title);
      const base = clean(show);
      if (base && value.toLowerCase().startsWith(base.toLowerCase() + " - ")) {
        return clean(value.slice(base.length + 3));
      }
      return value;
    };
    const resultOf = (item, season, episode, show, epTitle, year, isMovie) => {
      const s = season ? pad(season) : "";
      const e = episode ? pad(episode) : "";
      const isEpisodic = !isMovie && Boolean(e || s);
      const label = isEpisodic
        ? (s && e ? "S" + s + "E" + e : (e ? "E" + e : "S" + s))
        : "";
      const base = cleanTitle(show || "");
      const movieTitle = year && base && !new RegExp("\\b" + year + "\\b").test(base)
        ? clean(base + " (" + year + ")")
        : base;
      return {
        isEpisodic,
        provider: "prime-video",
        season: isEpisodic ? s : "",
        episode: isEpisodic ? e : "",
        episodeLabel: label,
        showTitle: base,
        episodeTitle: clean(epTitle),
        year: isMovie ? year : "",
        displayTitle: isEpisodic && base
          ? clean([base, label, clean(epTitle)].filter(Boolean).join(" "))
          : movieTitle
      };
    };

    let showTitle = "";
    let episodeTitle = "";
    let season = "";
    let episode = "";
    let year = "";
    let movieDetected = false;
    let seriesDetected = false;

    const h1 = document.querySelector('[data-automation-id="title"], h1[data-automation-id="title"], #dv-action-box h1, h1');
    if (h1) showTitle = cleanTitle(textFrom(h1));
    const epTitleEl = document.querySelector('[data-automation-id="ep-title"], [data-automation-id="episode-title"]');
    if (epTitleEl) episodeTitle = cleanTitle(textFrom(epTitleEl));

    // Explicit titleType on the page is authoritative for movie vs series.
    const titleTypeInputs = Array.from(document.querySelectorAll('input[name="titleType"]')).slice(0, 20);
    for (const input of titleTypeInputs) {
      const value = String(input.getAttribute("value") || "").toLowerCase();
      if (value === "movie" || value === "feature") movieDetected = true;
      if (value === "season" || value === "episode" || value === "tv") seriesDetected = true;
    }
    const ogTypeEl = document.querySelector('meta[property="og:type"]');
    const ogType = String((ogTypeEl && ogTypeEl.getAttribute("content")) || "").toLowerCase();
    if (ogType.indexOf("movie") >= 0) movieDetected = true;
    if (ogType.indexOf("tv") >= 0 || ogType.indexOf("episode") >= 0) seriesDetected = true;

    // Prime's movie release-year badge: <span role="img" aria-label="Uitgebracht in 2018" data-automation-id="release-year-badge">2018</span>.
    const releaseBadges = Array.from(
      document.querySelectorAll('[data-automation-id="release-year-badge"], [data-automation-id="release-year"], [data-testid="dp-atf-badges"]')
    ).slice(0, 10);
    for (const badge of releaseBadges) {
      if (!badge || typeof badge.getAttribute !== "function") continue;
      const found = validYear(textFrom(badge)) || validYear(badge.getAttribute("aria-label") || "");
      if (found) {
        year = found;
        break;
      }
    }

    const badgeSeasonCount = document.querySelector('[data-automation-id="release-year-badge"], [data-testid="dp-atf-badges"]');
    if (badgeSeasonCount && /\b\d{1,3}\s*(?:seizoenen|seasons|saisons|staffeln)\b/i.test(textFrom(badgeSeasonCount))) {
      seriesDetected = true;
    }

    // Selected season from Prime's season dropdown.
    const seasonSelector = document.querySelector('[data-testid="dp-season-selector"], [data-automation-id="season-dropdown"]');
    if (seasonSelector) {
      seriesDetected = true;
      const ariaLabel = seasonSelector.querySelector('[aria-label]') || seasonSelector;
      const labelText = textFrom(seasonSelector.querySelector('label')) || textFrom(seasonSelector);
      season = findSeasonOnly((ariaLabel.getAttribute ? ariaLabel.getAttribute("aria-label") : "") || "") || findSeasonOnly(labelText) || season;
    }

    // ATF resume/play button is authoritative: "S7 AFL.2hervatten", "Aflevering 2 downloaden".
    const atf = document.querySelector('[data-testid="atf-component-next-gen"], .DVWebNode-detail-atf-wrapper');
    let atfEpisode = "";
    if (atf) {
      const playButton = atf.querySelector('[data-testid="dp-atf-play-button"], [data-automation-id="dp-atf-play-button"]');
      const playText = clean((playButton && (playButton.textContent || playButton.innerText || "")) + " " + (playButton && (playButton.getAttribute("aria-label") || "")));
      const downloadButton = atf.querySelector('[data-testid^="download-button"], [data-automation-id^="download-button"]');
      const downloadText = clean((downloadButton && (downloadButton.getAttribute("aria-label") || "")) + " " + (downloadButton && (downloadButton.textContent || "")));
      const atfCandidates = [playText, downloadText].filter(Boolean);
      for (const candidate of atfCandidates) {
        const numbers = findNumbers(candidate);
        if (numbers.season || numbers.episode) {
          if (numbers.season) season = numbers.season;
          if (numbers.episode) {
            episode = numbers.episode;
            atfEpisode = numbers.episode;
          }
          seriesDetected = true;
          break;
        }
      }
    }

    // Episode cards are a fallback only; ATF resume/play never loses to "Aflevering 1" in the list.
    if (!atfEpisode) {
      const episodeNodes = Array.from(document.querySelectorAll('[data-automation-id*="episode"], [data-testid*="episode"], [id*="av-ep-episode"], [aria-label*="AFL"], [aria-label*="Aflevering"], [aria-label*="Episode"]')).slice(0, 250);
      const scored = [];
      for (const el of episodeNodes) {
        const label = clean((el.getAttribute && (el.getAttribute("aria-label") || el.getAttribute("title"))) || "");
        const text = clean(el.textContent || "");
        const hay = (label + " " + text).trim();
        const numbers = findNumbers(hay);
        if (!numbers.episode) continue;
        if (season && numbers.season && numbers.season !== season) continue;
        let score = 0;
        const cls = String(el.className || "");
        if (/selected|active|current|playing/i.test(cls) || el.getAttribute("aria-selected") === "true" || el.getAttribute("aria-current") === "true") score += 10;
        if (/hervat|resume|continue/i.test(hay)) score += 8;
        if (el.querySelector && el.querySelector('[data-testid*="progress"], [role="progressbar"], progress')) score += 4;
        if (numbers.season) score += 2;
        scored.push({ season: numbers.season || season, episode: numbers.episode, score });
      }
      scored.sort((a, b) => b.score - a.score || (parseInt(a.episode, 10) - parseInt(b.episode, 10)));
      const bestEpisode = scored[0];
      if (bestEpisode && bestEpisode.score > 0) {
        season = bestEpisode.season || season;
        episode = bestEpisode.episode;
        seriesDetected = true;
      }
    }

    // JSON-LD for structured episode metadata.
    document.querySelectorAll('script[type="application/ld+json"]').forEach((element) => {
      try {
        const data = JSON.parse(element.textContent || "{}");
        const items = Array.isArray(data) ? data : [data];
        for (const item of items) {
          if (!item || typeof item !== "object") continue;
          const itemType = String(item["@type"] || "").toLowerCase();
          if (itemType.indexOf("movie") >= 0) movieDetected = true;
          if (itemType.indexOf("episode") >= 0 || itemType.indexOf("series") >= 0 || item.partOfSeason) seriesDetected = true;
          if (!episode && typeof item.episodeNumber !== "undefined") episode = pad(parseInt(item.episodeNumber, 10));
          if (!season && item.partOfSeason && typeof item.partOfSeason.seasonNumber !== "undefined") season = pad(parseInt(item.partOfSeason.seasonNumber, 10));
          if (!season && typeof item.seasonNumber !== "undefined") season = pad(parseInt(item.seasonNumber, 10));
          if (!showTitle && item.partOfSeries && typeof item.partOfSeries.name === "string") showTitle = cleanTitle(item.partOfSeries.name);
          if (!year && typeof item.datePublished === "string") year = validYear(item.datePublished);
        }
      } catch (error) {
      }
    });

    // Embedded script JSON for seasonNumber/titleType on season detail pages.
    const scripts = Array.from(document.querySelectorAll('script:not([src])')).slice(0, 120);
    for (const el of scripts) {
      const raw = String(el.textContent || "");
      if (!raw || raw.length < 20 || raw.length > 1500000) continue;
      if (raw.indexOf("seasonNumber") === -1 && raw.indexOf("titleType") === -1 && raw.indexOf("parentTitle") === -1) continue;
      const typeMatch = raw.match(/"titleType"\s*:\s*"(season|episode|movie)"/i);
      const seasonMatch = raw.match(/"seasonNumber"\s*:\s*(\d{1,3})/);
      const parentMatch = raw.match(/"parentTitle"\s*:\s*"([^"]{1,200})"/);
      if (typeMatch && /movie/i.test(typeMatch[1])) movieDetected = true;
      if (typeMatch && /season|episode/i.test(typeMatch[1])) seriesDetected = true;
      if (!movieDetected && seasonMatch) {
        if (!season) season = pad(parseInt(seasonMatch[1], 10));
        seriesDetected = true;
      }
      if (!showTitle && parentMatch) showTitle = cleanTitle(parentMatch[1].replace(/\\u0026/g, "&").replace(/\\"/g, '"'));
    }

    // Meta tags / document title for title + year only (not to invent a season).
    const candidates = [];
    document.querySelectorAll('meta[property], meta[name]').forEach((element) => {
      const name = String(element.getAttribute("property") || element.getAttribute("name") || "");
      if (/title/i.test(name)) candidates.push(cleanTitle(element.getAttribute("content") || ""));
      if (!year && /year|date|released/i.test(name)) year = validYear(element.getAttribute("content") || "");
    });
    const pageTitle = clean(document.title || "");
    candidates.push(pageTitle);
    if (!showTitle) {
      showTitle = candidates.find((text) => text && !/^(?:prime video|amazon prime video|home)$/i.test(text)) || "";
    }
    if (!year) year = validYear(pageTitle);

    if (movieDetected) {
      season = "";
      episode = "";
    } else if (!episode && !seriesDetected) {
      // No explicit series signal: leave the episode field empty, never assume S01.
      season = "";
      episode = "";
    }

    const domMeta = resultOf(
      { isEpisodic: Boolean(episode || (!movieDetected && season)) },
      season,
      episode,
      showTitle || pageTitle,
      episodeTitle,
      year,
      movieDetected
    );

    // Prime's own getDetailPage / playback API responses captured by the page hook.
    const store = (typeof window !== "undefined" && window.__crisperfxPrimeMeta) || {};
    const wantedId = clean(expectedId || "");
    const byId = store.byTitleId || {};
    const detailRecord =
      (wantedId && byId[wantedId.toUpperCase()]) ||
      (store.latest && (!wantedId || clean(store.latest.titleId).toUpperCase() === wantedId.toUpperCase()) ? store.latest : null) ||
      null;
    const playing = store.playing && Date.now() - Number(store.playing.updatedAt || 0) < 15 * 60 * 1000
      ? store.playing
      : null;
    const sameShow = (record) => {
      if (!record || !record.showTitle || !domMeta.showTitle) return true;
      const a = clean(record.showTitle).toLowerCase();
      const b = clean(domMeta.showTitle).toLowerCase();
      return a === b || a.indexOf(b) >= 0 || b.indexOf(a) >= 0;
    };
    const exactOf = (record) =>
      record && record.episodeLabel && record.episodeLabel.indexOf("E") >= 0 ? record : null;
    const apiRecord = exactOf(playing && sameShow(playing) ? playing : null) ||
      exactOf(detailRecord && sameShow(detailRecord) ? detailRecord : null);

    if (apiRecord) {
      const merged = resultOf(
        null,
        apiRecord.season || domMeta.season,
        apiRecord.episode || domMeta.episode,
        apiRecord.showTitle || domMeta.showTitle,
        apiRecord.episodeTitle || domMeta.episodeTitle,
        apiRecord.year || domMeta.year,
        Boolean(detailRecord && !detailRecord.isEpisodic && !apiRecord.episode) || (movieDetected && !apiRecord.episode)
      );
      if (merged.episodeLabel && merged.episodeLabel.indexOf("E") >= 0) return merged;
    }

    // Same-origin fallback when DOM only exposed the season selector (e.g. "Nordin S01").
    if (wantedId && typeof fetch === "function" && (!domMeta.episode || domMeta.episodeLabel.indexOf("E") < 0)) {
      try {
        const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), 4500) : null;
        const endpointUrl = "/gp/video/api/getDetailPage?titleID=" + encodeURIComponent(wantedId) +
          "&isElcano=1&sections=Atf&sections=Btf";
        const response = await fetch(endpointUrl, {
          headers: { Accept: "application/json" },
          credentials: "same-origin",
          signal: controller ? controller.signal : undefined
        });
        if (timer) clearTimeout(timer);
        if (response.ok) {
          const json = await response.json();
          const widgets = json && json.widgets;
          if (widgets) {
            const pageContext = widgets.pageContext || {};
            const details = (widgets.productDetails && widgets.productDetails.detail) ||
              (widgets.header && widgets.header.detail) || {};
            const self = widgets.self || {};
            const titleType = clean(details.titleType || pageContext.subPageType || self.titleType || "").toLowerCase();
            const isMovie = /\b(?:movie|feature|event)\b/i.test(titleType);
            const apiSeason = details.seasonNumber ? pad(details.seasonNumber) : domMeta.season;
            const apiYear = validYear(details.releaseYear) || domMeta.year;
            const apiShow = clean(details.parentTitle || "") ||
              clean(details.title || "").replace(/\s*[|·•\-–—]\s*(?:Seizoen|Season|Saison|Staffel)\s+\d{1,3}\s*$/i, "") ||
              domMeta.showTitle;
            const episodes = (widgets.episodeList && widgets.episodeList.episodes) || [];
            const episodeMap = {};
            for (const entry of episodes) {
              const d = entry.detail || {};
              const s = entry.self || {};
              const num = pad(s.sequenceNumber || "");
              const item = {
                season: apiSeason,
                episode: num,
                episodeTitle: episodeName(d.title, apiShow)
              };
              if (num) {
                episodeMap[clean(s.compactGTI || "").toUpperCase()] = item;
                episodeMap[clean(d.catalogId || d.gti || s.gti || "").toUpperCase()] = item;
                episodeMap[baseOf(clean(s.compactGTI || d.gti || ""))] = item;
              }
            }
            const buybox = widgets.buybox || {};
            const bestSelf = (buybox.bestSelf || {});
            const actions = buybox.action
              ? [...(buybox.action.primaryActions || []), ...(buybox.action.secondaryActions || [])]
              : [];
            let apiEpisode = "";
            let apiEpTitle = "";
            const bestCompact = clean(bestSelf.compactGTI || bestSelf.gti || "");
            const bestMatch = episodeMap[bestCompact.toUpperCase()] || episodeMap[baseOf(bestCompact)];
            if (bestMatch && bestMatch.episode) {
              apiEpisode = bestMatch.episode;
              apiEpTitle = bestMatch.episodeTitle;
            }
            const playingForShow = playing && sameShow(playing) ? playing : null;
            const playingMatch = playingForShow
              ? (episodeMap[clean(playingForShow.titleId || "").toUpperCase()] ||
                 episodeMap[baseOf(playingForShow.gti || playingForShow.titleId || "")])
              : null;
            if (playingMatch && playingMatch.episode) {
              apiEpisode = playingMatch.episode;
              apiEpTitle = playingMatch.episodeTitle;
            }
            if (!apiEpisode) {
              for (const action of actions) {
                let meta = {};
                try {
                  meta = JSON.parse(action.actionMetadata || "{}");
                } catch (error) {
                  meta = {};
                }
                const label = clean(meta.label || (action.presentation && action.presentation.primaryLabel) || "");
                const num = labelEpisode(label);
                if (num) {
                  apiEpisode = num;
                  const payload = action.payload || {};
                  const refId = (payload.playback && payload.playback.titleID) ||
                    (payload.download && payload.download.titleID) || bestCompact;
                  const refMatch = episodeMap[clean(refId).toUpperCase()] || episodeMap[baseOf(refId)];
                  apiEpTitle = (refMatch && refMatch.episodeTitle) || "";
                  break;
                }
              }
            }
            if (!isMovie && (apiEpisode || apiSeason)) {
              const merged = resultOf(
                null,
                apiSeason,
                apiEpisode,
                apiShow,
                apiEpTitle || domMeta.episodeTitle,
                "",
                false
              );
              if (merged.episodeLabel && merged.episodeLabel.indexOf("E") >= 0) return merged;
            }
            if (isMovie && apiYear) {
              return resultOf(null, "", "", apiShow, "", apiYear, true);
            }
          }
        }
      } catch (error) {
        /* fall back to DOM evidence */
      }
    }

    return domMeta;
  }

  async function pageMeta(tab) {
    try {
      const titleId = titleIdFromUrl(tab && tab.url);
      const results = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        world: "MAIN",
        func: readPrimeVideoMetaInPage,
        args: [titleId]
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

  function freshExactLabel(meta, currentValue) {
    const label = String((meta && meta.episodeLabel) || "");
    if (!/S\d{1,3}E\d{1,4}|E\d{1,4}/i.test(label)) return "";
    const current = String(currentValue || "").trim();
    const stale = !current || /^S\d{1,3}$/i.test(current) ||
      current === lastAssignedWanted || current === (lastMeta && lastMeta.episodeLabel);
    return stale ? label : "";
  }

  function applyMeta(meta) {
    lastMeta = meta;
    if (episodeEl) {
      const exact = freshExactLabel(meta, episodeEl.value);
      if (exact) {
        episodeEl.value = exact;
        lastAssignedWanted = exact;
      }
    }
    setPreview(meta, episodeEl && episodeEl.value);
    return String((episodeEl && episodeEl.value.trim()) || meta.episodeLabel || "");
  }

  async function loadForTab(tab) {
    if (!section) return;
    if (!tab || !isPrimeUrl(tab.url)) {
      section.hidden = true;
      lastMeta = null;
      lastAssignedWanted = "";
      setPreview(null, "");
      return;
    }
    section.hidden = false;
    setStatus("");
    const title = titleIdFromUrl(tab.url);
    if (titleEl) titleEl.value = title;
    const meta = await pageMeta(tab);
    if (episodeEl && !episodeEl.value) episodeEl.value = meta.episodeLabel;
    applyMeta(meta);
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
      const wanted = applyMeta(meta);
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
            video_bitrate: cfg.video_bitrate || "",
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

  window.__crisperfxPrime = { isPrimeUrl, titleIdFromUrl, langCodes, qualityFromSelection };

  document.addEventListener("DOMContentLoaded", init);
})();
