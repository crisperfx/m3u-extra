window.addEventListener("message", (event) => {
  if (event.source !== window) return;
  const data = event.data;
  if (!data) return;
  if (data.type === "CRISPERFX_AMAZON_CUSTOMER_ID") {
    const customerID = String(data.customerID || "").trim();
    if (!customerID) return;
    try {
      chrome.runtime.sendMessage({ type: "amazonCustomerID", customerID });
    } catch (error) {
      /* ignore */
    }
    return;
  }
  if (data.type === "CRISPERFX_AMAZON_TTML") {
    try {
      chrome.runtime.sendMessage({
        type: "amazonTtml",
        titleId: String(data.titleId || "").trim(),
        languageCode: String(data.languageCode || "und").trim(),
        url: String(data.url || "")
      });
    } catch (error) {
      /* ignore */
    }
    return;
  }
  if (data.type === "CRISPERFX_AMAZON_SUBTITLES") {
    const subtitles = Array.isArray(data.subtitles) ? data.subtitles : [];
    if (!subtitles.length) return;
    try {
      chrome.runtime.sendMessage({
        type: "amazonSubtitles",
        titleId: String(data.titleId || "").trim(),
        subtitles
      });
    } catch (error) {
      /* ignore */
    }
  }
});

if (chrome.runtime && chrome.runtime.onMessage) {
  chrome.runtime.onMessage.addListener((message) => {
    if (!message || message.type !== "amazonTtmlLanguage") return;
    console.info(
      "[Crisperfx] Prime TTML:",
      String(message.languageCode || "und")
    );
  });
}
