// MAIN world: intercept fetch to capture play-config response
(function () {
  if (window.__strmzCaptureInstalled) return;
  window.__strmzCaptureInstalled = true;

  const PLAY_CONFIG_RE = /videoplayer-service\.dpgmedia\.net\/play-config\//i;

  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const url = (typeof args[0] === "string" ? args[0] : args[0]?.url) || "";
    const response = await origFetch.apply(this, args);

    if (PLAY_CONFIG_RE.test(url)) {
      try {
        const clone = response.clone();
        const data = await clone.json();
        const uuidMatch = url.match(/play-config\/([0-9a-f-]{36})/i);
        const uuid = uuidMatch ? uuidMatch[1] : null;

        // Extract key info
        const video = data.video || (data.headers || {}).video || {};
        const streams = video.streams || [];
        const dashStream = streams.find(s => s.type === "application/dash+xml" || s.type === "mpd" || (s.url || "").includes(".mpd"));
        const mpdUrl = dashStream ? dashStream.url : null;

        const meta = video.metadata || {};
        const program = meta.program || {};
        const showTitle = (typeof program === "object" ? program.title : program) || meta.title || "";
        const epTitle = meta.title || "";
        const epObj = meta.episode || {};
        const seasonObj = epObj.season || {};
        const season = seasonObj.order || epObj.season || 1;
        const number = epObj.order || 1;

        // Auth token from page __NEXT_DATA__ (fallback)
        let authToken = null;
        try {
          const nd = document.getElementById("__NEXT_DATA__");
          if (nd) {
            const parsed = JSON.parse(nd.textContent);
            const us = (parsed.props || {}).pageProps || {};
            authToken = (us.userSession || {}).accessToken || null;
          }
        } catch (e) {}

        const capture = {
          uuid,
          mpdUrl,
          authToken,
          showTitle,
          epTitle,
          season: parseInt(season) || 1,
          number: parseInt(number) || 1,
          subtitles: video.subtitles || [],
          timestamp: Date.now(),
        };

        // Send to isolated world via postMessage
        window.postMessage({ type: "STRMZ_PLAY_CONFIG_CAPTURED", payload: capture }, "*");
      } catch (e) {
        // Silently fail — don't break the page
      }
    }

    return response;
  };
})();
