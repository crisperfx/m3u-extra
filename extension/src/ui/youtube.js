(function () {
  const DEFAULTS = {
    server_url: "",
    ext_token: "",
    button_action: "copy_send",
    youtube_quality: "1080",
    youtube_audio: "best",
    youtube_subtitles: "none",
    youtube_subtitle_langs: "nl.*,en.*",
    youtube_container: "mkv",
    youtube_button_action: "copy_send"
  };
  const KEYS = Object.keys(DEFAULTS);
  const YOUTUBE_PATTERN = /^https?:\/\/(?:(?:www|m|music)\.)?youtube\.com\/(?:watch\?|shorts\/|live\/|embed\/)|^https?:\/\/(?:www\.)?youtube-nocookie\.com\/embed\/|^https?:\/\/youtu\.be\//i;
  const section = document.getElementById("youtube-section");
  const urlEl = document.getElementById("youtube-url");
  const summaryEl = document.getElementById("youtube-summary");
  const actionEl = document.getElementById("youtube-action");
  const statusEl = document.getElementById("youtube-status");
  let currentTitle = "";

  function config() {
    return new Promise((resolve) => {
      try {
        chrome.storage.sync.get(KEYS, (values) => resolve({
          server_url: String(values.server_url || "").replace(/\/+$/, ""),
          ext_token: values.ext_token || "",
          button_action: values.button_action || DEFAULTS.button_action,
          youtube_quality: values.youtube_quality || DEFAULTS.youtube_quality,
          youtube_audio: values.youtube_audio || DEFAULTS.youtube_audio,
          youtube_subtitles: values.youtube_subtitles || DEFAULTS.youtube_subtitles,
          youtube_subtitle_langs: values.youtube_subtitle_langs || DEFAULTS.youtube_subtitle_langs,
          youtube_container: values.youtube_container || DEFAULTS.youtube_container,
          youtube_button_action: values.youtube_button_action || values.button_action || DEFAULTS.youtube_button_action
        }));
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

  function qualityLabel(quality) {
    if (quality === "audio") return "Audio only";
    if (quality === "best") return "Best";
    return quality + "p";
  }

  function subtitleLabel(cfg) {
    if (cfg.youtube_subtitles === "embed") return "Embed " + cfg.youtube_subtitle_langs;
    if (cfg.youtube_subtitles === "all") return "Embed all languages";
    return "None";
  }

  function payload(cfg) {
    return {
      url: urlEl.value.trim(),
      title: cleanTitle(currentTitle),
      quality: cfg.youtube_quality,
      audio: cfg.youtube_audio,
      subtitles: cfg.youtube_subtitles,
      subtitle_langs: cfg.youtube_subtitle_langs,
      container: cfg.youtube_container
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
      args.push("--write-subs", "--write-auto-subs", "--sub-langs", data.subtitle_langs, "--embed-subs");
    } else if (data.subtitles === "all") {
      args.push("--write-subs", "--write-auto-subs", "--all-subs", "--embed-subs");
    }
    const outputBase = data.title ? data.title.replace(/%/g, "%%") : "%(title)s";
    args.push("--output", quote(outputBase + ".%(ext)s"));
    args.push(quote(data.url));
    return args.join(" ");
  }

  function summaryRow(container, name, value) {
    const row = document.createElement("div");
    row.className = "youtube-summary-row";
    const labelEl = document.createElement("span");
    labelEl.className = "youtube-summary-label";
    labelEl.textContent = name;
    const valueEl = document.createElement("span");
    valueEl.className = "youtube-summary-value";
    valueEl.textContent = value;
    row.append(labelEl, valueEl);
    container.append(row);
  }

  function renderSummary(cfg) {
    if (!summaryEl) return;
    summaryEl.replaceChildren();
    if (!urlEl.value.trim()) {
      const empty = document.createElement("span");
      empty.className = "youtube-summary-empty";
      empty.textContent = "Open a YouTube video to prepare a download.";
      summaryEl.append(empty);
    } else {
      summaryRow(summaryEl, "Title", cleanTitle(currentTitle) || "Detected by server");
      summaryRow(summaryEl, "Quality", qualityLabel(cfg.youtube_quality));
      summaryRow(summaryEl, "Subtitles", subtitleLabel(cfg));
      summaryRow(summaryEl, "Audio", cfg.youtube_audio === "all" ? "All tracks" : "Best track");
      summaryRow(summaryEl, "Container", String(cfg.youtube_container || "mkv").toUpperCase());
    }
    actionEl.textContent = label(cfg.youtube_button_action);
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
    const action = cfg.youtube_button_action;
    const data = payload(cfg);
    if (!data.url) {
      setStatus("no YouTube video", true);
      return;
    }
    const parts = [];
    const text = command(data);
    if (action === "copy_only" || action === "copy_send") {
      parts.push((await copyText(text)) ? "copied" : "copy failed");
    }
    if (action === "send_only" || action === "copy_send") {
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
      actionEl.textContent = label(action);
      actionEl.classList.remove("copied");
      actionEl.disabled = false;
    }, 3000);
  }

  function refresh() {
    return config().then(renderSummary);
  }

  function loadForTab(tab) {
    if (!tab || !YOUTUBE_PATTERN.test(tab.url || "")) {
      section.hidden = true;
      return;
    }
    urlEl.value = tab.url;
    currentTitle = cleanTitle(tab.title || "");
    section.hidden = false;
    setStatus("", false);
    refresh();
  }

  async function init() {
    if (!section || !actionEl) return;
    actionEl.addEventListener("click", runAction);
    chrome.storage.onChanged.addListener((changes, area) => {
      if (area === "sync") refresh();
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
