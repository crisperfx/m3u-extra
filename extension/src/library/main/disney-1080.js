(() => {
  if (window.__wp2Disney1080) return;
  window.__wp2Disney1080 = true;

  const PLAYBACK_PREFIX = "https://disney.playback.edge.bamgrid.com/v7/playback/";
  const PLAYBACK_REGULAR_URL = PLAYBACK_PREFIX + "ctr-regular";
  const PLAYBACK_HIGH_URL = PLAYBACK_PREFIX + "ctr-high";

  function rewriteUrl(url) {
    if (typeof url !== "string" || !url.startsWith(PLAYBACK_REGULAR_URL)) {
      return { url, rewritten: false };
    }
    return {
      url: PLAYBACK_HIGH_URL + url.slice(PLAYBACK_REGULAR_URL.length),
      rewritten: true,
    };
  }

  function rewriteBody(body) {
    if (typeof body !== "string" || !body.includes("1280x720")) return body;
    return body.replace(/1280x720/g, "1920x1080");
  }

  const originalOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    const rewritten = rewriteUrl(url);
    this.__wp2Disney1080Rewritten = rewritten.rewritten;
    return originalOpen.call(this, method, rewritten.url, ...rest);
  };

  const originalSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (body) {
    if (this.__wp2Disney1080Rewritten) body = rewriteBody(body);
    return originalSend.call(this, body);
  };

  if (typeof window.fetch === "function") {
    const originalFetch = window.fetch.bind(window);
    window.fetch = async function (input, init) {
      let target = input;
      let nextInit = init ? Object.assign({}, init) : init;

      if (typeof input === "string") {
        const result = rewriteUrl(input);
        if (result.rewritten) {
          target = result.url;
          if (nextInit && typeof nextInit.body === "string") {
            nextInit.body = rewriteBody(nextInit.body);
          }
        }
      } else if (typeof Request !== "undefined" && input instanceof Request) {
        const result = rewriteUrl(input.url);
        if (result.rewritten) {
          target = result.url;
          nextInit = nextInit || {};
          nextInit.method = nextInit.method || input.method;
          nextInit.headers = nextInit.headers || input.headers;

          if (!("body" in nextInit)) {
            if (input.method !== "GET" && input.method !== "HEAD") {
              nextInit.body = await input.clone().text();
            }
          }

          if (typeof nextInit.body === "string") {
            nextInit.body = rewriteBody(nextInit.body);
          }

          const copiedFields = [
            "mode",
            "credentials",
            "cache",
            "redirect",
            "referrer",
            "referrerPolicy",
            "integrity",
            "keepalive",
            "signal",
          ];

          for (const field of copiedFields) {
            if (nextInit[field] == null && input[field] != null) {
              nextInit[field] = input[field];
            }
          }
        }
      }

      return originalFetch(target, nextInit);
    };
  }
})();
