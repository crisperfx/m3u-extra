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

  function capture(text) {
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
                .then(capture)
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
        capture(this.responseText);
      }
    });
    return originalSend.apply(this, args);
  };
})();
