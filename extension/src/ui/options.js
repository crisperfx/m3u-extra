const DEFAULTS = Object.freeze({
    ui_language: "nl",
    server_url: "",
    ext_token: "",
    button_action: "copy_send",
    youtube_quality: "1080",
    youtube_audio: "best",
    youtube_subtitles: "none",
    youtube_subtitle_langs: "nl.*,en.*",
    youtube_container: "mkv",
    youtube_button_action: "copy_send",
    select_video: "res=^1280x:for=best",
    select_audio: "for=all",
    select_subtitle: "for=all",
    video_bitrate: ""
});

const VIDEO_PRESETS = Object.freeze([
    ["", "options.presetNone", "Geen"],
    ["best", "options.presetBest", "Beste stream"],
    ["res=^1920x", "", "1080p - ^1920x"],
    ["res=^1280x", "", "720p - ^1280x"],
    ["res=^1024x", "", "576p - ^1024x"],
    ["res=^768x", "", "432p - ^768x"],
    ["res=^3840x", "", "4K - ^3840x"],
    ["__custom__", "options.presetCustom", "Aangepast..."]
]);

const LANG_KEYS = Object.freeze(["select_audio", "select_subtitle"]);
const KEYS = Object.keys(DEFAULTS);
const FILTER_KEYS = new Set(["id", "lang", "name", "codecs", "res", "frame", "channel", "range", "url", "segsmin", "segsmax", "plistdurmin", "plistdurmax", "bwmin", "bwmax", "role", "for"]);
const LANG_CODES = Object.freeze({ nl: ["nl", "nld"], nl_be: ["nl-BE"], en: ["en", "eng"] });
const AUDIO_LANG_CODES = Object.freeze({ orig: ["orig"], ...LANG_CODES });
const langCodesFor = (key) => (key === "select_audio" ? AUDIO_LANG_CODES : LANG_CODES);
const LANG_ALIASES = Object.freeze({
    orig: "orig",
    nl: "nl", nld: "nl", dut: "nl", "nl-nl": "nl",
    "nl-be": "nl-be", vlaams: "nl-be", flemish: "nl-be",
    en: "en", eng: "en",
    fr: "fr", fra: "fr", fre: "fr",
    de: "de", deu: "de", ger: "de",
    es: "es", spa: "es",
    it: "it", ita: "it",
    pt: "pt", por: "pt",
    ja: "ja", jpn: "ja",
    ko: "ko", kor: "ko",
    zh: "zh", zho: "zh", chi: "zh",
    ru: "ru", rus: "ru",
    ar: "ar", ara: "ar",
    hi: "hi", hin: "hi"
});
const LANG_PATTERNS = Object.freeze({
    orig: ["^orig$"],
    nl: ["^nl$", "^nld$", "^dut$", "^nl-NL$"],
    "nl-be": ["^nl-BE$"],
    en: ["^en(-[A-Za-z0-9]+)?$", "^eng$"],
    fr: ["^fr(-[A-Za-z0-9]+)?$", "^fra$", "^fre$"],
    de: ["^de(-[A-Za-z0-9]+)?$", "^deu$", "^ger$"],
    es: ["^es(-[A-Za-z0-9]+)?$", "^spa$"],
    it: ["^it(-[A-Za-z0-9]+)?$", "^ita$"],
    pt: ["^pt(-[A-Za-z0-9]+)?$", "^por$"],
    ja: ["^ja(-[A-Za-z0-9]+)?$", "^jpn$"],
    ko: ["^ko(-[A-Za-z0-9]+)?$", "^kor$"],
    zh: ["^zh(-[A-Za-z0-9]+)?$", "^zho$", "^chi$"],
    ru: ["^ru(-[A-Za-z0-9]+)?$", "^rus$"],
    ar: ["^ar(-[A-Za-z0-9]+)?$", "^ara$"],
    hi: ["^hi(-[A-Za-z0-9]+)?$", "^hin$"]
});
const escapeRegExp = (value) => String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const byId = (id) => document.getElementById(id);
let statusTimer = null;

