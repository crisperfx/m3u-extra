// Isolated world: forward captured play-config to service worker
(function () {
  window.addEventListener("message", (event) => {
    if (event.source !== window) return;
    if (!event.data || event.data.type !== "STRMZ_PLAY_CONFIG_CAPTURED") return;

    try {
      chrome.runtime.sendMessage({
        type: "STRMZ_PLAY_CONFIG_CAPTURED",
        payload: event.data.payload,
      });
    } catch (e) {
      // Extension context may be invalidated
    }
  });
})();
