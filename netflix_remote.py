"""Netflix key resolution through a remote unshackle server's server_cdm API."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import threading
import time
import uuid
import zlib
from pathlib import Path
from typing import Any

import aiohttp
import requests

DEFAULT_REMOTE_URL = "https://services-eu.unshackle.dev"
REMOTE_CONFIG = Path("/unshackle/unshackle.yaml")
REMOTE_COOKIES = Path("/unshackle/Cookies/NF/default.txt")
REMOTE_CACHE = Path("/unshackle/Cache/NF")
TEXT_CACHE_LIMIT = 4 * 1024 * 1024
COMPRESS_MIN_BYTES = 4096
AUTH_TIMEOUT = 60.0
CHANNEL_TIMEOUT = 12.0


def _remote_settings():
    url = os.environ.get("NETFLIX_REMOTE_URL", "").strip() or DEFAULT_REMOTE_URL
    key = os.environ.get("NETFLIX_REMOTE_API_KEY", "").strip()
    username = os.environ.get("NETFLIX_REMOTE_USER", "").strip()
    password = os.environ.get("NETFLIX_REMOTE_PASS", "").strip()
    try:
        text = REMOTE_CONFIG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    if not key:
        section = re.search(r"^\s*remote_services:\s*$([\s\S]*?)(?=^\S|\Z)", text, re.M)
        block = section.group(1) if section else ""
        for entry in re.split(r"^\s{2,4}[A-Za-z0-9_-]+:\s*$", block, flags=re.M):
            if "server_cdm: true" not in entry:
                continue
            found_url = re.search(r"^\s*url:\s*['\"]?([^\s'\"]+)", entry, re.M)
            found_key = re.search(r"^\s*api_key:\s*['\"]?([^\s'\"]+)", entry, re.M)
            if found_url:
                url = found_url.group(1).strip()
            if found_key:
                key = found_key.group(1).strip()
            break
    if not username or not password:
        cred = re.search(
            r"^\s*credentials:\s*$([\s\S]*?)(?=^\S|\Z)", text, re.M
        )
        if cred:
            nf = re.search(r"^\s+NF:\s*([^:\s]+):([^\s#]+)", cred.group(1), re.M)
            if nf:
                username = username or nf.group(1).strip()
                password = password or nf.group(2).strip()
    return url.rstrip("/"), key, username, password


def _cookie_payload():
    try:
        raw = REMOTE_COOKIES.read_bytes()
    except OSError:
        return ""
    if not raw.strip():
        return ""
    return base64.b64encode(zlib.compress(raw, 6)).decode("ascii")


def _cache_payload():
    files = {}
    total = 0
    if not REMOTE_CACHE.is_dir():
        return files
    for path in sorted(REMOTE_CACHE.rglob("*")):
        if not path.is_file():
            continue
        try:
            body = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        size = len(body.encode("utf-8"))
        if total + size > TEXT_CACHE_LIMIT:
            break
        total += size
        files[path.relative_to(REMOTE_CACHE).as_posix()] = body
    return files


class _RemoteServerCdm:
    def __init__(self, url, api_key):
        self.url = url
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "unshackle/7.2.0"
        for name in ("X-Secret-Key", "X-Api-Key"):
            self.session.headers[name] = api_key
        self.session_id = str(uuid.uuid4())
        self.channel_state = {}
        self._stop = threading.Event()
        self._thread = None

    def _post(self, endpoint, payload):
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        kwargs = {"headers": {"Content-Type": "application/json"}, "timeout": 120}
        if len(raw) >= COMPRESS_MIN_BYTES:
            import brotli

            kwargs["data"] = brotli.compress(raw, quality=4)
            kwargs["headers"]["Content-Encoding"] = "br"
        else:
            kwargs["data"] = raw
        resp = self.session.post(self.url + endpoint, **kwargs)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            raise RuntimeError("Remote server answered with a non-object")
        if data.get("status") == "error":
            raise RuntimeError(str(data.get("message") or data.get("error_code")))
        return data

    def _get(self, endpoint):
        resp = self.session.get(self.url + endpoint, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            raise RuntimeError("Remote server answered with a non-object")
        return data

    def attach_channel(self):
        headers = {
            k: str(v)
            for k, v in self.session.headers.items()
            if k.lower() != "connection"
        }
        target = self.url + "/api/session/" + self.session_id + "/channel"

        def run():
            async def loop():
                async with aiohttp.ClientSession(headers=headers) as client:
                    async with client.ws_connect(target, heartbeat=30) as ws:
                        while not self._stop.is_set():
                            msg = await ws.receive(timeout=5)
                            if msg.type in (
                                aiohttp.WSMsgType.CLOSED,
                                aiohttp.WSMsgType.CLOSE,
                                aiohttp.WSMsgType.ERROR,
                            ):
                                break
                            if msg.type != aiohttp.WSMsgType.TEXT:
                                continue
                            try:
                                event = json.loads(msg.data)
                            except ValueError:
                                continue
                            if not isinstance(event, dict):
                                continue
                            if event.get("type") == "status":
                                self.channel_state["status"] = event.get("status")
                            elif event.get("type") == "log":
                                message = str(event.get("message") or "")
                                if message.startswith("ESN: "):
                                    self.channel_state["esn"] = message[5:].strip()

            try:
                asyncio.run(loop())
            except Exception as exc:
                self.channel_state["channel_error"] = str(exc)

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        deadline = time.monotonic() + CHANNEL_TIMEOUT
        while time.monotonic() < deadline:
            status = self.channel_state.get("status")
            if status == "authenticated":
                return
            if status in ("error", "failed", "expired"):
                raise RuntimeError("Remote session auth status: " + str(status))
            if "channel_error" in self.channel_state:
                raise RuntimeError("Remote channel: " + self.channel_state["channel_error"])
            time.sleep(0.25)
        raise RuntimeError("Remote session channel did not authenticate in time")

    def close(self):
        self._stop.set()
        try:
            self.session.close()
        except Exception:
            pass


def _device_facts(device_path):
    facts = {
        "cdm_type": "widevine",
        "cdm_security_level": 3,
        "cdm_system_id": 8159,
        "cdm_device_type": "ANDROID",
    }
    if not device_path:
        return facts
    try:
        from pywidevine.device import Device

        device = Device.load(device_path)
        facts["cdm_type"] = "widevine"
        facts["cdm_security_level"] = int(device.security_level)
        facts["cdm_system_id"] = int(device.system_id)
        facts["cdm_device_type"] = str(getattr(device.type, "name", device.type)).upper()
    except Exception:
        pass
    return facts


def resolve_remote_netflix_keys(title_id, device_path=""):
    url, api_key, username, password = _remote_settings()
    if not api_key or not username or not password:
        raise RuntimeError("Remote unshackle API key or NF credentials are missing")
    client = _RemoteServerCdm(url, api_key)
    try:
        health = client._get("/api/health")
        if str(health.get("status") or "").lower() != "ok":
            raise RuntimeError("Remote server is not healthy")
        create = {
            "service": "NF",
            "title_id": str(title_id),
            "credentials": {"username": username, "password": password},
            "cookies": _cookie_payload(),
            "cache_text": _cache_payload(),
            "no_proxy": True,
            "client_region": "be",
            "range_": ["SDR"],
            "quality": [720],
            "best_available": True,
            "dl_params": {
                "lang": ["orig"],
                "v_lang": [],
                "a_lang": ["orig", "nl-be", "en", "lol"],
                "s_lang": ["nl", "en"],
                "acodec": [],
                "forced_subs": False,
                "exact_lang": False,
            },
            "service_params": {
                "show_esn": True,
                "profile": "MPL",
                "audio_type": "dub",
                "server_identity": True,
            },
            "plugins": {},
            **_device_facts(device_path),
            "client": {
                "version": "7.2.0",
                "code_hash": "ee7ca3a",
                "platform": "linux",
                "argv": "--remote NF " + str(title_id),
            },
            "session_id": client.session_id,
        }
        created = client._post("/api/session/create", create)
        if not created.get("server_cdm"):
            raise RuntimeError("Remote session did not grant server_cdm")
        client.attach_channel()
        listing = client._get("/api/session/" + client.session_id + "/titles")
        known = {str(t.get("id")) for t in (listing.get("titles") or []) if isinstance(t, dict)}
        if str(title_id) not in known:
            raise RuntimeError("Remote session did not list title " + str(title_id))
        response = client._post(
            "/api/session/" + client.session_id + "/tracks", {"title_id": str(title_id)}
        )
        videos = [
            v
            for v in (response.get("video") or [])
            if isinstance(v, dict) and v.get("drm") and v.get("id")
        ]
        if not videos:
            raise RuntimeError("Remote tracks did not contain DRM video tracks")
        drm_type = str((videos[0].get("drm") or [{}])[0].get("type") or "playready")
        keys = {}
        track_ids = [str(v["id"]) for v in videos]
        for start in range(0, len(track_ids), 8):
            batch = track_ids[start : start + 8]
            license_data = client._post(
                "/api/session/" + client.session_id + "/license",
                {
                    "track_ids": batch,
                    "mode": "server_cdm",
                    "drm_type": drm_type,
                },
            )
            for by_track in (license_data.get("keys") or {}).values():
                if isinstance(by_track, dict):
                    for kid, key in by_track.items():
                        normalized = re.sub(r"[^0-9a-fA-F]", "", str(kid)).lower()
                        if len(normalized) == 32 and re.fullmatch(r"[0-9a-f]{32}", str(key).lower()):
                            keys[normalized] = str(key).lower()
        if not keys:
            raise RuntimeError("Remote server_cdm returned no content keys")
        tracks = []
        for video in videos:
            for entry in video.get("drm") or []:
                if not isinstance(entry, dict):
                    continue
                for kid in entry.get("kids") or []:
                    normalized = re.sub(r"[^0-9a-fA-F]", "", str(kid)).lower()
                    if len(normalized) != 32:
                        continue
                    tracks.append(
                        {
                            "kid": normalized,
                            "url": video.get("url") or "",
                            "resH": int(video.get("height") or 0),
                            "resW": int(video.get("width") or 0),
                            "bitrate": int(video.get("bitrate_bps") or 0),
                        }
                    )
        ordered = sorted(
            tracks,
            key=lambda t: (int(t.get("resH") or 0), int(t.get("resW") or 0), int(t.get("bitrate") or 0)),
            reverse=True,
        )
        video_url = ""
        for track in ordered:
            if track["kid"] in keys and track["url"]:
                video_url = track["url"]
                break
        return {
            "failures": [],
            "tracks": tracks,
            "manifest": response,
            "video_url": video_url or str((ordered[0] or {}).get("url") or ""),
            "drm": drm_type,
            "esn": str(client.channel_state.get("esn") or ""),
            "title_id": str(title_id),
            "keys": [{"kid": kid, "key": key} for kid, key in sorted(keys.items())],
            "source": "remote_server_cdm",
        }
    finally:
        client.close()
