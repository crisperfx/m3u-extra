(() => {
  const STORE = "__crisperfxAmazonCustomerID";

  function isPlayback(url) {
    return /getplaybackresources/i.test(String(url || ""));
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

  function titleIdOf(url) {
    try {
      const parsed = new URL(url);
      return (
        parsed.searchParams.get("titleId") ||
        parsed.searchParams.get("asin") ||
        ""
      );
    } catch (error) {
      return "";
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

  function capture(text, url) {
    try {
      const data = JSON.parse(text);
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
    } catch (error) {
      /* ignore non-JSON responses */
    }
  }

  const originalFetch = window.fetch;
  if (originalFetch) {
    window.fetch = function (...args) {
      const promise = originalFetch.apply(this, args);
      try {
        const input = args[0];
        const url = typeof input === "string" ? input : input && input.url;
        if (isPlayback(url)) {
          promise
            .then((response) => {
              response
                .clone()
                .text()
                .then((text) => capture(text, url))
                .catch(() => {});
            })
            .catch(() => {});
        } else if (isTtml(url)) {
          promise
            .then((response) => {
              response
                .clone()
                .text()
                .then((text) => captureTtml(text, url))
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
    this.addEventListener("load", () => {
      if (isPlayback(this.__crisperfxUrl)) {
        capture(this.responseText, this.__crisperfxUrl);
      } else if (isTtml(this.__crisperfxUrl)) {
        captureTtml(this.responseText, this.__crisperfxUrl);
      }
    });
    return originalSend.apply(this, args);
  };
})();