function tr(key, fallback, vars) {
    if (window.ssI18n) return window.ssI18n.t(key, vars);
    let text = fallback || key;
    if (vars) {
        Object.keys(vars).forEach((name) => {
            text = text.split("{" + name + "}").join(vars[name]);
        });
    }
    return text;
}

function videoPresetLabel(entry) {
    const labelKey = entry[1];
    return labelKey ? tr(labelKey, entry[2]) : entry[2];
}

function setStatus(message, isError = false) {
    const element = byId("status");
    element.textContent = message || "";
    element.classList.toggle("error", Boolean(isError));
    if (statusTimer) clearTimeout(statusTimer);
    if (message && !isError) {
        statusTimer = setTimeout(() => {
            element.textContent = "";
        }, 5000);
    }
}

function hasForModifier(value) {
    return /(^|:)for=/.test(String(value || ""));
}

function splitSelection(value) {
    const stored = String(value || "").trim();
    const match = stored.match(/^(.*?)(:for=(?:best\d*|worst\d*|all))$/i);
    if (match) return [match[1], match[2]];
    return [stored, ""];
}

function cleanCode(value) {
    return String(value || "").trim().replace(/^(['"])(.*)\1$/, "$2").replace(/^\^/, "").replace(/\$$/, "").replace(/\\(.)/g, "$1");
}

function canonicalLangCode(value) {
    const code = cleanCode(value).toLowerCase();
    if (!code) return "";
    if (LANG_ALIASES[code]) return LANG_ALIASES[code];
    return LANG_ALIASES[code.split("-", 1)[0]] || "";
}

function langPatterns(codes) {
    const patterns = [];
    codes.forEach((code) => {
        const cleaned = cleanCode(code);
        if (!cleaned) return;
        const canonical = canonicalLangCode(cleaned);
        const expanded = canonical ? LANG_PATTERNS[canonical] : ["^" + escapeRegExp(cleaned) + "$"];
        expanded.forEach((pattern) => {
            if (!patterns.includes(pattern)) patterns.push(pattern);
        });
    });
    return patterns;
}

function langSelector(codes) {
    const patterns = langPatterns(codes);
    return patterns.length ? "lang=" + patterns.join("|") : "";
}

function decodeLangSelector(selector) {
    const canonical = new Set();
    const extra = [];
    let simple = true;
    String(selector || "").replace(/^lang=/i, "").split("|").forEach((raw) => {
        const pattern = raw.trim();
        if (!pattern) return;
        const known = Object.keys(LANG_PATTERNS).find((key) => LANG_PATTERNS[key].includes(pattern));
        if (known) {
            canonical.add(known);
            return;
        }
        if (!/^\^(?:orig|[A-Za-z]{2,3}(-[A-Za-z0-9]+)?)\$$/.test(pattern)) {
            simple = false;
            return;
        }
        const code = cleanCode(pattern);
        const mapped = canonicalLangCode(code);
        if (mapped) canonical.add(mapped);
        else extra.push(code);
    });
    return { canonical, extra, simple };
}

function normalizeCustomLangSelection(value) {
    const raw = String(value || "").trim();
    if (!raw) return "";
    const [base, modifier] = splitSelection(raw);
    const unquoted = base.replace(/^(['"])(.*)\1$/, "$2");
    const key = unquoted.split("=")[0].trim().toLowerCase();
    if (key === "lang") {
        const codes = unquoted.slice(5).split("|").map(cleanCode).filter(Boolean);
        if (!codes.length || !codes.every((code) => /^(?:orig|[A-Za-z]{2,3}(-[A-Za-z0-9]+)?)$/.test(code))) return raw;
        const normalized = langSelector(codes);
        return modifier ? normalized + modifier : normalized;
    }
    if (FILTER_KEYS.has(key)) return raw;
    const codes = unquoted.split("|").map(cleanCode).filter(Boolean);
    if (!codes.length || !codes.every((code) => /^(?:orig|[A-Za-z]{2,3}(-[A-Za-z0-9]+)?)$/.test(code))) return raw;
    const normalized = langSelector(codes);
    return modifier ? normalized + modifier : normalized;
}

function getLangCodes(key) {
    const codes = [];
    const codesFor = langCodesFor(key);
    Object.keys(codesFor).forEach((lang) => {
        if (byId(key + "_lang_" + lang).checked) codes.push(...codesFor[lang]);
    });
    const extra = byId(key + "_lang_extra").value.trim().split(/\s*\|\s*/).filter(Boolean);
    codes.push(...extra);
    return Array.from(new Set(codes));
}

function selectionBase(key) {
    if (key === "select_video") return byId(key).value.trim();
    const mode = getLangMode(key);
    if (mode === "none") return "";
    if (mode === "all") return "for=all";
    if (mode === "custom") return normalizeCustomLangSelection(byId(key).value.trim());
    return langSelector(getLangCodes(key));
}

function updateForModifier(key) {
    const base = selectionBase(key);
    const select = byId(key + "_for");
    const disabled = !base || hasForModifier(base);
    select.disabled = disabled;
    if (disabled) select.value = "";
}

function getLangMode(key) {
    if (byId(key + "_mode_none").checked) return "none";
    if (byId(key + "_mode_all").checked) return "all";
    if (byId(key + "_mode_langs").checked) return "langs";
    if (byId(key + "_mode_custom").checked) return "custom";
    return "langs";
}

function setLangMode(key, wanted) {
    ["none", "all", "langs", "custom"].forEach((mode) => {
        byId(key + "_mode_" + mode).checked = mode === wanted;
    });
    updateLangMode(key);
}

function updateLangMode(key) {
    const mode = getLangMode(key);
    byId(key + "_langs").hidden = mode !== "langs";
    byId(key + "_custom").hidden = mode !== "custom";
    const forSelect = byId(key + "_for");
    if (mode === "none" || mode === "all") {
        forSelect.disabled = true;
        forSelect.value = "";
    } else {
        updateForModifier(key);
    }
}

function composeVideoSelection() {
    const base = selectionBase("select_video");
    const modifier = byId("select_video_for").value.trim();
    if (!base || !modifier) return base;
    return hasForModifier(base) ? base : base + ":for=" + modifier;
}

function composeLangSelection(key) {
    const mode = getLangMode(key);
    if (mode === "none") return "";
    if (mode === "all") return "for=all";

    const base = selectionBase(key);
    if (!base) return "";

    const modifier = byId(key + "_for").value.trim();
    if (!base || !modifier) return base;
    return hasForModifier(base) ? base : base + ":for=" + modifier;
}

function composeSelection(key) {
    return key === "select_video" ? composeVideoSelection() : composeLangSelection(key);
}

function setVideoSelection(stored) {
    const [base, modifier] = splitSelection(stored);
    byId("select_video").value = base;
    byId("select_video_for").value = modifier ? modifier.replace(/^:for=/i, "") : "";
    updateForModifier("select_video");
}

function setLangSelection(key, stored) {
    const [base, modifier] = splitSelection(stored);
    let mode;
    if (!base) mode = "none";
    else if (base === "for=all" || base === "all") mode = "all";
    else if (/^lang=/.test(base)) mode = "langs";
    else mode = "custom";

    if (mode === "langs") {
        const decoded = decodeLangSelector(base);
        if (!decoded.simple) {
            mode = "custom";
            byId(key).value = base;
        } else {
            const codesFor = langCodesFor(key);
            Object.keys(codesFor).forEach((lang) => {
                byId(key + "_lang_" + lang).checked = codesFor[lang]
                    .map(canonicalLangCode)
                    .some((code) => decoded.canonical.has(code));
            });
            const checkboxCodes = new Set(
                Object.values(codesFor).flat().map(canonicalLangCode)
            );
            const extraCodes = Array.from(decoded.canonical).filter(
                (code) => !checkboxCodes.has(code)
            );
            decoded.extra.forEach((code) => {
                if (!checkboxCodes.has(canonicalLangCode(code))) extraCodes.push(code);
            });
            byId(key + "_lang_extra").value = Array.from(new Set(extraCodes)).join("|");
            byId(key).value = "";
        }
    } else if (mode === "custom") {
        byId(key).value = base;
    } else {
        byId(key).value = "";
    }

    setLangMode(key, mode);
    byId(key + "_for").value = modifier ? modifier.replace(/^:for=/i, "") : "";
    updateLangMode(key);
}

function setSelection(key, stored) {
    if (key === "select_video") setVideoSelection(stored);
    else setLangSelection(key, stored);
}

function normalizeServer(value, required = true) {
    const raw = String(value || "").trim();
    if (!raw) {
        if (required) throw new Error(tr("options.statusServerRequired", "Vul een server-URL in"));
        return "";
    }
    let url;
    try {
        url = new URL(raw);
    } catch (error) {
        throw new Error(tr("options.statusServerInvalid", "Ongeldige server-URL"));
    }
    if (!/^https?:$/.test(url.protocol)) {
        throw new Error(tr("options.statusProtocol", "Gebruik http:// of https://"));
    }
    return url.origin;
}

function requestOrigin(serverUrl) {
    if (!chrome.permissions || !chrome.permissions.request || !serverUrl) return Promise.resolve(true);
    const origin = new URL(serverUrl).origin + "/*";
    return new Promise((resolve) => {
        chrome.permissions.request({ origins: [origin] }, (granted) => resolve(Boolean(granted)));
    });
}

function getSettings() {
    return new Promise((resolve) => chrome.storage.sync.get(KEYS, resolve));
}

function setSettings(values) {
    return new Promise((resolve) => chrome.storage.sync.set(values, resolve));
}

function updateYoutubeSubtitleLangs() {
    byId("youtube_subtitle_langs_field").hidden = byId("youtube_subtitles").value !== "embed";
}

function buildControls() {
    const videoSelect = byId("select_video_preset");
    videoSelect.replaceChildren();
    VIDEO_PRESETS.forEach((entry) => {
        const option = document.createElement("option");
        option.value = entry[0];
        option.textContent = videoPresetLabel(entry);
        videoSelect.append(option);
    });
    videoSelect.addEventListener("change", () => applyVideoPreset());
    window.addEventListener("languagechange", () => {
        Array.from(videoSelect.options).forEach((option, index) => {
            option.textContent = videoPresetLabel(VIDEO_PRESETS[index]);
        });
    });
    byId("select_video").addEventListener("input", () => updateForModifier("select_video"));
    byId("youtube_subtitles").addEventListener("change", updateYoutubeSubtitleLangs);

    LANG_KEYS.forEach((key) => {
        ["none", "all", "langs", "custom"].forEach((mode) => {
            byId(key + "_mode_" + mode).addEventListener("change", () => updateLangMode(key));
        });
        byId(key + "_lang_extra").addEventListener("input", () => updateLangMode(key));
        byId(key).addEventListener("input", () => updateForModifier(key));
    });
}

function applyVideoPreset() {
    const selected = byId("select_video_preset").value;
    const custom = byId("select_video_custom");
    if (selected === "__custom__") {
        custom.hidden = false;
        byId("select_video").focus();
        updateForModifier("select_video");
        return;
    }
    byId("select_video").value = selected;
    custom.hidden = true;
    updateForModifier("select_video");
}

function syncVideoPreset() {
    const value = byId("select_video").value;
    const isPreset = VIDEO_PRESETS.some(([preset]) => preset === value);
    byId("select_video_preset").value = isPreset ? value : "__custom__";
    byId("select_video_custom").hidden = isPreset;
    updateForModifier("select_video");
}

async function load() {
    const values = await getSettings();
    byId("ui_language").value = values.ui_language || DEFAULTS.ui_language;
    byId("server_url").value = values.server_url || "";
    byId("ext_token").value = values.ext_token || "";
    byId("button_action").value = values.button_action || DEFAULTS.button_action;
    byId("youtube_quality").value = values.youtube_quality || DEFAULTS.youtube_quality;
    byId("youtube_audio").value = values.youtube_audio || DEFAULTS.youtube_audio;
    byId("youtube_subtitles").value = values.youtube_subtitles || DEFAULTS.youtube_subtitles;
    byId("youtube_subtitle_langs").value = values.youtube_subtitle_langs || DEFAULTS.youtube_subtitle_langs;
    byId("youtube_container").value = values.youtube_container || DEFAULTS.youtube_container;
    byId("youtube_button_action").value = values.youtube_button_action || DEFAULTS.youtube_button_action;
    updateYoutubeSubtitleLangs();
    setSelection("select_video", values.select_video !== undefined ? values.select_video : DEFAULTS.select_video);
    setSelection("select_audio", values.select_audio !== undefined ? values.select_audio : DEFAULTS.select_audio);
    setSelection("select_subtitle", values.select_subtitle !== undefined ? values.select_subtitle : DEFAULTS.select_subtitle);
    byId("video_bitrate").value = values.video_bitrate || "";
    syncVideoPreset();
}

function readForm() {
    const button_action = byId("button_action").value;
    const youtube_button_action = byId("youtube_button_action").value;
    return {
        ui_language: byId("ui_language").value || DEFAULTS.ui_language,
        server_url: normalizeServer(
            byId("server_url").value,
            button_action !== "copy_only" || youtube_button_action !== "copy_only"
        ),
        ext_token: byId("ext_token").value.trim(),
        button_action,
        youtube_quality: byId("youtube_quality").value,
        youtube_audio: byId("youtube_audio").value,
        youtube_subtitles: byId("youtube_subtitles").value,
        youtube_subtitle_langs: byId("youtube_subtitle_langs").value.trim() || DEFAULTS.youtube_subtitle_langs,
        youtube_container: byId("youtube_container").value,
        youtube_button_action,
        select_video: composeSelection("select_video"),
        select_audio: composeSelection("select_audio"),
        select_subtitle: composeSelection("select_subtitle"),
        video_bitrate: byId("video_bitrate").value.trim()
    };
}

async function save() {
    try {
        const values = readForm();
        const granted = await requestOrigin(values.server_url);
        if (!granted) {
            setStatus(tr("options.statusPermissionDenied", "Host-toestemming geweigerd"), true);
            return;
        }
        await setSettings(values);
        byId("server_url").value = values.server_url;
        setStatus(tr("options.statusSaved", "Opgeslagen"));
    } catch (error) {
        setStatus(error.message || String(error), true);
    }
}

async function testServer() {
    try {
        const server = normalizeServer(byId("server_url").value);
        const granted = await requestOrigin(server);
        if (!granted) {
            setStatus(tr("options.statusPermissionDenied", "Host-toestemming geweigerd"), true);
            return;
        }
        const response = await fetch(server + "/api/health", { method: "GET" });
        if (!response.ok) throw new Error("HTTP " + response.status);
        const data = await response.json();
        setStatus(
            data.ok
                ? tr("options.statusServerOk", "Server OK")
                : tr("options.statusServerError", "Server reageert, maar meldt een fout"),
            !data.ok
        );
    } catch (error) {
        setStatus(
            tr("options.statusUnreachable", "Server niet bereikbaar: {error}", {
                error: error.message || String(error)
            }),
            true
        );
    }
}

function reset() {
    byId("ui_language").value = DEFAULTS.ui_language;
    if (window.ssI18n) window.ssI18n.setLanguage(DEFAULTS.ui_language);
    byId("server_url").value = "";
    byId("ext_token").value = "";
    byId("button_action").value = DEFAULTS.button_action;
    byId("youtube_quality").value = DEFAULTS.youtube_quality;
    byId("youtube_audio").value = DEFAULTS.youtube_audio;
    byId("youtube_subtitles").value = DEFAULTS.youtube_subtitles;
    byId("youtube_subtitle_langs").value = DEFAULTS.youtube_subtitle_langs;
    byId("youtube_container").value = DEFAULTS.youtube_container;
    byId("youtube_button_action").value = DEFAULTS.youtube_button_action;
    updateYoutubeSubtitleLangs();
    setSelection("select_video", DEFAULTS.select_video);
    setSelection("select_audio", DEFAULTS.select_audio);
    setSelection("select_subtitle", DEFAULTS.select_subtitle);
    byId("video_bitrate").value = DEFAULTS.video_bitrate;
    syncVideoPreset();
    setStatus(tr("options.statusDefaults", "Standaardwaarden geladen; vul server en token in"));
}

document.addEventListener("DOMContentLoaded", () => {
    buildControls();
    byId("save").addEventListener("click", save);
    byId("test_server").addEventListener("click", testServer);
    byId("reset").addEventListener("click", reset);
    load();
});
