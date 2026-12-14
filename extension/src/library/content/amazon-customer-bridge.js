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
