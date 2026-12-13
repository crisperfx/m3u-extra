window.addEventListener("message", (event) => {
  if (event.source !== window) return;
  const data = event.data;
  if (!data || data.type !== "CRISPERFX_AMAZON_CUSTOMER_ID") return;
  const customerID = String(data.customerID || "").trim();
  if (!customerID) return;
  try {
    chrome.runtime.sendMessage({ type: "amazonCustomerID", customerID });
  } catch (error) {
    /* ignore */
  }
});
