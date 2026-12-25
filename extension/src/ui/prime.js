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
  function readPrimeVideoMetaInPage() {
    const pad = (value) => String(value).padStart(2, "0");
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
    const find = (text) => {
      const value = String(text || "");
      const patterns = [
        /\bS\s*(\d{1,3})\s*[:\-.\s]?\s*(?:E|Ep\.?|AFL\.?|Afl\.?)\s*(\d{1,4})\b/i,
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
    };
    const findSeasonOnly = (text) => {
      const match = String(text || "").match(/\b(?:Season|Seizoen|Saison|Staffel|Temporada|Stagione)\s*(\d{1,3})\b/i);
      return match ? pad(parseInt(match[1], 10)) : "";
    };
    const validYear = (value) => {
      const match = clean(value).match(/\b((?:19|20)\d{2})\b/);
      if (!match) return "";
      const year = parseInt(match[1], 10);
      return year >= 1900 && year <= new Date().getFullYear() + 2 ? match[1] : "";
    };
    const textFrom = (el) => clean(el && (el.textContent || el.innerText || el.getAttribute && el.getAttribute("content") || ""));
    const candidates = [];
    let showTitle = "";
    let episodeTitle = "";
    let season = "";
    let episode = "";
    let year = "";

    const add = (value) => {
      const text = cleanTitle(value);
      if (text && candidates.indexOf(text) === -1) candidates.push(text);
    };

    try {
      const titleEl = document.querySelector('[data-automation-id="title"], h1[data-automation-id="title"], #dv-action-box h1, h1');
      if (titleEl) showTitle = cleanTitle(textFrom(titleEl));

      const epTitleEl = document.querySelector('[data-automation-id="ep-title"], [data-automation-id="episode-title"], [data-automation-id="subtitle"] [data-automation-id="ep-title"]');
      if (epTitleEl) episodeTitle = cleanTitle(textFrom(epTitleEl));

      const seasonEpisodeSelectors = [
        '[data-automation-id="episode-release-year"]',
        '[data-automation-id="subtitle"]',
        '[data-automation-id="season-episode-text"]',
        '[data-automation-id="episode-metadata"]',
        '[data-automation-id="player-metadata"]'
      ];
      for (const selector of seasonEpisodeSelectors) {
        document.querySelectorAll(selector).forEach((el) => {
          const text = clean(textFrom(el));
          if (!text) return;
          add(text);
          const numbers = find(text);
          if (!episode && numbers.episode) {
            season = numbers.season || season;
            episode = numbers.episode;
          }
          if (!season) season = findSeasonOnly(text) || season;
        });
      }

      // Selected/active episode in episode carousel/list.
      const selectedEpisode = document.querySelector('[data-automation-id*="episode"].selected, [data-automation-id*="episode"][aria-selected="true"], [class*="selected"] [data-automation-id*="episode"], [data-testid*="episode"][aria-selected="true"]');
      if (selectedEpisode) {
        const text = clean(selectedEpisode.innerText || selectedEpisode.textContent || "");
        const numbers = find(text);
        if (!episode && numbers.episode) {
          season = numbers.season || season;
          episode = numbers.episode;
        }
        if (!episodeTitle) {
          const titleNode = selectedEpisode.querySelector('[data-automation-id="ep-title"], [data-automation-id="episode-title"], [title]');
          const title = cleanTitle(textFrom(titleNode) || (titleNode && titleNode.getAttribute("title")) || "");
          if (title && !/^S\d{1,3}/i.test(title)) episodeTitle = title;
        }
      }

      if (!season) {
        const seasonDropdown = document.querySelector('[data-automation-id="season-dropdown"], [data-automation-id*="season"] [aria-label], [data-automation-id*="season"]');
        if (seasonDropdown) {
          season = findSeasonOnly(textFrom(seasonDropdown) || seasonDropdown.getAttribute("aria-label") || "") || season;
        }
      }

      document.querySelectorAll('meta[property="og:title"], meta[name="title"], meta[property="twitter:title"]').forEach((element) => {
        add(element.getAttribute("content") || "");
      });
      document.querySelectorAll('meta[property], meta[name]').forEach((element) => {
        const name = String(element.getAttribute("property") || element.getAttribute("name") || "");
        if (/title|subtitle|description/i.test(name)) add(element.getAttribute("content") || "");
        if (!year && /year|date|released/i.test(name)) year = validYear(element.getAttribute("content") || "");
      });
      document.querySelectorAll('script[type="application/ld+json"]').forEach((element) => {
        try {
          const data = JSON.parse(element.textContent || "{}");
          const items = Array.isArray(data) ? data : [data];
          for (const item of items) {
            if (!item || typeof item !== "object") continue;
            if (typeof item.name === "string") add(item.name);
            if (typeof item.headline === "string") add(item.headline);
            if (typeof item.episodeNumber !== "undefined" && !episode) episode = pad(parseInt(item.episodeNumber, 10));
            if (item.partOfSeason && typeof item.partOfSeason === "object" && typeof item.partOfSeason.seasonNumber !== "undefined" && !season) {
              season = pad(parseInt(item.partOfSeason.seasonNumber, 10));
            }
            if (typeof item.seasonNumber !== "undefined" && !season) season = pad(parseInt(item.seasonNumber, 10));
            if (item.partOfSeries && typeof item.partOfSeries === "object" && typeof item.partOfSeries.name === "string" && !showTitle) {
              showTitle = cleanTitle(item.partOfSeries.name);
            }
            if (typeof item.datePublished === "string" && !year) year = validYear(item.datePublished);
          }
        } catch (error) {
        }
      });
    } catch (error) {
    }
    // Prime often embeds season/episode metadata in inline scripts (not JSON-LD).
    try {
      const scripts = Array.from(document.querySelectorAll('script:not([src])')).slice(0, 120);
      for (const el of scripts) {
        const raw = String(el.textContent || "");
        if (!raw || raw.length < 20 || raw.length > 1500000) continue;
        if (raw.indexOf("seasonNumber") === -1 && raw.indexOf("episodeNumber") === -1 && raw.indexOf("parentTitle") === -1) continue;

        // parentTitle + seasonNumber (season detail page)
        if (!showTitle) {
          const parentMatch = raw.match(/"parentTitle"\s*:\s*"([^"]{1,200})"/);
          const typeMatch = raw.match(/"titleType"\s*:\s*"(season|episode|movie)"/i);
          const seasonMatch = raw.match(/"seasonNumber"\s*:\s*(\d{1,3})/);
          if (parentMatch) {
            const parent = cleanTitle(parentMatch[1].replace(/\\u0026/g, "&").replace(/\\"/g, '"'));
            if (parent) showTitle = parent;
          }
          if (!season && seasonMatch) season = pad(parseInt(seasonMatch[1], 10));
          if (typeMatch && /movie/i.test(typeMatch[1])) {
            // keep as movie; do not force episodic
          }
        } else if (!season) {
          const seasonMatch = raw.match(/"seasonNumber"\s*:\s*(\d{1,3})/);
          if (seasonMatch) season = pad(parseInt(seasonMatch[1], 10));
        }

        // Selected/current episode hints in embedded state (best-effort).
        if (!episode) {
          const selectedBlock = raw.match(/"selectedEpisode"[\s\S]{0,400}?"episodeNumber"\s*:\s*(\d{1,4})[\s\S]{0,120}?"seasonNumber"\s*:\s*(\d{1,3})/i)
            || raw.match(/"currentEpisode"[\s\S]{0,400}?"episodeNumber"\s*:\s*(\d{1,4})[\s\S]{0,120}?"seasonNumber"\s*:\s*(\d{1,3})/i);
          if (selectedBlock) {
            episode = pad(parseInt(selectedBlock[1], 10));
            if (!season) season = pad(parseInt(selectedBlock[2], 10));
          }
        }

        // Episode title for a known episode number on the page (only when we already know episode).
        if (episode && !episodeTitle) {
          const epNum = String(parseInt(episode, 10));
          const epTitleMatch = raw.match(new RegExp('"title"\\s*:\\s*"([^"]{1,200})"[\\s\\S]{0,220}?"episodeNumber"\\s*:\\s*' + epNum + '\\b'))
            || raw.match(new RegExp('"episodeNumber"\\s*:\\s*' + epNum + '\\b[\\s\\S]{0,220}?"title"\\s*:\\s*"([^"]{1,200})"'));
          if (epTitleMatch) {
            const t = cleanTitle(epTitleMatch[1].replace(/\\u0026/g, "&").replace(/\\"/g, '"'));
            if (t && !/^S\d{1,3}/i.test(t) && t !== showTitle) episodeTitle = t;
          }
        }
      }
    } catch (error) {
    }

    // Season selector (Prime detail pages).
    if (!season) {
      try {
        const seasonSelectors = [
          '[data-testid="dp-season-selector"]',
          '[data-automation-id="season-dropdown"]',
          '[data-automation-id*="season-selector"]',
          '[aria-label*="Seizoen"]',
          '[aria-label*="Season"]'
        ];
        for (const selector of seasonSelectors) {
          const el = document.querySelector(selector);
          if (!el) continue;
          const found = findSeasonOnly(textFrom(el) || el.getAttribute("aria-label") || el.getAttribute("title") || "");
          if (found) { season = found; break; }
        }
      } catch (error) {
      }
    }

    // Episode cards/list items: aria-labels like "S1 AFL.1 ..." / "Seizoen 1 Aflevering 2".
    if (!episode) {
      try {
        const episodeNodes = Array.from(document.querySelectorAll('[data-automation-id*="episode"], [data-testid*="episode"], [id*="av-ep-episode"], [aria-label*="AFL"], [aria-label*="Aflevering"], [aria-label*="Episode"]')).slice(0, 200);
        const scored = [];
        for (const el of episodeNodes) {
          const label = clean((el.getAttribute && (el.getAttribute("aria-label") || el.getAttribute("title"))) || "");
          const text = clean(el.textContent || "");
          const hay = (label + " " + text).trim();
          const numbers = find(hay);
          if (!numbers.episode) continue;
          let score = 0;
          const cls = String(el.className || "");
          const selected = /selected|active|current|playing/i.test(cls) || el.getAttribute("aria-selected") === "true" || el.getAttribute("aria-current") === "true";
          const resume = /hervat|resume|continue|playing|afspelen/i.test(hay);
          if (selected) score += 10;
          if (resume) score += 8;
          if (el.querySelector && el.querySelector('[data-testid*="progress"], [role="progressbar"], progress')) score += 4;
          scored.push({ season: numbers.season || season, episode: numbers.episode, score, hay, label });
        }
        scored.sort((a, b) => b.score - a.score || (parseInt(a.season || "999", 10) - parseInt(b.season || "999", 10)) || (parseInt(a.episode, 10) - parseInt(b.episode, 10)));
        const best = scored[0];
        if (best && (best.score > 0 || scored.length === 1)) {
          season = best.season || season;
          episode = best.episode;
        }
      } catch (error) {
      }
    }

    add(document.title || "");

    const pageTitle = candidates.find((text) => text && !/^(?:prime video|amazon prime video|home)$/i.test(text)) || "";
    if (!showTitle) showTitle = pageTitle;

    for (const text of candidates) {
      const numbers = find(text);
      if (numbers.episode) {
        season = numbers.season || season;
        episode = numbers.episode;
        break;
      }
    }
    if (!season) {
      for (const text of candidates) {
        const found = findSeasonOnly(text);
        if (found) { season = found; break; }
      }
    }

    // Fallback: visible body text can contain "Season 3 Episode 2" on detail pages.
    if (!episode) {
      try {
        const bodyText = clean(document.body ? (document.body.innerText || "") : "").slice(0, 8000);
        const numbers = find(bodyText);
        if (numbers.episode) {
          season = numbers.season || season;
          episode = numbers.episode;
        }
        if (!season) season = findSeasonOnly(bodyText) || season;
      } catch (error) {
      }
    }

    // Season-only pages (Prime series/season detail) should still expose season.
    if (!season) {
      const seasonFromTitle = (pageTitle || "").match(/\b(?:Season|Seizoen|Saison|Staffel|Temporada|Stagione)\s*(\d{1,3})\b/i);
      if (seasonFromTitle) season = pad(parseInt(seasonFromTitle[1], 10));
    }
    if (episode && !season) season = "01";
    if (!year) year = validYear(pageTitle);

    const hasSeasonOnly = Boolean(season && !episode);
    const isEpisodic = Boolean(episode || hasSeasonOnly);
    const episodeLabel = episode
      ? (season ? "S" + pad(season) + "E" + pad(episode) : "E" + pad(episode))
      : (hasSeasonOnly ? "S" + pad(season) : "");
    showTitle = cleanTitle(showTitle);

    if (isEpisodic && showTitle) {
      const segments = pageTitle.split(/\s*[|·•\-–—:]\s*/).map(clean).filter(Boolean);
      if (!episodeTitle && episode) {
        episodeTitle = segments
          .filter((part) => part !== showTitle)
          .filter((part) => !/\b(?:S\d{1,3}\s*E\d{1,4}|Season\s+\d|Episode\s+\d|Seizoen\s+\d|Aflevering\s+\d)\b/i.test(part))
          .slice(0, 1)
          .join("");
        episodeTitle = cleanTitle(episodeTitle);
      }
    } else if (!isEpisodic) {
      // Do not leak UI junk like "Seizoen ... bekijken 3" as display title.
      showTitle = cleanTitle(showTitle || pageTitle);
    }

    const displayTitle = isEpisodic && showTitle
      ? clean([showTitle, episodeLabel, episodeTitle].filter(Boolean).join(" "))
      : cleanTitle(showTitle || pageTitle);

    return {
      isEpisodic,
      provider: "prime-video",
      season: season ? pad(season) : "",
      episode: episode ? pad(episode) : "",
      episodeLabel,
      showTitle,
      episodeTitle,
      year: isEpisodic ? "" : year,
      displayTitle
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
