(() => {
  const STORE = "__crisperfxAmazonCustomerID";
  const META_STORE = "__crisperfxPrimeMeta";
  const MAX_META_ENTRIES = 40;

  function isPlayback(url) {
    return /playbackresources/i.test(String(url || ""));
  }

  function isDetail(url) {
    return /getdetailpage|getdetailwidgets/i.test(String(url || ""));
  }

  function findCustomerID(value, depth) {
    if (!value || depth > 8) return "";
    if (Array.isArray(value)) {
      for (const item of value) {
        const found = findCustomerID(item, depth + 1);
        if (found) return found;
      }
      return "";
    }
    if (typeof value !== "object") return "";
    for (const key of ["grantedByCustomerId", "customerID", "customerId"]) {
      if (typeof value[key] === "string" && value[key]) return value[key];
    }
    for (const item of Object.values(value)) {
      const found = findCustomerID(item, depth + 1);
      if (found) return found;
    }
    return "";
  }

  const SUBTITLE_CONTAINER = /subtitle|forcednarrative|timedtext/i;

  function collectSubtitleEntries(value, context, depth, found) {
    if (!value || depth > 10) return;
    if (Array.isArray(value)) {
      for (const item of value) {
        collectSubtitleEntries(item, context, depth + 1, found);
      }
      return;
    }
    if (typeof value !== "object") return;
    if (context && typeof value.url === "string" && value.url) {
      if (!found.some((item) => item.url === value.url)) {
        const language =
          value.languageCode || value.language || value.lang || "und";
        const type = value.type || value.subtitleType || "";
        found.push({
          url: value.url,
          languageCode: String(language).replace(/_/g, "-"),
          type: String(type)
        });
      }
    }
    for (const [name, item] of Object.entries(value)) {
      const next = SUBTITLE_CONTAINER.test(name) ? name : context;
      collectSubtitleEntries(item, next, depth + 1, found);
    }
  }

  function paramOf(url, name) {
    try {
      const parsed = new URL(String(url || ""), window.location.href);
      for (const [key, value] of parsed.searchParams.entries()) {
        if (key.toLowerCase() === name.toLowerCase()) return value;
      }
    } catch (error) {
      /* ignore malformed URLs */
    }
    return "";
  }

  function titleIdOf(url) {
    return paramOf(url, "titleId") || paramOf(url, "asin") || "";
  }

  function pad(value) {
    return String(parseInt(value, 10) || "").padStart(2, "0");
  }

  function clean(value) {
    return String(value || "").replace(/\s+/g, " ").trim();
  }

  function ensureMetaStore() {
    if (
      !window[META_STORE] ||
      typeof window[META_STORE] !== "object" ||
      !window[META_STORE].byTitleId
    ) {
      window[META_STORE] = { byTitleId: {}, episodes: {}, latest: null, playing: null };
    }
    return window[META_STORE];
  }

  function parseMetadataJson(raw) {
    try {
      return JSON.parse(String(raw || "{}"));
    } catch (error) {
      return {};
    }
  }

  function labelNumbers(label) {
    const text = clean(label);
    const ep = text.match(/\b(?:Episode|Aflevering|AFL\.?|Afl\.?|Ep\.?|Épisode|Folge|Episodio)\s*(\d{1,4})(?!\d)/i) ||
      text.match(/\bS\s*(\d{1,3})\s*[:\-. ]?\s*E\s*(\d{1,4})(?!\d)/i);
    if (ep && ep[2] != null) return pad(ep[1]);
    if (ep) return pad(ep[1]);
    const plain = text.match(/\b(\d{1,4})\s*(?:min\.?(?: over)?|%)?$/i);
    return plain ? pad(plain[1]) : "";
  }

  function titleBaseOf(gti) {
    const value = clean(gti);
    const match = value.match(/^amzn1\.dv\.gti\.([a-z0-9-]+)$/i);
    return match ? match[1] : value.replace(/[^A-Za-z0-9]/g, "").slice(0, 32);
  }

  function episodeName(title, showTitle) {
    const value = clean(title);
    const base = clean(showTitle);
    if (base && value.toLowerCase().startsWith(base.toLowerCase() + " - ")) {
      return clean(value.slice(base.length + 3));
    }
    return value;
  }

  function storeWidgets(url, data) {
    if (!data || typeof data !== "object") return null;
    const widgets = data.widgets || (data.productDetails ? data : null);
    if (!widgets || typeof widgets !== "object") return null;
    const store = ensureMetaStore();
    const pageContext = widgets.pageContext || {};
    const details = (widgets.productDetails && widgets.productDetails.detail) ||
      (widgets.header && widgets.header.detail) || {};
    const self = widgets.self || {};
    const titleType = clean(details.titleType || pageContext.subPageType || self.titleType || "").toLowerCase();
    const season = details.seasonNumber ? pad(details.seasonNumber) : "";
    const year = /^(?:19|20)\d{2}$/.test(String(details.releaseYear || "")) ? String(details.releaseYear) : "";
    const showTitle = clean(details.parentTitle || (titleType === "movie" ? details.title : "")) ||
      clean(details.title || "").replace(/\s*[|·•\-–—]\s*(?:Seizoen|Season|Saison|Staffel)\s+\d{1,3}\s*$/i, "");
    const urlTitleId = titleIdOf(url) || self.compactGTI || "";
    const requestedId = titleBaseOf(urlTitleId);

    const buybox = widgets.buybox || {};
    const bestSelf = buybox.bestSelf || {};
    const actions = (buybox.action && [
      ...(buybox.action.primaryActions || []),
      ...(buybox.action.secondaryActions || [])
    ]) || [];
    let primaryLabel = "";
    let primaryEpisode = "";
    let primaryPlaybackId = "";
    for (const action of actions) {
      const meta = parseMetadataJson(action.actionMetadata);
      const label = clean(meta.label || (action.presentation && action.presentation.primaryLabel) || "");
      const candidate = labelNumbers(label);
      if (candidate && !primaryEpisode) {
        primaryEpisode = candidate;
        primaryLabel = label;
        const payload = action.payload || {};
        primaryPlaybackId = (payload.playback && payload.playback.titleID) ||
          (payload.download && payload.download.titleID) || "";
      }
    }

    const episodeList = (widgets.episodeList && widgets.episodeList.episodes) || [];
    const episodesById = {};
    for (const entry of episodeList) {
      const detail = entry.detail || {};
      const entrySelf = entry.self || {};
      const compact = clean(entrySelf.compactGTI || "");
      const gti = clean(detail.catalogId || detail.gti || entrySelf.gti || "");
      const number = pad(entrySelf.sequenceNumber || "");
      const title = clean(detail.title || "");
      const item = {
        titleId: compact,
        gti,
        season,
        episode: number,
        title,
        episodeTitle: episodeName(title, showTitle)
      };
      if (compact) episodesById[compact.toUpperCase()] = item;
      if (gti) episodesById[gti.toUpperCase()] = item;
      if (number) episodesById["S" + season + "E" + number] = item;
    }

    const bestCompact = clean(bestSelf.compactGTI || "");
    const bestGti = clean(bestSelf.gti || "");
    const resolved = episodesById[bestCompact.toUpperCase()] ||
      episodesById[bestGti.toUpperCase()] ||
      episodesById[titleBaseOf(primaryPlaybackId).toUpperCase()] || null;
    const episode = (resolved && resolved.episode) || (bestSelf.sequenceNumber ? pad(bestSelf.sequenceNumber) : "") || primaryEpisode;
    const episodeTitle = (resolved && resolved.episodeTitle) || episodeName(details.title, showTitle);
    const isMovie = /\bmovie\b|\bfeature\b|\bevent\b/i.test(titleType);
    const isEpisodic = !isMovie && Boolean(season || episode || /\bseason\b|\bepisode\b/i.test(titleType));
    const episodeLabel = isEpisodic
      ? (season && episode ? "S" + season + "E" + episode : (episode ? "E" + episode : (season ? "S" + season : "")))
      : "";
    const movieTitle = year && showTitle && !new RegExp("\\b" + year + "\\b").test(showTitle)
      ? clean(showTitle + " (" + year + ")")
      : showTitle;
    const record = {
      titleId: requestedId,
      compactGTI: self.compactGTI || "",
      bestTitleId: bestCompact || bestGti || "",
      isEpisodic,
      provider: "prime-video",
      season: isEpisodic ? season : "",
      episode: isEpisodic ? episode : "",
      episodeLabel,
      showTitle,
      episodeTitle,
      year: isMovie ? year : "",
      displayTitle: isEpisodic
        ? clean([showTitle, episodeLabel, episodeTitle].filter(Boolean).join(" "))
        : movieTitle,
      primaryLabel,
      updatedAt: Date.now()
    };

    const keys = Object.keys(store.byTitleId);
    if (keys.length >= MAX_META_ENTRIES) delete store.byTitleId[keys[0]];
    if (requestedId) store.byTitleId[requestedId.toUpperCase()] = record;
    if (self.compactGTI) store.byTitleId[String(self.compactGTI).toUpperCase()] = record;
    store.latest = record;
    Object.assign(store.episodes, episodesById);
    const episodeCount = Object.keys(store.episodes).length;
    if (episodeCount > MAX_META_ENTRIES * 20) store.episodes = {};

    window.postMessage({ type: "CRISPERFX_AMAZON_META", meta: record }, "*");
    return record;
  }

  function playbackTitleId(url, body) {
    const fromUrl = titleIdOf(url);
    if (fromUrl) return fromUrl;
    const raw = clean(body);
    if (!raw) return "";
    const match = raw.match(/"titleID"\s*:\s*"([^"]{6,})"/i) ||
      raw.match(/(?:^|&)titleID=([A-Za-z0-9._-]+)/i);
    return match ? match[1] : "";
  }

  function storePlayback(url, data, body) {
    const store = ensureMetaStore();
    const titleId = playbackTitleId(url, body);
    const key = clean(titleId).toUpperCase();
    const base = titleBaseOf(titleId);
    const episodes = store.episodes || {};
    const match = episodes[key] || episodes[base.toUpperCase()] ||
      Object.values(store.byTitleId || {}).find((item) =>
        item && item.bestTitleId && item.bestTitleId.toUpperCase() === key
      ) || null;
    const detail = data && typeof data === "object" ? data : {};
    const playback = detail.playback || detail.playbackResources || {};
    const resolvedId = clean(playback.titleID || playback.titleId || titleId);
    const resolved = episodes[clean(resolvedId).toUpperCase()] || episodes[titleBaseOf(resolvedId).toUpperCase()] || match;
    const meta = match && match.isEpisodic ? match : (store.latest || null);
    if (!resolved && !meta) return;
    const season = (resolved && resolved.season) || (meta && meta.season) || "";
    const episode = (resolved && resolved.episode) || (meta && meta.episode) || "";
    const episodeLabel = season && episode ? "S" + season + "E" + episode :
      (episode ? "E" + episode : (season ? "S" + season : ""));
    const playing = {
      titleId: base || clean(resolvedId),
      gti: clean(resolvedId),
      season,
      episode,
      episodeLabel,
      episodeTitle: (resolved && resolved.episodeTitle) || "",
      showTitle: (meta && meta.showTitle) || "",
      isEpisodic: Boolean(episodeLabel),
      provider: "prime-video",
      updatedAt: Date.now()
    };
    store.playing = playing;
    window.postMessage({ type: "CRISPERFX_AMAZON_PLAYING", playing }, "*");
  }

  function capture(text, url, body) {
    const trimmed = String(text || "").trim();
    if (!trimmed || trimmed[0] !== "{" && trimmed[0] !== "[") return;
    let data;
    try {
      data = JSON.parse(trimmed);
    } catch (error) {
      return;
    }
    const customerID = findCustomerID(data, 0);
    if (customerID) {
      window[STORE] = String(customerID);
      window.postMessage(
        {
          type: "CRISPERFX_AMAZON_CUSTOMER_ID",
          customerID: String(customerID)
        },
        "*"
      );
    }
    const subtitles = [];
    collectSubtitleEntries(data, "", 0, subtitles);
    if (subtitles.length) {
      const titleId = titleIdOf(url);
      console.info(
        "[Crisperfx] Prime subtitles:",
        subtitles
          .map(
            (item) =>
              item.languageCode + (item.type ? ` (${item.type})` : "")
          )
          .join(", ")
      );
      window.postMessage(
        {
          type: "CRISPERFX_AMAZON_SUBTITLES",
          titleId,
          subtitles
        },
        "*"
      );
    }
    if (isDetail(url)) {
      storeWidgets(url, data);
    } else if (isPlayback(url)) {
      storePlayback(url, data, body);
    }
  }

  function isTtml(url) {
    return /\.ttml2?(?:$|\?)/i.test(String(url || "")) ||
      /timedtext/i.test(String(url || ""));
  }

  function captureTtml(text, url) {
    const match = String(text || "").match(
      /\b(?:xml:lang|lang)=["']([^"']+)["']/i
    );
    const languageCode = match ? match[1] : "und";
    console.info("[Crisperfx] Prime TTML:", languageCode);
    window.postMessage(
      {
        type: "CRISPERFX_AMAZON_TTML",
        titleId: titleIdOf(url),
        languageCode,
        url: String(url || "")
      },
      "*"
    );
  }

  const originalFetch = window.fetch;
  if (originalFetch) {
    window.fetch = function (...args) {
      const promise = originalFetch.apply(this, args);
      try {
        const input = args[0];
        const url = typeof input === "string" ? input : input && input.url;
        const body = args[1] && typeof args[1].body === "string" ? args[1].body : "";
        if (isDetail(url) || isPlayback(url) || isTtml(url)) {
          promise
            .then((response) => {
              response
                .clone()
                .text()
                .then((text) => {
                  if (isTtml(url)) captureTtml(text, url);
                  else capture(text, url, body);
                })
                .catch(() => {});
            })
            .catch(() => {});
        }
      } catch (error) {
        /* never break the page request */
      }
      return promise;
    };
  }

  const originalOpen = XMLHttpRequest.prototype.open;
  const originalSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.__crisperfxUrl = url;
    return originalOpen.call(this, method, url, ...rest);
  };
  XMLHttpRequest.prototype.send = function (...args) {
    const self = this;
    this.addEventListener("load", () => {
      const url = self.__crisperfxUrl;
      const body = typeof args[0] === "string" ? args[0] : "";
      if (isTtml(url)) captureTtml(self.responseText, url);
      else if (isDetail(url) || isPlayback(url)) capture(self.responseText, url, body);
    });
    return originalSend.apply(this, args);
  };
})();
