(function () {
  const DEFAULTS = {
    server_url: "",
    ext_token: "",
    button_action: "copy_send"
  };
  const YOUTUBE_PATTERN = /^https?:\/\/(?:(?:www|m|music)\.)?youtube\.com\/(?:watch\?|shorts\/|live\/|embed\/)|^https?:\/\/(?:www\.)?youtube-nocookie\.com\/embed\/|^https?:\/\/youtu\.be\//i;
  const section = document.getElementById("youtube-section");
  const urlEl = document.getElementById("youtube-url");
  const titleEl = document.getElementById("youtube-title");
  const qualityEl = document.getElementById("youtube-quality");
  const subtitlesEl = document.getElementById("youtube-subtitles");
  const allAudioEl = document.getElementById("youtube-all-audio");
  const actionEl = document.getElementById("youtube-action");
  const statusEl = document.getElementById("youtube-status");

  function config() {
    return new Promise((resolve) => {
      try {
        chrome.storage.sync.get(
          ["server_url", "ext_token", "button_action"],
          (values) => resolve({
            server_url: String(values.server_url || "").replace(/\/+$/, ""),
            ext_token: values.ext_token || "",
            button_action: values.button_action || DEFAULTS.button_action
          })
        );
      } catch (error) {
        resolve({ ...DEFAULTS });
      }
    });
  }

  function label(action) {
    return action === "copy_only" ? "copy" : action === "send_only" ? "send" : "copy+send";
  }

  function endpoint(server) {
    const value = String(server || "").replace(/\/+$/, "");
    return /\/api\/extension\/submit$/.test(value) ? value : value + "/api/extension/submit";
  }

  function cleanTitle(value) {
    return String(value || "")
      .replace(/\s*[-|]\s*YouTube(?:\s+Music)?\s*$/i, "")
      .replace(/[\u0000-\u001f\u007f]+/g, "")
      .replace(/[<>:"/\\|?*]+/g, "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 120);
  }

  function quote(value) {
    return '"' + String(value == null ? "" : value).replace(/"/g, '\\"') + '"';
  }

  function formatSelector(quality) {
    if (quality === "audio") return "bestaudio/best";
    if (quality === "best") return "bestvideo*+bestaudio/best";
    return "bestvideo[height<=" + quality + "]+bestaudio/best[height<=" + quality + "]/best";
  }

  function payload() {
    return {
      url: urlEl.value.trim(),
      title: cleanTitle(titleEl.value),
      quality: qualityEl.value,
      audio: allAudioEl.checked ? "all" : "best",
      subtitles: subtitlesEl.value,
      container: "mkv"
    };
  }

  function command(data) {
    const args = [
      "yt-dlp",
      "--no-playlist",
      "--newline",
      "--no-color",
      "-f",
      formatSelector(data.quality),
      "--merge-output-format",
      data.container
    ];
    if (data.audio === "all") args.push("--audio-multistreams");
    if (data.subtitles === "embed") {
      args.push("--write-subs", "--write-auto-subs", "--sub-langs", "nl.*,en.*", "--embed-subs");
    } else if (data.subtitles === "all") {
      args.push("--write-subs", "--write-auto-subs", "--all-subs", "--embed-subs");
    }
    const outputBase = data.title ? data.title.replace(/%/g, "%%") : "%(title)s";
    args.push("--output", quote(outputBase + ".%(ext)s"));
    args.push(quote(data.url));
    return args.join(" ");
  }

  async function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (error) {}
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    let copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (error) {}
    area.remove();
    return copied;
  }

  function setStatus(message, isError) {
    statusEl.textContent = message || "";
    statusEl.classList.toggle("error", Boolean(isError));
  }

  async function runAction() {
    const cfg = await config();
    const data = payload();
    if (!data.url) {
      setStatus("no YouTube video", true);
      return;
    }
    const parts = [];
    const text = command(data);
    if (cfg.button_action === "copy_only" || cfg.button_action === "copy_send") {
      parts.push((await copyText(text)) ? "copied" : "copy failed");
    }
    if (cfg.button_action === "send_only" || cfg.button_action === "copy_send") {
      if (!cfg.server_url) {
        parts.push("server not configured");
      } else {
        try {
          const response = await fetch(endpoint(cfg.server_url), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              token: cfg.ext_token,
              kind: "youtube",
              youtube: data,
              meta: { title: data.title }
            })
          });
          const result = await response.json();
          parts.push(result.ok ? "sent" : "error: " + (result.error || ""));
        } catch (error) {
          parts.push("offline or no permission: " + ((error && error.message) || error));
        }
      }
    }
    actionEl.textContent = parts.join(" + ") || "done";
    actionEl.classList.add("copied");
    actionEl.disabled = true;
    setTimeout(() => {
      actionEl.textContent = label(cfg.button_action);
      actionEl.classList.remove("copied");
      actionEl.disabled = false;
    }, 3000);
  }

  function refreshLabel() {
    config().then((cfg) => {
      actionEl.textContent = label(cfg.button_action);
    });
  }

  function loadForTab(tab) {
    if (!tab || !YOUTUBE_PATTERN.test(tab.url || "")) {
      section.hidden = true;
      return;
    }
    urlEl.value = tab.url;
    titleEl.value = cleanTitle(tab.title || "");
    section.hidden = false;
    setStatus("", false);
    refreshLabel();
  }

  async function init() {
    if (!section || !actionEl) return;
    actionEl.addEventListener("click", runAction);
    chrome.storage.onChanged.addListener((changes, area) => {
      if (area === "sync") refreshLabel();
    });
    try {
      const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
      loadForTab(tab);
    } catch (error) {
      section.hidden = true;
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
