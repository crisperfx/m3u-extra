import base64
import gzip
import json
try:
    import pty
except ImportError:
    pty = None
import os
import queue
import re
import shlex
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import uuid
import zlib
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlparse, urlsplit, urlunsplit

import yaml

from flask import Flask, Response, abort, jsonify, render_template, request, send_file
from netflix_drm import (
    detect_title_id,
    is_netflix_license_url,
    is_netflix_url,
    resolve_netflix_keys,
)

APP_DIR = Path(__file__).resolve().parent
APP_VERSION = "2.0.3.86-dev"
APP_DISPLAY_VERSION = "2.0.3.86-dev"
STATIC_DIR = APP_DIR / "static"
DOWNLOAD_DIR = Path(os.environ.get("DOWNLOAD_DIR", "/downloads")).resolve()
NDL_BINARY = os.environ.get("NDL_BINARY", "/usr/local/bin/N_m3u8DL-RE")
YOUTUBE_DL_BINARY = (
    os.environ.get("YOUTUBE_DL_BINARY")
    or shutil.which("yt-dlp")
    or shutil.which("youtube-dl")
    or "yt-dlp"
)
YOUTUBE_COOKIES_FILE = os.environ.get("YOUTUBE_COOKIES_FILE", "").strip()
YOUTUBE_COOKIES_MAX_BYTES = 512 * 1024
YOUTUBE_PROXY = os.environ.get("YOUTUBE_PROXY", "").strip()
FFMPEG_BINARY = os.environ.get("FFMPEG_BINARY") or shutil.which("ffmpeg") or "ffmpeg"
FFPROBE_BINARY = (
    os.environ.get("FFPROBE_BINARY")
    or shutil.which("ffprobe")
    or str(Path(FFMPEG_BINARY).with_name("ffprobe"))
)
MP4DECRYPT_BINARY = os.environ.get("MP4DECRYPT_BINARY", "/usr/local/bin/mp4decrypt")
UNSHACKLE_BINARY = os.environ.get("UNSHACKLE_BINARY", "/usr/local/bin/unshackle")
UNSHACKLE_CONFIG_FILE = Path(
    os.environ.get("UNSHACKLE_CONFIG_FILE", "/unshackle/unshackle.yaml")
)
UNSHACKLE_COOKIES_DIR = Path(
    os.environ.get("UNSHACKLE_COOKIES_DIR", "/unshackle/Cookies")
)
UNSHACKLE_COOKIE_SERVICES = {"NF", "AMZN", "VRT", "VTMGO", "STRMZ"}
EXT_COOKIE_MAX_BYTES = 2 * 1024 * 1024
SHAKA_PACKAGER_BINARY = os.environ.get(
    "SHAKA_PACKAGER_BINARY", "/usr/local/bin/shaka-packager"
)
UNSHACKLE_REMOTE = os.environ.get("UNSHACKLE_REMOTE", "true").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)
UNSHACKLE_LOCAL_PROXY = os.environ.get("UNSHACKLE_LOCAL_PROXY", "true").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)
UNSHACKLE_VIDEO_BITRATE = os.environ.get("UNSHACKLE_VIDEO_BITRATE", "").strip() or None
PORT = int(os.environ.get("PORT", "8000"))
MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT", "3"))
WEB_USER = os.environ.get("WEB_USER")
WEB_PASSWORD = os.environ.get("WEB_PASSWORD")
TERMINAL_PORT = os.environ.get("TERMINAL_PORT", "7681").strip()
TERMINAL_PUBLIC_URL = os.environ.get("TERMINAL_PUBLIC_URL", "").strip()
EXT_TOKEN = os.environ.get("EXT_TOKEN", "")

DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = Path(os.environ.get("LOG_DIR", str(DOWNLOAD_DIR / ".logs"))).resolve()
LOG_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_DIR = Path(os.environ.get("SETTINGS_DIR", "/settings")).resolve()
try:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass
SETTINGS_FILE = Path(os.environ.get("SETTINGS_FILE", str(SETTINGS_DIR / "settings.json")))
KEY_DB_FILE = Path(os.environ.get("KEY_DB_FILE", str(SETTINGS_DIR / "keys.json")))
LEGACY_SETTINGS_FILE = DOWNLOAD_DIR / ".settings.json"
PLAYREADY_DEVICE = os.environ.get(
    "PLAYREADY_DEVICE", str(SETTINGS_DIR / "playready.prd")
).strip()
WIDEVINE_DEVICE = os.environ.get(
    "WIDEVINE_DEVICE", str(SETTINGS_DIR / "device.wvd")
).strip()
WIDEVINE_SERVICE_CERTIFICATE = os.environ.get(
    "WIDEVINE_SERVICE_CERTIFICATE",
    str(SETTINGS_DIR / "widevine-service-cert.b64"),
).strip()
WIDEVINE_PROBE_ENABLED = os.environ.get(
    "WIDEVINE_PROBE_ENABLED", "false"
).strip().lower() in ("1", "true", "yes", "on")
try:
    WIDEVINE_PROBE_DELAY = max(
        0.0, min(float(os.environ.get("WIDEVINE_PROBE_DELAY", "2")), 60.0)
    )
except (TypeError, ValueError):
    WIDEVINE_PROBE_DELAY = 2.0
PLAYREADY_LICENSE_URL = os.environ.get("PLAYREADY_LICENSE_URL", "").strip()
PLAYREADY_LICENSE_HEADERS = os.environ.get("PLAYREADY_LICENSE_HEADERS", "").strip()
PLAYREADY_SYSTEM_ID = "9a04f079-9840-4286-ab92-e65be0885f95"
WIDEVINE_SYSTEM_ID = "edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"
PLAYREADY_KEYFORMAT = "com.microsoft.playready"
PLAYREADY_KEYFORMAT_UUID = "urn:uuid:9a04f079-9840-4286-ab92-e65be0885f95"
PLAYREADY_DATA_URI_PATTERN = re.compile(r"^data:[^,]*;base64,(.*)$", re.I | re.S)
HLS_KEY_LINE_PATTERN = re.compile(r"^#EXT-X-(?:SESSION-)?KEY:(.*)$", re.I)
WRM_KID_VALUE_PATTERN = re.compile(r'<KID[^>]*\bVALUE="([^"]+)"', re.I)
WRM_KID_TEXT_PATTERN = re.compile(r"<KID>(.*?)</KID>", re.I | re.S)
DEFAULT_SETTINGS = {
    "uploader_tag": "",
    "resolution_tag": True,
    "auto_start": True,
    "folder_movies": True,
    "folder_series": False,
    "folder_uploader_tag": False,
    "folder_resolution_tag": False,
    "avoid_dv_video": True,
    "max_tasks": 5,
}
KID_OUTPUT_PATTERN = re.compile(r"\bKID:\s*([0-9a-fA-F]{32})")
JOB_ID_PATTERN = re.compile(r"^[0-9a-f]{12}$")
SUBTITLE_FILTER_ZZZ = re.compile(r"^subtitle_language\s*:\s*zzz$", re.I)
MANIFEST_MAX_BYTES = 64 * 1024 * 1024
RESOLUTION_TAG_PATTERN = re.compile(r"(?<!\S)\d{3,4}p(?!\S)", re.I)
SERIES_TITLE_PATTERN = re.compile(r"(?<!\S)S\d{1,3}[EA]\d{1,4}(?!\S)", re.I)
SOURCE_LABEL_PATTERN = (
    r"(?:VTM\s*GO|VRT\s*MAX|Streamz|Netflix|Play\.tv|Disney\+|"
    r"Amazon\s+Prime\s+Video|Prime\s+Video|HBO\s+Max|Videoland|Pickx|Telenet|VideoHub)"
)
SOURCE_LABEL_RE = re.compile(
    r"\s*(?:[-–—|:]\s*)?" + SOURCE_LABEL_PATTERN + r"(?!\w)"
    r"(?=\s*(?:\(|S\d{1,3}E\d{1,4}|(?:19|20)\d{2}|$))",
    re.I,
)
EPISODE_NOISE_RE = re.compile(
    r"\bS\d{1,3}\s*[:\-]?\s*A\d{1,4}\b"
    r"(?:\s+(?:Episode|Aflevering|Afl\.?|Ep\.?)\s*\d{1,4}\b)?",
    re.I,
)
VRT_NOISE_RE = re.compile(
    r"\s*[-–—]\s*\d+\s*\(\d+\)\s*(?:CrFX)?", re.I
)
VRT_YEAR_RE = re.compile(r"\s*\(\d{4}\)", re.I)
VRT_DATETIME_RE = re.compile(
    r"\s*[-??]\s*(?:maandag|dinsdag|woensdag|donderdag|vrijdag|zaterdag|zondag)\s+"
    r"\d{1,2}\s+(?:januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december)\s+"
    r"\d{4}(?:\s+om\s+\d{1,2}:\d{2}(?:\s*uur)?)?\b",
    re.I,
)
SERIES_CODE_PATTERN = re.compile(r"(?:^|[\s(])(S\d{1,3}[EA]\d{1,4})\b", re.I)
VRTMAX_SLUG_EP_RE = re.compile(r"^(?P<title>.+)-s(?P<season>\d{1,3})a(?P<episode>\d{1,4})$", re.I)
MOVIE_CODE_RE = re.compile(r"\s+S\d{1,3}E\d{1,4}\b", re.I)
MOVIE_YEAR_FALLBACKS = {
    "blue beetle": "2023",
    "titanic": "1997",
    "wonka": "2023",
}
MOVIE_PLAIN_YEAR_TITLES = {"blue beetle", "wonka"}
VRTMAX_URL_TITLE_LOWER_WORDS = {
    "met", "en", "van", "de", "het", "een", "a", "the", "and", "of", "or",
    "for", "to", "in", "op", "bij", "over",
}
SERIES_NAME_PATTERNS = (
    re.compile(
        r"^(?P<title>.+?)\s+-\s+S(?P<season>\d{1,3})\s*[-:]\s*"
        r"(?:Aflevering|Afl\.?|Episode|Ep\.?)\s*(?P<episode>\d{1,4})\b",
        re.I,
    ),
    re.compile(
        r"^(?P<title>.+?)\s+-\s+S(?P<season>\d{1,3})\s*E(?P<episode>\d{1,4})\b",
        re.I,
    ),
    re.compile(
        r"^(?P<title>.+?)\s+S(?P<season>\d{1,3})\s+A(?P<episode>\d{1,4})\b",
        re.I,
    ),
    re.compile(
        r"^(?P<title>.+?)\s+-\s+Seizoen\s+(?P<season>\d{1,3})\s*[-:]\s*"
        r"(?:Aflevering|Afl\.?|Episode|Ep\.?)\s*(?P<episode>\d{1,4})\b",
        re.I,
    ),
)
VIDEO_SUFFIXES = {".mkv", ".mp4", ".mov", ".webm", ".m4v", ".ts"}
DV_VIDEO_CODEC_PREFIXES = {"dvh1", "dvhe", "dva1", "dvav"}
NON_DV_VIDEO_CODEC_PREFIXES = {"avc1", "avc3", "hvc1", "hev1", "vp09", "av01"}
CODEC_ATTRIBUTE_PATTERN = re.compile(r'codecs=[\"\']([^\"\']+)[\"\']', re.I)
DV_VIDEO_DROP_FILTER = "codecs=^(dvh1|dvhe|dva1|dvav)"
DV_STREAM_CODEC_PATTERN = re.compile(r"\b(dvh1|dvhe|dva1|dvav)\b", re.I)
NON_DV_STREAM_CODEC_PATTERN = re.compile(r"\b(avc1|avc3|hvc1|hev1|vp09|av01)\b", re.I)
STREAM_BITRATE_PATTERN = re.compile(r"(\d+(?:\.\d+)?)\s*Kbps", re.I)
YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}
YOUTUBE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
YOUTUBE_QUALITIES = {"best", "2160", "1440", "1080", "720", "480", "360", "audio"}
YOUTUBE_AUDIO_MODES = {"best", "all"}
YOUTUBE_SUBTITLE_MODES = {"none", "embed", "all"}
YOUTUBE_CONTAINERS = {"mkv", "mp4"}
DEFAULT_YOUTUBE_SUBTITLE_LANGS = "nl.*,en.*"
YOUTUBE_SUBTITLE_LANGS_PATTERN = re.compile(r"^[A-Za-z0-9_.*,\-]+$")
YOUTUBE_PROGRESS_PATTERN = re.compile(r"\[download\]\s+(\d{1,3}(?:\.\d+)?)%")
YOUTUBE_DESTINATION_PATTERN = re.compile(r"\[download\]\s+Destination:\s+(.+?)\s*$")
YOUTUBE_SIZE_PATTERN = re.compile(r"of\s+~?\s*([\d.]+)\s*([KMGTP]?i?B)", re.I)
YOUTUBE_FORMATS_PATTERN = re.compile(r"Downloading\s+\d+\s+format\(s\):\s*([^\r\n]+)", re.I)
YOUTUBE_SIZE_UNITS = {
    "B": 1,
    "KB": 1000,
    "KIB": 1024,
    "MB": 1000 ** 2,
    "MIB": 1024 ** 2,
    "GB": 1000 ** 3,
    "GIB": 1024 ** 3,
    "TB": 1000 ** 4,
    "TIB": 1024 ** 4,
    "PB": 1000 ** 5,
    "PIB": 1024 ** 5,
}
YOUTUBE_TITLE_SUFFIX_PATTERN = re.compile(r"\s*[-|]\s*YouTube(?:\s+Music)?\s*$", re.I)
YOUTUBE_AUDIO_SUFFIXES = {
    ".m4a",
    ".opus",
    ".mp3",
    ".aac",
    ".ogg",
    ".oga",
    ".flac",
}
YOUTUBE_MEDIA_SUFFIXES = VIDEO_SUFFIXES | YOUTUBE_AUDIO_SUFFIXES
YOUTUBE_SUBTITLE_SUFFIXES = {
    ".vtt",
    ".srt",
    ".ass",
    ".ssa",
    ".lrc",
    ".srv1",
    ".srv2",
    ".srv3",
    ".ttml",
    ".dfxp",
    ".json3",
}


def log_file_path(job_id):
    return LOG_DIR / f"{job_id}.log"


def metadata_file_path(job_id):
    return LOG_DIR / f"{job_id}.json"


def find_job_file(job_id, suffix):
    canonical = LOG_DIR / f"{job_id}{suffix}"
    if canonical.is_file():
        return canonical
    if not valid_job_id(job_id):
        return canonical
    candidates = [
        path
        for path in LOG_DIR.glob(f"{job_id} *{suffix}")
        if path.is_file()
    ]
    if not candidates:
        return canonical
    return max(candidates, key=lambda path: path.stat().st_mtime)


def find_log_file(job_id):
    return find_job_file(job_id, ".log")


def find_metadata_file(job_id):
    return find_job_file(job_id, ".json")


def job_log_paths(job_id):
    canonical = log_file_path(job_id)
    if not valid_job_id(job_id):
        return [canonical]
    return [canonical] + sorted(
        (path for path in LOG_DIR.glob(f"{job_id} *.log") if path.is_file()),
        key=lambda path: path.stat().st_mtime,
    )


def valid_job_id(job_id):
    return bool(JOB_ID_PATTERN.match(job_id or ""))


def job_id_from_log_name(name):
    return Path(str(name or "").split(" ", 1)[0]).stem


def read_archived_info(job_id):
    if not valid_job_id(job_id):
        return None
    try:
        info = json.loads(find_metadata_file(job_id).read_text(encoding="utf-8"))
        if isinstance(info, dict) and info.get("status") == "running":
            info["status"] = "interrupted"
            info["phase"] = "onderbroken"
            info["archived"] = True
        return info
    except (OSError, ValueError):
        return None


def write_archived_info(job):
    info = job.info()
    info["archived"] = True
    info["title_override"] = getattr(job, "title_override", None)
    try:
        metadata_file_path(job.id).write_text(
            json.dumps(info, ensure_ascii=False), encoding="utf-8"
        )
    except OSError:
        pass


def clean_tag(value, limit=40):
    text = str(value or "").replace("\x00", "")
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def load_settings():
    settings = dict(DEFAULT_SETTINGS)
    path = SETTINGS_FILE
    if not path.exists() and LEGACY_SETTINGS_FILE.exists():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                LEGACY_SETTINGS_FILE.read_text(encoding="utf-8"), encoding="utf-8"
            )
            LEGACY_SETTINGS_FILE.unlink()
        except OSError:
            path = LEGACY_SETTINGS_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    if not isinstance(data, dict):
        return settings
    settings["uploader_tag"] = clean_tag(data.get("uploader_tag"))
    settings["resolution_tag"] = bool(data.get("resolution_tag", True))
    settings["auto_start"] = bool(data.get("auto_start", True))
    settings["folder_movies"] = bool(data.get("folder_movies", True))
    settings["folder_series"] = bool(data.get("folder_series", False))
    settings["folder_uploader_tag"] = bool(data.get("folder_uploader_tag", False))
    settings["folder_resolution_tag"] = bool(data.get("folder_resolution_tag", False))
    settings["avoid_dv_video"] = bool(data.get("avoid_dv_video", True))
    return settings


def save_settings(data):
    current = load_settings()
    if isinstance(data, dict):
        if "uploader_tag" in data:
            current["uploader_tag"] = clean_tag(data.get("uploader_tag"))
        if "resolution_tag" in data:
            current["resolution_tag"] = bool(data.get("resolution_tag"))
        if "auto_start" in data:
            current["auto_start"] = bool(data.get("auto_start"))
        if "folder_movies" in data:
            current["folder_movies"] = bool(data.get("folder_movies"))
        if "folder_series" in data:
            current["folder_series"] = bool(data.get("folder_series"))
        if "folder_uploader_tag" in data:
            current["folder_uploader_tag"] = bool(data.get("folder_uploader_tag"))
        if "folder_resolution_tag" in data:
            current["folder_resolution_tag"] = bool(data.get("folder_resolution_tag"))
        if "avoid_dv_video" in data:
            current["avoid_dv_video"] = bool(data.get("avoid_dv_video"))
        if "max_tasks" in data:
            try:
                max_tasks = int(data.get("max_tasks"))
            except (TypeError, ValueError):
                raise ValueError("Ongeldig max aantal taken")
            max_tasks = max(1, min(100, max_tasks))
            current["max_tasks"] = max_tasks
    with _settings_lock:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(
            json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return current


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 512 * 1024
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0


def static_version(filename):
    try:
        return int(STATIC_DIR.joinpath(filename).stat().st_mtime)
    except OSError:
        return 0


@app.context_processor
def inject_static_version():
    return {"app_version": APP_DISPLAY_VERSION or APP_VERSION, "static_version": static_version}


_jobs = {}
_jobs_lock = threading.Lock()
_settings_lock = threading.Lock()
_key_db_lock = threading.Lock()
_queue_pump_lock = threading.Lock()
_queue_pump_active = {"ndl": False, "youtube": False}

_KEY_DB_HEX_RE = re.compile(r"[0-9a-f]{32}")
_KEY_DB_MANIFEST_OPTIONS = {
    "--key", "--save-dir", "--save-name", "--save-title", "--sub-file",
    "--header", "--log-file-path", "--ffmpeg-binary-path", "--decryption-binary-path",
    "--referer", "--user-agent",
}


def clean_key_db_manifest(value):
    manifest = " ".join(str(value or "").split())[:2000]
    if any(ord(ch) < 32 for ch in manifest):
        return ""
    return manifest


def extract_manifest_url(command_or_argv):
    if isinstance(command_or_argv, (list, tuple)):
        tokens = [str(token) for token in command_or_argv]
    else:
        try:
            tokens = shlex.split(str(command_or_argv or ""), posix=True)
        except ValueError:
            tokens = []
    start = 1 if tokens and Path(tokens[0]).name in BINARY_NAMES else 0
    index = start
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if token.startswith("-"):
            if token in _KEY_DB_MANIFEST_OPTIONS:
                index += 1
            continue
        candidate = token.strip()
        if _MANIFEST_URL_RE.fullmatch(candidate):
            lowered = candidate.lower()
            if any(marker in lowered for marker in (".asmx", "getplaybackresources", "/license", "/licence")):
                continue
            return clean_key_db_manifest(_clean_manifest_url(candidate))
        if candidate.lower().endswith((".mpd", ".m3u8", ".ism")):
            return clean_key_db_manifest(candidate)
    return ""


def clean_key_db_title(value):
    title = " ".join(str(value or "").split())[:200].strip()
    title = re.sub(
        r"\s*[-–—|•]\s*(?:Amazon\s+Prime\s+Video|Prime\s+Video|Netflix|VideoHub|"
        r"VTM\s*GO|Play\.tv|Disney\+)(?:\s+S\d{1,4}E\d{1,4})?\s*$",
        "",
        title,
        flags=re.I,
    )
    return title.strip(" -–—|•")[:200].strip()


def _read_key_db():
    try:
        payload = json.loads(KEY_DB_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"titles": {}}
    titles = payload.get("titles") if isinstance(payload, dict) else None
    if not isinstance(titles, dict):
        return {"titles": {}}
    result = {}
    seen_pairs = set()
    for raw_title, entries in titles.items():
        title = clean_key_db_title(raw_title)
        if not title or not isinstance(entries, list):
            continue
        items = []
        seen_kids = set()
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            kid = normalize_kid(entry.get("kid"))
            key = str(entry.get("key") or "").strip().lower()
            if not _KEY_DB_HEX_RE.fullmatch(kid) or not _KEY_DB_HEX_RE.fullmatch(key):
                continue
            pair = (kid, key)
            if pair in seen_pairs or kid in seen_kids:
                continue
            seen_pairs.add(pair)
            seen_kids.add(kid)
            try:
                updated_at = float(entry.get("updated_at") or time.time())
            except (TypeError, ValueError):
                updated_at = time.time()
            pssh = str(entry.get("pssh") or "").strip() or None
            drm_type = str(entry.get("drm_type") or "").strip().lower() or None
            items.append(
                {
                    "kid": kid,
                    "key": key,
                    "source": clean_key_db_title(entry.get("source")) or "onbekend",
                    "provider": normalize_provider(entry.get("provider")) or "other",
                    "manifest": clean_key_db_manifest(entry.get("manifest")),
                    "pssh": pssh,
                    "drm_type": drm_type,
                    "updated_at": updated_at,
                }
            )
        if items:
            result.setdefault(title, []).extend(items)
    return {"titles": result}


def _write_key_db(db):
    try:
        KEY_DB_FILE.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=str(KEY_DB_FILE.parent), prefix=".keys-", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(db, handle, ensure_ascii=False, indent=2, sort_keys=True)
            os.replace(temporary, KEY_DB_FILE)
        except OSError:
            try:
                os.unlink(temporary)
            except OSError:
                pass
    except OSError:
        pass


def save_key_pairs(title, pairs, source="onbekend", provider=None, manifest=None, pssh=None, drm_type=None):
    title = clean_key_db_title(title)
    if not title or not isinstance(pairs, dict):
        return False
    source = clean_key_db_title(source) or "onbekend"
    provider = normalize_provider(provider) or "other"
    manifest = clean_key_db_manifest(manifest)
    pssh = str(pssh or "").strip() or None
    drm_type = str(drm_type or "").strip().lower() or None
    updates = {}
    for raw_kid, raw_key in pairs.items():
        kid = normalize_kid(raw_kid)
        key = str(raw_key or "").strip().lower()
        if _KEY_DB_HEX_RE.fullmatch(kid) and _KEY_DB_HEX_RE.fullmatch(key):
            update = {"key": key, "source": source, "provider": provider, "updated_at": time.time()}
            if manifest:
                update["manifest"] = manifest
            if pssh:
                update["pssh"] = pssh
            if drm_type:
                update["drm_type"] = drm_type
            updates[kid] = update
    if not updates:
        return False
    with _key_db_lock:
        db = _read_key_db()
        pairs = {
            (item["kid"], item["key"])
            for items in db["titles"].values()
            for item in items
        }
        kid_index = {
            item["kid"]: (stored_title, item)
            for stored_title, items in db["titles"].items()
            for item in items
        }
        changed = False
        for kid, update in updates.items():
            pair = (kid, update["key"])
            existing = kid_index.get(kid)
            if pair in pairs:
                if manifest and existing and existing[1].get("manifest") != manifest:
                    existing[1]["manifest"] = manifest
                    changed = True
                continue
            if existing:
                stored_title, item = existing
                pairs.discard((kid, item["key"]))
                if stored_title != title:
                    db["titles"][stored_title] = [
                        entry for entry in db["titles"][stored_title] if entry["kid"] != kid
                    ]
                    if not db["titles"][stored_title]:
                        db["titles"].pop(stored_title, None)
                    item.update(update)
                    db["titles"].setdefault(title, []).append(item)
                    kid_index[kid] = (title, item)
                else:
                    item.update(update)
                changed = True
            else:
                item = {"kid": kid}
                item.update(update)
                db["titles"].setdefault(title, []).append(item)
                kid_index[kid] = (title, item)
                changed = True
            pairs.add(pair)
        if changed:
            _write_key_db(db)
        return changed


def save_key_pair(title, kid, key, source="onbekend", provider=None, manifest=None, pssh=None, drm_type=None):
    return save_key_pairs(title, {kid: key}, source, provider, manifest, pssh, drm_type)


def save_command_key_pairs(command, title=None, source="onbekend", provider=None, manifest=None):
    try:
        tokens = shlex.split(str(command or ""), posix=True)
    except ValueError:
        return False
    if len(tokens) < 2:
        return False
    title = clean_key_db_title(title) or clean_key_db_title(extract_title(tokens[1:]))
    if provider is None:
        provider = detect_provider(command=command, argv=tokens[1:]) or "other"
    manifest = clean_key_db_manifest(manifest) or extract_manifest_url(tokens)
    return save_key_pairs(title, decryption_key_map(tokens[1:]), source, provider, manifest)


def load_key_db():
    with _key_db_lock:
        db = _read_key_db()
        try:
            raw = json.loads(KEY_DB_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return db
        raw_titles = raw.get("titles") if isinstance(raw, dict) else None
        if not isinstance(raw_titles, dict):
            return db
        raw_keys = []
        for raw_title, entries in raw_titles.items():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                kid = normalize_kid(entry.get("kid"))
                key = str(entry.get("key") or "").strip().lower()
                if _KEY_DB_HEX_RE.fullmatch(kid) and _KEY_DB_HEX_RE.fullmatch(key):
                    raw_keys.append((str(raw_title), kid, key))
        clean_keys = [
            (title, item["kid"], item["key"])
            for title, items in db["titles"].items()
            for item in items
        ]
        if len(raw_keys) != len(clean_keys) or set(raw_keys) != set(clean_keys):
            _write_key_db(db)
        return db


def key_db_keys_for_job(title, manifest=None):
    wanted_title = clean_key_db_title(title)
    wanted_manifest = clean_key_db_manifest(manifest)
    db = load_key_db()
    pairs = {}
    for stored_title, items in db["titles"].items():
        title_match = bool(wanted_title) and clean_key_db_title(stored_title) == wanted_title
        for item in items:
            if not title_match and not (
                wanted_manifest
                and clean_key_db_manifest(item.get("manifest")) == wanted_manifest
            ):
                continue
            kid = normalize_kid(item.get("kid"))
            key = str(item.get("key") or "").strip().lower()
            if _KEY_DB_HEX_RE.fullmatch(kid) and _KEY_DB_HEX_RE.fullmatch(key):
                pairs[kid] = key
    return pairs


BINARY_NAMES = {"N_m3u8DL-RE", "N_m3u8DL-RE.exe"}
PHASE_PATTERNS = (
    ("parsing", re.compile(r"parsing streams|loading url|content matched|selected streams|extracted,? there are", re.I)),
    ("downloading", re.compile(r"start downloading|reading media info|binary merging|extracting[^\r\n]*subtitle|pssh\(wv\)|kid:", re.I)),
    ("decrypting", re.compile(r"decrypting using", re.I)),
    ("muxing", re.compile(r"muxing to|cleaning files|rename to", re.I)),
)
TERMINAL_PHASES = {"muxing", "klaar", "gefaald", "geannuleerd"}
PROGRESS_PATTERN = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%")
ANSI_PATTERN = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
ANSI_TOKEN_PATTERN = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|.", re.S)
UNSHACKLE_GROUP_PATTERN = re.compile(
    r"^\s*[│┃\s]*\d+\s+(Videos?|Audios?|Subtitles?|Closed Captions?|Chapters?|Attachments?)\s*[│┃]?\s*$",
    re.I,
)
UNSHACKLE_BRANCH_PATTERN = re.compile(
    r"^\s*[│┃\s]*[├└][─═-]{1,}\s*(.+?)\s*[│┃]?\s*$"
)
UNSHACKLE_BOX_GLYPH_PATTERN = re.compile(r"^[\s│┃┌┐└┘├┤┬┴┼─═╭╮╰╯]+$")
UNSHACKLE_LIST_BITRATE_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:kbps|kb/s)", re.I
)
UNSHACKLE_CHANNELS_PATTERN = re.compile(r"^(?:[1-8](?:\.[0-9])?)$")


def _unshackle_track_bitrate(item):
    text = " ".join(str(item.get(key) or "") for key in ("details", "name"))
    match = UNSHACKLE_LIST_BITRATE_PATTERN.search(text)
    return int(round(float(match.group(1)))) if match else None


def _unshackle_track_channels(item):
    for part in str(item.get("details") or "").split(" · "):
        if UNSHACKLE_CHANNELS_PATTERN.fullmatch(part.strip()):
            return part.strip()
    return None
UNSHACKLE_TRACK_PROGRESS_PATTERN = re.compile(
    r"([━╸╺\-─]{6,})\s*•\s*([^•]+?)\s*•\s*(.+)$"
)
UNSHACKLE_SPINNER_FRAME_PATTERN = re.compile(
    r"[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]|[━╸╺─]{4,}|•\s*(?:\d{2}:\d{2}|--:--)\s*•"
)
UNSHACKLE_TERMINAL_STATES = {"Downloaded", "Decrypted", "SKIPPED", "Merging", "LICENSED"}
TIMESTAMP_PATTERN = re.compile(r"(?=\d{2}:\d{2}:\d{2}\.\d{3}\s)")
HIDDEN_DIRS = {"@eaDir", "#recycle", "#snapshot", "@tmp", "$RECYCLE.BIN"}
LANGUAGE_LABELS = {
    "nederlands": "Nederlands",
    "nld": "Nederlands",
    "dut": "Nederlands",
    "nl": "Nederlands",
    "nl-be": "Vlaams",
    "vlaams": "Vlaams",
    "flemish": "Vlaams",
    "english": "Engels",
    "eng": "Engels",
    "en": "Engels",
    "en-au": "Engels (AU)",
    "en-gb": "Engels (UK)",
    "frans": "Frans",
    "fra": "Frans",
    "fre": "Frans",
    "fr": "Frans",
    "fr-fr": "Frans",
    "fr-ca": "Frans (Canada)",
    "duits": "Duits",
    "deu": "Duits",
    "ger": "Duits",
    "de": "Duits",
    "spaans": "Spaans",
    "spa": "Spaans",
    "es": "Spaans",
    "italiaans": "Italiaans",
    "ita": "Italiaans",
    "it": "Italiaans",
    "portugees": "Portugees",
    "por": "Portugees",
    "pt": "Portugees",
    "japans": "Japans",
    "jpn": "Japans",
    "ja": "Japans",
    "koreaans": "Koreaans",
    "kor": "Koreaans",
    "ko": "Koreaans",
    "chinees": "Chinees",
    "zho": "Chinees",
    "chi": "Chinees",
    "zh": "Chinees",
    "russisch": "Russisch",
    "rus": "Russisch",
    "ru": "Russisch",
    "arabisch": "Arabisch",
    "ara": "Arabisch",
    "ar": "Arabisch",
    "hindi": "Hindi",
    "hin": "Hindi",
    "hi": "Hindi",
}
LANGUAGE_CANONICAL_CODES = {
    "nl": "nl",
    "nld": "nl",
    "dut": "nl",
    "nl-nl": "nl",
    "nl-be": "nl-be",
    "vlaams": "nl-be",
    "flemish": "nl-be",
    "en": "en",
    "eng": "en",
    "fr": "fr",
    "fra": "fr",
    "fre": "fr",
    "de": "de",
    "deu": "de",
    "ger": "de",
    "es": "es",
    "spa": "es",
    "it": "it",
    "ita": "it",
    "pt": "pt",
    "por": "pt",
    "ja": "ja",
    "jpn": "ja",
    "ko": "ko",
    "kor": "ko",
    "zh": "zh",
    "zho": "zh",
    "chi": "zh",
    "ru": "ru",
    "rus": "ru",
    "ar": "ar",
    "ara": "ar",
    "hi": "hi",
    "hin": "hi",
}
LANGUAGE_SELECTOR_PATTERNS = {
    "nl": ("^nl$", "^nld$", "^dut$", "^nl-NL$"),
    "nl-be": ("^nl-BE$",),
    "en": ("^en(-[A-Za-z0-9]+)?$", "^eng$"),
    "fr": ("^fr(-[A-Za-z0-9]+)?$", "^fra$", "^fre$"),
    "de": ("^de(-[A-Za-z0-9]+)?$", "^deu$", "^ger$"),
    "es": ("^es(-[A-Za-z0-9]+)?$", "^spa$"),
    "it": ("^it(-[A-Za-z0-9]+)?$", "^ita$"),
    "pt": ("^pt(-[A-Za-z0-9]+)?$", "^por$"),
    "ja": ("^ja(-[A-Za-z0-9]+)?$", "^jpn$"),
    "ko": ("^ko(-[A-Za-z0-9]+)?$", "^kor$"),
    "zh": ("^zh(-[A-Za-z0-9]+)?$", "^zho$", "^chi$"),
    "ru": ("^ru(-[A-Za-z0-9]+)?$", "^rus$"),
    "ar": ("^ar(-[A-Za-z0-9]+)?$", "^ara$"),
    "hi": ("^hi(-[A-Za-z0-9]+)?$", "^hin$"),
}
SIMPLE_LANGUAGE_SELECTOR_PATTERN = re.compile(
    r"^(?:lang=)?"
    r"(?P<codes>\^[A-Za-z]{2,3}(?:-[A-Za-z0-9]+)?\$"
    r"(?:\|\^[A-Za-z]{2,3}(?:-[A-Za-z0-9]+)?\$)*)"
    r"(?P<modifier>:(?:for=(?:best\d*|worst\d*|all)))?$",
    re.I,
)


def build_language_pattern(mapping):
    alternatives = "|".join(sorted((re.escape(code) for code in mapping), key=len, reverse=True))
    return re.compile(r"(?<!\w)(" + alternatives + r")(?!\w)", re.I)


LANGUAGE_REGION_LABELS = {code: label for code, label in LANGUAGE_LABELS.items() if "-" in code}
LANGUAGE_CODE_LABELS = {code: label for code, label in LANGUAGE_LABELS.items() if len(code) <= 3}
LANGUAGE_NAME_LABELS = {code: label for code, label in LANGUAGE_LABELS.items() if len(code) > 3 and "-" not in code}
LANGUAGE_REGION_PATTERN = build_language_pattern(LANGUAGE_REGION_LABELS)
LANGUAGE_CODE_PATTERN = build_language_pattern(LANGUAGE_CODE_LABELS)
LANGUAGE_NAME_PATTERN = build_language_pattern(LANGUAGE_NAME_LABELS)
RESOLUTION_PATTERN = re.compile(r"(?<!\w)(\d{3,4}[xX]\d{3,4})(?!\w)")
STREAM_LINE_PATTERN = re.compile(r"^(Vid|Aud|Sub|Text)\b", re.I)
SELECTED_STREAMS_PATTERN = re.compile(r"selected streams\s*:", re.I)
NO_MATCHED_STREAMS_PATTERN = re.compile(
    r"no (?:matched )?streams? (?:were )?(?:found|selected|to download)", re.I
)
LOG_LEVEL_PATTERN = re.compile(r"^\s*(?:INFO|WARN|WARNING|ERROR|DEBUG|TRACE)\s*:\s*", re.I)
TIMESTAMP_LINE_PATTERN = re.compile(r"^\s*\d{2}:\d{2}:\d{2}\.\d{3}\s+")
STREAM_KIND_MAP = {"vid": "video", "aud": "audio", "sub": "subtitle", "text": "subtitle"}
STREAM_LABELS = {"video": "Video", "audio": "Audio", "subtitle": "Ondertiteling"}
STREAM_IGNORE_PATTERN = re.compile(r"segments|~\s*\d|\d+\s*%", re.I)
PROGRESS_LINE_PATTERN = re.compile(
    r"^(Vid|Aud|Sub|Text)\s+(.+?)\s*(?:-{3,}\s*)?(\d+)\s*/\s*(\d+)\s+(\d+(?:\.\d+)?)\s*%\s*(.*)$",
    re.I,
)
SEGMENT_PART_PATTERN = re.compile(r"\s*[\(\[]\s*\d+\s*/\s*\d+\s*[\)\]]", re.I)
PROGRESS_STATUS_WORD_PATTERN = re.compile(
    r"\s*(?:Downloading|Decrypting|Merging|Extracting|Downloaded|Decrypted|SKIPPED)\b.*$",
    re.I,
)
STANDALONE_PERCENT_PATTERN = re.compile(r"^\d{1,3}(?:\.\d+)?\s*%$")
KEY_PAIR_PATTERN = re.compile(r"\b([0-9a-fA-F]{32})\s*:\s*([0-9a-fA-F]{32})\b")
STREAM_STATUS_BAR_PATTERN = re.compile(
    r"^(?:\d{2}:\d{2}:\d{2}\.\d{3}\s+\w+\s*:\s*)?"
    r"(Vid|Aud|Sub|Text)\b.*"
    r"\b(?:Downloading|Decrypting|Merging|Extracting|Muxing|Finalizing|Processing completed)\b",
    re.I,
)
DASH_AD_PERIOD_REGEX = (
    r"(mid-roll|mid_roll|midroll|pre-roll|pre_roll|preroll|"
    r"post-roll|post_roll|postroll|ad-pod|ad_pod|adpod|ad-break|ad_break|adbreak|"
    r"bump|bumper|promo|break)"
)
DASH_AD_URL_KEYWORD = r"dai\.google\.com/segments/redirect"
AD_PERIOD_PATTERN = re.compile(DASH_AD_PERIOD_REGEX, re.I)
TRACK_HINT_PATTERN = re.compile(r"^(?:video|audio|stream|text|sub)[A-Za-z0-9_=:-]*$", re.I)


@app.before_request
def require_auth():
    if request.path in {"/api/extension/submit", "/api/extension/cookies"}:
        return None
    if not WEB_USER or not WEB_PASSWORD:
        return None
    auth = request.authorization
    if auth and auth.username == WEB_USER and auth.password == WEB_PASSWORD:
        return None
    return Response(
        "Authentication required",
        401,
        {"WWW-Authenticate": 'Basic realm="N_m3u8DL-RE"'},
    )


@app.after_request
def add_cors(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Ext-Token"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    return response


def strip_option(tokens, name, has_value=True):
    kept = []
    value = None
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token == name:
            if has_value and i + 1 < len(tokens):
                value = tokens[i + 1]
                i += 2
            else:
                i += 1
            continue
        if token.startswith(name + "="):
            value = token[len(name) + 1 :]
            i += 1
            continue
        kept.append(token)
        i += 1
    return kept, value


def safe_dir(value):
    if not value:
        return DOWNLOAD_DIR
    candidate = Path(value.replace("\\", "/"))
    if not candidate.is_absolute():
        candidate = DOWNLOAD_DIR / candidate
    candidate = candidate.resolve()
    if candidate != DOWNLOAD_DIR and DOWNLOAD_DIR not in candidate.parents:
        raise ValueError("--save-dir moet binnen /downloads blijven")
    return candidate


def safe_name(value, limit=120):
    name = value.replace("\\", "/").rsplit("/", 1)[-1]
    name = name.replace("\x00", "").strip()
    name = name[:limit].rstrip(" ._")
    return name or "download"


def _strip_source_labels(value):
    name = re.sub(
        r"^(?:Amazon\s+)?Prime\s+Video[\s_\-–—:|]+", "", str(value or ""), flags=re.I
    )
    name = SOURCE_LABEL_RE.sub("", name).strip()
    name = re.sub(r"\s*[-–—]\s*Kijk\s+gratis\s+online\b", "", name, flags=re.I)
    name = re.sub(r"\s{2,}", " ", name).strip()
    return name


def _clean_series_label(value):
    name = _strip_source_labels(safe_name(value, limit=120))
    name = VRT_DATETIME_RE.sub("", name)
    name = VRT_NOISE_RE.sub("", name)
    name = re.sub(r"\bCrFX\b", "", name, flags=re.I)
    name = re.sub(
        r"\s*[-��]\s*(?:Seizoen|Season)\s*\d+(?=\s*(?:[-��]\s*)?S\d{1,3}[EA]\d{1,4}\b|$)",
        "",
        name,
        flags=re.I,
    ).strip()
    match = re.match(
        r"^(?P<title>.+?)\s*[-–—]\s*(?:Seizoen|Season)\s*\d+\s+"
        r"(?P<code>S\d{1,3}E\d{1,4})\b",
        name,
        re.I,
    )
    if match:
        title = match.group("title").strip(" -–—:|")
        return f"{title} {match.group('code').upper()}"
    code_match = SERIES_CODE_PATTERN.search(name)
    if code_match:
        code = code_match.group(1).upper()
        prefix = name[: code_match.start()]
        prefix = EPISODE_NOISE_RE.sub("", prefix)
        prefix = re.sub(r"\s+-\s*$", "", prefix).strip(" -–—:|")
        prefix = re.sub(r"\s{2,}", " ", prefix)
        suffix = name[code_match.end():]
        suffix = _strip_source_labels(suffix).strip(" )-–—:|")
        parts = [part for part in (prefix, code, suffix) if part]
        if parts and parts[0] != "download":
            return " ".join(parts)
    if SERIES_TITLE_PATTERN.search(name):
        prefix = name[: SERIES_TITLE_PATTERN.search(name).start()]
        code = SERIES_TITLE_PATTERN.search(name).group(0)
        suffix = name[SERIES_TITLE_PATTERN.search(name).end() :]
        prefix = EPISODE_NOISE_RE.sub("", prefix)
        prefix = re.sub(r"\s+-\s*$", "", prefix).strip(" -–—:|")
        prefix = re.sub(r"\s{2,}", " ", prefix)
        suffix = _strip_source_labels(suffix).strip(" )-–—:|")
        return " ".join(part for part in (prefix, code.upper(), suffix) if part)
    return name


def slug_to_title(slug):
    parts = re.split(r"[-_]+", str(slug or ""))
    out = []
    for index, part in enumerate(parts):
        lower = part.lower()
        if index == 0 or lower not in VRTMAX_URL_TITLE_LOWER_WORDS:
            out.append(lower.capitalize())
        else:
            out.append(lower)
    return " ".join(out)


def is_vrtmax_page(page_url):
    return bool(re.search(r"vrt\.be/vrtmax|vrtmax", str(page_url or ""), re.I))


def vrtmax_url_title(page_url):
    try:
        parts = [part for part in urlparse(str(page_url or "")).path.split("/") if part]
    except ValueError:
        return ""
    ignore = {
        "vrtmax", "a-z", "films", "series", "seizoen", "season",
        "aflevering", "episode", "film", "films",
    }
    candidates = [
        part for part in parts
        if part.lower() not in ignore and not re.fullmatch(r"\d{1,4}[a-z]?", part)
    ]
    if not candidates:
        return ""
    return slug_to_title(candidates[-1])


def _title_year(title, year, meta=None):
    year_match = re.search(r"(?:19|20)\d{2}", str(year or ""))
    if not year_match:
        return title
    value = year_match.group(0)
    number = int(value)
    if number < 1900 or number > datetime.now().year + 2:
        return title
    if isinstance(meta, dict) and meta.get("is_episodic") is True:
        return title
    page_url = ""
    provider = ""
    if isinstance(meta, dict):
        page_url = str(meta.get("pageUrl") or meta.get("url") or "")
        provider = str(meta.get("provider") or "")
    if is_vrtmax_page(page_url):
        url_title = vrtmax_url_title(page_url)
        if url_title:
            title = url_title
    if re.search(rf"\b{re.escape(value)}\b", title):
        return title
    title_key = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    plain_year = (
        provider in {"netflix", "play-tv", "streamz"}
        or title_key in MOVIE_PLAIN_YEAR_TITLES
        or re.search(r"netflix\.com|play\.tv|streamz\.be", page_url, re.I)
    )
    return f"{title} {value}" if plain_year else f"{title} ({value})"


def title_from_meta(meta):
    if not isinstance(meta, dict):
        return None
    title = _clean_series_label(meta.get("title"))
    if not title or title == "download":
        return None
    page_url = str(
        meta.get("pageUrl")
        or meta.get("page_url")
        or meta.get("url")
        or meta.get("webpage_url")
        or ""
    )
    url_season, url_episode, url_title = episode_code_from_page_url(page_url)
    provider = str(meta.get("provider") or "")
    year_match = re.search(r"(?:19|20)\d{2}", str(meta.get("year") or ""))
    try:
        season = int(meta.get("season"))
        episode = int(meta.get("episode"))
    except (TypeError, ValueError):
        season = episode = None
    if (not season or not episode) and url_season and url_episode:
        season, episode = int(url_season), int(url_episode)
    episode_code = canonical_episode_code(season, episode)
    fallback_key = re.sub(
        r"[^a-z0-9]+", " ", MOVIE_CODE_RE.sub("", title).lower()
    ).strip()
    movie_year = (
        year_match.group(0)
        if year_match
        else MOVIE_YEAR_FALLBACKS.get(fallback_key, "")
        if not episode_code
        else ""
    )
    if movie_year and meta.get("is_episodic") is not True:
        title = MOVIE_CODE_RE.sub("", title).strip()
        return _title_year(title, movie_year, meta)
    if episode_code and meta.get("is_episodic") is not False:
        base = EPISODE_NOISE_RE.sub("", title)
        base = VRT_DATETIME_RE.sub("", base)
        base = VRT_NOISE_RE.sub("", base)
        base = VRT_YEAR_RE.sub("", base)
        base = SERIES_TITLE_PATTERN.sub("", base)
        base = re.sub(r"\s+-\s+S\d{1,3}\s*[-:]\s*(?:Aflevering|Afl\.?|Episode|Ep\.?)\s*\d{1,4}\b.*$", "", base, flags=re.I)
        base = re.sub(r"\s*[-–—]\s*Seizoen\s+\d{1,3}.*$", "", base, flags=re.I)
        base = re.sub(r"\bCrFX\b", "", base, flags=re.I)
        base = re.sub(r"\s{2,}", " ", base).strip(" -–—:|")
        if not base or base.lower() == "download":
            base = url_title or title
        return f"{base} {episode_code}".strip()
    normalized = normalize_series_name(title)
    if normalized:
        return normalized
    title = MOVIE_CODE_RE.sub("", title).strip()
    return _title_year(title, meta.get("year"), meta)


def is_series_title(name):
    return bool(SERIES_TITLE_PATTERN.search(str(name or "")))


def canonical_episode_code(season, episode):
    try:
        season = int(season)
        episode = int(episode)
    except (TypeError, ValueError):
        return ""
    if season < 1 or episode < 1:
        return ""
    return f"S{season:02d}E{episode:02d}"


def normalize_episode_code(code):
    value = str(code or "").strip().upper()
    match = re.fullmatch(r"S(\d{1,3})[EA](\d{1,4})", value)
    if not match:
        return ""
    return canonical_episode_code(match.group(1), match.group(2))


def episode_code_from_page_url(page_url):
    try:
        parts = [part for part in urlparse(str(page_url or "")).path.split("/") if part]
    except ValueError:
        return "", "", ""
    if not parts:
        return "", "", ""
    slug = parts[-1]
    match = VRTMAX_SLUG_EP_RE.match(slug)
    if not match:
        return "", "", ""
    season = str(int(match.group("season")))
    episode = str(int(match.group("episode")))
    title = slug_to_title(match.group("title")) or ""
    return season, episode, title


def normalize_series_name(value):
    if not value:
        return None
    name = _clean_series_label(value)
    if not name or name == "download":
        return None
    name = VRT_DATETIME_RE.sub("", name)
    name = VRT_NOISE_RE.sub("", name)
    name = VRT_YEAR_RE.sub("", name)
    if is_series_title(name):
        return re.sub(r"(?<!\S)S(\d{1,3})[Aa](\d{1,4})(?!\S)", lambda m: canonical_episode_code(m.group(1), m.group(2)), name, flags=re.I)
    code_match = SERIES_CODE_PATTERN.search(name)
    if code_match:
        code = normalize_episode_code(code_match.group(1))
        if code:
            title = name[: code_match.start()]
            title = EPISODE_NOISE_RE.sub("", title)
            title = re.sub(r"\s+-\s*$", "", title).strip(" -:|")
            title = re.sub(r"\s{2,}", " ", title)
            suffix = name[code_match.end():]
            suffix = _strip_source_labels(suffix).strip(" )-:|")
            suffix = re.sub(r"\bCrFX\b", "", suffix, flags=re.I).strip(" -:|")
            parts = [part for part in (title, code, suffix) if part]
            if parts and parts[0] != "download":
                return " ".join(parts)
    for pattern in SERIES_NAME_PATTERNS:
        match = pattern.match(name)
        if not match:
            continue
        title = safe_name(match.group("title"), limit=120)
        title = re.sub(r"[\s\-–—:|]+$", "", title).strip()
        season = int(match.group("season"))
        episode = int(match.group("episode"))
        if title and title != "download" and season and episode:
            return f"{title} S{season:02d}E{episode:02d}"
    return None


def folder_tags(settings, resolution=None):
    uploader = clean_tag(settings.get("uploader_tag"))
    tags = []
    if resolution and settings.get("folder_resolution_tag"):
        tags.append(resolution)
    if uploader and settings.get("folder_uploader_tag"):
        tags.append(uploader)
    return tags


def job_folder_name(save_dir, save_name, settings=None):
    if not save_name or save_dir == DOWNLOAD_DIR:
        return None
    settings = settings or load_settings()
    uploader = clean_tag(settings.get("uploader_tag"))
    base = strip_name_tags(save_name, [uploader])
    candidates = {
        safe_name(base, limit=80),
        safe_name(save_name, limit=80),
    }
    if uploader:
        candidates.add(safe_name(append_name_tags(base, [uploader]), limit=80))
    return save_dir.name if save_dir.name in candidates else None


def append_name_tags(name, tags):
    if not name:
        return name
    parts = [name]
    lowered = name.lower()
    for tag in tags:
        cleaned = clean_tag(tag)
        if cleaned and cleaned.lower() not in lowered:
            parts.append(cleaned)
            lowered = " ".join(parts).lower()
    return " ".join(parts)


def option_value(argv, option):
    for index, token in enumerate(argv):
        if token == option and index + 1 < len(argv):
            return argv[index + 1]
        if token.startswith(option + "="):
            return token[len(option) + 1 :]
    return None


STREAM_OPTIONS = {
    "video": ("--select-video", "-sv"),
    "audio": ("--select-audio", "-sa"),
    "subtitle": ("--select-subtitle", "-ss"),
}


def stream_selectors(argv):
    result = {}
    for kind, options in STREAM_OPTIONS.items():
        for option in options:
            value = option_value(argv, option)
            if value is not None:
                result[kind] = value
                break
    return result


def canonical_language_code(code):
    value = str(code or "").strip().lower()
    if not value:
        return None
    exact = LANGUAGE_CANONICAL_CODES.get(value)
    if exact:
        return exact
    return LANGUAGE_CANONICAL_CODES.get(value.split("-", 1)[0])


def expand_language_selector(value):
    text = re.sub(r"\(\?:", "(", str(value or "").strip())
    match = SIMPLE_LANGUAGE_SELECTOR_PATTERN.fullmatch(text)
    if not match:
        return text
    patterns = []
    for code in re.findall(
        r"\^([A-Za-z]{2,3}(?:-[A-Za-z0-9]+)?)\$", match.group("codes")
    ):
        canonical = canonical_language_code(code)
        expanded = (
            LANGUAGE_SELECTOR_PATTERNS[canonical]
            if canonical
            else (f"^{re.escape(code)}$",)
        )
        for pattern in expanded:
            if pattern not in patterns:
                patterns.append(pattern)
    selector = "lang=" + "|".join(patterns)
    modifier = match.group("modifier") or ""
    return selector + modifier


def expand_language_selectors(tokens):
    result = list(tokens)
    options = STREAM_OPTIONS["audio"] + STREAM_OPTIONS["subtitle"]
    for index, token in enumerate(result):
        for option in options:
            if token == option and index + 1 < len(result):
                result[index + 1] = expand_language_selector(result[index + 1])
            elif token.startswith(option + "="):
                result[index] = (
                    option + "=" + expand_language_selector(token[len(option) + 1 :])
                )
    return result


def selector_for_tracks(tracks):
    if not isinstance(tracks, (list, tuple)):
        raise ValueError("Ongeldige streamselectie")
    values = []
    for item in tracks:
        value = str(item).strip()
        if not value:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_ =.()\-]+", value):
            raise ValueError("Ongeldig stream-id")
        if value not in values:
            values.append(value)
    if not values:
        return "for=all"
    values.sort(key=lambda value: (0, int(value)) if value.isdigit() else (1, value))
    return "id=^(" + "|".join(re.escape(value) for value in values) + ")$:for=all"


def selected_track_ids(value):
    text = str(value or "")
    match = re.match(r"id=\^\((.*)\)\$(?::|$)", text, re.I)
    if match:
        return {
            re.sub(r"\\(.)", r"\1", item).strip()
            for item in re.split(r"(?<!\\)\|", match.group(1))
            if re.sub(r"\\(.)", r"\1", item).strip()
        }
    match = re.search(r"id=(?:\^\()?([^):]+)", text, re.I)
    if not match:
        return set()
    return {
        item.strip().replace("\\ ", " ")
        for item in match.group(1).split("|")
        if item.strip().replace("\\ ", " ")
    }


def is_exact_id_selector(value):
    parts = str(value or "").strip().split(":")
    return bool(parts) and parts[0].startswith("id=") and all(
        part.startswith("for=") for part in parts[1:]
    )


def manifest_attribute(element, name):
    value = element.get(name)
    if value is not None:
        return str(value)
    for key, candidate in element.attrib.items():
        if local_name(key) == name:
            return str(candidate)
    return ""


def manifest_role(element):
    values = []
    for child in element.iter():
        if local_name(child.tag) == "Role":
            value = str(child.get("value") or "").strip()
            if value:
                values.append(value)
    return ",".join(sorted(set(values)))


def manifest_period_is_ad(period):
    parts = [period.get("id", "")]
    for element in period.iter():
        if local_name(element.tag) == "BaseURL" and element.text:
            parts.append(element.text)
        for key in ("media", "initialization", "index"):
            value = element.get(key)
            if value:
                parts.append(value)
    blob = " ".join(parts)
    return bool(
        AD_PERIOD_PATTERN.search(period.get("id", ""))
        or re.search(r"dai\.google\.com|googlevideo\.com|dclk_video_ads", blob, re.I)
    )


def manifest_representation_signature(kind, representation, adaptation):
    mime = manifest_attribute(representation, "mimeType") or manifest_attribute(
        adaptation, "mimeType"
    )
    lang = manifest_attribute(representation, "lang") or manifest_attribute(
        adaptation, "lang"
    )
    codecs = manifest_attribute(representation, "codecs") or manifest_attribute(
        adaptation, "codecs"
    )
    bandwidth = manifest_attribute(representation, "bandwidth")
    role = manifest_role(adaptation)
    if kind == "video":
        return (
            kind,
            manifest_attribute(representation, "width")
            or manifest_attribute(adaptation, "width"),
            manifest_attribute(representation, "height")
            or manifest_attribute(adaptation, "height"),
            codecs,
            bandwidth,
            role,
        )
    if kind == "audio":
        return (
            kind,
            lang,
            codecs,
            manifest_attribute(representation, "audioSamplingRate")
            or manifest_attribute(adaptation, "audioSamplingRate"),
            bandwidth,
            role,
        )
    return (kind, lang, mime, bandwidth, role)


def expand_multi_period_selectors(selectors, tokens):
    if not is_dash_input(tokens):
        return selectors
    candidates = {
        kind: value
        for kind, value in selectors.items()
        if kind in STREAM_OPTIONS and is_exact_id_selector(value)
    }
    if not candidates:
        return selectors
    source = find_manifest_input(tokens)
    if not source:
        return selectors
    text = fetch_manifest_text(source, extract_headers(tokens))
    if not text:
        return selectors
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return selectors
    periods = [element for element in root.iter() if local_name(element.tag) == "Period"]
    if len(periods) < 2:
        return selectors
    entries = []
    for period in periods:
        if manifest_period_is_ad(period):
            continue
        for adaptation in period.iter():
            if local_name(adaptation.tag) != "AdaptationSet":
                continue
            mime = manifest_attribute(adaptation, "mimeType").lower()
            content_type = manifest_attribute(adaptation, "contentType").lower()
            if mime.startswith("video/") or content_type == "video":
                kind = "video"
            elif mime.startswith("audio/") or content_type == "audio":
                kind = "audio"
            elif (
                mime.startswith("text/")
                or "ttml" in mime
                or content_type in ("text", "subtitle", "subtitles")
            ):
                kind = "subtitle"
            else:
                continue
            for representation in adaptation:
                if local_name(representation.tag) != "Representation":
                    continue
                track = str(representation.get("id") or "").strip()
                if not track:
                    continue
                entries.append(
                    (
                        kind,
                        track,
                        manifest_representation_signature(kind, representation, adaptation),
                    )
                )
    if not entries:
        return selectors
    by_id = {track: (kind, signature) for kind, track, signature in entries}
    by_signature = {}
    for kind, track, signature in entries:
        by_signature.setdefault((kind, signature), []).append(track)
    result = dict(selectors)
    for kind, value in candidates.items():
        chosen = selected_track_ids(value)
        if not chosen:
            continue
        expanded = []
        for track in chosen:
            entry = by_id.get(track)
            if entry and entry[0] == kind:
                expanded.extend(by_signature.get((kind, entry[1]), [track]))
            else:
                expanded.append(track)
        expanded = list(dict.fromkeys(expanded))
        if expanded and set(expanded) != chosen:
            result[kind] = selector_for_tracks(expanded)
    return result


def stream_text(stream):
    if not isinstance(stream, dict):
        return ""
    return f"{stream.get('details', '')} {stream.get('raw', '')}"


def stream_is_dv(stream):
    return bool(DV_STREAM_CODEC_PATTERN.search(stream_text(stream)))


def stream_is_non_dv(stream):
    return bool(NON_DV_STREAM_CODEC_PATTERN.search(stream_text(stream)))


def stream_bitrate(stream):
    match = STREAM_BITRATE_PATTERN.search(stream_text(stream))
    return float(match.group(1)) if match else 0.0


def stream_resolution_pixels(stream):
    text = f"{stream.get('resolution') or ''} {stream_text(stream)}"
    match = RESOLUTION_PATTERN.search(text)
    if not match:
        return 0
    width, height = re.split(r"[xX]", match.group(1))
    return int(width) * int(height)


def best_stream(streams):
    return max(streams, key=lambda item: (stream_resolution_pixels(item), stream_bitrate(item)))


def prefer_non_dv_selectors(selectors, video_streams, selected_streams=None):
    value = selectors.get("video")
    if not value or DV_STREAM_CODEC_PATTERN.search(str(value)):
        return selectors
    selected_ids = selected_track_ids(value)
    streams = [item for item in (video_streams or []) if isinstance(item, dict)]
    if selected_ids:
        selected = [item for item in streams if str(item.get("track")) in selected_ids]
        if not selected:
            selected = [
                item
                for item in (selected_streams or [])
                if isinstance(item, dict)
                and str(item.get("track")) in selected_ids
            ]
    else:
        selected = [
            item
            for item in (selected_streams or [])
            if isinstance(item, dict) and stream_is_dv(item)
        ]
        if not selected:
            match = re.search(r"res=(?:\^)?(\d{3,4})x", str(value), re.I)
            if match:
                width = match.group(1)
                selected = [
                    item
                    for item in streams
                    if str(item.get("resolution") or "").startswith(width + "x")
                    and stream_is_dv(item)
                ]
    if not any(stream_is_dv(item) for item in selected):
        return selectors
    alternatives = [item for item in streams if stream_is_non_dv(item)]
    if not alternatives:
        return selectors
    resolutions = []
    for item in selected:
        resolution = item.get("resolution")
        if resolution not in resolutions:
            resolutions.append(resolution)
    tracks = []
    for resolution in resolutions:
        pool = [item for item in alternatives if item.get("resolution") == resolution]
        if not pool:
            pool = alternatives
        best = max(pool, key=stream_bitrate)
        track = str(best.get("track") or "").strip()
        if track and track not in tracks:
            tracks.append(track)
    if not tracks:
        return selectors
    result = dict(selectors)
    result["video"] = selector_for_tracks(tracks)
    return result


def rewrite_stream_selectors(command, selectors):
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError as exc:
        raise ValueError("Ongeldig commando") from exc

    cleaned = {}
    for kind, value in selectors.items():
        if kind not in STREAM_OPTIONS or value is None:
            continue
        value = str(value).replace("\r", " ").replace("\n", " ").strip()
        if "\x00" in value:
            raise ValueError("Ongeldig teken in streamselectie")
        if len(value) > 200:
            raise ValueError("Streamselectie is te lang")
        cleaned[kind] = value

    for options in STREAM_OPTIONS.values():
        for option in options:
            tokens, _ = strip_option(tokens, option)
    for kind, options in STREAM_OPTIONS.items():
        value = cleaned.get(kind)
        if value:
            tokens += [options[0], value]
    return shlex.join(tokens)


def strip_name_tags(name, tags):
    result = str(name or "")
    for tag in tags:
        cleaned = clean_tag(tag)
        if cleaned:
            result = re.sub(
                rf"(?<!\S){re.escape(cleaned)}(?!\S)", "", result, flags=re.I
            )
    return re.sub(r"\s+", " ", result).strip()


def _resolution_label(width, height):
    try:
        width = int(width)
        height = int(height)
    except (TypeError, ValueError):
        return None
    if width <= 0 and height <= 0:
        return None
    if width > 0 and height > 0 and width >= height:
        height = max(height, round(width * 9 / 16))
    elif width > 0 and height <= 0:
        height = round(width * 9 / 16)
    return f"{height}p" if height > 0 else None


def probe_video_resolution(path):
    binary = shutil.which(str(FFPROBE_BINARY)) if FFPROBE_BINARY else None
    if not binary or not Path(binary).exists():
        return None
    try:
        result = subprocess.run(
            [
                binary,
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_entries",
                "stream=width,height",
                "-of",
                "csv=p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    labels = []
    for line in result.stdout.splitlines():
        match = re.fullmatch(r"\s*(\d+)\s*,\s*(\d+)\s*", line)
        if not match:
            continue
        label = _resolution_label(match.group(1), match.group(2))
        if label:
            labels.append((int(label[:-1]), label))
    return max(labels)[1] if labels else None


def find_output_video(job):
    directory = job.save_dir
    if not directory or not directory.is_dir():
        return None
    files = [
        path
        for path in directory.rglob("*")
        if path.is_file()
        and path.suffix.lower() in VIDEO_SUFFIXES
        and path.stat().st_mtime >= (job.started or 0) - 2
    ]
    if not files:
        files = [
            path
            for path in directory.rglob("*")
            if path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES
        ]
    return max(files, key=lambda path: path.stat().st_mtime) if files else None


def apply_effective_resolution(job):
    if not job.resolution_tag:
        return None
    video = find_output_video(job)
    if video is None:
        app.logger.warning("resolutie-tag: geen mediabestand gevonden in %s", job.save_dir)
        return None
    resolution = probe_video_resolution(video)
    if not resolution:
        app.logger.warning("resolutie-tag: geen resolutie voor %s", video)
        return None
    settings = load_settings()
    uploader = clean_tag(settings.get("uploader_tag"))
    old_name = job.save_name or video.stem
    base_name = strip_name_tags(old_name, [resolution, uploader])
    base_name = re.sub(RESOLUTION_TAG_PATTERN, "", base_name)
    base_name = re.sub(r"\s+", " ", base_name).strip() or "download"
    file_tags = [resolution]
    if uploader:
        file_tags.append(uploader)
    new_name = append_name_tags(base_name, file_tags)
    app.logger.warning("resolutie-tag: %s -> %s", old_name, new_name)
    directory = video.parent
    renamed_file = False
    for path in sorted(directory.iterdir()):
        if not path.is_file():
            continue
        if path.name == old_name or path.name.startswith(old_name + "."):
            target = path.with_name(new_name + path.name[len(old_name) :])
            if target == path or target.exists():
                continue
            try:
                path.rename(target)
                renamed_file = True
            except OSError:
                pass
    renamed_folder = False
    target_folder_name = None
    if job.folder_name and directory.name == job.folder_name:
        target_folder_name = safe_name(
            append_name_tags(base_name, folder_tags(settings, resolution)), limit=80
        )
        if target_folder_name and target_folder_name != directory.name:
            target_dir = directory.with_name(target_folder_name)
            if not target_dir.exists():
                try:
                    directory.rename(target_dir)
                    job.save_dir = target_dir
                    job.folder_name = target_folder_name
                    renamed_folder = True
                except OSError:
                    pass
    if not renamed_file and not renamed_folder:
        return None
    if renamed_file:
        job.save_name = new_name
        job.title = new_name
        message = f"[webserver] Bestandsnaam bijgewerkt naar {new_name}\n"
    else:
        message = f"[webserver] Mapnaam bijgewerkt naar {target_folder_name}\n"
    job.append_log(message)
    job.output.put(("log", message))
    return new_name if renamed_file else target_folder_name


def extract_title(argv):
    for index, token in enumerate(argv):
        if token == "--save-name" and index + 1 < len(argv):
            return argv[index + 1]
    for token in argv[1:]:
        if token.startswith("-"):
            continue
        try:
            path = urlparse(token).path
        except ValueError:
            path = token
        name = Path(path.rstrip("/")).name
        if name:
            return name
    return "Taak"


def detect_phase(text):
    matches = []
    for phase, pattern in PHASE_PATTERNS:
        for match in pattern.finditer(text):
            matches.append((match.start(), phase))
    if not matches:
        return None
    return max(matches, key=lambda item: item[0])[1]


def detect_progress(text):
    matches = PROGRESS_PATTERN.findall(text)
    if not matches:
        return None
    return min(100, max(0, int(float(matches[-1]))))


def split_output(text):
    clean = ANSI_PATTERN.sub("", text)
    segments = []
    for part in re.split(r"[\r\n]+", clean):
        for segment in TIMESTAMP_PATTERN.split(part):
            if segment.strip():
                segments.append(segment.strip())
    return segments


def last_log_detail(text):
    segments = split_output(text)
    return segments[-1][-200:] if segments else ""


def clean_log_line(raw):
    text = ANSI_PATTERN.sub("", raw)
    text = TIMESTAMP_LINE_PATTERN.sub("", text)
    text = LOG_LEVEL_PATTERN.sub("", text)
    return text.strip()


# Netflix TV-OTP: unshackle prints a tv2 URL and then an "Enter code" prompt.
# Keep the code out of the stream parser and expose it on the job so the UI
# can show a badge instead of making the user read the log.
OTP_CODE_PATTERN = re.compile(
    r"\b(?:enter\s+(?:the\s+)?code(?:\s+shown\s+on\s+your\s+TV)?\s*:?\s*)"
    r"(\d{4})\s*[- ]\s*(\d{4})\b",
    re.I,
)
OTP_URL_PATTERN = re.compile(r"https?://(?:www\.)?netflix\.com/tv2\b", re.I)
NETFLIX_TV_URL = "https://www.netflix.com/tv2"


def detect_otp_line(raw):
    line = clean_log_line(raw)
    url_match = OTP_URL_PATTERN.search(line)
    code_match = OTP_CODE_PATTERN.search(line)
    code = None
    if code_match:
        code = f"{code_match.group(1)}-{code_match.group(2)}"
    if not code and not url_match:
        return None
    return {
        "required": True,
        "code": code,
        "url": url_match.group(0) if url_match else None,
    }


def ansi_bar_percent(raw):
    chars = []
    style = ""
    for match in ANSI_TOKEN_PATTERN.finditer(raw or ""):
        token = match.group(0)
        if token.startswith("\x1b["):
            style = token
        else:
            chars.append((token, style))
    text = "".join(char for char, _ in chars)
    match = re.search(r"[━╸╺\-─][━╸╺\-─ ]{5,}", text)
    if not match:
        return None
    values = chars[match.start(): match.end()]
    if values and values[-1][0] == " ":
        values.pop()
    if any(char == " " for char, _ in values):
        score = sum(1.0 if char in ("━", "─", "-") else 0.5 for char, _ in values if char != " ")
        return min(100.0, max(0.0, score * 100 / len(values)))
    background = values[-1][1]
    trailing = 0
    while trailing < len(values) and values[-1 - trailing][1] == background:
        trailing += 1
    if trailing >= len(values):
        return None
    filled = values[: len(values) - trailing]
    score = sum(1.0 if char in ("━", "─", "-") else 0.5 for char, _ in filled)
    return min(100.0, max(0.0, score * 100 / len(values)))


def parse_unshackle_stream_line(raw, kind, track=None):
    line = clean_log_line(raw)
    match = UNSHACKLE_BRANCH_PATTERN.match(line)
    if not match:
        return None
    text = match.group(1).strip().rstrip("│┃┘└┐┌├┤┬┴┼─═╭╮╰╯ ").strip()
    if UNSHACKLE_BOX_GLYPH_PATTERN.fullmatch(text) or not re.search(r"[A-Za-z0-9]", text):
        return None
    parts = [part.strip() for part in text.split("|") if part.strip()]
    code, language = stream_language(text)
    resolution_match = RESOLUTION_PATTERN.search(text)
    resolution = resolution_match.group(1) if resolution_match else None
    bitrate_match = UNSHACKLE_LIST_BITRATE_PATTERN.search(text)
    bitrate = float(bitrate_match.group(1)) if bitrate_match else None
    aliases = {alias.lower() for alias, label in LANGUAGE_LABELS.items() if label == language}
    details = []
    for part in parts:
        if code and part.lower() == code:
            continue
        if language and (part.lower() == language.lower() or part.lower() in aliases):
            continue
        details.append(part)
    name = resolution or language or (parts[0] if parts else text)
    return {
        "kind": kind,
        "label": STREAM_LABELS.get(kind, kind.title()),
        "name": name,
        "resolution": resolution,
        "bitrate": bitrate,
        "language": language,
        "language_code": code,
        "track": track,
        "details": " · ".join(details),
        "raw": line,
    }


SPINNER_CHAR_PATTERN = re.compile(r"^[\s⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]+")
UNSHACKLE_BANNER_LINE_PATTERN = re.compile(r"^(?=.*[\u2580-\u259F])[^\w]*$")
UNSHACKLE_STATUS_PATTERN = re.compile(
    r"^(?:Loading|Preparing|Fetching|Getting|Sorting|Selecting|Retrieving|Subscribing to)\b",
    re.I,
)
UNSHACKLE_CDM_PATTERN = re.compile(
    r"^(?:Using server CDM \([^)]*\); no local CDM required"
    r"|playready-[A-Za-z0-9_-]+ from Local SQLite)\s*$",
    re.I,
)
UNSHACKLE_KEY_SOURCE_PATTERN = re.compile(
    r"^(?:playready-[A-Za-z0-9_-]+|from\s+(?:vault\s+API|local\s+SQLite)|using\s+(?:vault\s+API|local\s+SQLite))\s*$",
    re.I,
)
UNSHACKLE_SENSITIVE_PATTERN = re.compile(
    r"^(?:PlayReady\(x|ESN:|Session: Using cached|MSL: Using cached)", re.I
)


def is_unshackle_live_line(raw):
    line = clean_log_line(raw)
    return bool(
        UNSHACKLE_GROUP_PATTERN.match(line)
        or UNSHACKLE_BRANCH_PATTERN.match(line)
        or UNSHACKLE_TRACK_PROGRESS_PATTERN.search(line)
    )


def is_unshackle_status_line(raw):
    line = SPINNER_CHAR_PATTERN.sub("", clean_log_line(raw)).strip()
    return bool(
        UNSHACKLE_STATUS_PATTERN.match(line)
        or UNSHACKLE_SENSITIVE_PATTERN.match(line)
        or UNSHACKLE_CDM_PATTERN.match(line)
        or UNSHACKLE_KEY_SOURCE_PATTERN.match(line)
    )


def stream_language(text):
    match = LANGUAGE_REGION_PATTERN.search(text) or LANGUAGE_CODE_PATTERN.search(text) or LANGUAGE_NAME_PATTERN.search(text)
    if not match:
        return None, None
    code = match.group(1).lower()
    return code, LANGUAGE_LABELS[code]


def looks_like_track_id(text):
    value = str(text or "").strip().strip("*").strip()
    if not value or re.fullmatch(r"\d{3,4}[xX]\d{3,4}", value):
        return False
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return True
    if value.upper().endswith("CH"):
        return False
    if TRACK_HINT_PATTERN.match(value):
        return True
    if re.fullmatch(r"[^=|]+=\d+", value):
        return True
    return bool(re.fullmatch(r"[A-Za-z0-9_=-]*[_-][A-Za-z0-9_=-]*", value))


def track_from_stream_line(line):
    parts = [part.strip() for part in line.split("|") if part.strip()]
    if not parts:
        return None
    prefix = STREAM_LINE_PATTERN.sub("", parts[0], count=1).strip()
    prefix = re.sub(r"^\*[A-Za-z0-9_]+\s+", "", prefix).strip()
    if looks_like_track_id(prefix):
        return prefix
    for index, part in enumerate(parts[:-1]):
        if "kbps" in part.lower() and looks_like_track_id(parts[index + 1]):
            return parts[index + 1].strip()
    return None


def parse_stream_line(raw):
    line = clean_log_line(raw)
    match = STREAM_LINE_PATTERN.match(line)
    if not match:
        return None
    kind = STREAM_KIND_MAP[match.group(1).lower()]
    parts = [part.strip() for part in line.split("|") if part.strip()]
    main = parts[0]
    rest = main[match.end() :].strip()
    code, language = stream_language(line)
    aliases = {alias.lower() for alias, label in LANGUAGE_LABELS.items() if label == language}
    resolution_match = RESOLUTION_PATTERN.search(line)
    resolution = resolution_match.group(1) if resolution_match else None
    track = track_from_stream_line(line)
    details = []
    for part in parts[1:]:
        if STREAM_IGNORE_PATTERN.search(part):
            continue
        if code and part.lower() == code:
            continue
        if language and (part.lower() == language.lower() or part.lower() in aliases):
            continue
        details.append(part)
    name = resolution or language or rest or STREAM_LABELS[kind]
    return {
        "kind": kind,
        "label": STREAM_LABELS[kind],
        "name": name,
        "resolution": resolution,
        "language": language,
        "language_code": code,
        "track": track,
        "details": " · ".join(details),
        "raw": line,
    }


def normalize_progress_label(value):
    label = SEGMENT_PART_PATTERN.sub("", value)
    label = PROGRESS_STATUS_WORD_PATTERN.sub("", label)
    label = re.sub(r"[\s━─—-]+$", "", label).strip()
    return re.sub(r"\s+", " ", label)


def parse_progress_line(raw):
    line = clean_log_line(raw)
    match = PROGRESS_LINE_PATTERN.match(line)
    if not match:
        return None
    kind = STREAM_KIND_MAP[match.group(1).lower()]
    return {
        "kind": kind,
        "label": normalize_progress_label(match.group(2)),
        "current": int(match.group(3)),
        "total": int(match.group(4)),
        "percent": float(match.group(5)),
        "tail": match.group(6).strip(),
        "text": SEGMENT_PART_PATTERN.sub("", line).strip(),
    }


def normalize_progress_item(item):
    total = item.get("total")
    if total and (item.get("percent", 0) >= 99.5 or item.get("current", 0) >= total - 1):
        item["current"] = total
        item["percent"] = 100.0
    return item


def progress_key(item):
    return (item.get("kind"), normalize_progress_label(item.get("label", "")).lower())


def stream_progress_percent(item):
    if not item or not item.get("total"):
        return 0.0
    return min(100.0, max(0.0, item.get("current", 0) * 100 / item["total"]))


def aggregate_stream_progress(progress_streams, selected_streams=None):
    if selected_streams:
        slots = []
        for kind in ("video", "audio", "subtitle"):
            selected = selected_streams.get(kind) or []
            entries = progress_streams.get(kind) or []
            for index in range(len(selected)):
                slots.append(
                    stream_progress_percent(entries[index] if index < len(entries) else None)
                )
        if slots:
            return int(sum(slots) / len(slots))
    entries = []
    for items in progress_streams.values():
        entries.extend(item for item in items if item.get("total"))
    total = sum(item["total"] for item in entries)
    if not total:
        return None
    current = sum(min(item["current"], item["total"]) for item in entries)
    return min(100, max(0, int(current * 100 / total)))


class LogFilter:
    def __init__(self):
        self.residue = ""

    def feed(self, text):
        if not text:
            return ""
        data = self.residue + ANSI_PATTERN.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
        self.residue = ""
        if not data.endswith("\n"):
            head, _, self.residue = data.rpartition("\n")
            lines = head.split("\n") if head else []
        else:
            lines = data.split("\n")[:-1]
        kept = []
        for line in lines:
            if not line.strip() or parse_progress_line(line) or STREAM_STATUS_BAR_PATTERN.match(line):
                continue
            kept.append(line)
        return "".join(line + "\n" for line in kept)


class StreamCollector:
    def __init__(self):
        self.video = []
        self.audio = []
        self.subtitle = []
        self.chapter = []
        self.attachment = []
        self.available = {
            "video": [],
            "audio": [],
            "subtitle": [],
            "chapter": [],
            "attachment": [],
        }
        self.collecting = False
        self.residue = ""

    def buckets(self):
        return {
            "video": self.video,
            "audio": self.audio,
            "subtitle": self.subtitle,
            "chapter": self.chapter,
            "attachment": self.attachment,
        }

    def feed(self, text):
        if not text:
            return False
        data = self.residue + ANSI_PATTERN.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
        self.residue = ""
        if not data.endswith("\n"):
            head, _, self.residue = data.rpartition("\n")
            lines = head.split("\n") if head else []
        else:
            lines = data.split("\n")[:-1]
        changed = False
        for raw in lines:
            changed = self.consume(raw) or changed
        return changed

    def consume(self, raw):
        line = clean_log_line(raw)
        if not line:
            return False
        if SELECTED_STREAMS_PATTERN.search(line):
            self.video = []
            self.audio = []
            self.subtitle = []
            self.collecting = True
            return True
        parsed = parse_stream_line(line)
        if not parsed:
            if self.collecting:
                self.collecting = False
            return False
        changed = False
        available_bucket = self.available[parsed["kind"]]
        if parsed not in available_bucket:
            available_bucket.append(parsed)
            changed = True
        if self.collecting:
            bucket = self.buckets()[parsed["kind"]]
            if parsed not in bucket:
                bucket.append(parsed)
                changed = True
        return changed

    def info(self):
        return {
            "video": list(self.video),
            "audio": list(self.audio),
            "subtitle": list(self.subtitle),
            "chapter": list(self.chapter),
            "attachment": list(self.attachment),
            "available_streams": {
                kind: [dict(item) for item in items]
                for kind, items in self.available.items()
            },
        }


def has_option(tokens, names):
    for token in tokens:
        if token in names:
            return True
        if any(name.startswith("--") and token.startswith(name + "=") for name in names):
            return True
    return False


def probe_argv(argv):
    tokens = list(argv or [])
    is_unshackle = tokens and Path(tokens[0]).name.lower().startswith("unshackle")
    if has_option(tokens, {"--list", "--skip-dl"}):
        # --list en --skip-dl zijn al probe-vormen; --skip-download mag de
        # track-uitvoer niet onderdrukken.
        pass
    elif not has_option(tokens, {"--skip-download"}):
        tokens.append("--skip-download")
    if has_option(tokens, {"--list"}):
        # --list mode enumerates every available track: drop stream selectors so
        # the list is not narrowed down to the originally requested audio/subtitles.
        if is_unshackle:
            tokens = strip_unshackle_selectors(tokens)
        else:
            for option in STREAM_OPTIONS["audio"] + STREAM_OPTIONS["subtitle"] + STREAM_OPTIONS["video"]:
                tokens, _ = strip_option(tokens, option)
    has_selectors = any(
        has_option(tokens, set(options)) for options in STREAM_OPTIONS.values()
    )
    if not has_selectors and not has_option(tokens, {"--auto-select"}):
        if not (is_unshackle or has_option(tokens, {"--list"})):
            for options in STREAM_OPTIONS.values():
                tokens += [options[0], "all"]
    return tokens


def strip_probe_flags(command):
    try:
        tokens = shlex.split(command or "", posix=True)
    except ValueError:
        return command
    return shlex.join([token for token in tokens if token not in UNSHACKLE_PROBE_FLAGS])


def prepare_real_download(job):
    if not is_probe_job(job):
        return
    job.command = strip_probe_flags(job.command or "")
    job.list_mode = False
    job.skip_dl_mode = False
    if getattr(job, "engine", None) == "unshackle":
        try:
            job.argv = shlex.split(job.command)
        except ValueError:
            pass
        return
    try:
        job.argv = parse_command(job.command, title_override=job.title_override)
    except ValueError:
        pass


def manifest_input_pairs(tokens):
    for token in tokens:
        if token.startswith("-"):
            continue
        yield token, token
        if "://" not in token:
            continue
        try:
            query = parse_qsl(urlparse(token).query, keep_blank_values=True)
        except ValueError:
            continue
        for key, value in query:
            if key.lower() in ("manifesturl", "manifest", "url", "src") and "://" in value:
                yield token, value


def manifest_urls(tokens):
    for _, url in manifest_input_pairs(tokens):
        yield url


def is_dash_input(tokens):
    for candidate in manifest_urls(tokens):
        path = urlparse(candidate).path if "://" in candidate else candidate
        if path.lower().endswith(".mpd"):
            return True
    return False


def find_manifest_input(tokens):
    for token, candidate in manifest_input_pairs(tokens):
        path = urlparse(candidate).path if "://" in candidate else candidate
        if path.lower().endswith(".mpd"):
            return token
    return None


def extract_headers(tokens):
    headers = {}
    for index, token in enumerate(tokens):
        if token in ("-H", "--header") and index + 1 < len(tokens):
            value = tokens[index + 1]
            if ":" in value:
                name, header_value = value.split(":", 1)
                headers[name.strip()] = header_value.strip()
            continue
        for name in ("--header=", "-H="):
            if token.startswith(name):
                value = token[len(name) :]
                if ":" in value:
                    key, header_value = value.split(":", 1)
                    headers[key.strip()] = header_value.strip()
                break
    return headers


def strip_subtitle_filter(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if not parts.query:
        return url

    changed = False
    kept = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key.lower() == "aws.manifestfilter" and value:
            clauses = [clause for clause in value.split(";") if clause.strip()]
            remaining = [
                clause
                for clause in clauses
                if not SUBTITLE_FILTER_ZZZ.fullmatch(clause.strip())
            ]
            if len(remaining) != len(clauses):
                changed = True
                if remaining:
                    kept.append((key, ";".join(remaining)))
                continue
        kept.append((key, value))

    if not changed:
        return url
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment)
    )


def sanitize_manifest_filters(tokens):
    source = find_manifest_input(tokens)
    if not source:
        return tokens
    cleaned = strip_subtitle_filter(source)
    if cleaned == source:
        return tokens
    return [cleaned if token == source else token for token in tokens]


_manifest_cache = {}
_manifest_cache_lock = threading.Lock()


def fetch_manifest_text(url, headers, fresh=False):
    if not url.lower().startswith(("http://", "https://")):
        return None
    key = (url, tuple(sorted((str(k), str(v)) for k, v in headers.items())))
    now = time.time()
    if not fresh:
        with _manifest_cache_lock:
            cached = _manifest_cache.get(key)
            if cached and now - cached[0] < 30:
                return cached[1]
    request_headers = {"User-Agent": "Mozilla/5.0"}
    for name, value in (headers or {}).items():
        if str(name).lower() == "accept-encoding":
            continue
        request_headers[str(name)] = value
    request_headers["Accept-Encoding"] = "identity"
    text = None
    try:
        request = urllib.request.Request(url, headers=request_headers)
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read(MANIFEST_MAX_BYTES)
            content_encoding = (
                response.headers.get("Content-Encoding") or ""
            ).strip().lower()
        if content_encoding == "gzip":
            body = gzip.decompress(body)
        elif content_encoding == "deflate":
            try:
                body = zlib.decompress(body)
            except zlib.error:
                body = zlib.decompress(body, -zlib.MAX_WBITS)
        text = body.decode("utf-8", "replace")
    except Exception:
        return None
    with _manifest_cache_lock:
        if len(_manifest_cache) > 50:
            _manifest_cache.clear()
        _manifest_cache[key] = (now, text)
    return text


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def parse_manifest_resolution(text):
    if not text:
        return None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    heights = []
    for element in root.iter():
        if local_name(element.tag) not in (
            "Representation",
            "SubRepresentation",
            "AdaptationSet",
        ):
            continue
        height = element.get("height")
        if height and height.isdigit():
            heights.append(int(height))
            continue
        match = re.search(r"(\d{3,4})x(\d{3,4})", element.get("res", ""), re.I)
        if match:
            heights.append(int(match.group(2)))
    return f"{max(heights)}p" if heights else None


def detect_manifest_resolution(tokens):
    source = find_manifest_input(tokens)
    if not source:
        return None
    return parse_manifest_resolution(fetch_manifest_text(source, extract_headers(tokens)))


def manifest_video_dimensions(element):
    width = manifest_attribute(element, "width")
    height = manifest_attribute(element, "height")
    if width.isdigit():
        return int(width), int(height) if height.isdigit() else 0
    match = re.search(
        r"(\d{3,4})x(\d{3,4})", manifest_attribute(element, "res"), re.I
    )
    if match:
        return int(match.group(1)), int(match.group(2))
    return None


def parse_mpd_video_resolutions(text):
    if not text:
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    periods = [element for element in root.iter() if local_name(element.tag) == "Period"]
    if not periods:
        periods = [root]
    resolutions = set()
    for period in periods:
        if manifest_period_is_ad(period):
            continue
        for adaptation in period.iter():
            if local_name(adaptation.tag) != "AdaptationSet":
                continue
            mime = manifest_attribute(adaptation, "mimeType").lower()
            content_type = manifest_attribute(adaptation, "contentType").lower()
            if not (mime.startswith("video/") or content_type == "video"):
                continue
            representation_resolutions = []
            for representation in adaptation:
                if local_name(representation.tag) != "Representation":
                    continue
                size = manifest_video_dimensions(representation)
                if size and size[0]:
                    representation_resolutions.append(size)
            if representation_resolutions:
                resolutions.update(representation_resolutions)
            else:
                size = manifest_video_dimensions(adaptation)
                if size and size[0]:
                    resolutions.add(size)
    return sorted(resolutions)


def parse_hls_video_resolutions(text):
    if not text or "#EXTM3U" not in text:
        return []
    resolutions = set()
    for line in text.splitlines():
        line = line.strip()
        if not line.upper().startswith("#EXT-X-STREAM-INF:"):
            continue
        match = re.search(
            r"(?:^|,)RESOLUTION=(\d{2,5})x(\d{2,5})(?:,|$)", line, re.I
        )
        if not match:
            continue
        width, height = int(match.group(1)), int(match.group(2))
        if width and height:
            resolutions.add((width, height))
    return sorted(resolutions)


def parse_manifest_video_resolutions(text):
    resolutions = parse_hls_video_resolutions(text)
    if resolutions:
        return resolutions
    return parse_mpd_video_resolutions(text)


def parse_manifest_video_widths(text):
    return sorted(
        {width for width, _ in parse_manifest_video_resolutions(text) if width}
    )


def normalize_video_resolutions(resolutions):
    normalized = []
    for resolution in resolutions:
        if isinstance(resolution, (tuple, list)):
            width = int(resolution[0] or 0)
            height = int(resolution[1] or 0) if len(resolution) > 1 else 0
        else:
            width = int(resolution)
            height = 0
        if width:
            normalized.append((width, height))
    return normalized


def fallback_video_width(value, resolutions):
    match = re.search(r"(?:^|:)res=\^?(\d{3,4})x", value, re.I)
    if not match:
        return value
    requested = int(match.group(1))
    candidates = normalize_video_resolutions(resolutions)
    if not candidates:
        return value
    if requested in {width for width, _ in candidates}:
        return value
    matching = [item for item in candidates if max(item) == requested]
    if matching:
        target = min(width for width, _ in matching)
    else:
        lower = [item for item in candidates if max(item) <= requested]
        if lower:
            chosen = max(lower, key=lambda item: (max(item), item[0]))
        else:
            chosen = min(candidates, key=lambda item: (max(item), item[0]))
        target = chosen[0]
    if target == requested:
        return value
    start, end = match.span(1)
    return value[:start] + str(target) + value[end:]


def find_resolution_manifest_input(tokens):
    for _, candidate in manifest_input_pairs(tokens):
        path = urlparse(candidate).path if "://" in candidate else candidate
        if path.lower().endswith((".mpd", ".m3u8", ".m3u")):
            return candidate
    return None


def apply_video_resolution_fallback(args):
    if option_value(args, "-sv") is None and option_value(args, "--select-video") is None:
        return args
    source = find_resolution_manifest_input(args)
    if not source:
        return args
    resolutions = parse_manifest_video_resolutions(
        fetch_manifest_text(source, extract_headers(args))
    )
    if not resolutions:
        return args
    result = list(args)
    for index, token in enumerate(result):
        if token in ("-sv", "--select-video") and index + 1 < len(result):
            result[index + 1] = fallback_video_width(result[index + 1], resolutions)
        elif token.startswith(("-sv=", "--select-video=")):
            option, value = token.split("=", 1)
            result[index] = option + "=" + fallback_video_width(value, resolutions)
    return result


def manifest_video_codecs(text):
    result = {"dvh1": set(), "other": set()}
    if not text:
        return result
    for match in CODEC_ATTRIBUTE_PATTERN.finditer(text):
        for codec in match.group(1).split(","):
            name = codec.strip().lower().split(".", 1)[0]
            if name in DV_VIDEO_CODEC_PREFIXES:
                result["dvh1"].add(name)
            elif name in NON_DV_VIDEO_CODEC_PREFIXES:
                result["other"].add(name)
    return result


def detect_manifest_video_codecs(tokens):
    headers = extract_headers(tokens)
    sources = []
    for candidate in manifest_urls(tokens):
        path = urlparse(candidate).path if "://" in candidate else candidate
        lower = path.lower()
        if (lower.endswith(".mpd") or lower.endswith(".m3u8")) and candidate not in sources:
            sources.append(candidate)
    outer = find_manifest_input(tokens)
    if outer and outer not in sources:
        sources.append(outer)
    for source in sources:
        codecs = manifest_video_codecs(fetch_manifest_text(source, headers))
        if codecs["dvh1"] or codecs["other"]:
            return codecs
    return {"dvh1": set(), "other": set()}


def normalize_kid(value):
    return str(value or "").replace("-", "").strip().lower()


def decryption_key_kids(tokens):
    result = set()
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--key" and index + 1 < len(tokens):
            value = tokens[index + 1]
            index += 2
        elif token.startswith("--key="):
            value = token[len("--key=") :]
            index += 1
        else:
            index += 1
            continue
        if ":" not in value:
            continue
        kid = normalize_kid(value.split(":", 1)[0])
        if re.fullmatch(r"[0-9a-f]{32}", kid):
            result.add(kid)
    return result


def decryption_key_value_kids(tokens):
    return set(decryption_key_map(tokens).keys())


def decryption_key_map(tokens):
    result = {}
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--key" and index + 1 < len(tokens):
            value = tokens[index + 1]
            index += 2
        elif token.startswith("--key="):
            value = token[len("--key=") :]
            index += 1
        else:
            index += 1
            continue
        if ":" not in value:
            continue
        kid, key_value = value.split(":", 1)
        kid = normalize_kid(kid)
        key_value = str(key_value or "").strip().lower()
        if re.fullmatch(r"[0-9a-f]{32}", kid) and key_value:
            result[kid] = key_value
    return result


def playready_device_path():
    path = PLAYREADY_DEVICE
    if not path or not os.path.exists(path):
        return None
    return path


def widevine_device_path():
    path = WIDEVINE_DEVICE
    if not path or not os.path.exists(path):
        return None
    return path


def _widevine_device_candidates(current=None):
    directories = [SETTINGS_DIR]
    if current:
        try:
            directories.append(Path(current).resolve().parent)
        except OSError:
            pass
    candidates = {}
    for directory in directories:
        try:
            for path in directory.glob("*.wvd"):
                candidates[str(path.resolve())] = path.resolve()
        except OSError:
            continue
    if current:
        try:
            candidates.pop(str(Path(current).resolve()), None)
        except OSError:
            pass

    def rank(path):
        name = path.name.lower()
        if "28917" in name or "28919" in name:
            return (0, name)
        if name.startswith("device"):
            return (2, name)
        return (1, name)

    return sorted(candidates.values(), key=rank)


def widevine_service_certificate():
    value = WIDEVINE_SERVICE_CERTIFICATE
    if not value:
        return None
    try:
        if os.path.exists(value):
            text = Path(value).read_text(encoding="utf-8")
        elif len(value) > 100 and re.fullmatch(r"[A-Za-z0-9+/=\s]+", value):
            text = value
        else:
            return None
    except OSError:
        return None
    text = re.sub(r"\s+", "", text)
    return text or None


def _kid_variants(value):
    variants = set()
    try:
        variants.add(value.hex)
        variants.add(uuid.UUID(bytes_le=value.bytes).hex)
    except Exception:
        text = str(value or "").replace("-", "").strip().lower()
        if text:
            variants.add(text)
    return {item for item in variants if re.fullmatch(r"[0-9a-f]{32}", item or "")}


def _decode_playready_kid(value):
    try:
        raw = base64.b64decode(value)
    except Exception:
        return None
    if isinstance(raw, (bytes, bytearray)) and len(raw) == 16:
        return uuid.UUID(bytes_le=bytes(raw)).hex
    return None


def _playready_kids_from_header(header):
    try:
        text = header.dumps() if hasattr(header, "dumps") else str(header)
    except Exception:
        text = str(header)
    kids = []
    seen = set()
    for pattern in (WRM_KID_VALUE_PATTERN, WRM_KID_TEXT_PATTERN):
        for match in pattern.finditer(text or ""):
            kid = _decode_playready_kid(match.group(1).strip())
            if kid and kid not in seen:
                seen.add(kid)
                kids.append(kid)
    return kids


def _playready_kids_from_pssh(pssh_b64):
    try:
        from pyplayready.system.pssh import PSSH

        pssh = PSSH(pssh_b64)
    except Exception:
        return []
    kids = []
    for header in getattr(pssh, "wrm_headers", []) or []:
        key_ids = getattr(header, "key_ids", []) or []
        if key_ids:
            for key_id in key_ids:
                value = getattr(key_id, "value", None)
                if value is None:
                    continue
                kid = value.hex
                if kid not in kids:
                    kids.append(kid)
            continue
        for kid in _playready_kids_from_header(header):
            if kid not in kids:
                kids.append(kid)
        if kids:
            continue
        getter = getattr(header, "get_kid", None)
        if callable(getter):
            try:
                raw = getter()
            except Exception:
                raw = None
            if isinstance(raw, str):
                raw = _decode_playready_kid(raw)
            elif isinstance(raw, (bytes, bytearray)) and len(raw) == 16:
                raw = uuid.UUID(bytes_le=bytes(raw)).hex
            else:
                raw = None
            if raw and raw not in kids:
                kids.append(raw)
    return kids


def _playready_kid_from_pssh(pssh_b64):
    kids = _playready_kids_from_pssh(pssh_b64)
    return kids[0] if kids else None


def parse_hls_attribute_list(value):
    attributes = {}
    if not value:
        return attributes
    index = 0
    length = len(value)
    while index < length:
        while index < length and value[index] in " ,":
            index += 1
        start = index
        while index < length and value[index] not in "=,":
            index += 1
        name = value[start:index].strip()
        if not name or index >= length or value[index] != "=":
            break
        index += 1
        if index < length and value[index] == '"':
            index += 1
            start = index
            while index < length and value[index] != '"':
                index += 1
            item = value[start:index]
            index += 1
        else:
            start = index
            while index < length and value[index] != ",":
                index += 1
            item = value[start:index].strip()
        attributes[name.upper()] = item
    return attributes


def _playready_pssh_from_data_uri(uri):
    match = PLAYREADY_DATA_URI_PATTERN.match((uri or "").strip())
    if not match:
        return None
    return match.group(1).strip()


def _parse_hls_playready_tracks(text):
    tracks = []
    seen = set()
    for line in text.splitlines():
        match = HLS_KEY_LINE_PATTERN.match(line.strip())
        if not match:
            continue
        attributes = parse_hls_attribute_list(match.group(1))
        keyformat = str(attributes.get("KEYFORMAT") or "").strip().lower()
        if (
            PLAYREADY_KEYFORMAT not in keyformat
            and PLAYREADY_KEYFORMAT_UUID not in keyformat
        ):
            continue
        pssh = _playready_pssh_from_data_uri(attributes.get("URI") or "")
        if not pssh:
            continue
        for kid in _playready_kids_from_pssh(pssh):
            if kid in seen:
                continue
            seen.add(kid)
            tracks.append({"kid": kid, "pssh": pssh})
    return tracks


def _hls_sub_playlist_urls(text, base_url):
    if not text:
        return []
    urls = []
    seen = set()
    pending_stream = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith("#EXT-X-STREAM-INF"):
            pending_stream = True
            continue
        if line.upper().startswith("#EXT-X-MEDIA:"):
            attributes = parse_hls_attribute_list(line.split(":", 1)[1])
            if str(attributes.get("TYPE") or "").upper() == "SUBTITLES":
                continue
            uri = attributes.get("URI")
            if uri:
                resolved = urljoin(base_url, uri.strip())
                if resolved not in seen:
                    seen.add(resolved)
                    urls.append(resolved)
            continue
        if line.startswith("#"):
            continue
        if pending_stream:
            pending_stream = False
            resolved = urljoin(base_url, line)
            if resolved not in seen:
                seen.add(resolved)
                urls.append(resolved)
    return urls


def _fetch_manifest_texts(urls, headers, fresh=False):
    if not urls:
        return []
    workers = min(16, len(urls))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        if fresh:
            return list(
                pool.map(lambda url: fetch_manifest_text(url, headers, fresh=True), urls)
            )
        return list(pool.map(lambda url: fetch_manifest_text(url, headers), urls))


def _playready_protection_info(container, inherited=None):
    inherited_kid, inherited_pssh = inherited or (None, None)
    kid = None
    pssh = None
    for protection in container:
        if local_name(protection.tag) != "ContentProtection":
            continue
        scheme = str(protection.get("schemeIdUri") or "").lower()
        for name, value in protection.attrib.items():
            if local_name(name).lower() != "default_kid":
                continue
            candidate = normalize_kid(value)
            if re.fullmatch(r"[0-9a-f]{32}", candidate):
                kid = kid or candidate
        if PLAYREADY_SYSTEM_ID in scheme or "playready" in scheme:
            for child in protection.iter():
                if local_name(child.tag).lower() != "pssh":
                    continue
                value = (child.text or "").strip()
                if value:
                    pssh = value
    return kid or inherited_kid, pssh or inherited_pssh


def parse_playready_tracks(text):
    tracks = []
    if not text:
        return tracks
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("#EXTM3U") or "#EXT-X-" in stripped[:4096]:
        return _parse_hls_playready_tracks(text)
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return tracks
    for adaptation in root.iter():
        if local_name(adaptation.tag) != "AdaptationSet":
            continue
        inherited = _playready_protection_info(adaptation)
        for representation in adaptation:
            if local_name(representation.tag) != "Representation":
                continue
            kid, pssh = _playready_protection_info(representation, inherited)
            if not pssh:
                continue
            if not kid:
                kid = _playready_kid_from_pssh(pssh)
            if not kid:
                continue
            tracks.append({"kid": kid, "pssh": pssh})
    return tracks


def _widevine_pssh_box(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        raw = base64.b64decode(text)
    except Exception:
        return None
    if not raw:
        return None
    if len(raw) < 8 or raw[4:8] != b"pssh":
        data = raw
        raw = (
            struct.pack(">I", 32 + len(data))
            + b"pssh"
            + b"\x00\x00\x00\x00"
            + uuid.UUID(WIDEVINE_SYSTEM_ID).bytes
            + struct.pack(">I", len(data))
            + data
        )
    return base64.b64encode(raw).decode("ascii")


def _widevine_pssh_from_kid(kid):
    kid = normalize_kid(kid)
    if not re.fullmatch(r"[0-9a-f]{32}", kid):
        return None
    data = b"\x12\x10" + uuid.UUID(kid).bytes
    return _widevine_pssh_box(base64.b64encode(data).decode("ascii"))


def _widevine_kid_from_pssh(pssh):
    box = _widevine_pssh_box(pssh)
    if not box:
        return None
    try:
        raw = base64.b64decode(box)
    except Exception:
        return None
    data = raw[32:]
    index = data.find(b"\x12\x10")
    if index < 0 or len(data) < index + 18:
        return None
    return data[index + 2 : index + 18].hex()


def _widevine_protection_info(container, inherited=None):
    inherited_kid, inherited_pssh = inherited or (None, None)
    kid = None
    pssh = None
    for protection in container:
        if local_name(protection.tag) != "ContentProtection":
            continue
        scheme = str(protection.get("schemeIdUri") or "").lower()
        for name, value in protection.attrib.items():
            if local_name(name).lower() != "default_kid":
                continue
            candidate = normalize_kid(value)
            if re.fullmatch(r"[0-9a-f]{32}", candidate):
                kid = kid or candidate
        if WIDEVINE_SYSTEM_ID in scheme or "widevine" in scheme:
            for child in protection.iter():
                if local_name(child.tag).lower() != "pssh":
                    continue
                value = (child.text or "").strip()
                if value:
                    pssh = value
    return kid or inherited_kid, pssh or inherited_pssh


def parse_widevine_tracks(text):
    tracks = []
    if not text:
        return tracks
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("#EXTM3U") or "#EXT-X-" in stripped[:4096]:
        return tracks
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return tracks
    for adaptation in root.iter():
        if local_name(adaptation.tag) != "AdaptationSet":
            continue
        inherited = _widevine_protection_info(adaptation)
        for representation in adaptation:
            if local_name(representation.tag) != "Representation":
                continue
            kid, pssh = _widevine_protection_info(representation, inherited)
            pssh = _widevine_pssh_box(pssh) if pssh else _widevine_pssh_from_kid(kid)
            if not pssh:
                continue
            if not kid:
                kid = _widevine_kid_from_pssh(pssh)
            if not kid:
                continue
            tracks.append({"kid": kid, "pssh": pssh})
    return tracks


def _playready_manifest_url(url):
    try:
        parts = urlsplit(str(url or ""))
    except ValueError:
        return url
    if not parts.path:
        return url
    path = re.sub(r"_corrected(?=\.[^/]+$)", "", parts.path, count=1, flags=re.I)
    if path == parts.path:
        return url
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


def _discover_drm_tracks(tokens, parser):
    headers = extract_headers(tokens)
    source_groups = []

    def add_source(candidate):
        preferred = _playready_manifest_url(candidate)
        group = (preferred,) if preferred == candidate else (preferred, candidate)
        if group not in source_groups:
            source_groups.append(group)

    for candidate in manifest_urls(tokens):
        path = urlparse(candidate).path if "://" in candidate else candidate
        lower = path.lower()
        if lower.endswith(".mpd") or lower.endswith(".m3u8"):
            add_source(candidate)
    outer = find_manifest_input(tokens)
    if outer:
        add_source(outer)
    tracks = []
    seen = set()
    fresh = _is_amazon_manifest(tokens)

    def add_tracks(parsed):
        for track in parsed:
            if track["kid"] in seen:
                continue
            seen.add(track["kid"])
            tracks.append(track)

    for group in source_groups:
        for source in group:
            if fresh:
                text = fetch_manifest_text(source, headers, fresh=True)
            else:
                text = fetch_manifest_text(source, headers)
            if not text:
                continue
            before = len(tracks)
            add_tracks(parser(text))
            sub_urls = _hls_sub_playlist_urls(text, source)
            if sub_urls:
                for sub_text in _fetch_manifest_texts(sub_urls, headers, fresh=fresh):
                    if sub_text:
                        add_tracks(parser(sub_text))
            if len(tracks) > before:
                break
    return tracks, headers


def discover_playready_tracks(tokens):
    return _discover_drm_tracks(tokens, parse_playready_tracks)


def discover_widevine_tracks(tokens):
    return _discover_drm_tracks(tokens, parse_widevine_tracks)


def _is_amazon_license_url(url):
    try:
        host = (urlsplit(str(url or "")).hostname or "").lower()
    except ValueError:
        return False
    if host == "primevideo.com" or host.endswith(".primevideo.com"):
        return True
    return bool(re.search(r"(?:^|\.)amazon\.[a-z.]+$", host))


def _wrm_pssh_from_kid(kid):
    kid = normalize_kid(kid)
    if not re.fullmatch(r"[0-9a-f]{32}", kid):
        return None
    value = base64.b64encode(uuid.UUID(kid).bytes_le).decode("ascii")
    xml = (
        '<WRMHEADER version="4.1.0.0"><DATA><PROTECTINFO>'
        f'<KID VALUE="{value}" ALGID="AESCTR"/>'
        "</PROTECTINFO></DATA></WRMHEADER>"
    )
    raw = xml.encode("utf-16-le")
    record = struct.pack("<HH", 1, len(raw)) + raw
    obj = struct.pack("<I", 4 + 2 + len(record)) + struct.pack("<H", 1) + record
    return base64.b64encode(obj).decode("ascii")


def _amazon_playback_os(quality):
    if str(quality or "").strip().upper() == "SD":
        return "Linux", "unknown"
    return "Windows", "10.0"


def _amazon_nerid():
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    stamp = int(time.time() * 1000)
    epoch = []
    for _ in range(7):
        epoch.append(alphabet[stamp % 64])
        stamp //= 64
    rand = "".join(alphabet[byte % 64] for byte in os.urandom(15))
    return "".join(reversed(epoch)) + rand + "00"


def _amazon_playready_license_url(license_auth):
    candidate = str((license_auth or {}).get("url") or "").strip()
    if not candidate or not _is_amazon_license_url(candidate):
        return ""
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    path = parts.path or ""
    if "getwidevinelicense" in path.lower():
        path = "/cdp/catalog/GetPlaybackResources"
    elif "getplaybackresources" not in path.lower():
        path = "/cdp/catalog/GetPlaybackResources"
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    title_id = str(query.get("asin") or query.get("titleId") or "").strip()
    if title_id:
        query["asin"] = title_id
    query.pop("titleId", None)
    query.pop("nerid", None)
    customer_id = str(
        (license_auth or {}).get("customerID")
        or (license_auth or {}).get("customerId")
        or ""
    ).strip()
    if customer_id:
        query["customerID"] = customer_id
    query["desiredResources"] = "PlayReadyLicense"
    query.setdefault("consumptionType", "Streaming")
    query.setdefault("resourceUsage", "ImmediateConsumption")
    query.setdefault("videoMaterialType", "Feature")
    query.setdefault("deviceDrmOverride", "CENC")
    query.setdefault("deviceStreamingTechnologyOverride", "DASH")
    query.setdefault("deviceVideoQualityOverride", "SD")
    query.setdefault("deviceHdrFormatsOverride", "None")
    query["operatingSystemName"] = "Windows"
    query["operatingSystemVersion"] = "10.0"
    query.setdefault("firmware", "1")
    query.setdefault("gascEnabled", "true")
    return urlunsplit((parts.scheme, parts.netloc, path, urlencode(query), ""))


def _amazon_widevine_license_url(license_auth):
    candidate = str((license_auth or {}).get("url") or "").strip()
    if not candidate or not _is_amazon_license_url(candidate):
        return ""
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    path = parts.path or ""
    lower = path.lower()
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if "getplaybackresources" not in lower:
        path = "/cdp/catalog/GetPlaybackResources"
    query["desiredResources"] = "Widevine2License"
    title_id = str(query.get("asin") or query.get("titleId") or "").strip()
    if title_id:
        query.setdefault("asin", title_id)
    customer_id = str(
        (license_auth or {}).get("customerID")
        or (license_auth or {}).get("customerId")
        or ""
    ).strip()
    if customer_id:
        query["customerID"] = customer_id
    return urlunsplit((parts.scheme, parts.netloc, path, urlencode(query), ""))


def _amazon_playready_webplayer_url(license_auth):
    candidate = str((license_auth or {}).get("url") or "").strip()
    if not candidate or not _is_amazon_license_url(candidate):
        return ""
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    if "/playback/drm-vod/getplayreadylicense" in parts.path.lower():
        return _with_query_value(candidate, "nerid", _amazon_nerid())
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    title_id = str(query.get("titleId") or query.get("asin") or "").strip()
    if not title_id:
        return ""
    cleaned = {
        "deviceID": query.get("deviceID") or query.get("deviceId") or "",
        "deviceTypeID": query.get("deviceTypeID") or "",
        "gascEnabled": "true",
        "marketplaceID": query.get("marketplaceID") or "",
        "uxLocale": query.get("uxLocale") or "en_US",
        "firmware": query.get("firmware") or "1",
        "titleId": title_id,
        "nerid": _amazon_nerid(),
    }
    return urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            "/playback/drm-vod/GetPlayReadyLicense",
            urlencode({key: value for key, value in cleaned.items() if value}),
            "",
        )
    )


def _amazon_widevine_webplayer_url(license_auth):
    candidate = str((license_auth or {}).get("url") or "").strip()
    if not candidate or not _is_amazon_license_url(candidate):
        return ""
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    if "/playback/drm-vod/getwidevinelicense" in parts.path.lower():
        return _with_query_value(candidate, "nerid", _amazon_nerid())
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    title_id = str(query.get("titleId") or query.get("asin") or "").strip()
    if not title_id:
        return ""
    params = {
        "deviceID": query.get("deviceID", ""),
        "deviceTypeID": query.get("deviceTypeID", ""),
        "gascEnabled": query.get("gascEnabled", "true"),
        "marketplaceID": query.get("marketplaceID", ""),
        "uxLocale": "en_US",
        "firmware": query.get("firmware", "1"),
        "titleId": title_id,
        "nerid": _amazon_nerid(),
    }
    return urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            "/playback/drm-vod/GetWidevineLicense",
            urlencode(params),
            "",
        )
    )


def _is_amazon_manifest(tokens):
    sources = list(manifest_urls(tokens))
    outer = find_manifest_input(tokens)
    if outer:
        sources.append(outer)
    for candidate in sources:
        try:
            host = (urlsplit(str(candidate or "")).hostname or "").lower()
        except ValueError:
            continue
        if not host:
            continue
        if _is_amazon_license_url(candidate):
            return True
        if host == "pv-cdn.net" or host.endswith(".pv-cdn.net"):
            return True
    return False


def manifest_default_kids(tokens):
    headers = extract_headers(tokens)
    source_groups = []

    def add_source(candidate):
        preferred = _playready_manifest_url(candidate)
        group = (preferred,) if preferred == candidate else (preferred, candidate)
        if group not in source_groups:
            source_groups.append(group)

    for candidate in manifest_urls(tokens):
        path = urlparse(candidate).path if "://" in candidate else candidate
        if path.lower().endswith(".mpd"):
            add_source(candidate)
    outer = find_manifest_input(tokens)
    if outer:
        add_source(outer)
    kids = set()
    fresh = _is_amazon_manifest(tokens)
    for group in source_groups:
        for source in group:
            if fresh:
                text = fetch_manifest_text(source, headers, fresh=True)
            else:
                text = fetch_manifest_text(source, headers)
            if not text:
                continue
            try:
                root = ET.fromstring(text)
            except ET.ParseError:
                continue
            source_kids = set()
            for protection in root.iter():
                if local_name(protection.tag) != "ContentProtection":
                    continue
                for name, value in protection.attrib.items():
                    if local_name(name).lower() != "default_kid":
                        continue
                    kid = normalize_kid(value)
                    if re.fullmatch(r"[0-9a-f]{32}", kid):
                        source_kids.add(kid)
            if source_kids:
                kids.update(source_kids)
                break
    return sorted(kids)


def discover_amazon_playready_tracks(tokens, license_auth=None):
    license_url = _amazon_playready_license_url(license_auth)
    if (
        not license_url
        and not _is_amazon_license_url(PLAYREADY_LICENSE_URL)
        and not _is_amazon_manifest(tokens)
    ):
        return []
    tracks = []
    for kid in manifest_default_kids(tokens):
        pssh = _wrm_pssh_from_kid(kid)
        if not pssh:
            continue
        tracks.append({"kid": kid, "pssh": pssh})
    return tracks


def _wrm_la_url(header):
    try:
        text = header.dumps() if hasattr(header, "dumps") else str(header)
    except Exception:
        text = str(header)
    match = re.search(r"<LA_URL>(.*?)</LA_URL>", text or "", re.S)
    if not match:
        return ""
    return match.group(1).strip()


def _playready_license_url(header, license_auth):
    base = _wrm_la_url(header)
    candidate = str((license_auth or {}).get("url") or "").strip()
    if not candidate or not base:
        return candidate or base
    try:
        base_parts = urlsplit(base)
        candidate_parts = urlsplit(candidate)
    except ValueError:
        return base
    if candidate_parts.scheme not in ("http", "https") or not candidate_parts.netloc:
        return base
    if candidate_parts.netloc.lower() != base_parts.netloc.lower():
        return base
    if base_parts.path and not candidate_parts.path.lower().startswith(
        base_parts.path.lower()
    ):
        return base
    return candidate


def _playready_url_from_widevine(candidate):
    candidate = str(candidate or "").strip()
    if not candidate:
        return ""
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return ""
    lower = candidate.lower()
    if "playready" in lower or ".asmx" in lower:
        return candidate
    path = parts.path or ""
    path_lower = path.lower()
    if "widevine" not in path_lower and "fairplay" not in path_lower:
        return ""
    host = (parts.hostname or "").lower()
    if host not in (
        "disney.playback.edge.bamgrid.com",
        "disney-entertainment.playback.edge.bamgrid.com",
    ):
        return ""
    new_path = re.sub(r"/(?:widevine|fairplay)/", "/playready/", path, count=1, flags=re.I)
    new_path = re.sub(
        r"/obtain-license(?:\.asmx)?/?$", "/obtain-license.asmx", new_path, flags=re.I
    )
    netloc = parts.netloc
    if host == "disney.playback.edge.bamgrid.com":
        netloc = "disney-entertainment.playback.edge.bamgrid.com"
    return urlunsplit((parts.scheme, netloc, new_path, parts.query, parts.fragment))


AMAZON_BROWSER_CLIENT_ID = "f22dbddb-ef2c-48c5-8876-bed0d47594fd"


def _with_query_value(url, name, value):
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query[name] = value
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def _amazon_http_get_json(url, headers):
    request_headers = dict(headers or {})
    for name in list(request_headers):
        if name.lower() in ("accept", "content-length", "content-type", "host"):
            del request_headers[name]
    request_headers["Accept"] = "application/json"
    try:
        from curl_cffi import requests as curl_requests
    except ImportError:
        curl_requests = None
    if curl_requests is not None:
        try:
            response = curl_requests.get(
                url,
                headers=request_headers,
                timeout=30,
                impersonate="chrome",
            )
            if response.status_code >= 400:
                app.logger.warning(
                    "Amazon customerID-lookup HTTP %s", response.status_code
                )
                return None
            return json.loads(response.text)
        except Exception as exc:
            app.logger.warning(
                "Amazon customerID-lookup mislukt: %s", type(exc).__name__
            )
            return None
    try:
        request = urllib.request.Request(url, headers=request_headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read(2_000_000).decode("utf-8", "replace")
        return json.loads(text)
    except Exception as exc:
        app.logger.warning(
            "Amazon customerID-lookup mislukt: %s", type(exc).__name__
        )
        return None


def _amazon_playback_api_url(license_auth, codec="H264", bitrate="CBR"):
    auth_url = str((license_auth or {}).get("url") or "").strip()
    if not auth_url:
        return ""
    try:
        parts = urlsplit(auth_url)
    except ValueError:
        return ""
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    title_id = str(query.get("asin") or query.get("titleId") or "").strip()
    if not title_id:
        return ""
    quality = query.get("deviceVideoQualityOverride", "SD")
    operating_system, operating_system_version = _amazon_playback_os(quality)
    params = {
        "asin": title_id,
        "consumptionType": query.get("consumptionType", "Streaming"),
        "desiredResources": ",".join(
            [
                "PlaybackUrls",
                "AudioVideoUrls",
                "CatalogMetadata",
                "ForcedNarratives",
                "SubtitlePresets",
                "SubtitleUrls",
                "TransitionTimecodes",
                "TrickplayUrls",
                "CuepointPlaylist",
                "XRayMetadata",
                "PlaybackSettings",
            ]
        ),
        "deviceID": query.get("deviceID", ""),
        "deviceTypeID": query.get("deviceTypeID", ""),
        "firmware": query.get("firmware", "1"),
        "gascEnabled": query.get("gascEnabled", "true"),
        "marketplaceID": query.get("marketplaceID", ""),
        "resourceUsage": "CacheResources",
        "videoMaterialType": "Feature",
        "playerType": "html5",
        "clientId": AMAZON_BROWSER_CLIENT_ID,
        "operatingSystemName": operating_system,
        "operatingSystemVersion": operating_system_version,
        "deviceDrmOverride": "CENC",
        "deviceStreamingTechnologyOverride": "DASH",
        "deviceProtocolOverride": "Https",
        "deviceVideoCodecOverride": codec,
        "deviceBitrateAdaptationsOverride": bitrate,
        "deviceVideoQualityOverride": query.get("deviceVideoQualityOverride", "SD"),
        "deviceHdrFormatsOverride": "None",
        "supportedDRMKeyScheme": "DUAL_KEY",
        "liveManifestType": "live,accumulating",
        "titleDecorationScheme": "primary-content",
        "subtitleFormat": "TTMLv2",
        "languageFeature": "MLFv2",
        "uxLocale": "en_US",
        "xrayDeviceClass": "normal",
        "xrayPlaybackMode": "playback",
        "xrayToken": "XRAY_WEB_2020_V1",
        "playbackSettingsFormatVersion": "1.0.0",
        "playerAttributes": json.dumps({"frameRate": "HFR"}),
        "audioTrackId": "all",
    }
    path = parts.path
    if "getplaybackresources" not in path.lower():
        path = "/cdp/catalog/GetPlaybackResources"
    return urlunsplit(
        (parts.scheme, parts.netloc, path, urlencode(params), "")
    )


def _amazon_customer_id(license_auth, headers):
    auth_url = str((license_auth or {}).get("url") or "").strip()
    captured = str(
        (license_auth or {}).get("customerID")
        or (license_auth or {}).get("customerId")
        or ""
    ).strip()
    playback_url = str((license_auth or {}).get("playbackUrl") or "").strip()
    if playback_url and _is_amazon_license_url(playback_url):
        payload = _amazon_http_get_json(playback_url, headers)
        if isinstance(payload, dict):
            rendition = payload.get("returnedTitleRendition") or {}
            entitlement = rendition.get("selectedEntitlement") or {}
            if isinstance(entitlement, dict):
                for name in ("grantedByCustomerId", "customerID", "customerId"):
                    if entitlement.get(name):
                        app.logger.warning(
                            "Amazon customerID gevonden via playbackUrl"
                        )
                        return str(entitlement[name])
        else:
            app.logger.warning(
                "Amazon playbackUrl-lookup gaf geen JSON-respons"
            )
    if captured:
        return captured
    if not auth_url:
        return ""
    try:
        parts = urlsplit(auth_url)
    except ValueError:
        return ""
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    for name in ("customerID", "customerId"):
        if query.get(name):
            return str(query[name])
    lookup_url = _amazon_playback_api_url(license_auth)
    if not lookup_url:
        return ""
    payload = _amazon_http_get_json(lookup_url, headers)
    if not isinstance(payload, dict):
        app.logger.warning("Amazon customerID-lookup gaf geen JSON-respons")
        return ""
    errors = payload.get("errorsByResource") or {}
    if isinstance(errors, dict) and errors:
        codes = []
        for resource, error in errors.items():
            if isinstance(error, dict):
                code = (
                    error.get("errorCode")
                    or error.get("type")
                    or error.get("code")
                    or "?"
                )
            else:
                code = error
            codes.append(f"{resource}={code}")
        app.logger.warning("Amazon customerID-lookup errors: %s", ", ".join(codes))
    rendition = payload.get("returnedTitleRendition") or {}
    entitlement = rendition.get("selectedEntitlement") or {}
    if not isinstance(entitlement, dict):
        return ""
    rights_exception = entitlement.get("rightsException")
    if rights_exception:
        code = (
            rights_exception.get("errorCode")
            if isinstance(rights_exception, dict)
            else rights_exception
        )
        app.logger.warning("Amazon customerID-lookup rightsException: %s", code)
    for name in ("grantedByCustomerId", "customerID", "customerId"):
        if entitlement.get(name):
            return str(entitlement[name])
    app.logger.warning(
        "Amazon customerID-lookup zonder grantedByCustomerId (keys=%s)",
        ",".join(sorted(str(name) for name in payload)),
    )
    return ""


def _playready_license_urls(header, license_auth):
    urls = []

    def add(value):
        value = str(value or "").strip()
        if value and value not in urls:
            urls.append(value)

    if PLAYREADY_LICENSE_URL:
        add(PLAYREADY_LICENSE_URL)
        return urls
    amazon_url = _amazon_playready_license_url(license_auth)
    if amazon_url:
        add(amazon_url)
        return urls
    add(_wrm_la_url(header))
    candidate = str((license_auth or {}).get("url") or "").strip()
    if candidate:
        derived = _playready_url_from_widevine(candidate)
        add(derived)
        if not derived:
            lower = candidate.lower()
            is_widevine_like = (
                ("widevine" in lower or "fairplay" in lower)
                and "playready" not in lower
                and ".asmx" not in lower
                and "rightsmanager" not in lower
            )
            if not is_widevine_like:
                chosen = _playready_license_url(header, license_auth)
                add(chosen or candidate)
    return urls


def _parse_header_lines(value):
    headers = {}
    if not value:
        return headers
    try:
        data = json.loads(value)
    except ValueError:
        data = None
    if isinstance(data, dict):
        for name, item in data.items():
            if item is None:
                continue
            headers[str(name).strip()] = str(item)
        return headers
    for line in value.splitlines():
        if ":" not in line:
            continue
        name, item = line.split(":", 1)
        if name.strip():
            headers[name.strip()] = item.strip()
    return headers


def _set_header(headers, name, value):
    for existing in list(headers):
        if existing.lower() == name.lower():
            del headers[existing]
    headers[name] = value


PLAYREADY_LICENSE_SKIP_HEADERS = {"content-length"}


def _playready_license_headers(manifest_headers, license_auth, url=""):
    headers = {}
    lower = str(url or "").lower()
    is_disney = "disney" in lower
    is_amazon = _is_amazon_license_url(url)
    skip = set(PLAYREADY_LICENSE_SKIP_HEADERS)
    if is_disney or is_amazon:
        skip.update({"content-type", "accept", "soapaction"})
    for name, value in (manifest_headers or {}).items():
        if name and value is not None:
            _set_header(headers, str(name), str(value))
    if not any(name.lower() == "user-agent" for name in headers):
        headers["User-Agent"] = "Mozilla/5.0"
    if not is_disney and not is_amazon:
        _set_header(headers, "Content-Type", "text/xml; charset=UTF-8")
        if not any(name.lower() == "soapaction" for name in headers):
            _set_header(
                headers,
                "SOAPAction",
                "http://schemas.microsoft.com/DRM/2007/03/protocols/AcquireLicense",
            )
    for name, value in _parse_header_lines(PLAYREADY_LICENSE_HEADERS).items():
        _set_header(headers, name, value)
    auth = license_auth or {}
    for name, value in (auth.get("headers") or {}).items():
        if not name or value is None:
            continue
        if str(name).strip().lower() in skip:
            continue
        _set_header(headers, str(name), str(value))
    if is_disney:
        _set_header(headers, "Content-Type", "text/xml; charset=UTF-8")
        _set_header(
            headers,
            "SOAPAction",
            "http://schemas.microsoft.com/DRM/2007/03/protocols/AcquireLicense",
        )
        _set_header(
            headers,
            "Accept",
            "application/xml, application/vnd.media-service+json; version=2",
        )
    elif is_amazon:
        _set_header(headers, "Content-Type", "application/x-www-form-urlencoded")
        _set_header(headers, "Accept", "application/json")
    else:
        _set_header(headers, "Content-Type", "text/xml; charset=UTF-8")
        _set_header(
            headers,
            "SOAPAction",
            "http://schemas.microsoft.com/DRM/2007/03/protocols/AcquireLicense",
        )
    return headers


def _post_amazon_license_request(url, data, headers):
    try:
        from curl_cffi import requests as curl_requests
    except ImportError:
        return None
    try:
        response = curl_requests.post(
            url,
            data=data,
            headers=headers,
            timeout=30,
            impersonate="chrome",
        )
    except Exception as exc:
        raise RuntimeError(f"Amazon PlayReady-licentie mislukt: {exc}") from exc
    if response.status_code >= 400:
        detail = (response.text or "")[:400]
        raise RuntimeError(
            f"licentieserver HTTP {response.status_code}: {detail}".strip()
        )
    return response.text


def _decode_playready_license_response(value):
    text = str(value or "")
    try:
        decoded = base64.b64decode(text, validate=True).decode("utf-8")
    except Exception:
        return text
    if "Envelope" in decoded and "<" in decoded:
        return decoded
    return text


def _post_playready_license(url, challenge, headers):
    is_amazon = _is_amazon_license_url(url)
    text = None
    if is_amazon:
        value = challenge if isinstance(challenge, bytes) else challenge.encode("utf-8")
        data = urlencode(
            {
                "playReadyChallenge": base64.b64encode(value).decode("ascii"),
            }
        ).encode("utf-8")
        text = _post_amazon_license_request(url, data, headers)
    else:
        data = challenge.encode("utf-8") if isinstance(challenge, str) else challenge
    if text is None:
        request = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                text = response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:400]
            except Exception:
                detail = ""
            raise RuntimeError(f"licentieserver HTTP {exc.code}: {detail}".strip())
    if not is_amazon:
        return text
    try:
        payload = json.loads(text)
    except ValueError:
        raise RuntimeError("Amazon PlayReady-licentie gaf geen JSON-respons")
    license_data = payload.get("playReadyLicense") or {}
    encoded = license_data.get("encodedLicenseResponse")
    if encoded:
        return _decode_playready_license_response(encoded)
    errors = payload.get("errorsByResource") or {}
    error = None
    if isinstance(errors, dict):
        for name in ("PlayReadyLicense", "playReadyLicense", "Widevine2License"):
            if errors.get(name):
                error = errors[name]
                break
        if error is None and errors:
            error = errors
    if error is None:
        error = payload.get("error")
    if error is None and any(
        payload.get(name) for name in ("message", "errorCode", "type", "code")
    ):
        error = payload
    if isinstance(error, dict):
        message = error.get("message")
        code = error.get("errorCode") or error.get("type") or error.get("code")
        if message and code:
            detail = f"{message} [{code}]"
        else:
            detail = message or code
        if not detail:
            detail = json.dumps(error, ensure_ascii=False)[:400]
    elif isinstance(error, list):
        detail = json.dumps(error, ensure_ascii=False)[:400]
    elif error:
        detail = str(error)
    else:
        detail = ""
    if not detail:
        detail = "keys=" + ",".join(sorted(str(name) for name in payload.keys()))
    raise RuntimeError(f"Amazon PlayReady-licentie mislukt: {detail}")


def _post_amazon_playready_json(
    url,
    challenge,
    headers,
    playback_envelope,
    session_handoff_token,
    packaging_format="MPEG_DASH",
):
    value = challenge if isinstance(challenge, bytes) else str(challenge).encode()
    payload = {
        "packagingFormat": str(packaging_format or "MPEG_DASH"),
        "playbackEnvelope": playback_envelope,
        "sessionHandoffToken": session_handoff_token,
        "licenseChallenge": base64.b64encode(value).decode("ascii"),
    }
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    request_headers = dict(headers or {})
    _set_header(request_headers, "Content-Type", "text/plain")
    _set_header(request_headers, "Accept", "*/*")
    text = _post_amazon_license_request(url, body, request_headers)
    if text is None:
        raise RuntimeError("Amazon PlayReady-licentie kon niet verzonden worden")
    try:
        data = json.loads(text)
    except ValueError:
        return text
    license_data = data.get("playReadyLicense") or data.get("playReady2License") or {}
    encoded = None
    if isinstance(license_data, dict):
        encoded = license_data.get("license") or license_data.get(
            "encodedLicenseResponse"
        )
    if not encoded:
        encoded = data.get("license") or data.get("encodedLicenseResponse")
    if encoded:
        return _decode_playready_license_response(encoded)
    detail = _amazon_license_error(data)
    raise RuntimeError(
        f"Amazon PlayReady-licentie mislukt: {detail or 'onbekende fout'}"
    )


def _amazon_widevine_service_certificate(url, headers):
    from pywidevine.cdm import Cdm

    data = urlencode(
        {
            "widevine2Challenge": base64.b64encode(
                Cdm.service_certificate_challenge
            ).decode("ascii"),
            "includeHdcpTestKeyInLicense": "false",
        }
    ).encode("utf-8")
    text = None
    try:
        text = _post_amazon_license_request(url, data, headers)
    except Exception:
        return None
    if text is None:
        return None
    try:
        payload = json.loads(text)
    except ValueError:
        return None
    license_data = (
        payload.get("widevine2License")
        or payload.get("widevineLicense")
        or payload.get("Widevine2License")
        or {}
    )
    encoded = None
    if isinstance(license_data, dict):
        encoded = license_data.get("license") or license_data.get(
            "encodedLicenseResponse"
        )
    if not encoded:
        return None
    try:
        return base64.b64decode(encoded)
    except Exception:
        return None


AMAZON_AUTH_COOKIE_RE = re.compile(
    r"^(?:ubid|x|at)-(?:acb[a-z.]*|main(?:-av)?)$", re.I
)


def _amazon_auth_cookie(cookie_header):
    parsed = []
    seen = set()
    for item in str(cookie_header or "").split(";"):
        item = item.strip()
        if not item:
            continue
        name = item.split("=", 1)[0].strip()
        key = name.lower()
        if not AMAZON_AUTH_COOKIE_RE.match(key) or key in seen:
            continue
        seen.add(key)
        parsed.append((key, item))
    if not parsed:
        return ""
    suffix = ""
    for key, _item in parsed:
        match = re.match(r"^ubid-acb([a-z.]+)$", key)
        if match:
            suffix = match.group(1).strip(".")
            if suffix:
                break
    lookup = dict(parsed)
    acb_group = [f"{prefix}-acb{suffix}" for prefix in ("ubid", "x", "at")] if suffix else []
    main_group = [f"{prefix}-main" for prefix in ("ubid", "x", "at")]
    main_av_group = [f"{prefix}-main-av" for prefix in ("ubid", "x", "at")]
    if acb_group and all(name in lookup for name in acb_group):
        preferred = acb_group
    elif all(name in lookup for name in main_group):
        preferred = main_group
    elif all(name in lookup for name in main_av_group):
        preferred = main_av_group
    else:
        preferred = acb_group + main_group + main_av_group
        for key in lookup:
            if re.match(r"^(?:ubid|x|at)-acb", key):
                preferred.append(key)
    ordered = []
    seen_order = set()
    for name in preferred:
        if name in lookup and name not in seen_order:
            seen_order.add(name)
            ordered.append(lookup[name])
    if ordered:
        return "; ".join(ordered)
    return "; ".join(item for _key, item in parsed)


def _amazon_cookie_tld(cookie_header):
    for item in str(cookie_header or "").split(";"):
        name = item.split("=", 1)[0].strip().lower()
        match = re.match(r"^ubid-acb([a-z.]+)$", name)
        if match:
            tld = match.group(1).strip(".")
            if tld:
                return tld
    return ""


def _amazon_widevine_host(tld):
    tld = str(tld or "com").strip(".").lower()
    if tld == "com":
        return "atv-ps.amazon.com"
    return f"atv-ps-eu.amazon.{tld}"


def _amazon_widevine_simple_url(license_auth, cookie_header=""):
    candidate = str((license_auth or {}).get("url") or "").strip()
    parts = None
    query = {}
    if candidate:
        try:
            parts = urlsplit(candidate)
        except ValueError:
            parts = None
        if parts and parts.scheme in ("http", "https") and parts.netloc:
            query = dict(parse_qsl(parts.query, keep_blank_values=True))
    asin = str(
        query.get("asin")
        or query.get("titleId")
        or (license_auth or {}).get("asin")
        or (license_auth or {}).get("titleId")
        or ""
    ).strip()
    if not asin:
        return ""
    params = dict(query)
    params.update(
        {
            "asin": asin,
            "consumptionType": "Streaming",
            "desiredResources": "Widevine2License",
            "deviceDrmOverride": "CENC",
            "deviceStreamingTechnologyOverride": "DASH",
            "deviceTypeID": query.get("deviceTypeID") or "AOAGZA014O5RE",
            "deviceVideoQualityOverride": "SD",
            "firmware": query.get("firmware") or "1",
            "resourceUsage": "ImmediateConsumption",
            "videoMaterialType": query.get("videoMaterialType") or "Feature",
        }
    )
    if not query.get("deviceID"):
        params["userWatchSessionId"] = "x"
    if "gascEnabled" not in params:
        params["gascEnabled"] = "false"
    if parts and parts.path:
        host = parts.netloc
        path = parts.path
    else:
        tld = _amazon_cookie_tld(cookie_header)
        if not tld and candidate:
            try:
                host = (urlsplit(candidate).hostname or "").lower()
            except ValueError:
                host = ""
            match = re.search(r"amazon\.([a-z.]+)$", host)
            if match:
                tld = match.group(1).strip(".")
        host = _amazon_widevine_host(tld)
        path = "/cdp/catalog/GetPlaybackResources"
    return urlunsplit(("https", host, path, urlencode(params), ""))


def _amazon_license_error(payload):
    if not isinstance(payload, dict):
        return ""
    candidates = []
    error = payload.get("error")
    if error:
        candidates.append(error)
    errors = payload.get("errorsByResource")
    if isinstance(errors, dict):
        for value in errors.values():
            if isinstance(value, dict):
                candidates.append(value)
        if not candidates:
            candidates.append(errors)
    elif errors:
        candidates.append(errors)
    for item in candidates:
        if isinstance(item, dict):
            message = item.get("message") or item.get("description") or ""
            code = (
                item.get("errorCode")
                or item.get("code")
                or item.get("type")
                or ""
            )
            downstream = item.get("downstreamReason") or ""
            detail = str(message) if message else ""
            if code:
                detail = f"{detail} [{code}]" if detail else f"[{code}]"
            if downstream:
                detail = f"{detail} (downstream={downstream})"
            if detail:
                return detail
        elif item:
            return str(item)
    return ""


def _post_amazon_widevine_simple(url, challenge, cookie_header):
    value = challenge if isinstance(challenge, bytes) else str(challenge).encode()
    data = urlencode(
        {
            "widevine2Challenge": base64.b64encode(value).decode("ascii"),
            "includeHdcpTestKeyInLicense": "true",
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if cookie_header:
        headers["Cookie"] = cookie_header
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read(2_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:400]
        except Exception:
            detail = ""
        raise RuntimeError(
            f"licentieserver HTTP {exc.code}: {detail}".strip()
        )
    try:
        payload = json.loads(text)
    except ValueError:
        raise RuntimeError("Amazon Widevine-licentie gaf geen JSON-respons")
    license_data = (
        payload.get("widevine2License")
        or payload.get("widevineLicense")
        or payload.get("Widevine2License")
        or {}
    )
    encoded = None
    if isinstance(license_data, dict):
        encoded = license_data.get("license") or license_data.get(
            "encodedLicenseResponse"
        )
    if not encoded:
        encoded = payload.get("license")
    if encoded:
        try:
            return base64.b64decode(encoded)
        except Exception:
            return str(encoded).encode("utf-8")
    detail = _amazon_license_error(payload)
    raise RuntimeError(
        f"Amazon Widevine-licentie mislukt: {detail or 'onbekende fout'}"
    )


def _post_widevine_license(url, challenge, headers):
    if not _is_amazon_license_url(url):
        return None
    value = challenge if isinstance(challenge, bytes) else str(challenge).encode()
    data = urlencode(
        {
            "widevine2Challenge": base64.b64encode(value).decode("ascii"),
            "includeHdcpTestKeyInLicense": "false",
        }
    ).encode("utf-8")
    text = _post_amazon_license_request(url, data, headers)
    if text is None:
        raise RuntimeError("Amazon Widevine-licentie kon niet verzonden worden")
    try:
        payload = json.loads(text)
    except ValueError:
        raise RuntimeError("Amazon Widevine-licentie gaf geen JSON-respons")
    license_data = (
        payload.get("widevine2License")
        or payload.get("widevineLicense")
        or payload.get("Widevine2License")
        or {}
    )
    encoded = None
    if isinstance(license_data, dict):
        encoded = license_data.get("license") or license_data.get(
            "encodedLicenseResponse"
        )
    if not encoded:
        encoded = payload.get("license")
    if encoded:
        try:
            return base64.b64decode(encoded)
        except Exception:
            return str(encoded).encode("utf-8")
    detail = _amazon_license_error(payload)
    raise RuntimeError(
        f"Amazon Widevine-licentie mislukt: {detail or 'onbekende fout'}"
    )


def _post_amazon_widevine_json(
    url,
    challenge,
    headers,
    playback_envelope,
    session_handoff_token,
    include_hdcp=True,
):
    value = challenge if isinstance(challenge, bytes) else str(challenge).encode()
    payload = {
        "includeHdcpTestKey": bool(include_hdcp),
        "playbackEnvelope": playback_envelope,
        "sessionHandoffToken": session_handoff_token,
        "licenseChallenge": base64.b64encode(value).decode("ascii"),
    }
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    request_headers = dict(headers or {})
    _set_header(request_headers, "Content-Type", "text/plain")
    _set_header(request_headers, "Accept", "*/*")
    text = _post_amazon_license_request(url, body, request_headers)
    if text is None:
        raise RuntimeError("Amazon Widevine-licentie kon niet verzonden worden")
    try:
        data = json.loads(text)
    except ValueError:
        raise RuntimeError("Amazon Widevine-licentie gaf geen JSON-respons")
    license_data = data.get("widevineLicense") or data.get("widevine2License") or {}
    encoded = None
    if isinstance(license_data, dict):
        encoded = license_data.get("license") or license_data.get(
            "encodedLicenseResponse"
        )
    if not encoded:
        encoded = data.get("license")
    if encoded:
        try:
            return base64.b64decode(encoded)
        except Exception:
            return str(encoded).encode("utf-8")
    detail = _amazon_license_error(data)
    raise RuntimeError(
        f"Amazon Widevine-licentie mislukt: {detail or 'onbekende fout'}"
    )


class PlayReadyResolution(dict):
    def __init__(self, resolved=None, failures=None, kids=None):
        super().__init__(resolved or {})
        self.failures = list(failures or [])
        self.kids = list(kids or [])


WidevineResolution = PlayReadyResolution


def acquire_widevine_keys(
    tracks, manifest_headers, license_auth=None, device_path=None, allow_device_probe=True
):
    device_path = device_path or widevine_device_path()
    if not device_path:
        raise RuntimeError(
            f"Widevine-device niet gevonden (WIDEVINE_DEVICE={WIDEVINE_DEVICE!r})"
        )
    from pywidevine.cdm import Cdm
    from pywidevine.device import Device
    from pywidevine.pssh import PSSH

    form_url = _amazon_widevine_license_url(license_auth)
    webplayer_url = _amazon_widevine_webplayer_url(license_auth)
    playback_envelope = str(
        (license_auth or {}).get("playbackEnvelope") or ""
    ).strip()
    session_handoff_token = str(
        (license_auth or {}).get("sessionHandoffToken") or ""
    ).strip()
    include_hdcp = bool((license_auth or {}).get("includeHdcpTestKey", True))
    use_json = bool(
        playback_envelope and session_handoff_token and webplayer_url
    )
    url = webplayer_url if use_json else form_url
    if not url:
        raise RuntimeError("geen Widevine-licentie-URL")
    headers = _playready_license_headers(manifest_headers, license_auth, url)
    customer_id = _amazon_customer_id(license_auth, headers)
    service_url = form_url or url
    if customer_id:
        service_url = _with_query_value(service_url, "customerID", customer_id)
        if not use_json:
            url = service_url
    service_certificate = widevine_service_certificate()
    if not service_certificate:
        service_certificate = _amazon_widevine_service_certificate(
            service_url, headers
        )
    requested = {}
    for track in tracks:
        requested.setdefault(track["kid"], track)
    device = Device.load(device_path)
    cdm = Cdm.from_device(device)
    raw_cookie = headers.get("cookie") or headers.get("Cookie") or ""
    cookie = _amazon_auth_cookie(raw_cookie)
    simple_url = _amazon_widevine_simple_url(license_auth, cookie)
    simple_form_route = bool(
        simple_url
        and urlsplit(simple_url).path.endswith("/GetPlaybackResources")
    )
    resolved = {}
    simple_failures = []
    if simple_form_route and _is_amazon_license_url(simple_url) and cookie:
        for kid, track in requested.items():
            session_id = cdm.open()
            try:
                if service_certificate:
                    cdm.set_service_certificate(session_id, service_certificate)
                pssh = PSSH(track["pssh"])
                challenge = cdm.get_license_challenge(session_id, pssh)
                license_bytes = _post_amazon_widevine_simple(
                    simple_url, challenge, cookie
                )
                cdm.parse_license(session_id, license_bytes)
                for key in cdm.get_keys(session_id):
                    key_hex = key.key.hex()
                    for candidate in _kid_variants((getattr(key, "kid", None) or getattr(key, "key_id", None))):
                        if candidate in requested:
                            resolved[candidate] = key_hex
            except Exception as exc:
                simple_failures.append(f"form@{kid}: {exc}")
            finally:
                try:
                    cdm.close(session_id)
                except Exception:
                    pass
        if resolved and all(kid in resolved for kid in requested):
            return WidevineResolution(
                resolved, failures=simple_failures, kids=list(requested)
            )
    failures = list(simple_failures)
    for kid, track in requested.items():
        if kid in resolved:
            continue
        session_id = None
        try:
            pssh = PSSH(track["pssh"])
            session_id = cdm.open()
            if service_certificate:
                cdm.set_service_certificate(session_id, service_certificate)
            challenge = cdm.get_license_challenge(session_id, pssh)
            if use_json:
                license_bytes = _post_amazon_widevine_json(
                    url,
                    challenge,
                    headers,
                    playback_envelope,
                    session_handoff_token,
                    include_hdcp,
                )
            else:
                license_bytes = _post_widevine_license(url, challenge, headers)
            cdm.parse_license(session_id, license_bytes)
            for key in cdm.get_keys(session_id):
                key_hex = key.key.hex()
                for candidate in _kid_variants((getattr(key, "kid", None) or getattr(key, "key_id", None))):
                    if candidate in requested:
                        resolved[candidate] = key_hex
            if kid not in resolved:
                failures.append(
                    f"{'json' if use_json else 'form'}@{kid}: geen matching key in respons"
                )
        except Exception as exc:
            failures.append(f"{'json' if use_json else 'form'}@{kid}: {exc}")
        finally:
            if session_id is not None:
                try:
                    cdm.close(session_id)
                except Exception:
                    pass
    if failures and not resolved:
        detail = "; ".join(failures[-4:])
        cdm_denied = any(
            token in detail
            for token in (
                "UnsupportedCdmVersion",
                "untrusted_device",
                "PRS.Dependency.DRM.Widevine",
                "Denied",
            )
        )
        if not WIDEVINE_PROBE_ENABLED or not allow_device_probe or not cdm_denied:
            raise RuntimeError(detail)
        probe_failures = []
        for candidate in _widevine_device_candidates(device_path):
            if WIDEVINE_PROBE_DELAY:
                time.sleep(WIDEVINE_PROBE_DELAY)
            app.logger.warning("Widevine: probeer alternatief device %s", candidate.name)
            try:
                result = acquire_widevine_keys(
                    tracks,
                    manifest_headers,
                    license_auth,
                    device_path=str(candidate),
                    allow_device_probe=False,
                )
                if result:
                    combined = (
                        list(failures)
                        + probe_failures
                        + list(getattr(result, "failures", []) or [])
                    )
                    return WidevineResolution(
                        dict(result), failures=combined, kids=list(requested)
                    )
            except Exception as exc:
                probe_failures.append(f"{candidate.name}: {str(exc)[:300]}")
        raise RuntimeError("; ".join((probe_failures or failures)[-6:]))
    return WidevineResolution(resolved, failures=failures, kids=list(requested))


def acquire_playready_keys(tracks, manifest_headers, license_auth=None):
    device_path = playready_device_path()
    if not device_path:
        raise RuntimeError(
            f"PlayReady-device niet gevonden (PLAYREADY_DEVICE={PLAYREADY_DEVICE!r})"
        )
    from pyplayready.cdm import Cdm
    from pyplayready.device import Device
    from pyplayready.misc.revocation_list import RevocationList
    from pyplayready.system.pssh import PSSH

    requested = {}
    for track in tracks:
        requested.setdefault(track["kid"], track)
    device = Device.load(device_path)
    cdm = Cdm.from_device(device)
    resolved = {}
    failures = []
    kids_found = list(requested)
    amazon_customer_id = ""
    webplayer_url = _amazon_playready_webplayer_url(license_auth)
    playback_envelope = str(
        (license_auth or {}).get("playbackEnvelope") or ""
    ).strip()
    session_handoff_token = str(
        (license_auth or {}).get("sessionHandoffToken") or ""
    ).strip()
    use_json = bool(webplayer_url and playback_envelope and session_handoff_token)
    app.logger.warning(
        "PlayReady route=%s", "webplayer" if use_json else "form"
    )
    if license_auth and _is_amazon_license_url(str((license_auth or {}).get("url") or "")):
        amazon_headers = _playready_license_headers(
            manifest_headers,
            license_auth,
            str((license_auth or {}).get("url") or ""),
        )
        amazon_customer_id = _amazon_customer_id(license_auth, amazon_headers)
        app.logger.warning(
            "Amazon customerID aanwezig: %s", bool(amazon_customer_id)
        )
    app.logger.warning("PlayReady KIDs ontdekt: %s", kids_found)
    for kid, track in requested.items():
        if kid in resolved:
            continue
        try:
            pssh = PSSH(track["pssh"])
        except Exception as exc:
            failures.append(f"{kid}: PSSH {exc}")
            continue
        wrm_headers = getattr(pssh, "wrm_headers", []) or []
        if not wrm_headers:
            failures.append(f"{kid}: geen WRM-header")
            continue
        wrm = wrm_headers[0]
        urls = [webplayer_url] if use_json else _playready_license_urls(wrm, license_auth)
        if amazon_customer_id and not use_json:
            urls = [
                _with_query_value(url, "customerID", amazon_customer_id)
                if _is_amazon_license_url(url)
                else url
                for url in urls
            ]
        if not urls:
            failures.append(f"{kid}: geen licentie-URL")
            continue
        headers = None
        for url in urls:
            bad_license_request = False
            throttled = False
            headers = _playready_license_headers(manifest_headers, license_auth, url)
            attempts = [(None, "default")]
            if "disney" in (url or "").lower():
                attempts = [
                    (RevocationList.SupportedListIds, "on"),
                    (None, "off"),
                ]
            for rev_lists, rev_tag in attempts:
                session_id = cdm.open()
                try:
                    if rev_tag == "default":
                        challenge = cdm.get_license_challenge(session_id, wrm)
                    else:
                        challenge = cdm.get_license_challenge(
                            session_id,
                            wrm,
                            rev_lists=rev_lists,
                        )
                    if use_json:
                        response_text = _post_amazon_playready_json(
                            url,
                            challenge,
                            headers,
                            playback_envelope,
                            session_handoff_token,
                        )
                    else:
                        response_text = _post_playready_license(url, challenge, headers)
                    cdm.parse_license(session_id, response_text)
                    returned_kids = []
                    for key in cdm.get_keys(session_id):
                        key_hex = key.key.hex()
                        variants = _kid_variants((getattr(key, "kid", None) or getattr(key, "key_id", None)))
                        returned_kids.extend(variants)
                        for candidate in variants:
                            if candidate in requested:
                                resolved[candidate] = key_hex
                    if kid in resolved:
                        break
                    returned_set = sorted(set(returned_kids))
                    failures.append(
                        f"{kid} @ {url} [rev={rev_tag}]: "
                        f"geen matching key in respons ({returned_set})"
                    )
                    app.logger.warning(
                        "PlayReady respons zonder match kid=%s url=%s rev=%s returned=%s",
                        kid,
                        url,
                        rev_tag,
                        returned_set,
                    )
                except Exception as exc:
                    failures.append(
                        f"{kid} @ {url} [rev={rev_tag}]: {exc}"
                    )
                    app.logger.warning(
                        "PlayReady poging mislukt kid=%s url=%s rev=%s err=%s",
                        kid,
                        url,
                        rev_tag,
                        exc,
                    )
                    err = str(exc).lower()
                    if "throttl" in err or "http 429" in err:
                        throttled = True
                        break
                    is_bad_request = "bad-license-request" in err or "http 400" in err
                    if is_bad_request:
                        bad_license_request = True
                    if rev_lists is None or not is_bad_request:
                        break
                finally:
                    try:
                        cdm.close(session_id)
                    except Exception:
                        pass
            if kid in resolved:
                break
            if throttled:
                break
            if bad_license_request:
                session_id = cdm.open()
                try:
                    challenge = cdm.get_license_challenge(
                        session_id,
                        wrm,
                        rev_lists=None,
                    )
                    content_type_headers = dict(headers)
                    _set_header(
                        content_type_headers,
                        "Content-Type",
                        "text/xml; charset=utf-8",
                    )
                    response_text = _post_playready_license(
                        url, challenge, content_type_headers
                    )
                    cdm.parse_license(session_id, response_text)
                    for key in cdm.get_keys(session_id):
                        key_hex = key.key.hex()
                        variants = _kid_variants((getattr(key, "kid", None) or getattr(key, "key_id", None)))
                        for candidate in variants:
                            if candidate in requested:
                                resolved[candidate] = key_hex
                    if kid in resolved:
                        break
                    failures.append(
                        f"{kid} @ {url} [rev=off,content-type=utf-8]: "
                        "geen matching key in respons"
                    )
                except Exception as exc:
                    failures.append(
                        f"{kid} @ {url} [rev=off,content-type=utf-8]: {exc}"
                    )
                    app.logger.warning(
                        "PlayReady poging mislukt kid=%s url=%s content-type=utf-8 err=%s",
                        kid,
                        url,
                        exc,
                    )
                    err = str(exc).lower()
                    if "throttl" in err or "http 429" in err:
                        throttled = True
                finally:
                    try:
                        cdm.close(session_id)
                    except Exception:
                        pass
            if throttled:
                break
        if kid not in resolved:
            app.logger.warning("PlayReady-licentie mislukt voor KID %s", kid)
        if throttled:
            app.logger.warning(
                "PlayReady gestopt na throttle voor KID %s", kid
            )
            break
        if bad_license_request:
            app.logger.warning(
                "PlayReady gestopt na bad-license-request voor KID %s", kid
            )
            break
    if failures and not resolved:
        raise RuntimeError("; ".join(failures[-4:]))
    return PlayReadyResolution(resolved, failures=failures, kids=kids_found)


PROVIDER_PATTERNS = (
    ("vrt-max", re.compile(r"vrt\.be|vrtmax|vrt\s*max", re.I)),
    ("netflix", re.compile(r"netflix|nflx", re.I)),
    ("streamz", re.compile(r"streamz\.be|streamz", re.I)),
    ("vtm-go", re.compile(r"vtm\.be|vtmgo|vtm\s*go", re.I)),
    ("play-tv", re.compile(r"play\.tv|playtv|play4|play5|play6", re.I)),
    ("prime-video", re.compile(r"primevideo|amazon", re.I)),
    ("disney-plus", re.compile(r"disneyplus|dssott", re.I)),
    ("youtube", re.compile(r"youtube|youtu\.be|yt-dlp", re.I)),
)
PROVIDER_ALIASES = {
    "vrt": "vrt-max",
    "vrtmax": "vrt-max",
    "nf": "netflix",
    "netflix": "netflix",
    "nflx": "netflix",
    "vtm": "vtm-go",
    "vtmgo": "vtm-go",
    "streamz": "streamz",
    "ptv": "play-tv",
    "play": "play-tv",
    "playtv": "play-tv",
    "prime": "prime-video",
    "primevideo": "prime-video",
    "amazon": "prime-video",
    "amazonprime": "prime-video",
    "amzn": "prime-video",
    "dsnp": "disney-plus",
    "disney": "disney-plus",
    "disneyplus": "disney-plus",
    "youtube": "youtube",
    "yt": "youtube",
}
UNSHACKLE_SERVICE_PROVIDERS = {
    "VRTMAX": "vrt-max",
    "VRT": "vrt-max",
    "NF": "netflix",
    "VTM": "vtm-go",
    "VTMGO": "vtm-go",
    "STREAMZ": "streamz",
    "PTV": "play-tv",
    "PLAY": "play-tv",
    "PRIME": "prime-video",
    "AMZN": "prime-video",
    "AMAZON": "prime-video",
    "DSNP": "disney-plus",
    "DISNEY": "disney-plus",
}


def normalize_provider(value):
    key = re.sub(r"[^a-z0-9]+", "", str(value or "").lower())
    return PROVIDER_ALIASES.get(key, "")


def detect_provider(provider=None, service=None, command="", argv=None, license_auth=None, meta=None, kind=None):
    explicit = normalize_provider(provider)
    if not explicit and isinstance(meta, dict):
        explicit = normalize_provider(meta.get("provider"))
    if not explicit:
        explicit = normalize_provider(UNSHACKLE_SERVICE_PROVIDERS.get(str(service or "").strip().upper()))
    if explicit:
        return explicit
    if kind == "youtube":
        return "youtube"
    parts = [str(command or "")]
    if argv:
        parts.extend(str(item) for item in argv if item is not None)
    for source in (license_auth, meta):
        if isinstance(source, dict):
            for key, value in source.items():
                if any(token in str(key).lower() for token in ("url", "provider", "service", "title")):
                    parts.append(str(value or ""))
    blob = " ".join(parts)
    urls = [urlsplit(url).hostname or "" for url in _MANIFEST_URL_RE.findall(blob)]
    for name, pattern in PROVIDER_PATTERNS:
        if any(pattern.search(host) for host in urls) or pattern.search(blob):
            return name
    return "other"


def normalize_license_auth(value):
    if not isinstance(value, dict):
        return None
    headers = value.get("headers")
    if not isinstance(headers, dict):
        return None
    clean = {}
    for name, item in headers.items():
        name = str(name or "").strip()
        if not name or item is None:
            continue
        clean[name] = str(item)[:8000]
    if not clean:
        return None
    result = {
        "url": str(value.get("url") or "").strip(),
        "headers": clean,
        "captured_at": value.get("capturedAt") or value.get("captured_at"),
    }
    service = str(value.get("service") or "").strip()
    if service:
        result["service"] = service[:200]
    customer_id = str(
        value.get("customerID") or value.get("customerId") or ""
    ).strip()
    if customer_id:
        result["customerID"] = customer_id
    playback_url = str(value.get("playbackUrl") or "").strip()
    if playback_url:
        result["playbackUrl"] = playback_url
    for field in ("playbackEnvelope", "sessionHandoffToken"):
        item = str(value.get(field) or "").strip()
        if item:
            result[field] = item[:20000]
    if "includeHdcpTestKey" in value:
        result["includeHdcpTestKey"] = bool(value.get("includeHdcpTestKey"))
    for source, target in (
        ("pageUrl", "pageUrl"),
        ("page_url", "pageUrl"),
        ("titleId", "titleId"),
        ("title_id", "titleId"),
        ("drmSystem", "drmSystem"),
        ("drm_system", "drmSystem"),
    ):
        item = str(value.get(source) or "").strip()
        if item:
            result[target] = item[:8000]
    return result


def playready_auth_configured(license_auth):
    if license_auth:
        return True
    return bool(PLAYREADY_LICENSE_HEADERS or PLAYREADY_LICENSE_URL)


def _netflix_auth_url(license_auth):
    if not isinstance(license_auth, dict):
        return ""
    return str(license_auth.get("url") or "").strip()


def netflix_requested(command, license_auth=None):
    if is_netflix_license_url(_netflix_auth_url(license_auth)):
        return True
    auth = license_auth if isinstance(license_auth, dict) else {}
    for name in ("pageUrl", "page_url", "titleId", "title_id"):
        if is_netflix_url(str(auth.get(name) or "")):
            return True
    try:
        tokens = shlex.split(command or "")
    except (TypeError, ValueError):
        return False
    return any(is_netflix_url(token) for token in tokens)


def _netflix_command_input_token(args):
    skip_next = False
    value_options = {
        "-H",
        "--header",
        "--key",
        "--select-video",
        "--select-audio",
        "--select-subtitle",
        "--sub-langs",
        "--mux-import",
        "--save-name",
        "--save-dir",
    }
    for index, token in enumerate(args):
        if skip_next:
            skip_next = False
            continue
        if token in value_options:
            skip_next = True
            continue
        if token.startswith("-"):
            continue
        if is_netflix_url(token) or re.fullmatch(r"\d{6,}", token) or "://" in token:
            return index, token
    return None, None


def _netflix_device_paths(license_auth):
    auth = license_auth if isinstance(license_auth, dict) else {}
    requested = str(
        os.environ.get("NETFLIX_DRM_SYSTEM") or auth.get("drmSystem") or ""
    ).strip().lower()
    if requested not in ("widevine", "playready"):
        requested = ""
        if "playready" in _netflix_auth_url(license_auth).lower():
            requested = "playready"
    if requested == "playready":
        path = playready_device_path()
        return [path] if path else []
    if requested == "widevine":
        path = widevine_device_path()
        return [path] if path else []
    candidates = []
    for path in (widevine_device_path(), playready_device_path()):
        if path and path not in candidates:
            candidates.append(path)
    return candidates


def _netflix_resolution_value(resolution, name, default=None):
    if isinstance(resolution, dict):
        return resolution.get(name, default)
    return getattr(resolution, name, default)


def _merge_cookie_text(existing, incoming):
    merged = {}
    for source in (existing, incoming):
        for part in str(source or "").split(";"):
            index = part.find("=")
            if index <= 0:
                continue
            merged[part[:index].strip()] = part[index + 1:].strip()
    return "; ".join(f"{name}={value}" for name, value in merged.items())


def _augment_command_with_netflix(command, license_auth, tokens, args, existing):
    added = []
    notes = []
    command_headers = extract_headers(args)
    if command_headers:
        auth = dict(license_auth) if isinstance(license_auth, dict) else {}
        merged_headers = dict(auth.get("headers") or {})
        for name, value in command_headers.items():
            existing_name = next(
                (key for key in merged_headers if str(key).lower() == name.lower()),
                None,
            )
            if existing_name is not None and name.lower() == "cookie":
                merged_headers[existing_name] = _merge_cookie_text(
                    merged_headers[existing_name], value
                )
                continue
            if existing_name is not None:
                del merged_headers[existing_name]
            merged_headers[name] = value
        auth["headers"] = merged_headers
        license_auth = auth
    title_id = detect_title_id(*args, license_auth)
    if not title_id:
        notes.append("Netflix: geen title ID gevonden in command of pagina.")
        return command, added, notes
    devices = _netflix_device_paths(license_auth)
    remote_enabled = os.environ.get("NETFLIX_REMOTE_CDM", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    if not devices:
        notes.append(
            "Netflix: geen device gevonden. Zet NETFLIX_DRM_SYSTEM en mount "
            "een .wvd of .prd in /settings."
        )
        if not remote_enabled:
            return command, added, notes
    resolution = None
    for device_path in devices or [None]:
        try:
            resolution = resolve_netflix_keys(
                args, license_auth, device_path or "", str(SETTINGS_DIR)
            )
            break
        except Exception as exc:
            suffix = Path(device_path).suffix.lstrip(".").upper() if device_path else "REMOTE"
            notes.append(f"Netflix ({suffix}): {exc}")
    if resolution is None:
        return command, added, notes
    additions = []
    keys = _netflix_resolution_value(resolution, "keys", None) or []
    for item in keys:
        kid = normalize_kid((item or {}).get("kid"))
        key = str((item or {}).get("key") or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{32}", kid) or not re.fullmatch(r"[0-9a-f]{32}", key):
            continue
        if kid in existing:
            continue
        existing.add(kid)
        added.append(kid)
        additions.append(f' --key "{kid}:{key}"')
    video_url = str(_netflix_resolution_value(resolution, "video_url", "") or "").strip()
    index, _ = _netflix_command_input_token(args)
    if video_url and index is not None:
        args[index] = video_url
        command = shlex.join([tokens[0]] + args)
    notes.append(
        "Netflix: title="
        + str(_netflix_resolution_value(resolution, "title_id", "") or title_id)
        + "; drm="
        + str(_netflix_resolution_value(resolution, "drm", "") or "-")
        + "; tracks="
        + str(len(_netflix_resolution_value(resolution, "tracks", None) or []))
        + "; keys="
        + str(len(added))
    )
    failures = list(_netflix_resolution_value(resolution, "failures", None) or [])
    if failures:
        notes.append("Netflix-diagnostiek: " + "; ".join(failures[-6:]))
    if additions:
        command = command.rstrip() + "".join(additions)
    return command, added, notes


def _playready_device_security_level():
    if not playready_device_path():
        return "-"
    try:
        from pyplayready.device import Device

        return str(Device.load(playready_device_path()).security_level)
    except Exception:
        return "error"


def _playready_diagnostic(stage, tracks=None, existing=None, license_auth=None, missing=None):
    tracks = list(tracks or [])
    existing = set(existing or [])
    missing = list(missing or [])
    kids = sorted(str(track.get("kid") or "") for track in tracks if track.get("kid"))
    auth = license_auth or {}
    auth_headers = auth.get("headers") if isinstance(auth.get("headers"), dict) else {}
    auth_keys = sorted(str(name).lower() for name in auth_headers if name)
    return (
        "PlayReady-diagnostiek: stage="
        + stage
        + "; tracks="
        + str(len(tracks))
        + "; kids="
        + (",".join(kids) or "-")
        + "; existing="
        + (",".join(sorted(existing)) or "-")
        + "; missing="
        + str(len(missing))
        + "; auth="
        + str(bool(license_auth))
        + "; auth-keys="
        + (",".join(auth_keys) or "-")
        + "; license-url="
        + str(bool(str(auth.get("url") or "").strip()))
        + "; device="
        + str(bool(playready_device_path()))
        + "; device-security-level="
        + _playready_device_security_level()
    )


SUBTITLE_LANGUAGE_ALIASES = {
    "dut": "nl",
    "nld": "nl",
    "eng": "en",
    "ger": "de",
    "deu": "de",
    "fre": "fr",
    "fra": "fr",
    "msa": "ms",
    "may": "ms",
    "spa": "es",
    "por": "pt",
}


def _subtitle_language_key(value):
    text = str(value or "").strip().lower().replace("_", "-")
    primary = text.split("-", 1)[0]
    return SUBTITLE_LANGUAGE_ALIASES.get(primary, primary)


def _subtitle_selector_languages(selector):
    text = str(selector or "").lower()
    if not text or "for=all" in text:
        return None
    languages = set()
    ignored = {
        "all", "audio", "best", "for", "lang", "period", "res", "subtitle", "video"
    }
    for token in re.findall(r"[a-z]+", text):
        if len(token) < 2 or token in ignored:
            continue
        languages.add(_subtitle_language_key(token))
    return languages or None


def _subtitle_entries_from_payload(value, context="", depth=0, found=None):
    found = [] if found is None else found
    if not value or depth > 12:
        return found
    if isinstance(value, list):
        for item in value:
            _subtitle_entries_from_payload(item, context, depth + 1, found)
        return found
    if not isinstance(value, dict):
        return found
    if context and isinstance(value.get("url"), str) and value["url"]:
        url = value["url"]
        if not any(item["url"] == url for item in found):
            language = (
                value.get("languageCode")
                or value.get("language")
                or value.get("lang")
                or "und"
            )
            found.append(
                {
                    "url": url,
                    "languageCode": str(language).replace("_", "-"),
                    "type": str(value.get("type") or value.get("subtitleType") or ""),
                }
            )
    for name, item in value.items():
        next_context = (
            name
            if re.search(r"subtitle|forcednarrative|timedtext", str(name), re.I)
            else context
        )
        _subtitle_entries_from_payload(item, next_context, depth + 1, found)
    return found


def _amazon_playback_payload(license_auth, headers):
    playback_url = str((license_auth or {}).get("playbackUrl") or "").strip()
    url = (
        playback_url
        if playback_url and _is_amazon_license_url(playback_url)
        else _amazon_playback_api_url(license_auth)
    )
    if not url:
        return {}
    payload = _amazon_http_get_json(url, headers)
    return payload if isinstance(payload, dict) else {}


def _amazon_main_manifest(payload):
    playback = (
        ((payload or {}).get("vodPlaylistedPlaybackUrls") or {}).get("result")
        or {}
    ).get("playbackUrls") or {}
    for item in playback.get("intraTitlePlaylist") or []:
        if str(item.get("type") or "").lower() != "main":
            continue
        metadata = item.get("manifestMetadata") or {}
        for source in item.get("urls") or []:
            url = str((source or {}).get("url") or "").strip()
            if url:
                return url, metadata
    return "", {}


def _amazon_title_id(license_auth):
    try:
        query = dict(
            parse_qsl(
                urlsplit(str((license_auth or {}).get("url") or "")).query,
                keep_blank_values=True,
            )
        )
    except ValueError:
        query = {}
    return str(
        query.get("titleId")
        or query.get("asin")
        or (license_auth or {}).get("titleId")
        or (license_auth or {}).get("asin")
        or ""
    ).strip()


def _amazon_playback_post_body(license_auth, title_id, codec, bitrate):
    envelope = str((license_auth or {}).get("playbackEnvelope") or "").strip()
    if not envelope or not title_id:
        return None
    return {
        "globalParameters": {
            "deviceCapabilityFamily": "WebPlayer",
            "playbackEnvelope": envelope,
            "capabilityDiscriminators": {
                "operatingSystem": {"name": "Windows", "version": "10.0"},
                "middleware": {"name": "Chrome", "version": "159.0.0.0"},
                "nativeApplication": {"name": "Chrome", "version": "159.0.0.0"},
                "hfrControlMode": "Legacy",
                "displayResolution": {"height": 1080, "width": 1920},
            },
        },
        "auditPingsRequest": {},
        "widevineServiceCertificateRequest": {},
        "playbackDataRequest": {},
        "timedTextUrlsRequest": {
            "supportedTimedTextFormats": ["TTMLv2", "DFXP"]
        },
        "trickplayUrlsRequest": {},
        "transitionTimecodesRequest": {},
        "vodPlaylistedPlaybackUrlsRequest": {
            "device": {
                "hdcpLevel": "1.4",
                "maxVideoResolution": "1080p",
                "supportedStreamingTechnologies": ["DASH"],
                "streamingTechnologies": {
                    "DASH": {
                        "bitrateAdaptations": [bitrate],
                        "codecs": [codec],
                        "drmKeyScheme": "DualKey",
                        "drmType": "Widevine",
                        "dynamicRangeFormats": ["None"],
                        "edgeDeliveryAuthorizationSchemes": [
                            "PVExchangeV1",
                            "Transparent",
                        ],
                        "fragmentRepresentations": [
                            "ByteOffsetRange",
                            "SeparateFile",
                        ],
                        "frameRates": ["Standard", "High"],
                        "stitchType": "MultiPeriod",
                        "segmentInfoType": "Base",
                        "timedTextRepresentations": [
                            "NotInManifestNorStream",
                            "SeparateStreamInManifest",
                        ],
                        "trickplayRepresentations": ["NotInManifestNorStream"],
                        "variableAspectRatio": "supported",
                    }
                },
                "displayWidth": 1920,
                "displayHeight": 1080,
            },
            "ads": {
                "sitePageUrl": "https://www.primevideo.com/",
                "gdpr": {"enabled": False, "consentMap": {}},
                "mainContentResumeOffsetHintMillis": 0,
                "playerContractVersion": 1,
            },
            "playbackCustomizations": {},
            "playbackSettingsRequest": {
                "operatingSystemName": "Windows",
                "firmware": "UNKNOWN",
                "playerType": "xp",
                "responseFormatVersion": "1.0.0",
                "titleId": title_id,
            },
        },
        "vodXrayMetadataRequest": {
            "xrayDeviceClass": "normal",
            "xrayPlaybackMode": "playback",
            "xrayToken": "XRAY_WEB_2026_V1",
        },
    }


def _amazon_playback_post_payload(license_auth, headers, codec, bitrate):
    auth_url = str((license_auth or {}).get("url") or "").strip()
    title_id = _amazon_title_id(license_auth)
    body = _amazon_playback_post_body(license_auth, title_id, codec, bitrate)
    if not auth_url or not body:
        return {}
    try:
        parts = urlsplit(auth_url)
    except ValueError:
        return {}
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    params = {
        "deviceID": query.get("deviceID", ""),
        "deviceTypeID": query.get("deviceTypeID", ""),
        "gascEnabled": query.get("gascEnabled", "true"),
        "marketplaceID": query.get("marketplaceID", ""),
        "uxLocale": query.get("uxLocale", "en_US"),
        "firmware": query.get("firmware", "1"),
        "titleId": title_id,
        "nerid": _amazon_nerid(),
    }
    url = urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            "/playback/prs/GetVodPlaybackResources",
            urlencode(params),
            "",
        )
    )
    request_headers = dict(headers or {})
    _set_header(request_headers, "Content-Type", "text/plain")
    _set_header(request_headers, "Accept", "*/*")
    text = _post_amazon_license_request(
        url,
        json.dumps(body, separators=(",", ":")).encode("utf-8"),
        request_headers,
    )
    if text is None:
        return {}
    try:
        payload = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(payload, dict):
        return {}
    handoff = (payload.get("sessionization") or {}).get("sessionHandoffToken")
    if handoff and isinstance(license_auth, dict):
        license_auth["sessionHandoffToken"] = str(handoff)
    return payload


def _prefer_amazon_h265_manifest(args, license_auth):
    source = find_manifest_input(args)
    auth_url = str((license_auth or {}).get("url") or "")
    if not source or not _is_amazon_license_url(auth_url):
        return args, ""
    headers = _playready_license_headers({}, license_auth, auth_url)
    payload = {}
    if str((license_auth or {}).get("playbackEnvelope") or "").strip():
        try:
            payload = _amazon_playback_post_payload(
                license_auth, headers, "H265", "CVBR"
            )
        except Exception:
            payload = {}
    if not payload:
        lookup_url = _amazon_playback_api_url(license_auth, "H265", "CVBR")
        if not lookup_url:
            return args, ""
        payload = _amazon_http_get_json(lookup_url, headers)
    url, metadata = _amazon_main_manifest(payload)
    codec = str((metadata or {}).get("codec") or "").upper()
    if not url or (codec and codec != "H265"):
        return args, "Amazon manifest: H265 niet beschikbaar, H264 behouden."
    return [url if token == source else token for token in args], (
        "Amazon manifest: H265 1080p CVBR."
    )


def _http_get_text(url, headers):
    request = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:400]
        except Exception:
            detail = ""
        raise RuntimeError(f"HTTP {exc.code}: {detail}".strip())


def _ttml_time_to_seconds(value):
    text = str(value or "").strip().lower()
    if not text:
        return None
    try:
        if text.endswith("ms"):
            return float(text[:-2]) / 1000
        if text.endswith("s"):
            return float(text[:-1])
        parts = text.split(":")
        if len(parts) == 4:
            hours, minutes, seconds, frames = parts
            return (
                int(hours) * 3600
                + int(minutes) * 60
                + int(seconds)
                + int(frames) / 25.0
            )
        if len(parts) == 3:
            hours, minutes, seconds = parts
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        return float(text)
    except (TypeError, ValueError):
        return None


def _srt_time(seconds):
    total_ms = max(0, int(round(float(seconds) * 1000)))
    hours, rest = divmod(total_ms, 3600000)
    minutes, rest = divmod(rest, 60000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _ttml_node_text(node):
    chunks = []

    def walk(element):
        if local_name(element.tag) == "br":
            chunks.append("\n")
        if element.text:
            chunks.append(element.text)
        for child in element:
            walk(child)
            if child.tail:
                chunks.append(child.tail)

    walk(node)
    lines = []
    for line in "".join(chunks).replace("\r", "").split("\n"):
        cleaned = " ".join(line.split())
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines).strip()


def _ttml_to_srt(text):
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return ""
    blocks = []
    for paragraph in root.iter():
        if local_name(paragraph.tag) != "p":
            continue
        start = _ttml_time_to_seconds(paragraph.get("begin"))
        end = _ttml_time_to_seconds(paragraph.get("end"))
        if start is None or end is None or end <= start:
            continue
        content = _ttml_node_text(paragraph)
        if not content:
            continue
        blocks.append(
            f"{len(blocks) + 1}\n"
            f"{_srt_time(start)} --> {_srt_time(end)}\n"
            f"{content}"
        )
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def _subtitle_entry_priority(entry):
    kind = str((entry or {}).get("type") or "").lower()
    if "narrative" in kind:
        return 3
    if "forced" in kind:
        return 2
    if "sdh" in kind:
        return 1
    return 0


def _amazon_subtitle_mux_imports(args, license_auth, languages=None):
    if languages is None:
        selector = stream_selectors(args).get("subtitle", "")
        if not selector:
            return [], ""
        wanted = _subtitle_selector_languages(selector)
        wanted_label = selector
    else:
        codes = [str(code).strip() for code in languages if str(code).strip()]
        if not codes:
            return [], ""
        if any(code.lower() == "all" for code in codes):
            wanted = None
        else:
            wanted = {_subtitle_language_key(code) for code in codes}
        wanted_label = ",".join(codes)
    if not has_option(args, {"-M", "--mux-after-done"}):
        return [], "Ondertiteling: geen mux-optie, niet toegevoegd."
    headers = _playready_license_headers(
        {}, license_auth, str((license_auth or {}).get("url") or "")
    )
    payload = _amazon_playback_payload(license_auth, headers)
    entries = _subtitle_entries_from_payload(payload)
    if not entries:
        return [], "Ondertiteling: geen subtitle-URLs in playback-response."
    selected = [
        entry
        for entry in entries
        if wanted is None
        or _subtitle_language_key(entry["languageCode"]) in wanted
    ]
    if not selected:
        return [], f"Ondertiteling: geen match voor {wanted_label}."
    best = {}
    for entry in selected:
        language = _subtitle_language_key(entry["languageCode"])
        current = best.get(language)
        if current is None or _subtitle_entry_priority(entry) < _subtitle_entry_priority(
            current
        ):
            best[language] = entry
    selected = list(best.values())
    folder = Path(tempfile.mkdtemp(prefix="prime-subs-"))
    imports = []
    languages = []
    for index, entry in enumerate(selected, 1):
        ttml = _http_get_text(entry["url"], headers)
        srt = _ttml_to_srt(ttml)
        if not srt:
            continue
        language = _subtitle_language_key(entry["languageCode"]) or "und"
        label = entry["type"] or language
        path = folder / f"{language}-{index}.srt"
        path.write_text(srt, encoding="utf-8")
        imports.append(
            "--mux-import "
            + shlex.quote(f"path={path}:lang={language}:name={label}")
        )
        languages.append(language)
    note = (
        f"Ondertiteling: {len(imports)} TTML(s) toegevoegd "
        f"({','.join(sorted(set(languages))) or '-'})."
    )
    return imports, note


def _external_subtitle_entries_from_argv(argv):
    entries = []
    seen = set()
    for index, token in enumerate(argv):
        if token != "--mux-import" or index + 1 >= len(argv):
            continue
        value = str(argv[index + 1])
        language = re.search(r"(?:^|:)lang=([^:]+)", value)
        name = re.search(r"(?:^|:)name=([^:]+)", value)
        code = _subtitle_language_key(language.group(1) if language else "und")
        label = name.group(1) if name else ""
        key = (code, label)
        if key in seen:
            continue
        seen.add(key)
        entries.append(
            {
                "languageCode": code,
                "type": label if label and label != code else "",
                "selected": True,
            }
        )
    return entries


def _apply_external_subtitle_args(args, imports):
    result = list(args)
    if not imports:
        return result
    result, _ = strip_option(result, "-ss")
    result, _ = strip_option(result, "--select-subtitle")
    result += ["-ss", "id=^$:for=all"]
    for fragment in imports:
        result += shlex.split(fragment)
    return result


def _replace_amazon_subtitle_imports(command, license_auth, languages):
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return command, ""
    if not tokens:
        return command, ""
    args = tokens[1:]
    args, _ = strip_option(args, "--mux-import")
    imports, note = _amazon_subtitle_mux_imports(
        args, license_auth, languages=languages
    )
    if imports:
        args = _apply_external_subtitle_args(args, imports)
        return shlex.join([tokens[0]] + args), note
    if languages:
        return command, note
    return shlex.join([tokens[0]] + args), note


def augment_command_with_playready_keys(command, license_auth=None):
    added = []
    notes = []
    if not command:
        return command, added, notes
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        notes.append(_playready_diagnostic("command-parse-error", license_auth=license_auth))
        return command, added, notes
    if not tokens:
        notes.append(_playready_diagnostic("no-tokens", license_auth=license_auth))
        return command, added, notes
    args = tokens[1:]
    existing = decryption_key_kids(args)
    if netflix_requested(command, license_auth):
        return _augment_command_with_netflix(
            command, license_auth, tokens, args, existing
        )
    if license_auth:
        try:
            h265_args, manifest_note = _prefer_amazon_h265_manifest(
                args, license_auth
            )
        except Exception as exc:
            notes.append(f"Amazon manifest: H265-lookup mislukt ({exc}).")
        else:
            if h265_args != args:
                args = h265_args
                command = shlex.join([tokens[0]] + args)
                tokens = shlex.split(command)
            if manifest_note:
                notes.append(manifest_note)
    if license_auth:
        try:
            subtitle_imports, subtitle_note = _amazon_subtitle_mux_imports(
                args, license_auth
            )
        except Exception as exc:
            notes.append(f"Ondertiteling: ophalen mislukt ({exc}).")
        else:
            if subtitle_imports:
                command = shlex.join(
                    [tokens[0]]
                    + _apply_external_subtitle_args(args, subtitle_imports)
                )
            if subtitle_note:
                notes.append(subtitle_note)
    widevine_url = _amazon_widevine_license_url(license_auth)
    if widevine_url:
        widevine_fallback = False
        if not widevine_device_path():
            notes.append(
                "Widevine: device niet gevonden (WIDEVINE_DEVICE="
                f"{WIDEVINE_DEVICE!r}). Zet een .wvd in /settings."
            )
        else:
            try:
                wv_tracks, wv_headers = discover_widevine_tracks(args)
            except Exception as exc:
                notes.append(f"Widevine: manifest niet leesbaar ({exc}).")
                return command, added, notes
            wv_missing = [track for track in wv_tracks if track["kid"] not in existing]
            auth_headers = (license_auth or {}).get("headers") or {}
            raw_cookie = auth_headers.get("cookie") or auth_headers.get("Cookie") or ""
            cookie = _amazon_auth_cookie(raw_cookie)
            simple_url = _amazon_widevine_simple_url(license_auth, cookie)
            simple_form_route = bool(
                simple_url
                and urlsplit(simple_url).path.endswith("/GetPlaybackResources")
            )
            diagnostic_url = simple_url or widevine_url
            source_url = str((license_auth or {}).get("url") or "")
            try:
                source_parts = urlsplit(source_url)
            except ValueError:
                source_parts = None
            cookie_names = ",".join(
                item.split("=", 1)[0].strip()
                for item in cookie.split(";")
                if item.split("=", 1)[0].strip()
            )
            widevine_parts = urlsplit(diagnostic_url)
            widevine_query = dict(
                parse_qsl(widevine_parts.query, keep_blank_values=True)
            )
            notes.append(
                "Widevine-diagnostiek: tracks="
                + str(len(wv_tracks))
                + "; kids="
                + (",".join(sorted({track["kid"] for track in wv_tracks})) or "-")
                + "; missing="
                + str(len(wv_missing))
                + "; device=True; license-url=True; route="
                + ("form" if simple_form_route else "webplayer")
                + "; source-host="
                + ((source_parts.hostname if source_parts else "") or "-")
                + "; host="
                + (widevine_parts.hostname or "-")
                + "; path="
                + (widevine_parts.path or "-")
                + "; asin="
                + str(widevine_query.get("asin") or "-")
                + "; desired="
                + str(widevine_query.get("desiredResources") or "-")
                + "; quality="
                + str(widevine_query.get("deviceVideoQualityOverride") or "-")
                + "; cookies="
                + (cookie_names or "-")
            )
            if not wv_missing:
                return command, added, notes
            try:
                resolved = acquire_widevine_keys(
                    wv_missing, wv_headers, license_auth
                )
            except Exception as exc:
                notes.append(f"Widevine: sleutels ophalen mislukt ({exc}).")
                resolved = {}
                widevine_fallback = True
            for track in wv_missing:
                kid = track["kid"]
                key = resolved.get(kid)
                if not key or kid in existing:
                    continue
                added.append(kid)
                existing.add(kid)
                command = command.rstrip() + f' --key "{kid}:{key}"'
            unresolved = [
                track["kid"] for track in wv_missing if track["kid"] not in existing
            ]
            if unresolved:
                notes.append(
                    "Widevine: geen sleutels verkregen voor ontbrekende KID(s): "
                    + ", ".join(unresolved)
                )
                details = list(getattr(resolved, "failures", []) or [])
                if details:
                    notes.append("Widevine-diagnostiek: " + "; ".join(details[-8:]))
                widevine_fallback = True
            if not widevine_fallback:
                return command, added, notes
    try:
        tracks, manifest_headers = discover_playready_tracks(args)
        if not tracks:
            tracks = discover_amazon_playready_tracks(args, license_auth)
    except Exception as exc:
        notes.append(f"PlayReady: manifest niet leesbaar ({exc}).")
        notes.append(
            _playready_diagnostic(
                "discover-error", existing=existing, license_auth=license_auth
            )
        )
        app.logger.warning("PlayReady-manifest niet gelezen: %s", exc)
        return command, added, notes
    missing = [track for track in tracks if track["kid"] not in existing]
    if not missing:
        notes.append(
            _playready_diagnostic(
                "not-missing", tracks, existing, license_auth, missing
            )
        )
        return command, added, notes
    if not playready_auth_configured(license_auth):
        notes.append(
            "PlayReady: geen licentie-headers ontvangen. Speel de video eerst af "
            "in dezelfde tab en verstuur dan via de extensie, of zet "
            "PLAYREADY_LICENSE_HEADERS/PLAYREADY_LICENSE_URL."
        )
        notes.append(
            _playready_diagnostic(
                "no-license-auth", tracks, existing, license_auth, missing
            )
        )
        return command, added, notes
    if not playready_device_path():
        notes.append(
            "PlayReady: device niet gevonden (PLAYREADY_DEVICE="
            f"{PLAYREADY_DEVICE!r}). Zet playready.prd in /settings en mount die map."
        )
        notes.append(
            _playready_diagnostic(
                "no-device", tracks, existing, license_auth, missing
            )
        )
        return command, added, notes
    try:
        resolved = acquire_playready_keys(missing, manifest_headers, license_auth)
    except Exception as exc:
        notes.append(f"PlayReady: sleutels ophalen mislukt ({exc}).")
        notes.append(
            _playready_diagnostic(
                "acquire-error", tracks, existing, license_auth, missing
            )
        )
        app.logger.warning("PlayReady-sleutels niet opgehaald: %s", exc)
        return command, added, notes
    additions = []
    for track in missing:
        kid = track["kid"]
        key = resolved.get(kid)
        if not key or kid in existing:
            continue
        additions.append(f' --key "{kid}:{key}"')
        existing.add(kid)
        added.append(kid)
    unresolved = [track["kid"] for track in missing if track["kid"] not in existing]
    if unresolved:
        notes.append(
            "PlayReady: geen sleutels verkregen voor ontbrekende KID(s): "
            + ", ".join(unresolved)
        )
        details = list(getattr(resolved, "failures", []) or [])
        matching = []
        for item in details:
            failed_kid = item.split(" @", 1)[0].split(":", 1)[0].strip()
            if failed_kid in unresolved:
                matching.append(item)
        if matching:
            notes.append("PlayReady-diagnostiek: " + "; ".join(matching[-8:]))
    if not additions:
        return command, added, notes
    return command.rstrip() + "".join(additions), added, notes


def manifest_kid_map(tokens):
    result = {}
    headers = extract_headers(tokens)
    sources = []
    for candidate in manifest_urls(tokens):
        path = urlparse(candidate).path if "://" in candidate else candidate
        if path.lower().endswith(".mpd") and candidate not in sources:
            sources.append(candidate)
    outer = find_manifest_input(tokens)
    if outer and outer not in sources:
        sources.append(outer)
    for source in sources:
        text = fetch_manifest_text(source, headers)
        if not text:
            continue
        try:
            root = ET.fromstring(text)
        except ET.ParseError:
            continue
        for element in root.iter():
            if local_name(element.tag) != "Representation":
                continue
            track = str(element.get("id") or "").strip()
            if not track:
                continue
            kids = set()
            for protection in element.iter():
                if local_name(protection.tag) != "ContentProtection":
                    continue
                for name, value in protection.attrib.items():
                    if local_name(name).lower() != "default_kid":
                        continue
                    kid = normalize_kid(value)
                    if re.fullmatch(r"[0-9a-f]{32}", kid):
                        kids.add(kid)
            if kids:
                result.setdefault(track, set()).update(kids)
    return result


def filter_selectors_by_keys(selectors, available_streams, kid_map, key_kids):
    if not kid_map or not key_kids:
        return selectors
    result = dict(selectors)
    for kind in ("video", "audio"):
        tracks = [item for item in (available_streams.get(kind) or []) if isinstance(item, dict)]
        if not tracks:
            continue
        supported = []
        for item in tracks:
            track = str(item.get("track") or "").strip()
            kids = kid_map.get(track)
            if not track or not kids or kids & key_kids:
                supported.append(item)
        if not supported or len(supported) == len(tracks):
            continue
        supported_ids = [str(item.get("track") or "").strip() for item in supported]
        supported_ids = [value for value in dict.fromkeys(supported_ids) if value]
        if not supported_ids:
            continue
        current = result.get(kind)
        if current:
            chosen = selected_track_ids(current)
            if chosen and all(value in supported_ids for value in chosen):
                continue
        if kind == "video":
            best = best_stream(supported)
            best_id = str(best.get("track") or "").strip()
            if best_id:
                result[kind] = selector_for_tracks([best_id])
                continue
        result[kind] = selector_for_tracks(supported_ids)
    return result


def has_explicit_video_filter(args):
    for index, token in enumerate(args):
        if token in ("-sv", "--select-video") and index + 1 < len(args):
            value = args[index + 1].lower()
            if "id=" in value or "codecs=" in value:
                return True
        if token.startswith("--select-video="):
            value = token.split("=", 1)[1].lower()
            if "id=" in value or "codecs=" in value:
                return True
    return False


def drop_dv_video_if_alternative(args):
    if not load_settings().get("avoid_dv_video", True):
        return args
    if has_option(args, {"-dv", "--drop-video"}) or has_explicit_video_filter(args):
        return args
    codecs = detect_manifest_video_codecs(args)
    if codecs["dvh1"] and codecs["other"]:
        return list(args) + ["-dv", DV_VIDEO_DROP_FILTER]
    return args


def format_indices(indices):
    values = sorted(set(indices))
    if not values:
        return ""
    groups = []
    start = previous = values[0]
    for value in values[1:]:
        if value == previous + 1:
            previous = value
            continue
        groups.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = value
    groups.append(str(start) if start == previous else f"{start}-{previous}")
    return ",".join(groups)


def detect_vod_drop_parts(tokens):
    if has_option(tokens, {"--vod-list-parts", "--vod-drop-parts", "--vod-select-parts"}):
        return None
    source = find_manifest_input(tokens)
    if not source:
        return None
    text = fetch_manifest_text(source, extract_headers(tokens))
    if not text:
        return None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    periods = [element for element in root.iter() if local_name(element.tag) == "Period"]
    if len(periods) < 2:
        return None
    ad_indices = []
    for index, period in enumerate(periods):
        parts = [period.get("id", "")]
        for element in period.iter():
            if local_name(element.tag) == "BaseURL" and element.text:
                parts.append(element.text)
            for key in ("media", "initialization", "index"):
                value = element.get(key)
                if value:
                    parts.append(value)
        blob = " ".join(parts)
        if AD_PERIOD_PATTERN.search(period.get("id", "")) or re.search(
            r"dai\.google\.com|googlevideo\.com|dclk_video_ads", blob, re.I
        ):
            ad_indices.append(index)
    if not ad_indices or len(ad_indices) == len(periods):
        return None
    return format_indices(ad_indices)


def inject_dash_ad_filters(tokens):
    if not is_dash_input(tokens):
        return tokens
    if has_option(
        tokens,
        {
            "--ad-keyword",
            "--vod-list-parts",
            "--vod-drop-parts",
            "--vod-select-parts",
        },
    ):
        return tokens
    if any("period=" in token for token in tokens):
        return tokens
    result = list(tokens)
    drop_parts = detect_vod_drop_parts(result)
    if drop_parts:
        result += ["--vod-drop-parts", drop_parts]
    result += ["--ad-keyword", DASH_AD_URL_KEYWORD]
    selector = f"period={DASH_AD_PERIOD_REGEX}:for=all"
    if not has_option(result, {"-sv", "--select-video"}):
        result += ["-dv", selector]
    if not has_option(result, {"-sa", "--select-audio"}):
        result += ["-da", selector]
    if not has_option(result, {"-ss", "--select-subtitle"}):
        result += ["-ds", selector]
    return result


def normalize_mux_value(value):
    parts = value.split(":")
    if not any(part.lower() in ("mkv", "format=mkv") for part in parts):
        return value
    parts = [part for part in parts if not re.match(r"^muxer=", part, re.I)]
    parts.append("muxer=mkvmerge")
    return ":".join(parts)


def normalize_mkv_muxer(args):
    result = []
    index = 0
    while index < len(args):
        token = args[index]
        if token in ("-M", "--mux-after-done") and index + 1 < len(args):
            result.extend([token, normalize_mux_value(args[index + 1])])
            index += 2
            continue
        if token.startswith("--mux-after-done="):
            name, value = token.split("=", 1)
            result.append(f"{name}={normalize_mux_value(value)}")
        else:
            result.append(token)
        index += 1
    return result


def normalize_decryption_keys(tokens):
    key_values = []
    result = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--key" and index + 1 < len(tokens):
            key_values.append(tokens[index + 1])
            index += 2
            continue
        if token.startswith("--key="):
            key_values.append(token[len("--key=") :])
            index += 1
            continue
        result.append(token)
        index += 1
    if not key_values:
        return list(tokens)
    materials = []
    for value in key_values:
        material = value.split(":", 1)[-1] if ":" in value else value
        if not material:
            return list(tokens)
        materials.append(material)
    unique = list(dict.fromkeys(materials))
    if len(unique) != 1:
        return list(tokens)
    return result + ["--key", unique[0]]


def parse_command(raw, title_override=None):
    raw = raw.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").strip()
    if not raw:
        raise ValueError("Plak eerst een commando")
    if len(raw) > 20000:
        raise ValueError("Commando is te lang")

    tokens = shlex.split(raw, posix=True)
    if not tokens:
        raise ValueError("Ongeldig commando")
    if any("\x00" in token for token in tokens):
        raise ValueError("Ongeldig teken in commando")
    if Path(tokens[0]).name not in BINARY_NAMES:
        raise ValueError("Commando moet beginnen met N_m3u8DL-RE of N_m3u8DL-RE.exe")

    args = tokens[1:]

    for option in (
        "--log-file-path",
        "--ffmpeg-binary-path",
        "--decryption-binary-path",
    ):
        args, _ = strip_option(args, option)

    for option in ("--no-log", "--no-ansi-color", "--disable-update-check"):
        args, _ = strip_option(args, option, has_value=False)

    args, save_dir_raw = strip_option(args, "--save-dir")
    args, save_name_raw = strip_option(args, "--save-name")
    args = sanitize_manifest_filters(args)
    args = expand_language_selectors(args)
    args = inject_dash_ad_filters(args)
    args = apply_video_resolution_fallback(args)
    args = normalize_mkv_muxer(args)
    args = normalize_decryption_keys(args)
    args = drop_dv_video_if_alternative(args)

    base_dir = safe_dir(save_dir_raw)
    override = safe_name(title_override, limit=120) if title_override else None
    base_name = override or (
        safe_name(save_name_raw) if save_name_raw is not None else None
    )
    if base_name:
        cleaned = _clean_series_label(base_name)
        base_name = normalize_series_name(cleaned) or cleaned or base_name
    settings = load_settings()
    uploader = clean_tag(settings.get("uploader_tag"))
    file_tags = [uploader] if uploader else []
    save_name = append_name_tags(base_name, file_tags)
    use_folder = (
        settings.get("folder_series")
        if base_name and is_series_title(base_name)
        else settings.get("folder_movies")
    )
    if use_folder and base_name:
        folder_name = append_name_tags(base_name, folder_tags(settings))
        save_dir = base_dir / safe_name(folder_name, limit=80)
    else:
        save_dir = base_dir
    save_dir.mkdir(parents=True, exist_ok=True)

    argv = [NDL_BINARY] + args + [
        "--save-dir",
        str(save_dir),
        "--no-log",
        "--no-ansi-color",
        "--disable-update-check",
        "--ui-language",
        "en-US",
        "--ffmpeg-binary-path",
        FFMPEG_BINARY,
        "--decryption-binary-path",
        MP4DECRYPT_BINARY,
    ]
    if save_name is not None:
        argv += ["--save-name", save_name]

    return argv


def normalize_youtube_url(value):
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("Vul een VideoHub-URL in")
    try:
        parsed = urlparse(raw)
    except ValueError as exc:
        raise ValueError("Ongeldige VideoHub-URL") from exc
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Gebruik http:// of https://")
    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        raise ValueError("Alleen VideoHub-video's worden ondersteund")
    parts = [part for part in parsed.path.split("/") if part]
    video_id = ""
    if host == "youtu.be":
        video_id = parts[0] if parts else ""
    elif parts and parts[0] in {"shorts", "embed", "live", "v"} and len(parts) > 1:
        video_id = parts[1]
    else:
        video_id = dict(parse_qsl(parsed.query)).get("v", "")
    if not video_id:
        video_id = dict(parse_qsl(parsed.query)).get("v", "")
    if not YOUTUBE_ID_PATTERN.fullmatch(video_id):
        raise ValueError("Geen geldige VideoHub-video gevonden")
    return f"https://www.youtube.com/watch?v={video_id}"


def youtube_video_id(url):
    try:
        return dict(parse_qsl(urlparse(url).query)).get("v", "")
    except ValueError:
        return ""


def normalize_youtube_subtitle_langs(value):
    text = re.sub(r"\s+", "", str(value or ""))
    if not text:
        return DEFAULT_YOUTUBE_SUBTITLE_LANGS
    if not YOUTUBE_SUBTITLE_LANGS_PATTERN.fullmatch(text):
        raise ValueError("Ongeldige ondertiteltalen")
    return text[:200]


def youtube_oembed_title(url, timeout=8):
    endpoint = "https://www.youtube.com/oembed?" + urlencode(
        {"url": url, "format": "json"}
    )
    request = urllib.request.Request(
        endpoint, headers={"User-Agent": f"CrisperfxStreamStudio/{APP_VERSION}"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
    except (OSError, ValueError, urllib.error.URLError):
        return ""
    return safe_name(data.get("title"), limit=120)


def youtube_title(url, title=None):
    cleaned = safe_name(title, limit=120) if title else ""
    if cleaned:
        return cleaned
    cleaned = youtube_oembed_title(url)
    if cleaned:
        return cleaned
    video_id = youtube_video_id(url)
    return f"VideoHub {video_id}".strip()


def youtube_format_selector(quality):
    quality = str(quality or "best").strip().lower()
    if quality not in YOUTUBE_QUALITIES:
        quality = "best"
    if quality == "audio":
        return "bestaudio/best"
    if quality == "best":
        return "bestvideo*+bestaudio/best"
    return (
        f"bestvideo[height<={quality}]+bestaudio/best[height<={quality}]/best"
    )


def youtube_parse_size(text):
    match = YOUTUBE_SIZE_PATTERN.search(text or "")
    if not match:
        return 0
    try:
        value = float(match.group(1))
    except ValueError:
        return 0
    return int(value * YOUTUBE_SIZE_UNITS.get(match.group(2).upper(), 1))


def youtube_destination_label(path, kind=""):
    name = Path(str(path or "")).name
    parts = name.split(".")
    code = parts[-2] if len(parts) >= 2 and parts[-2] else Path(name).stem
    code = str(code or "").strip()
    kind_label = {"video": "Video", "audio": "Audio", "subtitle": "Ondertitel"}.get(kind, "")
    if code.startswith("f") and code[1:].isdigit():
        return f"{kind_label} {code}" if kind_label else code
    if kind == "subtitle" and code:
        return f"Ondertitel {code}"
    return f"{kind_label} {code}".strip() if kind_label else code


def youtube_destination_kind(path, media_index, quality):
    suffix = Path(str(path or "")).suffix.lower()
    if suffix in YOUTUBE_SUBTITLE_SUFFIXES:
        return "subtitle", media_index
    if suffix in YOUTUBE_AUDIO_SUFFIXES:
        return "audio", media_index
    if str(quality or "").lower() == "audio":
        return "audio", media_index
    if media_index == 0:
        return "video", media_index + 1
    return "audio", media_index + 1


def save_uploaded_youtube_cookies(value):
    text = str(value or "")
    if not text.strip():
        return None
    if len(text.encode("utf-8")) > YOUTUBE_COOKIES_MAX_BYTES:
        raise ValueError("Cookiebestand is te groot")
    if "\x00" in text:
        raise ValueError("Ongeldig cookiebestand")
    if not text.startswith("# Netscape HTTP Cookie File"):
        text = "# Netscape HTTP Cookie File\n" + text
    if not text.endswith("\n"):
        text += "\n"
    valid = 0
    for raw in text.splitlines():
        line = raw[len("#HttpOnly_") :] if raw.startswith("#HttpOnly_") else raw
        if not line or line.startswith("#"):
            continue
        if line.count("\t") >= 6:
            valid += 1
    if not valid:
        raise ValueError("Geen geldige cookies ontvangen")
    fd, name = tempfile.mkstemp(prefix="yt-cookies-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            Path(name).unlink()
        except OSError:
            pass
        raise
    return Path(name)


def remove_youtube_cookies_file(path):
    if not path:
        return
    try:
        Path(path).unlink()
    except OSError:
        pass


def build_youtube_job(url, title=None, quality="best", audio="best", subtitles="none", subtitle_langs=DEFAULT_YOUTUBE_SUBTITLE_LANGS, container="mkv", cookies_file=None):
    url = normalize_youtube_url(url)
    quality = str(quality or "best").strip().lower()
    audio = str(audio or "best").strip().lower()
    subtitles = str(subtitles or "none").strip().lower()
    container = str(container or "mkv").strip().lower()
    if quality not in YOUTUBE_QUALITIES:
        raise ValueError("Ongeldige videokwaliteit")
    if audio not in YOUTUBE_AUDIO_MODES:
        raise ValueError("Ongeldige audiokeuze")
    if subtitles not in YOUTUBE_SUBTITLE_MODES:
        raise ValueError("Ongeldige ondertitelkeuze")
    if container not in YOUTUBE_CONTAINERS:
        raise ValueError("Ongeldige container")
    subtitle_langs = normalize_youtube_subtitle_langs(subtitle_langs)
    title = youtube_title(url, title)
    settings = load_settings()
    uploader = clean_tag(settings.get("uploader_tag"))
    base_name = safe_name(title, limit=120)
    save_name = append_name_tags(base_name, [uploader] if uploader else [])
    use_folder = (
        settings.get("folder_series")
        if base_name and is_series_title(base_name)
        else settings.get("folder_movies")
    )
    if use_folder and base_name:
        folder_name = safe_name(
            append_name_tags(base_name, folder_tags(settings)), limit=80
        )
        save_dir = DOWNLOAD_DIR / folder_name
    else:
        save_dir = DOWNLOAD_DIR
    save_dir.mkdir(parents=True, exist_ok=True)
    output_path = save_dir / safe_name(save_name or base_name or "download", limit=120)
    output_template = str(output_path).replace("%", "%%") + ".%(ext)s"
    argv = [
        YOUTUBE_DL_BINARY,
        "--no-playlist",
        "--newline",
        "--no-color",
        "-f",
        youtube_format_selector(quality),
        "--merge-output-format",
        container,
        "--output",
        output_template,
    ]
    if audio == "all":
        argv.append("--audio-multistreams")
    if subtitles == "embed":
        argv += [
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs",
            subtitle_langs,
            "--embed-subs",
        ]
    elif subtitles == "all":
        argv += [
            "--write-subs",
            "--write-auto-subs",
            "--all-subs",
            "--embed-subs",
        ]
    if subtitles != "none":
        argv.append("--ignore-errors")
    cookie_path = Path(cookies_file) if cookies_file else None
    if cookie_path is None and YOUTUBE_COOKIES_FILE:
        cookie_path = Path(YOUTUBE_COOKIES_FILE)
    if cookie_path is not None and cookie_path.is_file():
        argv += ["--cookies", str(cookie_path)]
    argv.append(url)
    options = {
        "quality": quality,
        "audio": audio,
        "subtitles": subtitles,
        "subtitle_langs": subtitle_langs,
        "container": container,
    }
    return {
        "url": url,
        "title": title,
        "options": options,
        "argv": argv,
        "save_dir": save_dir,
        "save_name": output_path.name,
        "folder_name": save_dir.name if save_dir != DOWNLOAD_DIR else None,
    }


class Job:
    def __init__(self, command, argv, title_override=None, probe_streams=False, provider=None):
        self.id = uuid.uuid4().hex[:12]
        self.kind = "ndl"
        self.command = command
        self._provider_explicit = bool(normalize_provider(provider))
        self.provider = detect_provider(
            provider=provider,
            command=command,
            argv=argv,
        )
        self.title = extract_title(argv)
        self.argv = argv
        self.title_override = title_override
        self.license_auth = None
        self.list_mode = has_option(self.argv, {"--list"})
        self.skip_dl_mode = has_option(self.argv, {"--skip-dl"})
        self.list_selectors = {
            kind: value
            for kind, value in stream_selectors(self.argv).items()
            if value
        }
        self.key_kids = decryption_key_kids(argv)
        self.key_value_kids = dict.fromkeys(decryption_key_value_kids(argv))
        self.decryption_keys = dict(decryption_key_map(argv))
        save_key_pairs(
            self.title_override or self.title,
            self.decryption_keys,
            source="pre-manifest",
            provider=self.provider,
            manifest=extract_manifest_url(argv),
        )
        self.manifest_kids = manifest_kid_map(argv) if self.key_kids else {}
        self.manifest_url = extract_manifest_url(argv)
        self._kid_checks = set()
        self.needs_stream_selection = bool(probe_streams) or self.list_mode
        self.no_matched_streams = False
        self.selected_streams_seen = False
        self.auto_selection_retry = False
        self.resolution_tag = bool(load_settings().get("resolution_tag"))
        self.drm_info = None
        try:
            self.save_dir = safe_dir(option_value(argv, "--save-dir"))
        except ValueError:
            self.save_dir = DOWNLOAD_DIR
        self.save_name = option_value(argv, "--save-name")
        self.folder_name = job_folder_name(self.save_dir, self.save_name)
        self.external_subtitles = _external_subtitle_entries_from_argv(argv)
        self.output = queue.Queue()
        self.streams = StreamCollector()
        self.progress_streams = {"video": [], "audio": [], "subtitle": []}
        self.active_stream = None
        self.log_filter = LogFilter()
        self.log_file = None
        self.status = "queued"
        self.phase = "queued"
        self.progress = None
        self.aggregate_ready = False
        self.detail = ""
        self.returncode = None
        self.proc = None
        self.created = time.time()
        self.started = None
        self.finished = None
        self.otp_required = False
        self.otp_code = None
        self.otp_url = None
        self.otp_detected_at = None

    def add_decryption_key(self, kid, key):
        kid = normalize_kid(kid)
        key = str(key or "").strip().lower()
        if re.fullmatch(r"[0-9a-f]{32}", kid) and key and re.fullmatch(r"[0-9a-f]{32}", key):
            self.decryption_keys[kid] = key
            self.key_value_kids[kid] = key
            self.key_kids.add(kid)
            save_key_pair(
                self.title_override or self.title,
                kid,
                key,
                source="runtime",
                provider=self.provider,
                manifest=self.manifest_url or extract_manifest_url(self.argv),
            )

    def info(self):
        return {
            "id": self.id,
            "kind": self.kind,
            "engine": getattr(self, "engine", self.kind),
            "provider": getattr(self, "provider", "other"),
            "command": self.command,
            "title": self.title,
            "save_dir": str(self.save_dir) if self.save_dir else None,
            "save_name": self.save_name,
            "folder_name": self.folder_name,
            "status": self.status,
            "phase": self.phase,
            "selectors": stream_selectors(self.argv),
            "external_subtitles": [dict(item) for item in self.external_subtitles],
            "needs_stream_selection": self.needs_stream_selection,
            "progress": self.progress,
            "detail": self.detail,
            "otp": self.otp_info(),
            "drm": dict(self.drm_info) if getattr(self, "drm_info", None) else None,
            "keys": [
                {"kid": kid, "key": key}
                for kid, key in sorted(self.decryption_keys.items())
            ],
            "streams": {
                **self.streams.info(),
                "list_selection": bool(
                    getattr(self, "list_mode", False)
                    and has_unshackle_selection_flags(self.argv)
                ),
            },
            "progress_streams": {
                kind: [dict(item) for item in items]
                for kind, items in self.progress_streams.items()
            },
            "active_stream": dict(self.active_stream) if self.active_stream else None,
            "returncode": self.returncode,
            "created": self.created,
            "started": self.started,
            "finished": self.finished,
        }

    def otp_info(self):
        if not self.otp_required and not self.otp_code:
            return None
        return {
            "required": True,
            "code": self.otp_code,
            "url": self.otp_url,
            "detected_at": self.otp_detected_at,
        }

    def observe_otp(self, raw):
        detected = detect_otp_line(raw)
        if not detected:
            return False
        changed = False
        if detected["url"] and self.otp_url != detected["url"]:
            self.otp_url = detected["url"]
            changed = True
        if detected["code"] and self.otp_code != detected["code"]:
            self.otp_code = detected["code"]
            self.otp_detected_at = time.time()
            changed = True
        if not self.otp_required:
            self.otp_required = True
            changed = True
        if not self.otp_url and self.otp_code:
            self.otp_url = NETFLIX_TV_URL
            changed = True
        return changed

    def observe_progress(self, raw):
        parsed = parse_progress_line(raw)
        if not parsed:
            return None
        normalize_progress_item(parsed)
        key = progress_key(parsed)
        items = self.progress_streams[parsed["kind"]]
        existing = next((item for item in items if progress_key(item) == key), None)
        previous = existing.get("current", 0) if existing else 0
        if existing:
            previous_percent = existing.get("percent", 0)
            previous_current = existing.get("current", 0)
            existing.update(parsed)
            existing["percent"] = max(previous_percent, existing["percent"])
            existing["current"] = max(previous_current, existing["current"])
            normalize_progress_item(existing)
            current = existing
        else:
            items.append(parsed)
            current = parsed
        return current, current.get("current", 0) - previous

    def observe(self, line, stream_chunk=None):
        changed = False
        raw_stream = stream_chunk if stream_chunk is not None else line
        clean_stream = ANSI_PATTERN.sub("", raw_stream)
        if NO_MATCHED_STREAMS_PATTERN.search(clean_stream):
            self.no_matched_streams = True
        raw_lines = re.split(r"[\r\n]+", clean_stream)
        selected_seen = any(
            SELECTED_STREAMS_PATTERN.search(clean_log_line(part)) for part in raw_lines
        )
        if selected_seen:
            self.selected_streams_seen = True
        for match in KID_OUTPUT_PATTERN.finditer(clean_stream):
            kid = match.group(1).lower()
            if kid in self._kid_checks:
                continue
            self._kid_checks.add(kid)
            if kid in self.key_value_kids:
                key_status = "value-set"
            elif kid in self.key_kids:
                key_status = "key-entry-no-value"
            else:
                key_status = "missing"
            message = f"[webserver] KID-check {kid}: key={key_status}\n"
            self.append_log(message)
            self.output.put(("log", message))
        streams_before = self.streams.info()
        streams_changed = self.streams.feed(raw_stream)
        if streams_changed:
            changed = True
        if selected_seen and self.streams.info() != streams_before:
            self.progress_streams = {"video": [], "audio": [], "subtitle": []}
            self.active_stream = None
            self.aggregate_ready = False
            changed = True
        progress_updates = []
        for segment in raw_lines:
            update = self.observe_progress(segment)
            if update:
                changed = True
                progress_updates.append(update)
        detected_progress = None
        for segment in split_output(line):
            if parse_progress_line(segment) or STREAM_STATUS_BAR_PATTERN.match(segment):
                continue
            phase = detect_phase(segment)
            if phase and self.phase != phase:
                if self.phase not in TERMINAL_PHASES or phase in TERMINAL_PHASES:
                    self.phase = phase
                    changed = True
            value = detect_progress(segment)
            if value is not None:
                detected_progress = value
            detail = segment[-200:]
            if detail and detail != self.detail:
                self.detail = detail
                changed = True
        aggregate = aggregate_stream_progress(
            self.progress_streams, self.streams.info()
        )
        had_aggregate = self.aggregate_ready
        self.aggregate_ready = aggregate is not None
        if aggregate is not None:
            if had_aggregate and self.progress is not None:
                next_progress = max(self.progress, aggregate)
            else:
                next_progress = aggregate
        elif detected_progress is not None and not had_aggregate:
            next_progress = detected_progress
        else:
            next_progress = None
        if next_progress is not None and next_progress != self.progress:
            self.progress = next_progress
            changed = True
        advancing = [
            (item, delta)
            for item, delta in progress_updates
            if delta > 0 and item.get("percent", 100) < 100
        ]
        if advancing:
            # Prioritize video/audio over subtitles for active stream display
            def _stream_priority(pair):
                item = pair[0]
                kind = item.get("kind", "")
                kind_rank = 2 if kind == "video" else 1 if kind == "audio" else 0
                return (kind_rank, pair[1])
            self.active_stream = max(advancing, key=_stream_priority)[0]
        elif self.active_stream is None:
            self.active_stream = next(
                (item for items in self.progress_streams.values() for item in items),
                None,
            )
        if changed:
            self.output.put(("status", self.info()))

    def clear_progress_state(self):
        self.active_stream = None
        self.progress_streams = {"video": [], "audio": [], "subtitle": []}
        self._unshackle_items = {}
        self._unshackle_current = None

    def finish_phase(self):
        if self.status == "done":
            self.phase = "klaar"
            self.progress = 100
        elif self.status == "failed":
            self.phase = "gefaald"
        elif self.status == "cancelled":
            self.phase = "geannuleerd"
        elif self.status == "needs_selection":
            self.phase = "needsSelection"
        self.clear_progress_state()
        self.output.put(("status", self.info()))

    def append_log(self, text):
        text = ANSI_PATTERN.sub("", text or "")
        if not text:
            return
        try:
            if self.log_file is None:
                self.log_file = log_file_path(self.id).open("a", encoding="utf-8")
            self.log_file.write(text)
            self.log_file.flush()
        except OSError:
            pass

    def close_log(self):
        if self.log_file is not None:
            try:
                self.log_file.close()
            except OSError:
                pass
            self.log_file = None

    def launch(self):
        threading.Thread(target=self._run, daemon=True, name=f"job-{self.id}").start()

    def start(self):
        prepare_real_download(self)
        with _jobs_lock:
            if self.status != "queued":
                return False
            self.status = "running"
            self.phase = "initialiseren"
        self.launch()
        return True

    def run_probe(self):
        with _jobs_lock:
            if self.status not in ("queued", "running") or not self.needs_stream_selection:
                return False
            self.status = "running"
            self.phase = "streams controleren"
        self._run()
        return True

    def _apply_selected_streams(self, selectors):
        available = self.streams.available
        for kind in ("video", "audio", "subtitle"):
            selector = selectors.get(kind)
            if selector is None:
                continue
            text = str(selector).strip()
            if text.lower().startswith("for=all"):
                # "for=all" downloads every matching track; keep the current
                # selection so the editor does not light up every stream.
                continue
            pool = available.get(kind) or list(getattr(self.streams, kind))
            ids = selected_track_ids(text)
            if ids:
                chosen = [item for item in pool if str(item.get("track")) in ids]
            else:
                match = re.match(r"res=\^([0-9]{3,4})[xX]([0-9]{3,4})\$", text)
                if not match:
                    continue
                wanted = f"{match.group(1)}x{match.group(2)}".lower()
                chosen = [
                    item
                    for item in pool
                    if str(item.get("resolution") or "").lower() == wanted
                ]
            setattr(self.streams, kind, [dict(item) for item in chosen])

    def update_streams(self, selectors, external_subtitles=None):
        prepare_real_download(self)
        selectors = dict(selectors)
        if load_settings().get("avoid_dv_video", True):
            swapped = prefer_non_dv_selectors(
                selectors,
                self.streams.available["video"] or self.streams.video,
                self.streams.video,
            )
            if swapped != selectors:
                message = f"[webserver] DV-video vervangen door {swapped.get('video')}\n"
                self.append_log(message)
                self.output.put(("log", message))
                selectors = swapped
        filtered = filter_selectors_by_keys(
            selectors, self.streams.available, self.manifest_kids, self.key_kids
        )
        if filtered != selectors:
            message = f"[webserver] Key-filter toegepast: {filtered}\n"
            self.append_log(message)
            self.output.put(("log", message))
            selectors = filtered
        expanded = expand_multi_period_selectors(selectors, self.argv)
        if expanded != selectors:
            message = f"[webserver] Multi-period streams uitgebreid: {expanded}\n"
            self.append_log(message)
            self.output.put(("log", message))
            selectors = expanded
        command = rewrite_stream_selectors(self.command, selectors)
        if external_subtitles is not None:
            command, subtitle_note = _replace_amazon_subtitle_imports(
                command, self.license_auth, external_subtitles
            )
            if subtitle_note:
                message = f"[webserver] {subtitle_note}\n"
                self.append_log(message)
                self.output.put(("log", message))
        argv = parse_command(command, title_override=self.title_override)
        with _jobs_lock:
            if self.status not in ("queued", "needs_selection"):
                raise RuntimeError("Taak is al gestart")
            self._apply_selected_streams(selectors)
            self.command = command
            self.argv = argv
            self.external_subtitles = _external_subtitle_entries_from_argv(argv)
            self.title = extract_title(argv)
            self.save_dir = safe_dir(option_value(argv, "--save-dir"))
            self.save_name = option_value(argv, "--save-name")
            self.folder_name = job_folder_name(self.save_dir, self.save_name)
            self.resolution_tag = bool(load_settings().get("resolution_tag"))
            if self.status == "needs_selection":
                self.needs_stream_selection = False
                self.status = "queued"
                self.phase = "queued"
        return self.info()

    def _apply_list_selectors(self):
        if not self.list_mode:
            return
        if has_unshackle_selection_flags(self.argv):
            chosen = unshackle_list_selection(
                self.argv,
                self.streams.available,
                getattr(self, "_unshackle_original_language", None),
            )
            for kind in ("video", "audio", "subtitle"):
                setattr(self.streams, kind, [dict(item) for item in chosen.get(kind, [])])
            return
        if not self.list_selectors:
            return
        available = self.streams.available
        for kind in ("video", "audio", "subtitle"):
            selector = self.list_selectors.get(kind)
            if not selector:
                continue
            text = str(selector).strip().lower()
            if text.startswith("for=all"):
                continue
            wanted = set(code.strip() for code in text.split(",") if code.strip())
            pool = available.get(kind) or list(getattr(self.streams, kind))
            chosen = []
            for item in pool:
                haystack = " ".join(
                    str(item.get(field) or "")
                    for field in ("language_code", "language", "name", "details")
                ).lower()
                if any(code in haystack for code in wanted):
                    chosen.append(item)
            if chosen:
                setattr(self.streams, kind, [dict(item) for item in chosen])

    def _run(self):
        self.started = time.time()
        command_text = str(self.command or "").strip()
        if command_text:
            self.append_log(f"[webserver] Commando: {command_text}\n")
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["TERM"] = "xterm"
        # If a pre-captured play-config was supplied (e.g. from the browser
        # extension), persist it to a temp file and expose it to the unshackle
        # STRMZ service so it can skip the play-config HTTP call (which counts
        # against Streamz's concurrent-stream limit).
        _play_config = None
        _unshackle = getattr(self, "unshackle", None)
        if isinstance(_unshackle, dict):
            _play_config = _unshackle.get("play_config")
        if _play_config and isinstance(_play_config, dict):
            try:
                import tempfile, json as _json
                _fd, _path = tempfile.mkstemp(prefix="strmz_play_config_", suffix=".json")
                with os.fdopen(_fd, "w", encoding="utf-8") as _f:
                    _json.dump(_play_config, _f)
                env["STRMZ_PLAY_CONFIG_CACHE"] = _path
                self._strmz_play_config_cache_path = _path
            except Exception:
                pass
        run_argv = probe_argv(self.argv) if self.needs_stream_selection else self.argv
        run_argv = expand_language_selectors(run_argv)
        try:
            self.proc = subprocess.Popen(
                run_argv,
                cwd=str(DOWNLOAD_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                bufsize=1,
                env=env,
            )
            if self.proc.stdout is not None and hasattr(self.proc.stdout, "fileno"):
                carry = ""
                while True:
                    data = os.read(self.proc.stdout.fileno(), 8192)
                    if not data:
                        break
                    text = data.decode("utf-8", errors="replace")
                    combined = carry + text
                    self.observe(combined, text)
                    filtered = self.log_filter.feed(text)
                    if filtered:
                        self.append_log(filtered)
                        self.output.put(("log", filtered))
                    carry = combined[-200:]
            elif self.proc.stdout is not None:
                for line in self.proc.stdout:
                    self.observe(line, line)
                    filtered = self.log_filter.feed(line)
                    if filtered:
                        self.append_log(filtered)
                        self.output.put(("log", filtered))
            self.returncode = self.proc.wait()
            probe = self.needs_stream_selection
            retry_for_selection = False
            audio_selector = stream_selectors(self.argv).get("audio", "").strip()
            missing_audio_selection = bool(
                not probe
                and self.selected_streams_seen
                and audio_selector
                and audio_selector.lower() != "all"
                and not self.streams.audio
            )
            if self.returncode == 0 and not probe and self.status != "cancelled":
                try:
                    apply_effective_resolution(self)
                except Exception as exc:
                    message = f"[webserver] resolutie-tag niet toegepast: {exc}\n"
                    self.append_log(message)
                    self.output.put(("log", message))
            with _jobs_lock:
                if self.status != "cancelled":
                    if probe and (self.returncode == 0 or any(self.streams.info().values())):
                        if not self.streams.audio:
                            sole = [item for item in (self.streams.available.get("audio") or []) if isinstance(item, dict) and str(item.get("track") or "").strip()]
                            selectors = dict(stream_selectors(self.argv))
                            if len(sole) == 1:
                                track = str(sole[0].get("track") or "").strip()
                                if track:
                                    selectors["audio"] = selector_for_tracks([track])
                                    self._apply_selected_streams(selectors)
                                    try:
                                        command = rewrite_stream_selectors(self.command, selectors)
                                        argv = parse_command(command, title_override=self.title_override)
                                        self.command = command
                                        self.argv = argv
                                        self.detail = "Enige beschikbare audiotrack automatisch geselecteerd."
                                    except ValueError:
                                        pass
                        if self.list_mode:
                            self._apply_list_selectors()
                        self.status = "needs_selection"
                        self.phase = "queued"
                    else:
                        if missing_audio_selection:
                            self.status = "failed"
                        else:
                            self.status = "done" if self.returncode == 0 else "failed"
                        self.clear_progress_state()
                        write_archived_info(self)
                        retry_for_selection = bool(
                            self.status == "failed"
                            and (self.no_matched_streams or missing_audio_selection)
                            and not self.auto_selection_retry
                        )
                    self.finish_phase()
            if retry_for_selection:
                retried = requeue_without_stream_selectors(self)
                if retried is not None:
                    message = (
                        "[webserver] Geen match voor de gekozen streams; "
                        f"nieuwe taak {retried.id} staat in de wachtrij voor streamselectie.\n"
                    )
                    self.detail = message.strip()
                    self.append_log(message)
                    self.output.put(("log", message))
                    self.output.put(("status", self.info()))
        except Exception as exc:
            message = f"[webserver] {type(exc).__name__}: {exc}\n"
            self.append_log(message)
            self.output.put(("log", message))
            with _jobs_lock:
                if self.status != "cancelled":
                    self.status = "failed"
                    self.finish_phase()
        finally:
            self.finished = time.time()
            self.close_log()
            if self.status in ("done", "failed", "cancelled"):
                self.clear_progress_state()
                write_archived_info(self)
            self.output.put(("end", None))
            pump_queue_once(self.kind)

    def cancel(self):
        with _jobs_lock:
            if self.status not in ("running", "queued", "needs_selection"):
                return False
            self.status = "cancelled"
            self.finish_phase()
        self.finished = time.time()
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        cleanup = getattr(self, "cleanup_cookies_file", None)
        if cleanup:
            cleanup()
        self.output.put(("end", None))
        pump_queue_once(self.kind)
        return True


def youtube_run_argv(argv):
    """Add --proxy at launch time so proxy credentials never end up in the
    stored command, job history or the web UI."""
    argv = list(argv)
    if not YOUTUBE_PROXY or not argv or "--proxy" in argv:
        return argv
    return [argv[0], "--proxy", YOUTUBE_PROXY, *argv[1:]]


class YoutubeJob(Job):
    def __init__(self, url, argv, title, options, save_dir, save_name, folder_name, cookies_file=None):
        super().__init__(shlex.join(argv), argv, title_override=title, provider="youtube")
        self.kind = "youtube"
        self.provider = "youtube"
        self.url = url
        self.youtube = dict(options)
        self.title = title
        self.title_override = title
        self.save_dir = save_dir
        self.save_name = save_name
        self.folder_name = folder_name
        self.cookies_file = Path(cookies_file) if cookies_file else None
        self.needs_stream_selection = False
        self.key_kids = {}
        self.manifest_kids = {}
        self.youtube_media_index = 0
        self.youtube_current = None

    def cleanup_cookies_file(self):
        path = self.cookies_file
        self.cookies_file = None
        remove_youtube_cookies_file(path)

    def info(self):
        data = super().info()
        data["kind"] = "youtube"
        data["url"] = self.url
        data["youtube"] = dict(self.youtube)
        data["needs_stream_selection"] = False
        return data

    def update_options(self, title=None, quality="best", audio="best", subtitles="none", subtitle_langs=DEFAULT_YOUTUBE_SUBTITLE_LANGS, container="mkv"):
        data = build_youtube_job(
            self.url,
            title=title or self.title_override or self.title,
            quality=quality,
            audio=audio,
            subtitles=subtitles,
            subtitle_langs=subtitle_langs,
            container=container,
            cookies_file=self.cookies_file,
        )
        with _jobs_lock:
            if self.status != "queued":
                raise RuntimeError("VideoHub-opties zijn alleen aanpasbaar in de wachtrij")
            self.argv = data["argv"]
            self.command = shlex.join(data["argv"])
            self.title = data["title"]
            self.title_override = data["title"]
            self.youtube = dict(data["options"])
            self.save_dir = data["save_dir"]
            self.save_name = data["save_name"]
            self.folder_name = data["folder_name"]
            self.needs_stream_selection = False
        return self.info()

    def has_media_output(self):
        try:
            directory = Path(self.save_dir)
        except TypeError:
            return False
        if not directory.is_dir():
            return False
        if str(self.youtube.get("quality", "best")).lower() == "audio":
            suffixes = YOUTUBE_MEDIA_SUFFIXES
        else:
            suffixes = VIDEO_SUFFIXES
        threshold = (self.started or 0) - 2
        for path in directory.rglob("*"):
            try:
                stat = path.stat()
            except OSError:
                continue
            if not stat.st_size or stat.st_mtime < threshold:
                continue
            if path.suffix.lower() in suffixes:
                return True
        return False

    def cleanup_subtitle_files(self):
        if self.youtube.get("subtitles", "none") == "none":
            return 0
        try:
            directory = Path(self.save_dir)
        except TypeError:
            return 0
        if not directory.is_dir():
            return 0
        base = str(self.save_name or "")
        threshold = (self.started or 0) - 2
        removed = 0
        for path in directory.rglob("*"):
            if path.suffix.lower() not in YOUTUBE_SUBTITLE_SUFFIXES:
                continue
            if base and not path.name.startswith(base + "."):
                continue
            try:
                if path.stat().st_mtime < threshold:
                    continue
                path.unlink()
            except OSError:
                continue
            removed += 1
        return removed

    def observe_youtube(self, raw):
        line = ANSI_PATTERN.sub("", raw).strip()
        if not line:
            return
        changed = False

        if YOUTUBE_FORMATS_PATTERN.search(line):
            if any(self.progress_streams.values()) or self.active_stream is not None:
                self.progress_streams = {"video": [], "audio": [], "subtitle": []}
                self.active_stream = None
                changed = True
            self.youtube_media_index = 0
            self.youtube_current = None

        destination = YOUTUBE_DESTINATION_PATTERN.search(line)
        if destination:
            path = destination.group(1).strip()
            kind, index = youtube_destination_kind(
                path, self.youtube_media_index, self.youtube.get("quality", "best")
            )
            self.youtube_media_index = index
            label = youtube_destination_label(path, kind)
            items = self.progress_streams[kind]
            item = next((entry for entry in items if entry.get("label") == label), None)
            if item is None:
                item = {
                    "kind": kind,
                    "label": label,
                    "current": 0,
                    "total": 0,
                    "percent": 0.0,
                    "tail": "",
                    "text": Path(path).name,
                }
                items.append(item)
            else:
                item["text"] = Path(path).name
            self.youtube_current = item
            self.active_stream = item
            if self.phase != "downloading":
                self.phase = "downloading"
            changed = True

        match = YOUTUBE_PROGRESS_PATTERN.search(line)
        if match:
            percent = min(100.0, max(0.0, float(match.group(1))))
            item = self.youtube_current
            if item is not None:
                item["percent"] = percent
                total = youtube_parse_size(line)
                if total:
                    item["total"] = total
                if item.get("total"):
                    item["current"] = int(item["total"] * percent / 100)
                item["tail"] = line.split("]", 1)[-1].strip()
                item["text"] = line
                normalize_progress_item(item)
                self.active_stream = item
            if self.phase != "downloading":
                self.phase = "downloading"
            changed = True
        elif line.startswith(("[Merger]", "[ExtractAudio]", "[VideoConvertor]", "[FixupM3u8]", "[EmbedSubtitle]", "[Metadata]")):
            if self.phase != "muxing":
                self.phase = "muxing"
                changed = True
        elif line.startswith("[download]") and "Destination:" in line:
            if self.phase != "downloading":
                self.phase = "downloading"
                changed = True

        aggregate = aggregate_stream_progress(self.progress_streams)
        if aggregate is not None:
            self.aggregate_ready = True
            next_progress = aggregate
        elif match:
            next_progress = min(100, max(0, int(float(match.group(1)))))
        else:
            next_progress = self.progress
        if next_progress is not None and next_progress != self.progress:
            self.progress = next_progress
            changed = True

        if self.detail != line[-200:]:
            self.detail = line[-200:]
            changed = True
        if changed:
            self.output.put(("status", self.info()))

    def _run(self):
        self.started = time.time()
        command_text = str(self.command or "").strip()
        if command_text:
            self.append_log(f"[webserver] Commando: {command_text}\n")
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["TERM"] = "xterm"
        try:
            self.proc = subprocess.Popen(
                youtube_run_argv(self.argv),
                cwd=str(DOWNLOAD_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                bufsize=1,
                env=env,
            )
            if self.proc.stdout is not None and hasattr(self.proc.stdout, "fileno"):
                while True:
                    data = os.read(self.proc.stdout.fileno(), 8192)
                    if not data:
                        break
                    text = data.decode("utf-8", errors="replace")
                    for line in re.split(r"[\r\n]+", ANSI_PATTERN.sub("", text)):
                        line = line.strip()
                        if not line:
                            continue
                        self.observe_youtube(line)
                        if YOUTUBE_PROGRESS_PATTERN.search(line):
                            continue
                        self.append_log(line + "\n")
                        self.output.put(("log", line + "\n"))
            elif self.proc.stdout is not None:
                for line in self.proc.stdout:
                    line = line.strip()
                    if not line:
                        continue
                    self.observe_youtube(line)
                    if YOUTUBE_PROGRESS_PATTERN.search(line):
                        continue
                    self.append_log(line + "\n")
                    self.output.put(("log", line + "\n"))
            self.returncode = self.proc.wait()
            if (
                self.returncode == 0
                and self.status != "cancelled"
                and self.youtube.get("subtitles", "none") != "none"
                and not self.has_media_output()
            ):
                message = "[webserver] geen mediabestand gedownload; ondertitelfout wordt als mislukt beschouwd\n"
                self.append_log(message)
                self.output.put(("log", message))
                self.returncode = 1
            if self.returncode == 0 and self.status != "cancelled":
                removed = self.cleanup_subtitle_files()
                if removed:
                    message = f"[webserver] {removed} ondertitelbestand(en) opgeruimd na insluiten\n"
                    self.append_log(message)
                    self.output.put(("log", message))
                try:
                    apply_effective_resolution(self)
                except Exception as exc:
                    message = f"[webserver] resolutie-tag niet toegepast: {exc}\n"
                    self.append_log(message)
                    self.output.put(("log", message))
            with _jobs_lock:
                if self.status != "cancelled":
                    self.status = "done" if self.returncode == 0 else "failed"
                    self.finish_phase()
        except Exception as exc:
            message = f"[webserver] {type(exc).__name__}: {exc}\n"
            self.append_log(message)
            self.output.put(("log", message))
            with _jobs_lock:
                if self.status != "cancelled":
                    self.status = "failed"
                    self.finish_phase()
        finally:
            self.finished = time.time()
            self.close_log()
            if self.status in ("done", "failed", "cancelled"):
                write_archived_info(self)
            self.cleanup_cookies_file()
            self.output.put(("end", None))
            pump_queue_once(self.kind)


class ArchivedJob:
    def __init__(self, info):
        self.info_data = info
        self.id = info.get("id")
        self.command = info.get("command", "")
        self.status = info.get("status")
        self.title_override = info.get("title_override")

    def info(self):
        info = dict(self.info_data)
        info.setdefault("archived", True)
        return info


def get_job(job_id):
    if not valid_job_id(job_id):
        abort(404)
    # Een live taak heeft voorrang op archived metadata: bij enqueue wordt
    # al metadata geschreven, en een archieflezing zou een lopende taak
    # anders als "interrupted" presenteren (stop/delete faalt dan).
    job = _jobs.get(job_id)
    if job is not None:
        return job
    info = read_archived_info(job_id)
    if info is not None:
        return ArchivedJob(info)
    abort(404)


def get_live_job(job_id):
    if not valid_job_id(job_id):
        abort(404)
    job = _jobs.get(job_id)
    if job is None:
        abort(404)
    return job


def resolve_file(name):
    parts = Path(name).parts
    if any(part in HIDDEN_DIRS or part.startswith(".") for part in parts):
        return None
    try:
        target = (DOWNLOAD_DIR / name).resolve()
    except (OSError, ValueError):
        return None
    if target == DOWNLOAD_DIR or DOWNLOAD_DIR not in target.parents:
        return None
    return target if target.is_file() else None


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/log/<job_id>")
def log_page(job_id):
    get_job(job_id)
    return render_template("log.html", job_id=job_id)


@app.get("/options")
def options_page():
    return render_template("options.html")


@app.get("/api/settings")
def get_settings():
    return jsonify(load_settings())


@app.post("/api/settings")
def update_settings():
    return jsonify(save_settings(request.get_json(silent=True) or {}))


_UNSHACKLE_SECTION_HEADER_RE = re.compile(r"^#\s*\d+\s*\|")


def _unshackle_is_section_header(stripped):
    return bool(_UNSHACKLE_SECTION_HEADER_RE.match(stripped))


def _unshackle_is_divider(stripped):
    body = stripped.lstrip("#").strip()
    return bool(body) and set(body) <= set("=-*_ #")


def _unshackle_parse_sections(raw, data):
    sections = []
    current_title = None
    current_keys = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _unshackle_is_section_header(stripped):
            if current_title is not None:
                sections.append({"title": current_title, "keys": current_keys})
            current_title = stripped.lstrip("#").strip()
            current_keys = []
            continue
        if stripped.startswith("#"):
            continue
        if line and not line.startswith((" ", "\t")) and ":" in line:
            key = line.split(":", 1)[0].strip()
            if key and key in data and current_title is not None:
                current_keys.append(key)
    if current_title is not None:
        sections.append({"title": current_title, "keys": current_keys})
    if not sections:
        sections = [{"title": "Config", "keys": list(data.keys())}]
    return sections


_UNSHACKLE_META_KEYS = {"description", "type", "options", "default", "widget", "note", "sensitive", "examples", "min", "max", "unit", "placeholders", "source"}


def _unshackle_parse_option_list(text):
    raw = (text or "").strip()
    if not (raw.startswith("[") and raw.endswith("]")):
        return None
    try:
        parsed = yaml.safe_load(raw)
    except Exception:
        return None
    return parsed if isinstance(parsed, list) else None


def _unshackle_parse_meta_block(lines):
    meta = {}
    other = []
    recognized = False
    for line in lines:
        if ":" in line:
            key, value = line.split(":", 1)
            key = key.strip().lower()
            if key == "status":
                continue
            if key in _UNSHACKLE_META_KEYS:
                meta[key] = value.strip()
                recognized = True
                continue
        other.append(line)
    if not recognized:
        return {}
    if "description" not in meta and other:
        meta["description"] = " ".join(other).strip()
    if "sensitive" in meta:
        meta["sensitive"] = meta["sensitive"].strip().lower() in ("true", "yes", "1", "on")
    else:
        meta["sensitive"] = False
    if "options" in meta:
        options = _unshackle_parse_option_list(meta.get("options"))
        if options:
            meta["options_list"] = options
    return meta


def _unshackle_parse_annotations(raw):
    root = yaml.compose(raw)
    if root is None:
        return {}, {}
    key_by_line = {}

    def collect(node, path):
        if isinstance(node, yaml.MappingNode):
            for key_node, value_node in node.value:
                key = str(key_node.value)
                current = f"{path}.{key}" if path else key
                key_by_line[key_node.start_mark.line + 1] = current
                collect(value_node, current)
        elif isinstance(node, yaml.SequenceNode):
            for index, item in enumerate(node.value):
                collect(item, f"{path}.{index}" if path else str(index))

    collect(root, "")

    descriptions = {}
    metadata = {}
    pending = []
    for line_no, line in enumerate(raw.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            pending = []
            continue
        if stripped.startswith("#"):
            if _unshackle_is_section_header(stripped) or _unshackle_is_divider(stripped):
                pending = []
            else:
                body = stripped.lstrip("#").strip()
                if body.lower().startswith("status:"):
                    continue
                pending.append(body)
            continue
        if line_no in key_by_line:
            full = key_by_line[line_no]
            meta = _unshackle_parse_meta_block(pending)
            if meta:
                metadata[full] = meta
                text = meta.get("description", "")
            else:
                text = " ".join(pending).strip()
            if text:
                descriptions[full] = text
            pending = []
        else:
            pending = []
    return descriptions, metadata


def load_unshackle_config():
    path = UNSHACKLE_CONFIG_FILE
    if not path.exists():
        return {"path": str(path), "exists": False, "data": {}, "sections": []}
    raw = path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("unshackle.yaml moet een YAML-object (mapping) zijn")
    sections = _unshackle_parse_sections(raw, data)
    descriptions, metadata = _unshackle_parse_annotations(raw)
    return {"path": str(path), "exists": True, "data": data, "sections": sections, "descriptions": descriptions, "metadata": metadata}


def unshackle_remote_enabled():
    try:
        data = (load_unshackle_config().get("data") or {})
    except Exception:
        data = {}
    if "remote" in data:
        return bool(data.get("remote"))
    return bool(UNSHACKLE_REMOTE)


def unshackle_local_proxy_enabled():
    try:
        data = (load_unshackle_config().get("data") or {})
    except Exception:
        data = {}
    if "local-proxy" in data:
        return bool(data.get("local-proxy"))
    return bool(UNSHACKLE_LOCAL_PROXY)

def save_unshackle_config(data):
    if not isinstance(data, dict):
        raise ValueError("Configuratie moet een YAML-object zijn")
    path = UNSHACKLE_CONFIG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from ruamel.yaml import YAML
        yaml_rt = YAML()
        yaml_rt.preserve_quotes = True
        if path.exists():
            existing = yaml_rt.load(path.read_text(encoding="utf-8")) or {}
        else:
            existing = {}
        if not isinstance(existing, dict):
            existing = {}
        def merge(dst, src):
            for key, value in src.items():
                if isinstance(value, dict) and isinstance(dst.get(key), dict):
                    merge(dst[key], value)
                else:
                    dst[key] = value
        merge(existing, data)
        with path.open("w", encoding="utf-8") as handle:
            yaml_rt.dump(existing, handle)
        return {"path": str(path), "exists": True, "data": dict(existing)}
    except Exception:
        text = yaml.safe_dump(
            data,
            sort_keys=False,
            allow_unicode=True,
            default_flow_style=False,
            width=4096,
        )
        path.write_text(text, encoding="utf-8")
        return {"path": str(path), "exists": True, "data": data}


@app.get("/api/unshackle/config")
def get_unshackle_config():
    try:
        return jsonify(load_unshackle_config())
    except Exception as exc:
        return jsonify({"error": str(exc), "path": str(UNSHACKLE_CONFIG_FILE), "exists": UNSHACKLE_CONFIG_FILE.exists()}), 400


@app.post("/api/unshackle/config")
def update_unshackle_config():
    payload = request.get_json(silent=True) or {}
    data = payload.get("data")
    try:
        return jsonify(save_unshackle_config(data))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/keys")
def get_key_db():
    db = load_key_db()
    titles = []
    for title, items in sorted(db["titles"].items(), key=lambda entry: entry[0].lower()):
        keys = sorted(items, key=lambda item: item["kid"])
        titles.append(
            {
                "title": title,
                "keys": keys,
                "updated_at": max(item["updated_at"] for item in keys),
            }
        )
    return jsonify({"titles": titles})


@app.get("/api/terminal/config")
def terminal_config():
    return jsonify(
        {
            "enabled": bool(WEB_USER and WEB_PASSWORD and TERMINAL_PORT),
            "port": TERMINAL_PORT,
            "url": TERMINAL_PUBLIC_URL,
        }
    )


@app.get("/api/health")
def health():
    return jsonify(
        {
            "ok": True,
            "binary": NDL_BINARY,
            "youtube_binary": YOUTUBE_DL_BINARY,
            "youtube_cookies": bool(
                YOUTUBE_COOKIES_FILE and Path(YOUTUBE_COOKIES_FILE).is_file()
            ),
            "youtube_proxy": bool(YOUTUBE_PROXY),
            "unshackle_binary": UNSHACKLE_BINARY,
            "unshackle_remote": unshackle_remote_enabled(),
            "unshackle_local_proxy": unshackle_local_proxy_enabled(),
            "shaka_packager": bool(
                Path(SHAKA_PACKAGER_BINARY).is_file() or shutil.which("shaka-packager")
            ),
            "download_dir": str(DOWNLOAD_DIR),
            "max_concurrent": MAX_CONCURRENT,
            "playready_device": bool(playready_device_path()),
            "playready_device_path": PLAYREADY_DEVICE,
            "playready_license_url": bool(PLAYREADY_LICENSE_URL),
            "playready_license_headers": bool(PLAYREADY_LICENSE_HEADERS),
        }
    )


def job_kind(job):
    return getattr(job, "kind", "ndl")


def running_count(kind):
    return sum(
        1
        for item in _jobs.values()
        if job_kind(item) == kind and item.status == "running"
    )


def queued_count(kind):
    return sum(
        1
        for item in _jobs.values()
        if job_kind(item) == kind and item.status in ("queued", "needs_selection")
    )


def clean_unshackle_option(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.,:+\-]+", text):
        raise ValueError("Ongeldige unshackle-optie")
    return text


def clean_display_title(value):
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value or ""))
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text[:200]


def display_title_from_meta(meta):
    if not isinstance(meta, dict):
        return ""
    year_hint = meta.get("year")
    if not year_hint:
        title_hint = clean_display_title(meta.get("title") or meta.get("show_title") or "")
        key = re.sub(r"[^a-z0-9]+", " ", title_hint.lower()).strip()
        year_hint = MOVIE_YEAR_FALLBACKS.get(key, "")
    show = clean_display_title(meta.get("show_title") or meta.get("series") or "")
    show = _strip_source_labels(show)
    episode_title = clean_display_title(meta.get("episode_title") or "")
    page_title = clean_display_title(meta.get("title") or "")
    if page_title:
        page_title = _strip_source_labels(page_title)
    if not show and page_title:
        show = page_title.split(":", 1)[0].strip()
        if not episode_title and ":" in page_title:
            episode_title = page_title.split(":", 1)[1].strip()
    season = str(meta.get("season") or "").strip()
    episode = str(meta.get("episode") or "").strip()
    wanted = clean_display_title(meta.get("wanted") or "")
    explicit = meta.get("is_episodic")
    episodic = bool(explicit) if isinstance(explicit, bool) else bool(season and episode)
    label = ""
    if episodic:
        if season and episode:
            label = f"S{season.zfill(2)}E{episode.zfill(2)}"
        elif wanted:
            label = wanted
    if episodic:
        parts = [part for part in (show, label, episode_title) if part]
    else:
        show = _title_year(show, year_hint, meta)
        parts = [part for part in (show, episode_title) if part]
    return clean_display_title(" ".join(parts))


def unshackle_tokens(command):
    try:
        tokens = shlex.split(str(command or ""))
    except ValueError as exc:
        raise ValueError("Ongeldig commando") from exc
    if not tokens:
        raise ValueError("Leeg commando")
    index = 0
    executable = Path(tokens[0]).name.lower()
    if executable in ("python", "python3", "py") and len(tokens) > 2 and tokens[1] == "-m":
        index = 2
        executable = Path(tokens[index]).name.lower()
    if executable not in ("unshackle", "unshackle.exe"):
        raise ValueError("Geen unshackle-commando")
    index += 1
    # Voorliggende opties (bijv. --debug, --list) overslaan tot 'dl' subcommando.
    while index < len(tokens) and tokens[index].startswith("-") and tokens[index] != "--":
        index += 1
    if index >= len(tokens) or tokens[index].lower() != "dl":
        raise ValueError("unshackle-commando moet 'dl' bevatten")
    return tokens[index + 1 :]


def is_unshackle_command(command):
    try:
        unshackle_tokens(command)
        return True
    except ValueError:
        return False


def parse_unshackle_command(command):
    tokens = unshackle_tokens(command)
    value_flags = (
        (("-q", "--quality"), "quality"),
        (("-w", "--wanted"), "wanted"),
        (("-al", "--a-lang"), "audio_langs"),
        (("-sl", "--s-lang"), "subtitle_langs"),
        (("--display-name", "--display-title"), "display_title"),
    )
    set_flags = {"--remote": "remote", "--local-proxy": "local_proxy"}
    ignored_value_flags = {"--output", "--save-dir"}
    ignored_set_flags = {"--skip-subtitle-errors", "--no-folder", "--debug"}
    values = {}
    list_mode = False
    positionals = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        handled = False
        for names, key in value_flags:
            for name in names:
                if token == name:
                    if index + 1 >= len(tokens):
                        raise ValueError(f"Waarde ontbreekt voor {name}")
                    values[key] = tokens[index + 1]
                    index += 2
                    handled = True
                    break
                if token.startswith(name + "="):
                    values[key] = token[len(name) + 1 :]
                    index += 1
                    handled = True
                    break
            if handled:
                break
        if handled:
            continue
        if token in set_flags:
            values[set_flags[token]] = True
            index += 1
            continue
        if token == "--list":
            list_mode = True
            index += 1
            continue
        if token in ignored_set_flags:
            index += 1
            continue
        if token in ignored_value_flags:
            if index + 1 >= len(tokens):
                raise ValueError(f"Waarde ontbreekt voor {token}")
            index += 2
            continue
        if token.startswith("--") and "=" in token and token.split("=", 1)[0] in ignored_value_flags:
            index += 1
            continue
        if token == "--":
            positionals.extend(tokens[index + 1 :])
            break
        if token.startswith("-"):
            raise ValueError(f"Ongeldige unshackle-optie: {token}")
        positionals.append(token)
        index += 1
    if len(positionals) < 2:
        raise ValueError("unshackle-commando moet service en titel bevatten")
    result = {
        "service": positionals[0],
        "title": " ".join(positionals[1:]),
        "remote": values.get("remote"),
        "local_proxy": values.get("local_proxy"),
        "wanted": values.get("wanted"),
        "audio_langs": values.get("audio_langs"),
        "subtitle_langs": values.get("subtitle_langs"),
        "quality": values.get("quality"),
        "display_title": values.get("display_title"),
    }
    if list_mode:
        result["list_mode"] = True
    return result


# "Meer streams" verwijdert alle taal-/kwaliteitsfilters zodat --list elke track
# van de titel opsomt; de gebruiker kiest daarna expliciet in Edit streams.
UNSHACKLE_PROBE_FLAGS = {"--list", "--skip-dl", "--skip-download"}
UNSHACKLE_LIST_VALUE_OPTIONS = (
    "-l", "--lang", "-vl", "--v-lang", "-al", "--a-lang", "-sl", "--s-lang",
    "-fsl", "--forced-s-lang", "--require-audio", "--require-video", "--require-subs",
    "-q", "--quality", "-v", "--vcodec", "-a", "--acodec",
    "-vb", "--vbitrate", "-ab", "--abitrate",
    "-vb-range", "--vbitrate-range", "-ab-range", "--abitrate-range",
    "-r", "--range", "-c", "--channels",
)
UNSHACKLE_LIST_FLAG_OPTIONS = (
    "--exact-lang", "-fs", "--forced-subs", "-fso", "--forced-subs-only",
    "-naa", "--noatmos", "--worst", "-ad", "--audio-description",
    "-V", "--video-only", "-A", "--audio-only", "-S", "--subs-only", "-C", "--chapters-only",
    "-nv", "--no-video", "-na", "--no-audio", "-ns", "--no-subs",
    "-nc", "--no-chapters", "-nt", "--no-attachments",
)


def insert_unshackle_option(argv, *option):
    """Plaats opties vóór de laatste twee positionele args (service, title)."""
    tokens = list(argv or [])
    at = max(0, len(tokens) - 2)
    tokens[at:at] = list(option)
    return tokens


def strip_unshackle_selectors(argv):
    tokens = list(argv or [])
    for option in UNSHACKLE_LIST_VALUE_OPTIONS:
        tokens, _ = strip_option(tokens, option)
    for option in UNSHACKLE_LIST_FLAG_OPTIONS:
        tokens, _ = strip_option(tokens, option, has_value=False)
    return tokens


def strip_unshackle_selection_flags(argv):
    tokens = [token for token in list(argv or []) if token not in UNSHACKLE_PROBE_FLAGS]
    return strip_unshackle_selectors(tokens)


UNSHACKLE_LIST_SELECTION_OPTIONS = (
    ("-q", "--quality"),
    ("-vb-range", "--vbitrate-range"),
    ("-al", "--a-lang"),
    ("-sl", "--s-lang"),
    ("-l", "--lang"),
    ("-vl", "--v-lang"),
    ("-fsl", "--forced-s-lang"),
    ("-ab-range", "--abitrate-range"),
    ("-c", "--channels"),
    ("-a", "--acodec"),
    ("-v", "--vcodec"),
    ("-r", "--range"),
)


def _unshackle_option_values(argv, options):
    for option in options:
        value = option_value(argv, option)
        if value is not None:
            return value
    return None


def has_unshackle_selection_flags(argv):
    return any(
        _unshackle_option_values(argv, options) is not None
        for options in UNSHACKLE_LIST_SELECTION_OPTIONS
    ) or has_option(
        argv,
        {"-ad", "--audio-description", "-fs", "--forced-subs", "-fso", "--forced-subs-only"},
    )


def _unshackle_track_text(item):
    return " ".join(
        str(item.get(key) or "")
        for key in ("language_code", "language", "name", "details", "raw")
    )


def _unshackle_track_language_codes(item):
    text = _unshackle_track_text(item)
    codes = set()
    for pattern in (LANGUAGE_REGION_PATTERN, LANGUAGE_CODE_PATTERN, LANGUAGE_NAME_PATTERN):
        for match in pattern.finditer(text):
            code = canonical_language_code(match.group(1))
            if code:
                codes.add(code)
    code = canonical_language_code(item.get("language_code") or item.get("language"))
    if code:
        codes.add(code)
    return codes


def _unshackle_track_resolution(item):
    text = " ".join(str(item.get(key) or "") for key in ("resolution", "details", "raw"))
    match = RESOLUTION_PATTERN.search(text)
    if not match:
        return None, None
    width, height = match.group(1).lower().split("x")
    return int(height), int(width)


def _unshackle_track_rank(item):
    return (
        _unshackle_track_bitrate(item) or 0,
        _unshackle_track_resolution(item)[0] or 0,
        _unshackle_track_resolution(item)[1] or 0,
    )


def _unshackle_language_tokens(value):
    return [token.strip().lower() for token in str(value or "").split(",") if token.strip()]


def _resolve_unshackle_language_token(token, original_language):
    if token == "orig":
        return canonical_language_code(original_language)
    if token in ("all", "best"):
        return token
    return canonical_language_code(token) or token


def _unshackle_language_match(item, tokens, original_language=None):
    codes = _unshackle_track_language_codes(item)
    for token in tokens:
        if not token.startswith("-"):
            continue
        resolved = _resolve_unshackle_language_token(token[1:], original_language)
        if resolved and any(
            code == resolved or code.split("-")[0] == resolved.split("-")[0]
            for code in codes
        ):
            return False
    # "orig" is unresolved when the service did not report an original
    # language; dropping it lets explicit tokens decide, and an empty list
    # falls through to all tracks instead of selecting nothing.
    positive = [
        resolved
        for token in tokens
        if not token.startswith("-")
        and (resolved := _resolve_unshackle_language_token(token, original_language)) is not None
    ]
    if not positive or "all" in positive:
        return True
    positive = [token for token in positive if token not in ("all", "best")]
    if not positive:
        return True
    for token in positive:
        base = token.split("-")[0]
        for code in codes:
            if (
                code == token
                or code.split("-")[0] == base
                or (len(token) <= 2 and code.startswith(token + "-"))
            ):
                return True
    return False


def _unshackle_is_descriptive(item):
    text = _unshackle_track_text(item).lower()
    return "descriptive" in text or "audio description" in text


def _unshackle_is_forced(item):
    text = _unshackle_track_text(item).lower()
    return "forced" in text or "sdh" in text


def unshackle_list_selection(argv, available, original_language=None):
    """Map stored unshackle dl flags onto the tracks reported by an unfiltered --list.

    --list probes run with selection flags stripped, so the effective selection
    has to be reconstructed from the stored command before the user edits it.
    """
    argv = list(argv or [])
    available = available or {}
    result = {"video": [], "audio": [], "subtitle": []}

    quality = _unshackle_option_values(argv, ("-q", "--quality"))
    vb_range = _unshackle_option_values(argv, ("-vb-range", "--vbitrate-range"))
    a_lang = _unshackle_option_values(argv, ("-al", "--a-lang"))
    s_lang = _unshackle_option_values(argv, ("-sl", "--s-lang"))
    lang = _unshackle_option_values(argv, ("-l", "--lang"))
    best_available = has_option(argv, {"--warn-only", "--best-available"})
    forced_subs = has_option(argv, {"-fs", "--forced-subs", "-fso", "--forced-subs-only"})
    audio_description = has_option(argv, {"-ad", "--audio-description"})

    videos = [
        item for item in (available.get("video") or [])
        if isinstance(item, dict) and item.get("track") is not None
    ]
    if quality is not None or vb_range is not None:
        pool = videos
        bounds = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", str(vb_range or ""))
        if vb_range is not None and bounds:
            low, high = int(bounds.group(1)), int(bounds.group(2))
            pool = [
                item for item in pool
                if (bitrate := _unshackle_track_bitrate(item)) is not None
                and low <= bitrate <= high
            ]
        heights = [int(value) for value in re.findall(r"\d{3,4}", str(quality or ""))]
        if heights:
            chosen = []
            for height in heights:
                hits = [item for item in pool if _unshackle_track_resolution(item)[0] == height]
                if hits:
                    best = max(hits, key=_unshackle_track_rank)
                    if best not in chosen:
                        chosen.append(best)
            if not chosen and best_available and pool:
                chosen = [max(pool, key=_unshackle_track_rank)]
        elif pool:
            chosen = [max(pool, key=_unshackle_track_rank)]
        else:
            chosen = []
        result["video"] = [dict(item) for item in chosen]

    if a_lang is not None or lang is not None or audio_description:
        pool = [
            item for item in (available.get("audio") or [])
            if isinstance(item, dict) and item.get("track") is not None
        ]
        if not audio_description:
            pool = [item for item in pool if not _unshackle_is_descriptive(item)]
        tokens = _unshackle_language_tokens(a_lang or lang or "best")
        pool = [item for item in pool if _unshackle_language_match(item, tokens, original_language)]
        groups = {}
        for item in pool:
            codes = _unshackle_track_language_codes(item)
            key = min(codes) if codes else str(item.get("track"))
            if key not in groups or _unshackle_track_rank(item) > _unshackle_track_rank(groups[key]):
                groups[key] = item
        result["audio"] = [dict(groups[key]) for key in sorted(groups)]

    if s_lang is not None:
        pool = [
            item for item in (available.get("subtitle") or [])
            if isinstance(item, dict) and item.get("track") is not None
        ]
        if not forced_subs:
            pool = [item for item in pool if not _unshackle_is_forced(item)]
        tokens = _unshackle_language_tokens(s_lang)
        result["subtitle"] = [
            dict(item) for item in pool
            if _unshackle_language_match(item, tokens, original_language)
        ]

    if has_option(argv, {"-nv", "--no-video"}):
        result["video"] = []
    if has_option(argv, {"-na", "--no-audio"}):
        result["audio"] = []
    if has_option(argv, {"-ns", "--no-subs"}):
        result["subtitle"] = []
    if has_option(argv, {"-V", "--video-only"}):
        result["audio"] = []
        result["subtitle"] = []
    if has_option(argv, {"-A", "--audio-only"}):
        result["video"] = []
        result["subtitle"] = []
    if has_option(argv, {"-S", "--subs-only"}):
        result["video"] = []
        result["audio"] = []
    return result


def unshackle_probe_command(argv, flag="--list"):
    tokens = strip_unshackle_selection_flags(argv)
    dl_index = next((index for index, token in enumerate(tokens) if token == "dl"), None)
    if dl_index is not None:
        tokens.insert(dl_index + 1, flag)
    else:
        tokens.insert(0, flag)
    return tokens


def is_probe_job(job):
    return bool(getattr(job, "list_mode", False) or getattr(job, "skip_dl_mode", False))


def build_unshackle_argv(
    service,
    title,
    remote=None,
    local_proxy=None,
    wanted=None,
    audio_langs=None,
    subtitle_langs=None,
    quality=None,
    video_bitrate=None,
):
    service = str(service or "").strip()
    title = str(title or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", service):
        raise ValueError("Ongeldige unshackle-service")
    if not title or len(title) > 300 or title.startswith("-") or re.search(r"\s", title):
        raise ValueError("Ongeldige unshackle-titel of -ID")
    if remote is None:
        remote = unshackle_remote_enabled()
    else:
        remote = bool(remote) and unshackle_remote_enabled()
    if local_proxy is None:
        local_proxy = unshackle_local_proxy_enabled()
    else:
        local_proxy = bool(local_proxy) and unshackle_local_proxy_enabled()
    if local_proxy:
        remote = True
    wanted = clean_unshackle_option(wanted)
    audio_langs = clean_unshackle_option(audio_langs)
    subtitle_langs = clean_unshackle_option(subtitle_langs)
    quality = clean_unshackle_option(quality)
    video_bitrate = clean_unshackle_option(video_bitrate)
    argv = [UNSHACKLE_BINARY, "dl"]
    if wanted:
        argv.extend(["-w", wanted])
        argv.append("--no-folder")
    if audio_langs:
        argv.extend(["-al", audio_langs, "--warn-only"])
    if subtitle_langs:
        argv.extend(["-sl", subtitle_langs])
    if quality:
        argv.extend(["-q", quality])
    if video_bitrate:
        # STRMZ's play-config/DRMtoday caps 540p on Widevine L3 WVDs; PlayReady
        # (mtc_mtc_atv_atv_sl3000) serves the full-quality DASH renditions.
        # A low bitrate ceiling from the extension would clamp those anyway.
        if service.upper() == "STRMZ":
            try:
                _hi = int(str(video_bitrate).split("-")[-1])
                if _hi < 6000:
                    video_bitrate = ""
            except ValueError:
                pass
        if video_bitrate:
            argv.extend(["-vb-range", video_bitrate])
    argv.append("--skip-subtitle-errors")
    argv.extend(["--output", str(DOWNLOAD_DIR), service])
    if service.upper() == "STRMZ":
        argv.extend(["--drm-system", "playready"])
    argv.append(title)
    return argv


class UnshackleJob(Job):
    def __init__(
        self,
        argv,
        service,
        title,
        remote,
        local_proxy,
        wanted=None,
        audio_langs=None,
        subtitle_langs=None,
        quality=None,
        video_bitrate=None,
        display_title=None,
        provider=None,
        list_mode=False,
        play_config=None,
    ):
        display_title = clean_display_title(display_title)
        if not display_title:
            display_title = f"{service} {title}"
            if wanted:
                display_title += f" {wanted}"
        super().__init__(
            shlex.join(argv),
            argv,
            title_override=display_title,
            provider=detect_provider(provider=provider, service=service, command=shlex.join(argv), argv=argv),
        )
        self.kind = "ndl"
        self.engine = "unshackle"
        self.unshackle = {
            "service": service,
            "provider": self.provider,
            "title": title,
            "remote": bool(remote),
            "local_proxy": bool(local_proxy),
            "wanted": wanted,
            "audio_langs": audio_langs,
            "subtitle_langs": subtitle_langs,
            "quality": quality,
            "video_bitrate": video_bitrate,
            "display_title": display_title,
            "list_mode": list_mode,
            "play_config": play_config,
        }
        self.title = display_title
        self.title_override = display_title
        self.list_mode = list_mode or self.list_mode
        self.skip_dl_mode = has_option(argv, {"--skip-dl"})
        if self.list_mode or self.skip_dl_mode:
            self.needs_stream_selection = True
        else:
            self.needs_stream_selection = False
        self.key_kids = set()
        self.key_value_kids = {}
        self.manifest_kids = {}
        self.manifest_url = ""
        self.streams = StreamCollector()
        self._unshackle_group = None
        self._unshackle_current = None
        self._unshackle_items = {}
        self._unshackle_original_language = None
        self.list_track_map = {}
        self._unshackle_branch_map = {}
        self._before_paths = set()
        if quality:
            self.streams.video.append(
                {
                    "kind": "video",
                    "label": "Video",
                    "name": quality,
                    "resolution": quality,
                    "language": None,
                    "language_code": None,
                    "track": None,
                    "details": "",
                    "raw": quality,
                    "requested": True,
                }
            )
        for kind, value, label in (
            ("audio", audio_langs, "Audio"),
            ("subtitle", subtitle_langs, "Subtitle"),
        ):
            for code in str(value or "").split(","):
                code = code.strip()
                if not code:
                    continue
                self.streams.buckets()[kind].append(
                    {
                        "kind": kind,
                        "label": label,
                        "name": code,
                        "resolution": None,
                        "language": code,
                        "language_code": code,
                        "track": None,
                        "details": "",
                        "raw": code,
                        "requested": True,
                    }
                )
        self.save_dir = DOWNLOAD_DIR
        self.save_name = None
        self.folder_name = None

    def info(self):
        data = super().info()
        data["engine"] = "unshackle"
        data["provider"] = self.provider
        data["unshackle"] = dict(self.unshackle)
        return data

    def observe_skip_dl_stream(self, raw):
        parsed = parse_stream_line(raw)
        if not parsed:
            return False
        kind = parsed["kind"]
        available = self.streams.available.setdefault(kind, [])
        bucket = self.streams.buckets()[kind]
        if any(item.get("requested") or item.get("track") is None for item in bucket):
            bucket[:] = [item for item in bucket if not item.get("requested") and item.get("track") is not None]
        changed = False
        if parsed not in available:
            available.append(dict(parsed))
            changed = True
        if parsed not in bucket:
            bucket.append(dict(parsed))
            changed = True
        if parsed.get("track") is not None:
            self.list_track_map.setdefault(kind, {})[str(parsed["track"])] = dict(parsed)
        return changed

    def _unshackle_selected_items(self, kind, ids):
        lookup = {}
        for item in (self.list_track_map.get(kind) or {}).values():
            if item.get("track") is not None:
                lookup[str(item["track"])] = item
        for item in self.streams.available.get(kind) or []:
            if item.get("track") is not None:
                lookup.setdefault(str(item["track"]), item)
        selected = []
        for raw in ids:
            item = lookup.get(str(raw))
            if item is not None and item not in selected:
                selected.append(item)
        return selected

    def _unshackle_flags_for_tracks(self, kind, items):
        if not items:
            return [{"video": "-nv", "audio": "-na", "subtitle": "-ns"}[kind]]
        flags = []
        if kind == "video":
            heights = []
            for item in items:
                match = re.search(r"[xX](\d{3,4})", str(item.get("resolution") or ""))
                if match:
                    heights.append(str(int(match.group(1))))
            if heights:
                flags += ["-q", ",".join(dict.fromkeys(heights))]
            if len(items) == 1:
                bitrate = _unshackle_track_bitrate(items[0])
                if bitrate:
                    flags += ["-vb", str(bitrate)]
        elif kind == "audio":
            codes = []
            for item in items:
                code = str(item.get("language_code") or "").strip().lower()
                if code and code not in codes:
                    codes.append(code)
            flags += ["-al", ",".join(codes) if codes else "all"]
            if len(items) == 1:
                bitrate = _unshackle_track_bitrate(items[0])
                if bitrate:
                    flags += ["-ab", str(bitrate)]
                channels = _unshackle_track_channels(items[0])
                if channels:
                    flags += ["-c", channels]
        else:
            codes = []
            forced = False
            for item in items:
                code = str(item.get("language_code") or "").strip().lower()
                if code and code not in codes:
                    codes.append(code)
                if "forced" in str(item.get("details") or "").lower():
                    forced = True
            if codes:
                flags += ["-sl", ",".join(codes)]
            if forced:
                flags += ["-fs"]
        return flags

    def _unshackle_flags_from_selector(self, kind, text):
        text = str(text or "").strip()
        lowered = text.lower()
        if lowered.startswith("for=all") or not text:
            if not text or lowered.startswith("for=all"):
                if lowered.startswith("for=all"):
                    return {"video": ["-vl", "all"], "audio": ["-al", "all"], "subtitle": ["-sl", "all"]}[kind], list(
                        self.streams.available.get(kind) or []
                    )
                return [{"video": "-nv", "audio": "-na", "subtitle": "-ns"}[kind]], []
        ids = selected_track_ids(text)
        if ids:
            items = self._unshackle_selected_items(kind, ids)
            return self._unshackle_flags_for_tracks(kind, items), items
        lang_match = re.search(r"(?:^|:)lang=(?:\^)?([A-Za-z0-9_,|-]+)", text, re.I)
        if lang_match:
            codes = ",".join(dict.fromkeys(
                code.strip().lower()
                for code in lang_match.group(1).strip("$").split(",")
                if code.strip()
            ))
            if codes:
                return [{"video": "-vl", "audio": "-al", "subtitle": "-sl"}[kind], codes], list(
                    self.streams.available.get(kind) or []
                )
        res_match = re.search(r"res=\^?(\d{3,4})[xX](\d{3,4})", text, re.I)
        if res_match and kind == "video":
            return ["-q", str(int(res_match.group(2)))], list(self.streams.available.get("video") or [])
        return [], list(self.streams.available.get(kind) or [])

    def update_unshackle_streams(self, data):
        if self.status == "running":
            raise RuntimeError("Taak is bezig")
        data = data or {}
        try:
            base = shlex.split(self.command or shlex.join(self.argv))
        except ValueError as exc:
            raise ValueError("Ongeldig commando") from exc
        tokens = strip_unshackle_selection_flags(base)
        selectors = data.get("selectors") if isinstance(data.get("selectors"), dict) else {}
        tracks = data.get("tracks") if isinstance(data.get("tracks"), dict) else {}
        chosen = {}
        handled = False
        for kind in ("video", "audio", "subtitle"):
            if kind in selectors:
                if not isinstance(selectors[kind], str):
                    continue
                flags, items = self._unshackle_flags_from_selector(kind, selectors[kind])
                handled = True
            elif kind in tracks and isinstance(tracks[kind], list):
                items = self._unshackle_selected_items(kind, tracks[kind])
                flags = self._unshackle_flags_for_tracks(kind, items)
                handled = True
            elif kind in data and isinstance(data[kind], str):
                flags, items = self._unshackle_flags_from_selector(kind, data[kind])
                handled = True
            else:
                continue
            tokens = insert_unshackle_option(tokens, *flags)
            chosen[kind] = items
        if handled:
            tokens = [token for token in tokens if token not in UNSHACKLE_PROBE_FLAGS]
            self.argv = tokens
            self.command = shlex.join(tokens)
            self.list_mode = False
            self.skip_dl_mode = False
            self.needs_stream_selection = False
            self.status = "queued"
            self.phase = "queued"
            self.progress = None
            self.detail = ""
            self.selected_streams_seen = False
            self.no_matched_streams = False
            self.clear_progress_state()
            for kind in ("video", "audio", "subtitle"):
                if kind in chosen:
                    self.streams.buckets()[kind][:] = [dict(item) for item in chosen[kind]]
        return self.info()

    def observe_unshackle(self, raw):
        line = ANSI_PATTERN.sub("", raw).strip()
        if not line:
            return
        is_key_pair = bool(KEY_PAIR_PATTERN.fullmatch(line))
        cleaned = clean_log_line(raw)
        lowered = line.lower()
        original = re.search(
            r"original language:\s*([A-Za-z]{2,3}(?:-[A-Za-z0-9]+)?)", line, re.I
        )
        if original:
            self._unshackle_original_language = original.group(1).lower()
        changed = False
        if self.observe_otp(line):
            changed = True
        if self.skip_dl_mode and parse_stream_line(line):
            if self.observe_skip_dl_stream(line):
                changed = True
        progress_match = UNSHACKLE_TRACK_PROGRESS_PATTERN.search(cleaned)
        phase = None
        if "processed all titles" in lowered or "title downloaded" in lowered:
            phase = "klaar"
        elif "track downloads finished" in lowered or "multiplex" in lowered or "mux" in lowered:
            phase = "muxen"
        elif "licens" in lowered:
            phase = "licentie"
        elif "decrypt" in lowered or "shaka" in lowered or "decrypting" in lowered or "decryption" in lowered:
            phase = "decrypteren"
        elif progress_match or "download" in lowered or "%" in line:
            phase = "downloaden"
        # Zodra we in decrypteren zitten, val niet meteen terug naar downloaden
        # alleen omdat een volgende regel alleen een %-teken bevat. Blijf in
        # decrypteren tot er een duidelijke volgende fase (klaar/muxen/licentie) komt.
        if phase == "downloaden" and self.phase == "decrypteren":
            phase = self.phase
        if phase and phase != self.phase and not is_probe_job(self):
            self.phase = phase
            changed = True
        if phase == "klaar" and self.progress != 100 and not is_probe_job(self):
            self.progress = 100
            changed = True

        heading = UNSHACKLE_GROUP_PATTERN.match(cleaned)
        if heading:
            name = heading.group(1).lower()
            if name.startswith("video"):
                group = "video"
            elif name.startswith("audio"):
                group = "audio"
            elif name.startswith("sub") or name.startswith("closed"):
                group = "subtitle"
            elif name.startswith("chapter") or name.startswith("attach"):
                group = None
            else:
                group = None
            self._unshackle_group = group
            self._unshackle_current = None

        if progress_match and phase == "downloaden":
            status = ANSI_PATTERN.sub("", progress_match.group(3)).strip()
            status = re.sub(r"\s+", " ", status)
            item = self._unshackle_current
            if item is not None:
                percent = ansi_bar_percent(raw)
                if status in UNSHACKLE_TERMINAL_STATES:
                    percent = 100.0
                elif not status or status == "-":
                    percent = None
                else:
                    status_progress = PROGRESS_PATTERN.search(status)
                    if status_progress:
                        percent = float(status_progress.group(1))
                if percent is not None:
                    percent = max(item.get("percent", 0.0), percent)
                    item["percent"] = percent
                    item["current"] = int(percent)
                    item["total"] = 100
                item["tail"] = status
                item["text"] = " · ".join(
                    part for part in (item["label"], progress_match.group(2).strip(), status) if part
                )
                # Active stream met prioriteit: video > audio > subtitle.
                # Zodra video bezig is, mag subtitle niet als actieve stream
                # worden getoond, ook niet als subtitle de laatste branch was.
                _candidates = [
                    it
                    for kind_items in self.progress_streams.values()
                    for it in kind_items
                    if it.get("percent", 100) < 100
                ]
                if _candidates:

                    def _stream_prio(it):
                        k = it.get("kind", "")
                        return (
                            2 if k == "video" else 1 if k == "audio" else 0,
                            it.get("percent", 0),
                        )

                    self.active_stream = max(_candidates, key=_stream_prio)
                else:
                    self.active_stream = dict(item)
                changed = True
        elif (branch := UNSHACKLE_BRANCH_PATTERN.match(cleaned)):
            group = self._unshackle_group
            branch_content = (
                branch.group(1)
                .strip()
                .rstrip("│┃┘└┐┌├┤┬┴┼─═╭╮╰╯ ")
                .strip()
            )
            # Rich hertekent de boom bij elke frame; een losse hoek/vertical
            # (bijv. "┘") is geen track, en KID:KEY-regels onder de laatste
            # trackgroep (AMZN/PlayReady) zijn geen audiotrack.
            if (
                group
                and not UNSHACKLE_BOX_GLYPH_PATTERN.fullmatch(branch_content)
                and re.search(r"[A-Za-z0-9]", branch_content)
                and not KEY_PAIR_PATTERN.search(branch_content)
            ):
                available_bucket = self.streams.available.setdefault(group, [])
                bucket = self.streams.buckets()[group]
                # Rich hertekent dezelfde boom bij elke progress-frame; één
                # trackregel mag maar één keer een synthetisch track-ID krijgen.
                key = (
                    group,
                    re.sub(r"\s+", " ", branch_content).lower(),
                )
                parsed = self._unshackle_branch_map.get(key)
                if parsed is None:
                    prefix = {"video": "v", "audio": "a", "subtitle": "s"}.get(group, group[0])
                    track = f"{prefix}{len(available_bucket) + 1}"
                    parsed = parse_unshackle_stream_line(cleaned, group, track=track)
                    if parsed:
                        self._unshackle_branch_map[key] = parsed
                        if any(item.get("requested") or item.get("track") is None for item in bucket):
                            bucket[:] = [item for item in bucket if not item.get("requested") and item.get("track") is not None]
                            changed = True
                        available_bucket.append(dict(parsed))
                        self.list_track_map.setdefault(group, {})[track] = dict(parsed)
                        changed = True
                if parsed:
                    # --list toont alle beschikbare tracks; die worden niet
                    # automatisch als geselecteerd gemarkeerd.
                    if not self.list_mode and parsed not in bucket:
                        bucket.append(dict(parsed))
                        changed = True
                    if group in self.progress_streams:
                        item = self._unshackle_items.get(parsed["raw"])
                        if item is None:
                            item = {
                                "kind": group,
                                "label": parsed["name"],
                                "current": 0,
                                "total": 0,
                                "percent": 0.0,
                                "tail": "",
                                "text": parsed["raw"],
                            }
                            self._unshackle_items[parsed["raw"]] = item
                            self.progress_streams[group].append(item)
                            changed = True
                        self._unshackle_current = item

        for candidate in _MANIFEST_URL_RE.findall(line):
            lowered = candidate.lower()
            if any(marker in lowered for marker in (".asmx", "getplaybackresources", "/license", "/licence")):
                continue
            if not (lowered.endswith((".mpd", ".m3u8", ".ism")) or "manifest" in lowered):
                continue
            cleaned_manifest = clean_key_db_manifest(_clean_manifest_url(candidate))
            if cleaned_manifest and cleaned_manifest != self.manifest_url:
                self.manifest_url = cleaned_manifest
                for kid, key in list(self.decryption_keys.items()):
                    save_key_pair(
                        self.title_override or self.title,
                        kid,
                        key,
                        source="runtime",
                        provider=self.provider,
                        manifest=self.manifest_url,
                    )
                changed = True
            break

        for kid, key in KEY_PAIR_PATTERN.findall(line):
            if kid.lower() not in self.decryption_keys:
                self.add_decryption_key(kid, key)
                changed = True

        fallback = PROGRESS_PATTERN.search(line)
        if (
            fallback
            and not progress_match
            and not self._unshackle_items
            and not STANDALONE_PERCENT_PATTERN.match(line)
        ):
            progress = min(100, max(0, int(float(fallback.group(1)))))
            if progress != self.progress:
                self.progress = progress
                changed = True
            self.active_stream = {
                "kind": "video",
                "label": self.unshackle.get("title") or "NF",
                "text": line[-160:],
                "current": progress,
                "total": 100,
                "percent": progress,
                "tail": "",
            }
            # Synthetic fallback stream must NOT be added to progress_streams,
            # otherwise it shows up as a bogus "video 81948313 · Fetching
            # missing audio and text tracks 100%" entry in the UI list.

        if phase != "klaar":
            aggregate = aggregate_stream_progress(self.progress_streams)
            if aggregate is not None and aggregate != self.progress:
                self.progress = aggregate
                changed = True
        if line[-200:] != self.detail and not is_key_pair:
            self.detail = line[-200:]
            changed = True
        if changed:
            self.output.put(("status", self.info()))

    def apply_unshackle_tags(self):
        tag = clean_tag(load_settings().get("uploader_tag"))
        if not tag:
            return
        display = append_name_tags(clean_display_title(self.title) or self.title, [tag])
        self.title = display
        self.title_override = display
        new_paths = [
            path
            for path in DOWNLOAD_DIR.rglob("*")
            if path not in self._before_paths
            and LOG_DIR not in path.parents
            and not any(
                part in HIDDEN_DIRS or part.startswith(".")
                for part in path.relative_to(DOWNLOAD_DIR).parts
            )
        ]
        renamed = []
        for path in sorted(new_paths, key=lambda item: len(item.parts), reverse=True):
            try:
                if path.is_file():
                    name = append_name_tags(path.stem, [tag])
                    if name == path.stem:
                        continue
                    target = path.with_name(f"{name}{path.suffix}")
                    is_file = True
                elif path.is_dir():
                    name = append_name_tags(path.name, [tag])
                    if name == path.name:
                        continue
                    target = path.with_name(name)
                    is_file = False
                else:
                    continue
                if target.exists() and target != path:
                    continue
                path.rename(target)
                renamed.append((path, target, is_file))
            except OSError as exc:
                message = f"[webserver] tag '{tag}' kon niet worden toegevoegd aan {path.name}: {exc}\n"
                self.append_log(message)
                self.output.put(("log", message))
        if not renamed:
            return
        dir_map = {old: new for old, new, is_file in renamed if not is_file}
        files = [new for _, new, is_file in renamed if is_file]
        if files:
            parent = files[-1].parent
            while parent in dir_map:
                parent = dir_map[parent]
            self.save_dir = parent
            self.folder_name = parent.name if parent != DOWNLOAD_DIR else None
            self.save_name = files[-1].stem

    def _run(self):
        self.started = time.time()
        command_text = str(self.command or "").strip()
        if command_text:
            self.append_log(f"[webserver] Commando: {command_text}\n")
        download_root = Path(DOWNLOAD_DIR)
        self._before_paths = set(download_root.rglob("*")) if download_root.exists() else set()
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["TERM"] = "xterm"
        env["COLUMNS"] = "200"
        env["LINES"] = "50"
        # UnshackleJob overrides Job._run, so the play-config cache file must be
        # written here as well; STRMZ reads STRMZ_PLAY_CONFIG_CACHE in __init__.
        _play_config = (getattr(self, "unshackle", None) or {}).get("play_config")
        if isinstance(_play_config, dict) and _play_config:
            try:
                import tempfile, json as _json
                _fd, _path = tempfile.mkstemp(prefix="strmz_play_config_", suffix=".json")
                with os.fdopen(_fd, "w", encoding="utf-8") as _f:
                    _json.dump(_play_config, _f)
                env["STRMZ_PLAY_CONFIG_CACHE"] = _path
                self._strmz_play_config_cache_path = _path
            except Exception as _e:
                self.append_log(f"[webserver] STRMZ play-config cache write failed: {_e}\n")
        master_fd = None
        slave_fd = None
        try:
            last_logged = None
            seen_logged = set()

            def handle_line(raw):
                nonlocal last_logged
                line = raw.strip()
                if not line:
                    return
                cleaned = clean_log_line(line).strip()
                if not cleaned:
                    return
                if UNSHACKLE_BANNER_LINE_PATTERN.match(cleaned):
                    return
                self.observe_unshackle(line)
                status_text = SPINNER_CHAR_PATTERN.sub("", cleaned).strip()
                if UNSHACKLE_SENSITIVE_PATTERN.match(status_text) or KEY_PAIR_PATTERN.fullmatch(status_text):
                    return
                if is_unshackle_status_line(line):
                    cleaned = status_text
                progress = UNSHACKLE_TRACK_PROGRESS_PATTERN.search(cleaned)
                if progress:
                    state = re.sub(r"\s+", " ", progress.group(3).strip())
                    if state.lower() not in {item.lower() for item in UNSHACKLE_TERMINAL_STATES}:
                        return
                    cleaned = " • ".join(
                        part.strip() for part in (progress.group(2), state) if part.strip()
                    )
                elif UNSHACKLE_SPINNER_FRAME_PATTERN.search(cleaned):
                    return
                important = re.match(
                    r"^(?:Multiplexing|Track downloads finished|Processed all titles)\b",
                    cleaned,
                    re.I,
                )
                if progress is None and not important and is_unshackle_live_line(line):
                    if not (
                        UNSHACKLE_GROUP_PATTERN.match(cleaned)
                        or UNSHACKLE_BRANCH_PATTERN.match(cleaned)
                    ):
                        return
                cleaned = SPINNER_CHAR_PATTERN.sub("", cleaned).strip()
                if not cleaned or cleaned == last_logged or cleaned in seen_logged:
                    return
                last_logged = cleaned
                seen_logged.add(cleaned)
                self.append_log(cleaned + "\n")
                self.output.put(("log", cleaned + "\n"))

            if pty is not None:
                master_fd, slave_fd = pty.openpty()
                self.proc = subprocess.Popen(
                    self.argv,
                    cwd=str(DOWNLOAD_DIR),
                    stdin=subprocess.DEVNULL,
                    stdout=slave_fd,
                    stderr=slave_fd,
                    env=env,
                )
                os.close(slave_fd)
                slave_fd = None
                carry = ""
                while True:
                    try:
                        data = os.read(master_fd, 8192)
                    except OSError:
                        break
                    if not data:
                        break
                    combined = carry + data.decode("utf-8", errors="replace")
                    parts = re.split(r"[\r\n]+", combined)
                    carry = parts.pop() if parts else combined
                    for line in parts:
                        handle_line(line)
                if carry.strip():
                    handle_line(carry)
                os.close(master_fd)
                master_fd = None
            else:
                self.proc = subprocess.Popen(
                    self.argv,
                    cwd=str(DOWNLOAD_DIR),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    errors="replace",
                    bufsize=1,
                    env=env,
                )
                if self.proc.stdout is not None and hasattr(self.proc.stdout, "fileno"):
                    carry = ""
                    while True:
                        data = os.read(self.proc.stdout.fileno(), 8192)
                        if not data:
                            break
                        combined = carry + data.decode("utf-8", errors="replace")
                        parts = re.split(r"[\r\n]+", combined)
                        carry = parts.pop() if parts else combined
                        for line in parts:
                            handle_line(line)
                elif self.proc.stdout is not None:
                    for line in self.proc.stdout:
                        handle_line(line)
            self.returncode = self.proc.wait()
            self.clear_progress_state()
            if self.status != "cancelled":
                if self.returncode == 0:
                    if self.list_mode:
                        self._apply_list_selectors()
                    if is_probe_job(self):
                        # --list / --skip-dl probe: tracklijst is opgebouwd,
                        # terug naar wachtrij voor streamselectie.
                        if self.skip_dl_mode:
                            # --skip-dl liet unshackle zelf de streams kiezen;
                            # het oorspronkelijke download-commando is direct
                            # klaar voor Start queue zonder opnieuw op te slaan.
                            self.command = strip_probe_flags(self.command or "")
                            self.argv = [
                                token for token in self.argv
                                if token not in UNSHACKLE_PROBE_FLAGS
                            ]
                            self.skip_dl_mode = False
                            self.list_mode = False
                            self.needs_stream_selection = False
                            self.status = "queued"
                        else:
                            self.status = "needs_selection"
                        self.phase = "queued"
                        self.progress = None
                    else:
                        self.apply_unshackle_tags()
                        self.status = "done"
                        write_archived_info(self)
                        self.phase = "klaar"
                        self.progress = 100
                else:
                    self.status = "failed"
                    self.phase = "gefaald"
        except Exception as exc:
            self.returncode = 1
            message = f"[webserver] unshackle-taak mislukt: {exc}\n"
            self.append_log(message)
            self.output.put(("log", message))
            if self.status != "cancelled":
                self.status = "failed"
                self.phase = "gefaald"
        finally:
            for descriptor in (master_fd, slave_fd):
                if descriptor is None:
                    continue
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            self.finished = time.time()
            self.close_log()
            self.clear_progress_state()
            self.output.put(("status", self.info()))
            self.output.put(("end", None))
            pump_queue_once(self.kind)


def enqueue_unshackle_job(
    service,
    title,
    remote=None,
    local_proxy=None,
    queue=None,
    wanted=None,
    audio_langs=None,
    subtitle_langs=None,
    quality=None,
    video_bitrate=None,
    display_title=None,
    list_mode=False,
    play_config=None,
):
    argv = build_unshackle_argv(
        service,
        title,
        remote=remote,
        local_proxy=local_proxy,
        wanted=wanted,
        audio_langs=audio_langs,
        subtitle_langs=subtitle_langs,
        quality=quality,
        video_bitrate=video_bitrate,
    )
    if queue is None:
        queue = not bool(load_settings().get("auto_start", True))
    if list_mode:
        queue = True
    service_upper = str(service or "").strip().upper()
    # NF/AMZN in de wachtrij: --skip-dl haalt sleutels en de geselecteerde
    # tracks op zonder te downloaden, met de taal-/kwaliteitsflags van de
    # extensie (unshackle filtert zelf). --list is alleen voor "Meer streams".
    # Beide flags staan meteen na 'dl'.
    probe_flag = None
    if queue:
        if list_mode or service_upper == "VRT":
            probe_flag = "--list"
        elif service_upper in ("NF", "AMZN", "VTMGO", "STRMZ"):
            probe_flag = "--skip-dl"
    if probe_flag:
        dl_index = next((index for index, tok in enumerate(argv) if tok == "dl"), None)
        if dl_index is not None:
            argv.insert(dl_index + 1, probe_flag)
        else:
            argv.append(probe_flag)
    service = str(service or "").strip()
    title = str(title or "").strip()
    if remote is None:
        remote = unshackle_remote_enabled()
    else:
        remote = bool(remote) and unshackle_remote_enabled()
    if local_proxy is None:
        local_proxy = unshackle_local_proxy_enabled()
    else:
        local_proxy = bool(local_proxy) and unshackle_local_proxy_enabled()
    if local_proxy:
        remote = True
    with _jobs_lock:
        if not queue and running_count("ndl") >= MAX_CONCURRENT:
            return None
        job = UnshackleJob(
            argv,
            service,
            title,
            remote,
            local_proxy,
            wanted=wanted,
            audio_langs=audio_langs,
            subtitle_langs=subtitle_langs,
            quality=quality,
            video_bitrate=video_bitrate,
            display_title=display_title,
            provider=UNSHACKLE_SERVICE_PROVIDERS.get(str(service or "").strip().upper()),
            list_mode=(probe_flag == "--list"),
            play_config=play_config,
        )
        if not queue:
            job.status = "running"
            job.phase = "initialiseren"
        elif probe_flag:
            job.status = "queued"
            job.phase = "streams controleren"
            job.needs_stream_selection = True
        _jobs[job.id] = job
    try:
        write_archived_info(job)
    except Exception:
        pass
    if not queue:
        restore_extension_cookies(service)
        job.launch()
    elif probe_flag:
        # Probe draait direct in de achtergrond zodat de tracklijst meteen
        # beschikbaar is voor stream-edit.
        threading.Thread(
            target=job.run_probe, daemon=True, name=f"job-{job.id}-probe"
        ).start()
    return job


_MANIFEST_URL_RE = re.compile(r'''https?://[^\s"']+''')


def _clean_manifest_url(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    host = (parts.hostname or "").lower()
    if host != "dssott.com" and not host.endswith(".dssott.com"):
        return url
    if not parts.path.lower().endswith(".m3u8"):
        return url
    query_parts = parse_qsl(parts.query, keep_blank_values=True)
    query_keys = {key.lower() for key, _ in query_parts}
    if {"r", "v", "hash"} <= query_keys:
        query = urlencode(
            [
                (key, value)
                for key, value in query_parts
                if key.lower() not in {"a", "r", "v", "hash"}
            ]
        )
        return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))
    return url


def normalize_manifest_urls_in_command(command):
    if not command:
        return command

    def replace(match):
        return _clean_manifest_url(match.group(0))

    return _MANIFEST_URL_RE.sub(replace, command)


def enqueue_job(
    command,
    argv,
    queue=None,
    title_override=None,
    probe_now=None,
    license_auth=None,
):
    cleaned_command = normalize_manifest_urls_in_command(command)
    if cleaned_command != command:
        command = cleaned_command
        try:
            argv = parse_command(command, title_override=title_override)
        except ValueError:
            pass
    provider_hint = detect_provider(command=command, argv=argv, license_auth=license_auth) or "other"
    save_command_key_pairs(command, title_override, source="pre-manifest", provider=provider_hint)
    added_keys = []
    playready_notes = []
    augmented, added_keys, playready_notes = augment_command_with_playready_keys(
        command, license_auth
    )
    if augmented != command:
        save_command_key_pairs(augmented, title_override, source="gekoppeld", provider=provider_hint)
        try:
            argv = parse_command(augmented, title_override=title_override)
            command = augmented
        except ValueError:
            added_keys = []
    stored_keys = key_db_keys_for_job(
        title_override or extract_title(argv), extract_manifest_url(argv)
    )
    if stored_keys:
        present = decryption_key_map(argv)
        missing = {
            kid: key for kid, key in sorted(stored_keys.items()) if kid not in present
        }
        if missing:
            additions = "".join(
                f' --key "{kid}:{key}"' for kid, key in missing.items()
            )
            command = command.rstrip() + additions
            argv = list(argv) + [
                part
                for kid, key in missing.items()
                for part in ("--key", f"{kid}:{key}")
            ]
    if queue is None:
        queue = not bool(load_settings().get("auto_start", True))
    if probe_now is None:
        probe_now = queue or has_option(argv, {"--list"})
    # --list moet altijd als probe draaien (tracklijst opbouwen), dus forceer
    # de wachtrij-pad ook wanneer auto_start aan staat.
    if has_option(argv, {"--list"}):
        queue = True
        probe_now = True
    with _jobs_lock:
        if not queue:
            active = running_count("ndl")
            if active >= MAX_CONCURRENT:
                return None
        job = Job(
            command,
            argv,
            title_override=title_override,
            probe_streams=probe_now,
        )
        if not queue:
            job.status = "running"
            job.phase = "initialiseren"
        elif probe_now:
            if has_option(argv, {"--list"}):
                # --list job wordt als probe gelanceerd door pump_queue_once,
                # niet direct hier. Blijft op "queued" met needs_stream_selection.
                job.status = "queued"
                job.phase = "streams controleren"
            else:
                job.status = "running"
                job.phase = "streams controleren"
        _jobs[job.id] = job
        job.license_auth = license_auth
        detected = detect_provider(
            provider=job.provider,
            command=command,
            argv=argv,
            license_auth=license_auth,
            kind=job.kind,
        )
        if detected:
            job.provider = detected
    widevine_notes = [n for n in playready_notes if n.startswith("Widevine")]
    playready_note_list = [n for n in playready_notes if n.startswith("PlayReady")]
    widevine_attempted = any(n.startswith("Widevine-diagnostiek:") for n in widevine_notes)
    widevine_failed = any(
        n.startswith("Widevine: geen sleutels")
        or n.startswith("Widevine: sleutels ophalen mislukt")
        or n.startswith("Widevine: manifest niet leesbaar")
        or n.startswith("Widevine: device niet gevonden")
        for n in widevine_notes
    )
    playready_failed = any(
        n.startswith("PlayReady: geen sleutels")
        or n.startswith("PlayReady: manifest niet leesbaar")
        or n.startswith("PlayReady: geen licentie-headers")
        or n.startswith("PlayReady: geen device")
        or n.startswith("PlayReady-licentie mislukt")
        for n in playready_note_list
    )
    if widevine_attempted and not widevine_failed and added_keys:
        key_source = "widevine"
    elif added_keys:
        key_source = "playready"
    else:
        key_source = None
    if widevine_attempted and not widevine_failed:
        widevine_status = "ok"
    elif widevine_failed:
        widevine_status = "fail"
    else:
        widevine_status = "skip"
    if key_source == "playready":
        playready_status = "ok"
        if widevine_attempted and widevine_failed:
            pass
        elif not widevine_attempted:
            widevine_status = "skip"
    elif playready_failed:
        playready_status = "fail"
    elif playready_note_list and widevine_attempted and not widevine_failed:
        playready_status = "skip"
    elif playready_note_list:
        playready_status = "unknown"
    else:
        playready_status = "skip" if widevine_status in ("ok", "fail") else "skip"
    try:
        final_tokens = shlex.split(command, posix=True)
        final_args = final_tokens[1:] if final_tokens else []
    except ValueError:
        final_args = argv
    job.key_kids = decryption_key_kids(final_args)
    job.key_value_kids = decryption_key_value_kids(final_args)
    key_count = len(job.key_value_kids) or len(added_keys)
    no_drm_tracks = any("geen versleutelde tracks" in n.lower() for n in playready_note_list)
    has_drm_signal = (
        widevine_attempted
        or bool(added_keys)
        or bool(job.key_value_kids)
        or any(n.startswith("PlayReady") and not no_drm_tracks for n in playready_note_list)
        or widevine_failed
    )
    if has_drm_signal:
        job.drm_info = {
            "widevine": widevine_status,
            "playready": playready_status,
            "keys": key_count,
            "key_source": key_source,
        }
    else:
        job.drm_info = None
    if added_keys:
        label = "Widevine-sleutels toegevoegd" if key_source == "widevine" else "PlayReady-sleutels toegevoegd"
        message = (
            "[webserver] " + label + " ("
            + str(len(added_keys))
            + "): "
            + ", ".join(added_keys)
            + "\n"
        )
        job.detail = message.strip()
        job.append_log(message)
        job.output.put(("log", message))
    kids = ",".join(sorted(job.key_kids)) or "-"
    keys_with_value = ",".join(sorted(job.key_value_kids)) or "-"
    key_message = (
        "[webserver] Key-diagnostiek: kids="
        + kids
        + "; key-value-set="
        + keys_with_value
        + "; added-kids="
        + (",".join(added_keys) or "-")
        + "; key-source="
        + (key_source or "-")
        + "; notes="
        + str(len(playready_notes))
        + "\n"
    )
    job.detail = key_message.strip()
    job.append_log(key_message)
    job.output.put(("log", key_message))
    for note in playready_notes:
        message = f"[webserver] {note}\n"
        job.detail = message.strip()
        job.append_log(message)
        job.output.put(("log", message))
    if not queue:
        job.launch()
    elif probe_now:
        if has_option(argv, {"--list"}):
            # --list probe draait direct in de achtergrond (niet-blocking),
            # zodat de tracklijst meteen beschikbaar is voor stream-edit.
            threading.Thread(
                target=job.run_probe, daemon=True, name=f"job-{job.id}-probe"
            ).start()
        else:
            job.run_probe()
    return job


def sole_available_selector(job, kind):
    tracks = [
        str(item.get("track") or "").strip()
        for item in (getattr(job.streams, "available", {}).get(kind) or [])
        if isinstance(item, dict) and str(item.get("track") or "").strip()
    ]
    tracks = [value for value in dict.fromkeys(tracks) if value]
    if len(tracks) == 1:
        return selector_for_tracks(tracks)
    return None


def requeue_without_stream_selectors(job):
    if getattr(job, "auto_selection_retry", False) or not stream_selectors(job.argv):
        return None
    selectors = {}
    audio_selector = str(stream_selectors(job.argv).get("audio") or "").strip()
    missing_audio = bool(
        getattr(job, "selected_streams_seen", False)
        and audio_selector
        and audio_selector.lower() != "all"
        and not getattr(job.streams, "audio", [])
    )
    if missing_audio:
        sole = sole_available_selector(job, "audio")
        if sole:
            selectors["audio"] = sole
    try:
        command = rewrite_stream_selectors(job.command, selectors)
        argv = parse_command(command, title_override=job.title_override)
    except ValueError:
        return None
    retried = enqueue_job(
        command,
        argv,
        queue=True,
        title_override=job.title_override,
        probe_now=not selectors,
        license_auth=getattr(job, "license_auth", None),
    )
    if retried is not None:
        retried.auto_selection_retry = True
        if selectors:
            retried.detail = "Geen audiomatch; enige beschikbare audiotrack automatisch geselecteerd."
        else:
            retried.detail = "Geen match voor de gekozen streams; kies streams in de wachtrij."
    return retried


def enqueue_youtube_job(
    url,
    title=None,
    quality="best",
    audio="best",
    subtitles="none",
    subtitle_langs=DEFAULT_YOUTUBE_SUBTITLE_LANGS,
    container="mkv",
    queue=None,
    cookies_text=None,
):
    cookies_file = save_uploaded_youtube_cookies(cookies_text)
    try:
        data = build_youtube_job(
            url,
            title=title,
            quality=quality,
            audio=audio,
            subtitles=subtitles,
            subtitle_langs=subtitle_langs,
            container=container,
            cookies_file=cookies_file,
        )
    except Exception:
        remove_youtube_cookies_file(cookies_file)
        raise
    if queue is None:
        queue = not bool(load_settings().get("auto_start", True))
    with _jobs_lock:
        if not queue:
            active = running_count("youtube")
            if active >= MAX_CONCURRENT:
                remove_youtube_cookies_file(cookies_file)
                return None
        try:
            job = YoutubeJob(
                data["url"],
                data["argv"],
                data["title"],
                data["options"],
                data["save_dir"],
                data["save_name"],
                data["folder_name"],
                cookies_file=cookies_file,
            )
        except Exception:
            remove_youtube_cookies_file(cookies_file)
            raise
        if not queue:
            job.status = "running"
            job.phase = "initialiseren"
        _jobs[job.id] = job
    try:
        write_archived_info(job)
    except Exception:
        pass
    if not queue:
        job.launch()
    return job


@app.post("/api/jobs")
def create_job():
    data = request.get_json(silent=True) or {}
    command = str(data.get("command", ""))
    queue = data.get("queue")
    queue_value = None if queue is None else bool(queue)
    if is_unshackle_command(command):
        try:
            options = parse_unshackle_command(command)
            job = enqueue_unshackle_job(queue=queue_value, **options)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if job is None:
            return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
        return jsonify(job.info()), 201

    title_override = title_from_meta(data.get("meta"))
    try:
        argv = parse_command(command, title_override=title_override)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    job = enqueue_job(
        command,
        argv,
        queue=None if queue is None else bool(queue),
        title_override=title_override,
        license_auth=normalize_license_auth(data.get("license_auth")),
    )
    if job is None:
        return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
    return jsonify(job.info()), 201


@app.post("/api/unshackle/jobs")
def create_unshackle_job():
    data = request.get_json(silent=True) or {}
    try:
        job = enqueue_unshackle_job(
            data.get("service", "NF"),
            data.get("title") or data.get("id"),
            remote=None if data.get("remote") is None else bool(data.get("remote")),
            local_proxy=None
            if data.get("local_proxy") is None
            else bool(data.get("local_proxy")),
            queue=None if data.get("queue") is None else bool(data.get("queue")),
            wanted=data.get("wanted") or data.get("episode"),
            audio_langs=data.get("audio_langs") or data.get("al"),
            subtitle_langs=data.get("subtitle_langs") or data.get("sl"),
            quality=data.get("quality") or data.get("q"),
            video_bitrate=data.get("video_bitrate") or data.get("v"),
            display_title=data.get("display_title") or data.get("name"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if job is None:
        return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
    return jsonify(job.info()), 201


@app.post("/api/youtube/jobs")
def create_youtube_job():
    data = request.get_json(silent=True) or {}
    try:
        job = enqueue_youtube_job(
            data.get("url"),
            title=data.get("title"),
            quality=data.get("quality", "best"),
            audio=data.get("audio", "best"),
            subtitles=data.get("subtitles", "none"),
            subtitle_langs=data.get("subtitle_langs", DEFAULT_YOUTUBE_SUBTITLE_LANGS),
            container=data.get("container", "mkv"),
            queue=None if data.get("queue") is None else bool(data.get("queue")),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if job is None:
        return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
    return jsonify(job.info()), 201


@app.get("/api/youtube/info")
def youtube_info():
    try:
        url = normalize_youtube_url(request.args.get("url"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(
        {
            "url": url,
            "video_id": youtube_video_id(url),
            "title": youtube_oembed_title(url),
        }
    )


def save_extension_cookies(service, text):
    service = str(service or "").strip().upper()
    if service not in UNSHACKLE_COOKIE_SERVICES:
        raise ValueError("Ongeldige cookie-service")
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        raise ValueError("Geen cookies ontvangen")
    encoded = raw.encode("utf-8")
    if len(encoded) > EXT_COOKIE_MAX_BYTES:
        raise ValueError("Cookies te groot")
    count = 0
    lines = ["# Netscape HTTP Cookie File"]
    for line in raw.split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 7:
            raise ValueError("Ongeldig cookie-formaat")
        domain, flag, path, secure, expiry, name, value = fields
        if not domain or not name or not re.fullmatch(r"\d+", expiry):
            raise ValueError("Ongeldige cookie-regel")
        lines.append("\t".join(fields))
        count += 1
    if not count:
        raise ValueError("Geen cookies ontvangen")
    base = UNSHACKLE_COOKIES_DIR.resolve()
    target_dir = (base / service).resolve()
    if target_dir.parent != base:
        raise ValueError("Ongeldig cookie-pad")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "default.txt"
    fd, temp = tempfile.mkstemp(prefix=".cookies-", suffix=".tmp", dir=str(target_dir))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines) + "\n")
        os.chmod(temp, 0o644)
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    # Backup the original cookies into default.orig.txt, so they can be restored
    # before each unshackle job launch to prevent "Invalid device state for renewal".
    orig = target_dir / "default.orig.txt"
    with open(orig, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return target, count


def restore_extension_cookies(service):
    """Restore the original extension cookies into the service cookie file.

    After unshackle overwrites ``Cookies/<SERVICE>/default.txt`` with rotated session
    cookies, this restores the user-supplied cookies from ``default.orig.txt`` so that
    every job launch sees the same device state Netflix expects.
    """
    service = str(service or "").strip().upper()
    if service not in UNSHACKLE_COOKIE_SERVICES:
        return
    base = UNSHACKLE_COOKIES_DIR.resolve()
    target_dir = base / service
    orig_path = target_dir / "default.orig.txt"
    dest_path = target_dir / "default.txt"
    if not orig_path.exists():
        return
    try:
        shutil.copy2(orig_path, dest_path)
    except OSError:
        pass


@app.post("/api/extension/cookies")
def extension_cookies():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token", ""))
    if not EXT_TOKEN or token != EXT_TOKEN:
        return jsonify({"error": "Ongeldige token"}), 401
    try:
        path, count = save_extension_cookies(data.get("service"), data.get("cookies"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except OSError as exc:
        return jsonify({"error": f"Opslaan mislukt: {exc}"}), 500
    return jsonify({"ok": True, "path": str(path), "count": count})


@app.post("/api/extension/submit")
def extension_submit():
    data = request.get_json(silent=True) or {}
    token = str(data.get("token", ""))
    if not EXT_TOKEN or token != EXT_TOKEN:
        return jsonify({"error": "Ongeldige token"}), 401

    if str(data.get("kind", "")).lower() == "unshackle":
        unshackle = data.get("unshackle") if isinstance(data.get("unshackle"), dict) else data
        try:
            # Full meta (including year) wins over the extension's short display_title.
            meta_title = display_title_from_meta(data.get("meta"))
            job = enqueue_unshackle_job(
                unshackle.get("service") or "NF",
                unshackle.get("title") or unshackle.get("id"),
                remote=unshackle.get("remote"),
                local_proxy=unshackle.get("local_proxy"),
                queue=None if data.get("queue") is None else bool(data.get("queue")),
                wanted=unshackle.get("wanted") or unshackle.get("episode"),
                audio_langs=unshackle.get("audio_langs") or unshackle.get("al"),
                subtitle_langs=unshackle.get("subtitle_langs") or unshackle.get("sl"),
                quality=unshackle.get("quality") or unshackle.get("q"),
                video_bitrate=unshackle.get("video_bitrate") or unshackle.get("v"),
                display_title=meta_title or unshackle.get("display_title") or "",
                play_config=data.get("play_config"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if job is None:
            return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
        return jsonify({"ok": True, "id": job.id, "kind": "unshackle"}), 201

    if str(data.get("kind", "")).lower() == "youtube":
        youtube = data.get("youtube") if isinstance(data.get("youtube"), dict) else data
        try:
            job = enqueue_youtube_job(
                youtube.get("url"),
                title=youtube.get("title") or title_from_meta(data.get("meta")),
                quality=youtube.get("quality", "best"),
                audio=youtube.get("audio", "best"),
                subtitles=youtube.get("subtitles", "none"),
                subtitle_langs=youtube.get(
                    "subtitle_langs", DEFAULT_YOUTUBE_SUBTITLE_LANGS
                ),
                container=youtube.get("container", "mkv"),
                queue=None
                if data.get("queue") is None
                else bool(data.get("queue")),
                cookies_text=youtube.get("cookies"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if job is None:
            return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
        return jsonify({"ok": True, "id": job.id, "kind": "youtube"}), 201

    command = str(data.get("command", ""))
    title_override = title_from_meta(data.get("meta"))
    try:
        argv = parse_command(command, title_override=title_override)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    queue = data.get("queue")
    job = enqueue_job(
        command,
        argv,
        queue=None if queue is None else bool(queue),
        title_override=title_override,
        license_auth=normalize_license_auth(data.get("license_auth")),
    )
    if job is None:
        return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
    return jsonify({"ok": True, "id": job.id}), 201


def all_job_infos():
    with _jobs_lock:
        items = [job.info() for job in _jobs.values()]
    seen = {item.get("id") for item in items}
    for path in LOG_DIR.glob("*.json"):
        info = read_archived_info(job_id_from_log_name(path.name))
        if info and info.get("id") not in seen:
            items.append(info)
            seen.add(info.get("id"))
    return items


@app.get("/api/jobs")
def list_jobs():
    items = all_job_infos()
    items.sort(key=lambda item: item.get("created", 0), reverse=True)
    return jsonify(items)


@app.delete("/api/jobs")
def clear_jobs():
    global _jobs
    with _jobs_lock:
        running_ids = {
            job_id
            for job_id, job in _jobs.items()
            if job.status in ("running", "queued", "needs_selection")
        }
        _jobs = {
            job_id: job
            for job_id, job in _jobs.items()
            if job.status in ("running", "queued", "needs_selection")
        }
        stale_paths = [
            path
            for pattern in ("*.log", "*.json")
            for path in LOG_DIR.glob(pattern)
            if job_id_from_log_name(path.name) not in running_ids
        ]
    for path in stale_paths:
        try:
            path.unlink()
        except OSError:
            pass
    return jsonify({"ok": True})


def job_output_details(job=None, info=None):
    save_dir = getattr(job, "save_dir", None) if job is not None else None
    save_name = getattr(job, "save_name", None) if job is not None else None
    command = getattr(job, "command", "") if job is not None else ""
    if info:
        save_dir = save_dir or info.get("save_dir")
        save_name = save_name or info.get("save_name")
        command = command or info.get("command", "")
    try:
        argv = shlex.split(command or "")
    except ValueError:
        argv = []
    save_dir = save_dir or option_value(argv, "--save-dir")
    save_name = save_name or option_value(argv, "--save-name")
    if not save_name:
        template = option_value(argv, "--output")
        if template:
            template = template.replace("%%", "%")
            suffix = ".%(ext)s"
            if template.endswith(suffix):
                template = template[: -len(suffix)]
            output = Path(template)
            save_dir = save_dir or str(output.parent)
            save_name = output.name
    return save_dir, save_name


NDL_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def ndl_safe_file_name(value):
    return NDL_INVALID_FILENAME_CHARS.sub("_", str(value or "")).strip(".")


def job_cleanup_names(job=None, info=None, save_dir=None, save_name=None):
    values = []
    if job is not None:
        values.extend(
            [
                getattr(job, "save_name", None),
                getattr(job, "title_override", None),
                getattr(job, "folder_name", None),
            ]
        )
    if info:
        values.extend(
            [
                info.get("save_name"),
                info.get("title_override"),
                info.get("folder_name"),
            ]
        )
    values.append(save_name)
    if save_dir:
        try:
            save_dir_path = Path(save_dir).resolve()
            if save_dir_path != DOWNLOAD_DIR:
                values.append(save_dir_path.name)
        except (OSError, TypeError, ValueError):
            pass
    names = set()
    for value in values:
        text = str(value or "").strip()
        if not text or "/" in text or "\\" in text:
            continue
        for candidate in (text, ndl_safe_file_name(text)):
            if not candidate or candidate in (".", ".."):
                continue
            try:
                if Path(candidate).name != candidate:
                    continue
            except (OSError, ValueError):
                continue
            names.add(candidate)
    return names


def remove_job_temp_directories(save_dir, save_names):
    if isinstance(save_names, str):
        save_names = {save_names}
    try:
        save_dir_path = Path(save_dir).resolve() if save_dir else None
    except (OSError, TypeError, ValueError):
        save_dir_path = None
    roots = [DOWNLOAD_DIR]
    try:
        roots.append(Path(tempfile.gettempdir()).resolve())
    except OSError:
        pass
    seen = set()
    for root in roots:
        if root in seen:
            continue
        seen.add(root)
        for name in save_names:
            try:
                target = (root / name).resolve()
            except (OSError, TypeError, ValueError):
                continue
            if target == root or target == DOWNLOAD_DIR or root not in target.parents:
                continue
            if target.is_dir():
                if save_dir_path and target == save_dir_path:
                    try:
                        has_media = any(
                            path.is_file()
                            and path.suffix.lower() in YOUTUBE_MEDIA_SUFFIXES
                            for path in target.rglob("*")
                        )
                    except OSError:
                        has_media = True
                    if has_media:
                        continue
                shutil.rmtree(target, ignore_errors=True)
            elif target.is_file():
                try:
                    target.unlink()
                except OSError:
                    pass


def remove_partial_download_files(save_dir, save_names):
    if not save_dir:
        return
    try:
        directory = Path(save_dir)
    except (OSError, TypeError, ValueError):
        return
    if not directory.is_dir():
        return
    if isinstance(save_names, str):
        save_names = {save_names}
    prefixes = [
        (str(name).strip() + ".").lower()
        for name in save_names
        if str(name or "").strip()
    ]
    if not prefixes:
        return
    for path in directory.iterdir():
        try:
            if not path.is_file():
                continue
            name = path.name.lower()
            if not any(name.startswith(prefix) for prefix in prefixes):
                continue
            if (
                name.endswith((".part", ".ytdl", ".temp", ".tmp"))
                or ".part-frag" in name
                or ".temp." in name
            ):
                path.unlink()
        except OSError:
            continue


def remove_empty_job_directory(save_dir):
    if not save_dir:
        return
    try:
        directory = Path(save_dir)
    except (OSError, TypeError, ValueError):
        return
    if directory == DOWNLOAD_DIR or DOWNLOAD_DIR not in directory.parents:
        return
    try:
        directory.rmdir()
    except OSError:
        pass


def cleanup_job_artifacts(job_id, job=None):
    info = read_archived_info(job_id) if job is None else None
    save_dir, save_name = job_output_details(job=job, info=info)
    names = job_cleanup_names(
        job=job, info=info, save_dir=save_dir, save_name=save_name
    )
    remove_job_temp_directories(save_dir, names)
    remove_partial_download_files(save_dir, names)
    remove_empty_job_directory(save_dir)


@app.delete("/api/jobs/<job_id>")
def delete_job(job_id):
    if not valid_job_id(job_id):
        abort(404)
    with _jobs_lock:
        job = _jobs.get(job_id)
        if job is not None and job.status == "running":
            return jsonify({"error": "Actieve taak kan niet worden verwijderd"}), 409
        if job is not None:
            job.close_log()
            cleanup = getattr(job, "cleanup_cookies_file", None)
            if cleanup:
                cleanup()
            del _jobs[job_id]
    cleanup_job_artifacts(job_id, job)
    for path in (job_log_paths(job_id) + [find_metadata_file(job_id)]):
        try:
            path.unlink()
        except OSError:
            pass
    return jsonify({"ok": True})


@app.get("/api/jobs/<job_id>")
def job_detail(job_id):
    return jsonify(get_job(job_id).info())


@app.get("/api/jobs/<job_id>/log")
def job_log_text(job_id):
    if not valid_job_id(job_id):
        abort(404)
    job = _jobs.get(job_id)
    info = None
    if job is not None:
        info = job.info()
    else:
        archived = read_archived_info(job_id)
        if archived is not None:
            info = ArchivedJob(archived).info()
    text = ""
    path = find_log_file(job_id)
    if path.is_file():
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            text = ""
    if info is None and not text:
        abort(404)
    if info is None:
        info = {"id": job_id, "status": "unknown", "archived": True}
    return jsonify({"log": text, "info": info})


@app.get("/api/jobs/<job_id>/stream")
def job_stream(job_id):
    if not valid_job_id(job_id):
        abort(404)
    job = _jobs.get(job_id)
    archived = None
    if job is None:
        archived_info = read_archived_info(job_id)
        if archived_info is not None:
            archived = ArchivedJob(archived_info)
        elif find_log_file(job_id).is_file():
            archived = ArchivedJob({"id": job_id, "status": "unknown", "archived": True})
        else:
            abort(404)
    elif job.status in ("done", "failed", "cancelled"):
        archived = ArchivedJob(job.info())

    def generate():
        if archived is not None:
            path = find_log_file(job_id)
            if path.is_file():
                try:
                    with path.open("r", encoding="utf-8", errors="replace") as handle:
                        for line in handle:
                            yield "data: " + json.dumps({"line": line}, ensure_ascii=False) + "\n\n"
                except OSError:
                    pass
            yield "event: status\ndata: " + json.dumps(archived.info(), ensure_ascii=False) + "\n\n"
            yield "event: end\ndata: " + json.dumps(archived.info(), ensure_ascii=False) + "\n\n"
            return
        while True:
            try:
                kind, payload = job.output.get(timeout=10)
            except queue.Empty:
                if job.status != "running":
                    break
                yield ": ping\n\n"
                continue
            if kind == "end":
                break
            if kind == "status":
                yield "event: status\ndata: " + json.dumps(payload, ensure_ascii=False) + "\n\n"
                continue
            yield "data: " + json.dumps({"line": payload}, ensure_ascii=False) + "\n\n"
        yield "event: end\ndata: " + json.dumps(job.info(), ensure_ascii=False) + "\n\n"

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def start_queued_job(job):
    kind = job_kind(job)
    with _queue_pump_lock:
        with _jobs_lock:
            if running_count(kind) >= MAX_CONCURRENT:
                _queue_pump_active[kind] = True
                return 0
            if job.status != "queued":
                return 0
            job.status = "running"
            job.phase = "initialiseren"
    restore_extension_cookies(getattr(job, "unshackle", {}).get("service", "NF"))
    job.launch()
    return 1


def pump_queue_once(kind="ndl"):
    kind = kind if kind in _queue_pump_active else "ndl"
    to_start = []
    with _queue_pump_lock:
        if not _queue_pump_active.get(kind, False):
            with _jobs_lock:
                remaining = queued_count(kind)
            return 0, remaining
        with _jobs_lock:
            capacity = MAX_CONCURRENT - running_count(kind)
            if capacity > 0:
                for job in _jobs.values():
                    if capacity <= 0:
                        break
                    if job_kind(job) != kind or job.status not in ("queued", "needs_selection"):
                        continue
                    if (
                        job.status == "needs_selection"
                        and getattr(job, "auto_selection_retry", False)
                    ):
                        continue
                    if is_probe_job(job):
                        # --list / --skip-dl worden al als probe gelanceerd;
                        # pump_queue_once slaat ze over (dubbele lancering voorkomen).
                        continue
                    job.needs_stream_selection = False
                    job.status = "running"
                    job.phase = "initialiseren"
                    restore_extension_cookies(getattr(job, "unshackle", {}).get("service", "NF"))
                    prepare_real_download(job)
                    capacity -= 1
                    to_start.append(job)
            remaining = queued_count(kind)
            if remaining == 0:
                _queue_pump_active[kind] = False
    for job in to_start:
        job.launch()
    return len(to_start), remaining


def activate_queue(kind):
    kind = kind if kind in _queue_pump_active else "ndl"
    with _queue_pump_lock:
        _queue_pump_active[kind] = True
    return pump_queue_once(kind)


def start_queue_for(kind):
    started, remaining = activate_queue(kind)
    return jsonify({"started": started, "remaining": remaining})


@app.post("/api/jobs/queue/start")
def start_queue():
    return start_queue_for("ndl")


@app.post("/api/youtube/jobs/queue/start")
def start_youtube_queue():
    return start_queue_for("youtube")


@app.post("/api/jobs/<job_id>/streams")
def update_job_streams(job_id):
    job = get_live_job(job_id)
    if getattr(job, "kind", "ndl") == "youtube":
        return jsonify({"error": "VideoHub-taken hebben geen streamselectie"}), 400
    data = request.get_json(silent=True) or {}
    try:
        if getattr(job, "engine", None) == "unshackle":
            return jsonify(job.update_unshackle_streams(data))
        if isinstance(data.get("tracks"), dict):
            selectors = {
                kind: selector_for_tracks(data["tracks"][kind])
                for kind in STREAM_OPTIONS
                if kind in data["tracks"]
            }
        else:
            selectors = {kind: data[kind] for kind in STREAM_OPTIONS if kind in data}
        overrides = data.get("selectors")
        if isinstance(overrides, dict):
            for kind, value in overrides.items():
                if kind in STREAM_OPTIONS and str(value).strip():
                    selectors[kind] = value
        external_subtitles = data.get("external_subtitles")
        if external_subtitles is not None:
            if not isinstance(external_subtitles, list):
                return jsonify({"error": "Ongeldige ondertitelselectie"}), 400
            external_subtitles = [
                str(value).strip()
                for value in external_subtitles
                if str(value).strip()
            ]
        if not selectors and external_subtitles is not None:
            selectors = stream_selectors(job.argv)
        if not selectors:
            return jsonify({"error": "Geen streamselecties opgegeven"}), 400
        info = job.update_streams(
            selectors, external_subtitles=external_subtitles
        )
        return jsonify(info)
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 409
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/jobs/<job_id>/more-streams")
def more_job_streams(job_id):
    job = get_live_job(job_id)
    if getattr(job, "engine", None) != "unshackle":
        return jsonify({"error": "Meer streams is alleen voor unshackle-taken"}), 400
    if job.status == "running":
        return jsonify({"error": "Taak is bezig"}), 409
    try:
        argv = unshackle_probe_command(
            shlex.split(job.command or shlex.join(job.argv)), "--list"
        )
    except ValueError:
        return jsonify({"error": "Ongeldig commando"}), 400
    with _jobs_lock:
        job.argv = argv
        job.command = shlex.join(argv)
        job.list_mode = True
        job.skip_dl_mode = False
        job.needs_stream_selection = True
        job.status = "queued"
        job.phase = "streams controleren"
        job.progress = None
        job.detail = ""
        job.selected_streams_seen = False
        job.no_matched_streams = False
        job.finished = None
        job.clear_progress_state()
        job.streams = StreamCollector()
        job.list_track_map = {}
        job._unshackle_branch_map = {}
        job._unshackle_group = None
        job._unshackle_current = None
        job._unshackle_items = {}
    threading.Thread(
        target=job.run_probe, daemon=True, name=f"job-{job.id}-probe"
    ).start()
    return jsonify(job.info())


@app.post("/api/jobs/<job_id>/youtube")
def update_youtube_job(job_id):
    job = get_live_job(job_id)
    if job_kind(job) != "youtube":
        return jsonify({"error": "Taak is geen VideoHub-download"}), 400
    data = request.get_json(silent=True) or {}
    try:
        info = job.update_options(
            title=data.get("title"),
            quality=data.get("quality", "best"),
            audio=data.get("audio", "best"),
            subtitles=data.get("subtitles", "none"),
            subtitle_langs=data.get("subtitle_langs", DEFAULT_YOUTUBE_SUBTITLE_LANGS),
            container=data.get("container", "mkv"),
        )
        return jsonify(info)
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 409
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/jobs/<job_id>/retry")
def retry_job(job_id):
    job = get_job(job_id)
    if job.status not in ("failed", "interrupted"):
        return jsonify({"error": "Alleen gefaalde taken kunnen opnieuw"}), 409
    info = job.info()
    if info.get("engine") == "unshackle":
        unshackle = info.get("unshackle") or {}
        try:
            retried = enqueue_unshackle_job(
                unshackle.get("service", "NF"),
                unshackle.get("title"),
                remote=unshackle.get("remote"),
                local_proxy=unshackle.get("local_proxy"),
                queue=True,
                wanted=unshackle.get("wanted"),
                audio_langs=unshackle.get("audio_langs"),
                subtitle_langs=unshackle.get("subtitle_langs"),
                quality=unshackle.get("quality"),
                video_bitrate=unshackle.get("video_bitrate"),
                display_title=unshackle.get("display_title"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if retried is None:
            return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
        activate_queue(job_kind(retried))
        return jsonify(retried.info()), 201
    if info.get("kind") == "youtube":
        youtube = info.get("youtube") or {}
        try:
            retried = enqueue_youtube_job(
                info.get("url"),
                title=info.get("title_override") or info.get("title"),
                quality=youtube.get("quality", "best"),
                audio=youtube.get("audio", "best"),
                subtitles=youtube.get("subtitles", "none"),
                subtitle_langs=youtube.get(
                    "subtitle_langs", DEFAULT_YOUTUBE_SUBTITLE_LANGS
                ),
                container=youtube.get("container", "mkv"),
                queue=True,
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if retried is None:
            return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
        activate_queue(job_kind(retried))
        return jsonify(retried.info()), 201
    try:
        argv = parse_command(job.command, title_override=job.title_override)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    retried = enqueue_job(
        job.command,
        argv,
        queue=True,
        title_override=job.title_override,
        probe_now=False,
    )
    if retried is None:
        return jsonify({"error": f"Maximaal {MAX_CONCURRENT} gelijktijdige taken"}), 429
    activate_queue(job_kind(retried))
    return jsonify(retried.info()), 201


@app.post("/api/jobs/<job_id>/cancel")
def cancel_job(job_id):
    job = get_job(job_id)
    if isinstance(job, ArchivedJob) or not job.cancel():
        return jsonify({"error": "Taak is al klaar"}), 409
    return jsonify(job.info())


def youtube_output_keys():
    keys = []
    for info in all_job_infos():
        if str(info.get("kind") or "ndl").lower() != "youtube":
            continue
        if info.get("status") in ("queued", "needs_selection"):
            continue
        save_dir = info.get("save_dir")
        save_name = info.get("save_name")
        if not save_dir or not save_name:
            try:
                argv = shlex.split(info.get("command") or "")
            except ValueError:
                argv = []
            template = option_value(argv, "--output")
            if not template:
                continue
            template = template.replace("%%", "%")
            suffix = ".%(ext)s"
            if template.endswith(suffix):
                template = template[: -len(suffix)]
            output = Path(template)
            save_dir = str(output.parent)
            save_name = output.name
        try:
            directory = Path(save_dir).resolve()
        except (OSError, TypeError, ValueError):
            continue
        if save_name:
            keys.append((directory, str(save_name)))
    return keys


def download_file_kind(path, youtube_keys):
    try:
        directory = path.parent.resolve()
    except OSError:
        return "ndl"
    for target_dir, save_name in youtube_keys:
        if directory == target_dir and (
            path.name == save_name or path.name.startswith(save_name + ".")
        ):
            return "youtube"
    return "ndl"


@app.get("/api/files")
def list_files():
    files = []
    youtube_keys = youtube_output_keys()
    for root, dirs, filenames in os.walk(DOWNLOAD_DIR):
        dirs[:] = [d for d in dirs if d not in HIDDEN_DIRS and not d.startswith(".")]
        for filename in filenames:
            if filename.startswith(".") or Path(filename).suffix.lower() not in YOUTUBE_MEDIA_SUFFIXES:
                continue
            path = Path(root) / filename
            try:
                stat = path.stat()
            except OSError:
                continue
            files.append(
                {
                    "name": path.relative_to(DOWNLOAD_DIR).as_posix(),
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                    "kind": download_file_kind(path, youtube_keys),
                }
            )
    files.sort(key=lambda item: item["modified"], reverse=True)
    return jsonify(files)


@app.get("/api/files/<path:name>")
def download_file(name):
    target = resolve_file(name)
    if target is None:
        abort(404)
    return send_file(target, as_attachment=True, download_name=target.name)


@app.delete("/api/files/<path:name>")
def delete_file(name):
    target = resolve_file(name)
    if target is None:
        abort(404)
    target.unlink()
    return jsonify({"ok": True})


if __name__ == "__main__":
    from waitress import serve

    serve(app, host="0.0.0.0", port=PORT, threads=16)
def restore_queued_jobs():
    try:
        paths = list(LOG_DIR.glob("*.json"))
    except Exception:
        return
    for path in paths:
        job_id = job_id_from_log_name(path.name)
        if not valid_job_id(job_id):
            continue
        info = read_archived_info(job_id)
        if not isinstance(info, dict) or info.get("status") != "queued":
            continue
        try:
            if info.get("engine") == "unshackle" or info.get("unshackle"):
                unshackle = info.get("unshackle") or {}
                retried = enqueue_unshackle_job(
                    unshackle.get("service", "NF"),
                    unshackle.get("title"),
                    remote=unshackle.get("remote"),
                    local_proxy=unshackle.get("local_proxy"),
                    queue=True,
                    wanted=unshackle.get("wanted"),
                    audio_langs=unshackle.get("audio_langs"),
                    subtitle_langs=unshackle.get("subtitle_langs"),
                    quality=unshackle.get("quality"),
                    video_bitrate=unshackle.get("video_bitrate"),
                    display_title=unshackle.get("display_title"),
                )
            elif info.get("youtube") or info.get("kind") == "youtube":
                youtube = info.get("youtube") or {}
                retried = enqueue_youtube_job(
                    info.get("url"),
                    title=info.get("title_override") or info.get("title"),
                    quality=youtube.get("quality", "best"),
                    audio=youtube.get("audio", "best"),
                    subtitles=youtube.get("subtitles", "none"),
                    subtitle_langs=youtube.get("subtitle_langs", DEFAULT_YOUTUBE_SUBTITLE_LANGS),
                    queue=True,
                )
            else:
                command = info.get("command")
                argv = shlex.split(command or "")
                retried = enqueue_job(
                    command,
                    argv,
                    queue=True,
                    title_override=info.get("title_override") or info.get("title"),
                )
            if retried is not None:
                try:
                    find_metadata_file(job_id).unlink()
                except OSError:
                    pass
        except Exception:
            continue


try:
    restore_queued_jobs()
except Exception:
    pass
