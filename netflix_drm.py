import base64
import gzip
import json
import os
import random
import re
import struct
import time
import uuid
import zlib
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from Crypto.Cipher import AES, PKCS1_OAEP
from Crypto.Hash import HMAC, SHA256
from Crypto.PublicKey import RSA
from Crypto.Random import get_random_bytes
from Crypto.Util.Padding import pad, unpad

DEFAULTS = {
    "endpoints": {
        "manifest": "https://www.netflix.com/msl/playapi/cadmium/licensedmanifest/1",
        "license": "https://www.netflix.com/msl/playapi/cadmium/licensedmanifest/1",
        "phone_handshake": "https://android.prod.ftl.netflix.com/nq/androidui/pbo_tokens/~1.0.0/router",
        "phone_playback": "https://android15.prod.ftl.netflix.com/nq/androidui/samurai/~9.0.0/api",
    },
    "configuration": {
        "is_hdcp_engaged": False,
        "supported_hdcp_versions": [],
    },
}


class NetflixResolution(dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.failures = self.setdefault("failures", [])
        self.tracks = self.setdefault("tracks", [])
        self.manifest = self.setdefault("manifest", {})
        self.video_url = self.setdefault("video_url", "")
        self.drm = self.setdefault("drm", "")
        self.esn = self.setdefault("esn", "")
        self.title_id = self.setdefault("title_id", "")

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        self[name] = value


def _safe_b64decode(value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    pad_len = (-len(value)) % 4
    if pad_len:
        value += b"=" * pad_len
    try:
        return base64.urlsafe_b64decode(value)
    except Exception:
        return base64.b64decode(value)


def _b64encode(value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    return base64.b64encode(value).decode("utf-8")


def _load_yaml(path):
    try:
        import yaml
    except Exception:
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _deep_get(data, *keys, default=None):
    cur = data
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _merge_defaults(config):
    merged = json.loads(json.dumps(DEFAULTS))
    if not isinstance(config, dict):
        return merged
    for k, v in config.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v
    return merged


def _load_config(settings_dir):
    path = os.environ.get("NETFLIX_CONFIG")
    if not path and settings_dir:
        candidate = Path(settings_dir) / "netflix.yaml"
        if candidate.exists():
            path = str(candidate)
    if not path:
        return _merge_defaults({})
    try:
        if not Path(path).exists():
            return _merge_defaults({})
    except Exception:
        return _merge_defaults({})
    return _merge_defaults(_load_yaml(path))


def is_netflix_url(value):
    if not isinstance(value, str) or not value:
        return False
    try:
        parsed = urlparse(value)
    except Exception:
        return False
    host = (parsed.hostname or "").lower()
    if host == "netflix.com" or host.endswith(".netflix.com"):
        return True
    return "netflix.com" in value.lower()


def is_netflix_license_url(url):
    if not isinstance(url, str) or not url:
        return False
    lower = url.lower()
    return "netflix.com" in lower and ("msl" in lower or "licensedmanifest" in lower or "license" in lower)


def _extract_id(value):
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        n = str(int(value))
        return n if len(n) >= 6 else ""
    text = str(value)
    patterns = [
        r"(?:^|[^0-9a-zA-Z])Video(?:%3A|:)(\d{6,})",
        r"(?:title|watch|viewable)(?:/|%2F|id=)(\d{6,})",
        r"[?&](?:movieid|titleId|title_id|v)=([0-9]{6,})",
        r"(?:^|[^0-9])([0-9]{8,})(?:[^0-9]|$)",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1)
    return ""


def detect_title_id(*values):
    for value in values:
        if isinstance(value, dict):
            for key in ("title_id", "titleId", "movieid", "movieId", "viewableId", "url", "pageUrl", "itemId"):
                if key in value:
                    found = _extract_id(value.get(key))
                    if found:
                        return found
        found = _extract_id(value)
        if found:
            return found
    return ""


def _parse_cookies(license_auth):
    cookies = {}
    cookie_sources = []
    headers = license_auth.get("headers") if isinstance(license_auth, dict) else getattr(license_auth, "headers", None)
    headers = headers or {}
    if isinstance(headers, dict):
        for k, v in headers.items():
            if str(k).lower() == "cookie" and isinstance(v, str) and v.strip():
                cookie_sources.append(v.strip())
    env_cookies = os.environ.get("NETFLIX_COOKIES")
    if env_cookies:
        cookie_sources.append(env_cookies.strip())
    for source in cookie_sources:
        if not source:
            continue
        if source.startswith("{"):
            try:
                data = json.loads(source)
                if isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, str):
                            cookies[k] = v
                    continue
            except Exception:
                pass
        for part in source.split(";"):
            if "=" not in part:
                continue
            name, value = part.split("=", 1)
            name = name.strip()
            value = value.strip()
            if name:
                cookies[name] = value
    return cookies


def _get_auth_value(license_auth, name):
    if isinstance(license_auth, dict):
        return license_auth.get(name)
    return getattr(license_auth, name, None)


def _pick_header(headers, name):
    if not isinstance(headers, dict):
        return None
    for k, v in headers.items():
        if str(k).lower() == name.lower():
            return v
    return None


def _random_esn(drm):
    suffix = "".join(random.choice("0123456789ABCDEF") for _ in range(30))
    browser = (os.environ.get("NETFLIX_BROWSER") or "chrome").strip().lower()
    if drm == "widevine" and browser != "chromeos":
        return "NFCDIE-03-" + suffix
    return "NFCDCH-02-" + suffix


def _select_drm(device_path, config):
    env = (os.environ.get("NETFLIX_DRM_SYSTEM") or "").strip().lower()
    if env in ("widevine", "playready"):
        return env
    if isinstance(device_path, (str, Path)) and str(device_path).lower().endswith(".prd"):
        return "playready"
    if isinstance(device_path, (str, Path)) and str(device_path).lower().endswith(".wvd"):
        return "widevine"
    cfg = str(_deep_get(config, "drm_system", default="") or "").lower()
    if cfg in ("widevine", "playready"):
        return cfg
    return "widevine"


def _esn_from_mapping_lines(text, stem):
    result = None
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = re.split(r"\s*(?:->|=>|:|=|\t)\s*", line, maxsplit=1)
        if len(parts) != 2:
            continue
        left, right = (part.strip().strip("'\"") for part in parts)
        if re.match(r"^NF[A-Z0-9-]{10,}$", left):
            esn, other = left, right
        else:
            esn, other = right, left
        if not re.match(r"^NF[A-Z0-9-]{10,}$", esn):
            continue
        other_name = other.lower()
        for ext in (".wvd", ".prd", ".json"):
            if other_name.endswith(ext):
                other_name = other_name[: -len(ext)]
                break
        if other_name == stem.lower() or other_name.startswith(stem.lower()):
            result = esn
    return result


def _per_wvd_esn(device_path):
    if not device_path:
        return ""
    path = Path(device_path)
    stem = path.stem
    sidecars = [
        path.with_suffix(".esn"),
        path.with_name(stem + "_esn.txt"),
        path.with_name(stem + ".esn.txt"),
    ]
    mappings = [
        path.parent / "wvd-esp.txt",
        Path("/settings/wvd-esp.txt"),
    ]
    generics = [
        path.parent / "esn.txt",
        Path("/settings/esn.txt"),
        Path("/unshackle/WVDs/esn.txt"),
    ]

    def read_texts(paths):
        seen = set()
        for candidate in paths:
            key = str(candidate).lower()
            if key in seen:
                continue
            seen.add(key)
            try:
                yield candidate.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

    for text in read_texts(sidecars):
        for line in text.splitlines():
            value = line.strip().strip("'\"")
            if re.match(r"^NF[A-Z0-9-]{10,}$", value):
                return value
    for text in read_texts(mappings):
        found = _esn_from_mapping_lines(text, stem)
        if found:
            return found
    for text in read_texts(generics):
        for line in text.splitlines():
            value = line.strip().strip("'\"")
            if re.match(r"^NF[A-Z0-9-]{10,}$", value):
                return value
    return ""


def _browser_esn(value):
    text = str(value or "").strip()
    if not text.startswith("NF"):
        return ""
    return "" if text.startswith(("NFANDROID", "NFPH", "NFCRT", "NFBG")) else text


def _select_esn(drm, config, headers=None, device_path=None):
    env = (os.environ.get("NETFLIX_ESN") or "").strip()
    if env:
        return env
    for name in ("x-netflix-client-ftl-esn", "x-netflix.esn"):
        value = _pick_header(headers, name)
        if isinstance(value, str) and value.strip().startswith("NF"):
            return value.strip()
    per_wvd = _per_wvd_esn(device_path)
    if drm == "widevine":
        # ASYMMETRIC_WRAPPED browser MSL rejects Android-derived ESNs.
        per_wvd = _browser_esn(per_wvd)
    if per_wvd:
        return per_wvd
    if drm == "playready":
        esn = _deep_get(config, "PlayReady_Windows_CDM", "edge", "esn") or config.get("esn")
    else:
        esn = _deep_get(config, "Chrome_CDM", "chrome", "esn") or _deep_get(config, "Chrome_CDM", "chromeos", "esn") or config.get("esn")
        esn = _browser_esn(esn)
    if isinstance(esn, str) and esn.strip():
        return esn.strip()
    return _random_esn(drm)


def _select_challenge(drm, config):
    if drm == "playready":
        for key in ("NETFLIX_PLAYREADY_CHALLENGE", "NETFLIX_CHALLENGE"):
            val = os.environ.get(key)
            if val:
                return val.strip()
        val = _deep_get(config, "PlayReady_Windows_CDM", "edge", "payload_challenge_pr_windows")
        if not val:
            val = _deep_get(config, "PlayReady_Windows_CDM", "edge", "payload_challenge_pr")
        return val or ""
    for key in ("NETFLIX_WIDEVINE_CHALLENGE", "NETFLIX_CHALLENGE"):
        val = os.environ.get(key)
        if val:
            return val.strip()
    browser = os.environ.get("NETFLIX_BROWSER", "chrome").lower()
    val = _deep_get(config, "Chrome_CDM", browser, "payload_challenge")
    if not val:
        val = _deep_get(config, "Chrome_CDM", "chromeos", "payload_challenge")
    return val or ""


def _browser_manifest_mode():
    return (
        os.environ.get("NETFLIX_BROWSER_MODE")
        or os.environ.get("NETFLIX_MANIFEST_MODE")
        or "unshackle"
    ).strip().lower()


def _tv_msl_headers(request_name, referer=None):
    return {
        "User-Agent": (
            "Netflix/2026.1.6.0 "
            "(DEVTYPE=NFANDROID2-PRV-TWILIGHT; "
            "Platform=Android%20Ninja/ninja/13.1.4; "
            "Milo=1.0.6353; build_number=6353; build_sha=6774f443)"
        ),
        "Accept": "*/*",
        "Accept-Encoding": "deflate,gzip",
        "Content-Type": "application/json",
        "Content-Encoding": "msl_v1",
        "X-Gibbon-Cache-Control": "no-cache",
        "X-AllowCompression": "true",
        "X-Client-Request-Id": uuid.uuid4().hex,
        "X-DeviceModel": "Xiaomi_MiTV-AFMU0",
        "x-netflix.client.ftl.esn": (
            "NFANDROID2-PRV-TWILIGHT-XIAOMMITV-AFMU0-36179-"
            "44063A3885C813583A261CB03DCF37D11B0121BDF898116154210C1C502C02EB"
        ),
        "x-netflix.client.nrdjs.version": "v4.4.121-8-g9da807e87",
        "x-netflix.client.netjs.version": "3.0.9",
        "x-netflix.request.expiry.timeout": "12750",
        "X-Netflix.Client.Request.Name": request_name,
        "X-Netflix.Request.NonJson.Headers": "true",
        "X-Netflix.Request.Client.Context": '{"appstate":"foreground","reason":"unknown"}',
        "X-Netflix.request.attempt": "1",
        "Referer": referer or "",
    }


class MSLClient:
    def __init__(self, session, endpoint, sender, rsa_key, mastertoken, encryption_key, sign_key, message_id=None, user_auth=None):
        self.session = session
        self.endpoint = endpoint
        self.sender = sender
        self.rsa_key = rsa_key
        self.mastertoken = mastertoken
        self.encryption_key = encryption_key
        self.sign_key = sign_key
        self.message_id = message_id if message_id is not None else random.randint(0, 2**31 - 1)
        self.sequence_number = self._extract_sequence_number(mastertoken)
        self.user_auth = user_auth

    def _extract_sequence_number(self, mastertoken):
        try:
            tokendata = json.loads(_safe_b64decode(mastertoken.get("tokendata", "")).decode("utf-8"))
            return int(tokendata.get("sequencenumber", 0))
        except Exception:
            return 1

    @staticmethod
    def _gzip(data):
        out = BytesIO()
        with gzip.GzipFile(fileobj=out, mode="w") as fh:
            fh.write(data)
        return base64.b64encode(out.getvalue()).decode("utf-8")

    def _sign(self, text):
        return base64.b64encode(HMAC.new(self.sign_key, text.encode("utf-8"), SHA256).digest()).decode("utf-8")

    def _encrypt(self, plaintext):
        iv = get_random_bytes(16)
        ciphertext = AES.new(self.encryption_key, AES.MODE_CBC, iv).encrypt(pad(plaintext.encode("utf-8"), 16))
        envelope = {
            "ciphertext": _b64encode(ciphertext),
            "keyid": f"{self.sender}_{self.sequence_number}",
            "sha256": "AA==",
            "iv": _b64encode(iv),
        }
        return json.dumps(envelope, separators=(",", ":"))

    def _header(self, is_handshake, keyrequestdata=None):
        header = {
            "sender": self.sender,
            "recipient": "Netflix",
            "renewable": True,
            "messageid": self.message_id,
            "capabilities": {
                "languages": ["en-US"],
                "compressionalgos": ["GZIP"],
                "encoderformats": ["JSON"],
            },
            "handshake": bool(is_handshake),
            "nonreplayable": False,
            "timestamp": int(time.time()),
        }
        if keyrequestdata is not None:
            header["keyrequestdata"] = [keyrequestdata]
        if self.user_auth and not is_handshake:
            if self.user_auth.get("email") and self.user_auth.get("password"):
                header["userauthdata"] = {
                    "scheme": "EMAIL_PASSWORD",
                    "authdata": {
                        "email": self.user_auth.get("email"),
                        "password": self.user_auth.get("password"),
                    },
                }
            else:
                header["userauthdata"] = {
                    "scheme": "NETFLIXID",
                    "authdata": {
                        "netflixid": self.user_auth.get("NetflixId") or self.user_auth.get("netflixid") or "",
                        "securenetflixid": self.user_auth.get("SecureNetflixId") or self.user_auth.get("securenetflixid") or "",
                    },
                }
        return json.dumps(header, separators=(",", ":"))

    @staticmethod
    def _split_json_objects(text):
        objs = []
        depth = 0
        start = None
        in_str = False
        esc = False
        for i, ch in enumerate(text):
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif ch == "}":
                if depth > 0:
                    depth -= 1
                    if depth == 0 and start is not None:
                        objs.append(text[start:i + 1])
                        start = None
        return objs

    @staticmethod
    def _decode_error(errordata):
        try:
            data = json.loads(_safe_b64decode(errordata).decode("utf-8"))
            if isinstance(data, dict):
                for key in ("errormsg", "usermsg", "message"):
                    if data.get(key):
                        return str(data[key])
            return "Netflix MSL request failed"
        except Exception:
            return "Netflix MSL request failed"

    def _decrypt_payloads(self, chunks):
        raw = ""
        for chunk in chunks:
            payload = chunk.get("payload")
            if not payload:
                continue
            try:
                env = json.loads(_safe_b64decode(payload).decode("utf-8"))
                iv = _safe_b64decode(env["iv"])
                ciphertext = _safe_b64decode(env["ciphertext"])
                plaintext = unpad(AES.new(self.encryption_key, AES.MODE_CBC, iv).decrypt(ciphertext), 16)
                payload_json = json.loads(plaintext.decode("utf-8"))
                data = _safe_b64decode(payload_json.get("data", ""))
                if payload_json.get("compressionalgo", "").upper() == "GZIP":
                    data = zlib.decompress(data, 16 + zlib.MAX_WBITS)
                raw += data.decode("utf-8", errors="replace")
            except Exception:
                continue
        if not raw:
            if chunks:
                raise RuntimeError("Netflix MSL payload decryption failed")
            return {}
        try:
            decoded = json.loads(raw)
        except Exception:
            return {}
        if isinstance(decoded, dict) and "error" in decoded:
            err = decoded.get("error") or {}
            if isinstance(err, dict):
                msg = err.get("display") or err.get("detail") or "Netflix MSL request failed"
            else:
                msg = str(err)
            raise RuntimeError(re.sub(r" \(E3-[^)]+\)", "", str(msg)))
        if isinstance(decoded, dict) and "result" in decoded:
            return decoded["result"]
        return decoded

    def _parse_message(self, text):
        payloads = []
        for obj in self._split_json_objects(text):
            try:
                payloads.append(json.loads(obj))
            except Exception:
                continue
        if not payloads:
            raise RuntimeError("Netflix MSL response was not parseable")
        header = payloads[0]
        if "errordata" in header:
            raise RuntimeError(self._decode_error(header["errordata"]))
        payload_data = {}
        if len(payloads) > 1:
            payload_data = self._decrypt_payloads(payloads[1:])
        return header, payload_data

    def send(self, endpoint, params, application_data, headers=None, compress=True):
        self.message_id += 1
        headerdata = self._encrypt(self._header(is_handshake=False))
        header = {
            "headerdata": _b64encode(headerdata.encode("utf-8")),
            "signature": self._sign(headerdata),
            "mastertoken": self.mastertoken,
        }
        payload_obj = {
            "messageid": self.message_id,
            "data": self._gzip(json.dumps(application_data, separators=(",", ":")).encode("utf-8")) if compress else _b64encode(json.dumps(application_data, separators=(",", ":")).encode("utf-8")),
            "sequencenumber": 1,
            "endofmsg": True,
        }
        if compress:
            payload_obj["compressionalgo"] = "GZIP"
        payload_chunk = self._encrypt(json.dumps(payload_obj, separators=(",", ":")))
        message = json.dumps(header, separators=(",", ":")) + json.dumps({
            "payload": _b64encode(payload_chunk.encode("utf-8")),
            "signature": self._sign(payload_chunk),
        }, separators=(",", ":"))
        resp = self.session.post(endpoint, params=params, data=message, headers=headers, timeout=30)
        if resp.status_code >= 400:
            raise RuntimeError(f"Netflix MSL request failed ({resp.status_code})")
        return self._parse_message(resp.text)

    def mint_cookies(self, referer=None):
        payload = {
            "version": 2,
            "common": {
                "sdk": "2026.1.6.0",
                "platform": "2026.1.6.0",
                "application": (
                    "13.1.4-26080 R 2026.1 android-34-JPLAYER2 "
                    "ninja_10==Xiaomi/twilight/twilight:14/"
                    "UKG3.250107.001/V816.0.25.7.22.UZFAABX:user/release-keys"
                ),
                "uiversion": (
                    "UI-release-20260911_51373-gibbon-r100-darwinql-"
                    "clientName=tvui-uiExperience=eclipse-uiExperienceTier=standard-"
                    "nrdjs=v4.4.121_8_g9da807e87-80311=3,87043=2"
                ),
                "uiPlatform": "tv_ui",
                "clientVersion": "v4.4.121-8-g9da807e87",
                "apkVersion": "13.1.4",
            },
            "url": "/mintCookies",
            "languages": ["en-US", "en"],
            "params": {},
        }
        endpoint = "https://nrdp26.prod.ftl.netflix.com/nq/nrdjs/pbo_tokens/%5E1.0.0/router"
        self.send(
            endpoint,
            {},
            payload,
            headers=_tv_msl_headers("mintCookies", referer),
            compress=False,
        )
        cookies = {
            cookie.name: cookie.value
            for cookie in self.session.cookies
            if cookie.value
        }
        if not cookies.get("NetflixId") or not cookies.get("SecureNetflixId"):
            raise RuntimeError("Netflix MSL mintCookies did not return auth cookies")
        return cookies


def _handshake(session, endpoint, sender, user_auth=None):
    rsa_key = RSA.generate(2048)
    pub = rsa_key.publickey().export_key(format="DER")
    keyrequest = {
        "scheme": "ASYMMETRIC_WRAPPED",
        "keydata": {
            "publickey": _b64encode(pub),
            "mechanism": "JWK_RSA",
            "keypairid": "superKeyPair",
        },
    }
    message_id = random.randint(0, 2**31 - 1)
    header = {
        "sender": sender,
        "recipient": "Netflix",
        "renewable": True,
        "messageid": message_id,
        "capabilities": {
            "languages": ["en-US"],
            "compressionalgos": ["GZIP"],
            "encoderformats": ["JSON"],
        },
        "keyrequestdata": [keyrequest],
        "handshake": True,
        "nonreplayable": False,
        "timestamp": int(time.time()),
    }
    headerdata = base64.b64encode(json.dumps(header, separators=(",", ":")).encode("utf-8")).decode("utf-8")
    message = json.dumps({
        "entityauthdata": {"scheme": "NONE", "authdata": {"identity": sender}},
        "headerdata": headerdata,
        "signature": "",
    }, separators=(",", ":")) + json.dumps({
        "payload": _b64encode(json.dumps({
            "messageid": message_id,
            "data": "",
            "sequencenumber": 1,
            "endofmsg": True,
        }, separators=(",", ":")).encode("utf-8")),
        "signature": "",
    }, separators=(",", ":"))
    resp = session.post(endpoint, data=message, timeout=30)
    if resp.status_code >= 400:
        raise RuntimeError(f"Netflix MSL handshake failed ({resp.status_code})")
    payloads = MSLClient._split_json_objects(resp.text)
    if not payloads:
        raise RuntimeError("Netflix MSL handshake response was not parseable")
    header_obj = json.loads(payloads[0])
    if "errordata" in header_obj:
        raise RuntimeError(MSLClient._decode_error(header_obj["errordata"]))
    header_data = json.loads(_safe_b64decode(header_obj["headerdata"]).decode("utf-8"))
    keydata = (header_data.get("keyresponsedata") or {}).get("keydata") or {}
    mastertoken = (header_data.get("keyresponsedata") or {}).get("mastertoken")
    if not mastertoken or "encryptionkey" not in keydata or "hmackey" not in keydata:
        raise RuntimeError("Netflix MSL handshake did not return keys")
    cipher = PKCS1_OAEP.new(rsa_key)
    encryption_key = _safe_b64decode(json.loads(cipher.decrypt(_safe_b64decode(keydata["encryptionkey"])).decode("utf-8"))["k"])
    sign_key = _safe_b64decode(json.loads(cipher.decrypt(_safe_b64decode(keydata["hmackey"])).decode("utf-8"))["k"])
    return MSLClient(session, endpoint, sender, rsa_key, mastertoken, encryption_key, sign_key, message_id=message_id, user_auth=user_auth)


def _normalize_kid(hex_or_bytes, drm):
    if isinstance(hex_or_bytes, str):
        raw = bytes.fromhex(hex_or_bytes.replace("-", ""))
    else:
        raw = bytes(hex_or_bytes)
    if len(raw) != 16:
        raw = (raw + b"\x00" * 16)[:16]
    if drm == "playready":
        return uuid.UUID(bytes_le=raw).hex
    return uuid.UUID(hex=raw.hex()).hex


def _uuid_from_kid(kid_hex):
    return uuid.UUID(hex=kid_hex)


def _make_wv_pssh(kid_hex):
    kid = _uuid_from_kid(kid_hex)
    init = b"\x12\x10" + kid.bytes
    size = 12 + 16 + 4 + len(init)
    return base64.b64encode(struct.pack(">I", size) + b"pssh" + struct.pack(">I", 0) + bytes.fromhex("edef8ba979d64acea3c827dcd51d21ed") + struct.pack(">I", len(init)) + init).decode("utf-8")


def _make_pr_pssh(kid_hex):
    kid = _uuid_from_kid(kid_hex)
    kid_b64 = base64.b64encode(kid.bytes_le).decode("ascii")
    xml = (
        '<WRMHEADER version="4.1.0.0"><DATA><PROTECTINFO>'
        f'<KID VALUE="{kid_b64}" ALGID="AESCTR"/>'
        "</PROTECTINFO></DATA></WRMHEADER>"
    ).encode("utf-16-le")
    record = struct.pack("<HH", 1, len(xml)) + xml
    wrm = struct.pack("<I", 4 + 2 + len(record)) + struct.pack("<H", 1) + record
    size = 12 + 16 + 4 + len(wrm)
    return base64.b64encode(
        struct.pack(">I", size)
        + b"pssh"
        + struct.pack(">I", 0)
        + uuid.UUID("9a04f079-9840-4286-ab92-e65be0885f95").bytes
        + struct.pack(">I", len(wrm))
        + wrm
    ).decode("ascii")


def _flatten(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _flatten(item)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _flatten(item)
    elif value:
        yield str(value)


def _manifest_profiles(config):
    env = os.environ.get("NETFLIX_PROFILES", "").strip()
    if env:
        return sorted({item.strip() for item in env.split(",") if item.strip()})
    values = list(_flatten(_deep_get(config, "profiles", "video", default={})))
    if not values:
        values = [
            "playready-h264bpl30-dash",
            "playready-h264mpl30-dash",
            "playready-h264mpl31-dash",
            "playready-h264mpl40-dash",
            "playready-h264hpl30-dash",
            "playready-h264hpl31-dash",
            "playready-h264hpl40-dash",
            "hevc-main10-L30-dash-cenc",
            "hevc-main10-L31-dash-cenc",
            "hevc-main10-L40-dash-cenc",
            "hevc-main10-L41-dash-cenc",
            "hevc-hdr-main10-L30-dash-cenc",
            "hevc-hdr-main10-L31-dash-cenc",
            "hevc-hdr-main10-L40-dash-cenc",
            "hevc-hdr-main10-L41-dash-cenc",
            "hevc-dv5-main10-L30-dash-cenc",
            "hevc-dv5-main10-L31-dash-cenc",
            "hevc-dv5-main10-L40-dash-cenc",
            "hevc-dv5-main10-L41-dash-cenc",
        ]
    values.extend(_flatten(_deep_get(config, "profiles", "audio", default={})))
    values.extend(_flatten(_deep_get(config, "profiles", "subtitles", default=[])))
    values.extend(("heaac-2-dash", "webvtt-lssdh-ios8"))
    return sorted(set(values))


def _manifest_application_data(title_id, esn, drm, config, challenge):
    browser = os.environ.get("NETFLIX_BROWSER", "edge" if drm == "playready" else "chrome").lower()
    osname = _deep_get(config, "PlayReady_Windows_CDM" if drm == "playready" else "Chrome_CDM", "edge" if drm == "playready" else browser, "osname", default="windows")
    osversion = _deep_get(config, "PlayReady_Windows_CDM" if drm == "playready" else "Chrome_CDM", "edge" if drm == "playready" else browser, "osversion", default="10.0")
    browsername = _deep_get(config, "PlayReady_Windows_CDM" if drm == "playready" else "Chrome_CDM", "edge" if drm == "playready" else browser, "browsername", default="edge" if drm == "playready" else "chrome")
    browserversion = _deep_get(config, "PlayReady_Windows_CDM" if drm == "playready" else "Chrome_CDM", "edge" if drm == "playready" else browser, "browserversion", default="151.0.0")
    params = {
        "type": "standard",
        "viewableId": str(title_id),
        "profiles": _manifest_profiles(config),
        "flavor": "STANDARD",
        "drmType": "widevine" if drm == "widevine" else "playready",
        "drmVersion": 25 if drm == "widevine" else 30,
        "usePsshBox": True,
        "isBranching": False,
        "useHttpsStreams": True,
        "imageSubtitleHeight": 720,
        "uiVersion": "shakti-v1e667268",
        "clientVersion": "6.0026.291.011",
        "supportsPreReleasePin": True,
        "supportsWatermark": True,
        "showAllSubDubTracks": True,
        "videoOutputInfo": [{
            "type": "DigitalVideoOutputDescriptor",
            "outputType": "unknown",
            "supportedHdcpVersions": _deep_get(config, "configuration", "supported_hdcp_versions", default=[]),
            "isHdcpEngaged": bool(_deep_get(config, "configuration", "is_hdcp_engaged", default=False)),
        }],
        "preferAssistiveAudio": False,
        "isNonMember": False,
        "desiredVmaf": "plus_lts",
        "desiredSegmentVmaf": "plus_lts",
        "requestSegmentVmaf": True,
        "manifestVersion": "v3",
        "titleSpecificData": {str(title_id): {"unletterboxed": True}},
        "deviceSecurityLevel": "3000",
        "isUIAutoPlay": False,
        "supportsUnequalizedDownloadables": True,
        "supportsPartialHydration": False,
        "contentPlaygraph": ["v2"],
        "liveMetadataFormat": "INDEXED_SEGMENT_TEMPLATE",
        "supportsAdBreakHydration": True,
        "supportsNetflixMediaEvents": True,
        "playbackContextId": str(uuid.uuid4()),
        "useBetterTextUrls": True,
        "osName": osname,
        "osVersion": osversion,
        "platform": browserversion,
        "uiPlatform": "SHAKTI",
        "browsername": browsername,
        "browserversion": browserversion,
    }
    if challenge:
        params["challenge"] = challenge
    return {
        "version": 2,
        "url": "/manifest",
        "id": int(time.time() * 1000),
        "esn": esn,
        "languages": ["en-US"],
        "uiVersion": "shakti-v1e667268",
        "clientVersion": "6.0026.291.011",
        "params": params,
        "appLog": {"isPlayback": True},
    }


def _manifest_query(title_id, drm, config):
    browser = os.environ.get("NETFLIX_BROWSER", "edge" if drm == "playready" else "chrome").lower()
    osname = _deep_get(config, "PlayReady_Windows_CDM" if drm == "playready" else "Chrome_CDM", "edge" if drm == "playready" else browser, "osname", default="windows")
    osversion = _deep_get(config, "PlayReady_Windows_CDM" if drm == "playready" else "Chrome_CDM", "edge" if drm == "playready" else browser, "osversion", default="10.0")
    browsername = _deep_get(config, "PlayReady_Windows_CDM" if drm == "playready" else "Chrome_CDM", "edge" if drm == "playready" else browser, "browsername", default="edge" if drm == "playready" else "chrome")
    browserversion = _deep_get(config, "PlayReady_Windows_CDM" if drm == "playready" else "Chrome_CDM", "edge" if drm == "playready" else browser, "browserversion", default="151.0.0")
    return {
        "reqAttempt": 1,
        "reqName": "manifest",
        "reqId": "".join(random.choice("0123456789ABCDEF") for _ in range(32)),
        "mainContentViewableId": str(title_id),
        "clienttype": "akira",
        "uiversion": "v1e667268",
        "browsername": browsername,
        "browserversion": browserversion,
        "osname": osname,
        "osversion": osversion,
    }


def _unshackle_manifest_query():
    return {
        "reqAttempt": 1,
        "reqPriority": 10,
        "reqName": "manifest",
    }


def _unshackle_manifest_application_data(title_id, esn, drm, config, challenge):
    profiles = _manifest_profiles(config)
    hdcp_versions = _deep_get(
        config, "configuration", "supported_hdcp_versions", default=["2.2"]
    )
    if not isinstance(hdcp_versions, list) or not hdcp_versions:
        hdcp_versions = ["2.2"]
    hdcp_engaged = _deep_get(config, "configuration", "is_hdcp_engaged", default=True)
    drm_version = _deep_get(
        config,
        "configuration",
        "drm_version",
        default=25 if drm == "widevine" else 30,
    )
    challenge_value = challenge or ""
    params = {
        "clientVersion": "6.0051.090.911",
        "challenge": challenge_value,
        "challanges": {"default": challenge_value},
        "contentPlaygraph": ["v2"],
        "deviceSecurityLevel": "3000",
        "drmVersion": drm_version,
        "desiredVmaf": "plus_lts",
        "desiredSegmentVmaf": "plus_lts",
        "flavor": "STANDARD",
        "drmType": "widevine" if drm == "widevine" else "playready",
        "imageSubtitleHeight": 1080,
        "isBranching": False,
        "isNonMember": False,
        "isUIAutoPlay": False,
        "licenseType": "standard",
        "liveAdsCapability": "replace",
        "liveMetadataFormat": "INDEXED_SEGMENT_TEMPLATE",
        "manifestVersion": "v2",
        "osName": "windows",
        "osVersion": "10.0",
        "platform": "138.0.0.0",
        "profilesGroups": [{"name": "default", "profiles": profiles}],
        "profiles": profiles,
        "preferAssistiveAudio": False,
        "requestSegmentVmaf": False,
        "requiredAudioTrackId": None,
        "requiredTextTrackId": None,
        "supportsAdBreakHydration": False,
        "supportsNetflixMediaEvents": True,
        "supportsPartialHydration": True,
        "supportsPreReleasePin": True,
        "supportsUnequalizedDownloadables": True,
        "supportsWatermark": True,
        "titleSpecificData": {str(title_id): {"unletterboxed": False}},
        "type": "standard",
        "uiPlatform": "SHAKTI",
        "uiVersion": "shakti-v49577320",
        "useBetterTextUrls": True,
        "useHttpsStreams": True,
        "usePsshBox": True,
        "videoOutputInfo": [{
            "type": "DigitalVideoOutputDescriptor",
            "outputType": "unknown",
            "supportedHdcpVersions": hdcp_versions,
            "isHdcpEngaged": bool(hdcp_engaged),
        }],
        "viewableId": str(title_id),
        "xid": str(int((time.time() + 0.1612) * 1000)),
        "showAllSubDubTracks": True,
    }
    return {
        "version": 2,
        "url": "manifest",
        "id": int(time.time()),
        "esn": esn,
        "languages": ["en-US"],
        "clientVersion": "6.0026.291.011",
        "uiVersion": "shakti-v49577320",
        "params": params,
    }


def _iter_streams(manifest):
    if not isinstance(manifest, dict):
        return
    for key in ("video_tracks", "videoTracks", "audio_tracks", "audioTracks", "timedtexttracks", "timedTextTracks"):
        tracks = manifest.get(key)
        if not isinstance(tracks, list):
            continue
        for track in tracks:
            if not isinstance(track, dict):
                continue
            streams = track.get("streams")
            if not isinstance(streams, list):
                continue
            for stream in streams:
                if isinstance(stream, dict):
                    yield track, stream


def _extract_tracks(manifest, drm, require_kid=True):
    tracks = []
    seen = set()
    license_url = _deep_get(manifest, "links", "license", "href", default="") or _deep_get(manifest, "links", "license", "url", default="")
    for track, stream in _iter_streams(manifest):
        urls = stream.get("urls")
        url = ""
        if isinstance(urls, list) and urls:
            first = urls[0]
            if isinstance(first, dict):
                url = first.get("url") or ""
            elif isinstance(first, str):
                url = first
        elif isinstance(urls, dict) and urls:
            first = next(iter(urls.values()))
            if isinstance(first, dict):
                url = first.get("url") or ""
            elif isinstance(first, str):
                url = first
        if not url:
            continue
        kid_raw = stream.get("drmHeaderId") or track.get("drmHeaderId") or ""
        raw_drm = _deep_get(stream, "drmHeader", "bytes", default="") or _deep_get(track, "drmHeader", "bytes", default="")
        if not raw_drm and not kid_raw:
            continue
        kid = ""
        pssh = ""
        if kid_raw:
            try:
                key_bytes = bytes.fromhex(str(kid_raw).replace("-", ""))
                if raw_drm:
                    decoded = _safe_b64decode(raw_drm)
                    is_wrm = b"\x00W\x00R\x00M\x00H\x00E\x00A\x00D\x00E\x00R\x00" in decoded or b"WRMHEADER" in decoded
                    if is_wrm:
                        kid = uuid.UUID(bytes_le=key_bytes).hex
                    else:
                        kid = uuid.UUID(hex=key_bytes.hex()).hex
                    pssh = raw_drm
                else:
                    kid = _normalize_kid(kid_raw, drm)
            except Exception:
                kid = ""
                pssh = ""
        if raw_drm and drm == "widevine":
            pssh = raw_drm
            try:
                from pywidevine.pssh import PSSH
                key_ids = PSSH(raw_drm).key_ids
                if key_ids:
                    kid = key_ids[0].hex
            except Exception:
                pass
        elif raw_drm and not pssh:
            try:
                _safe_b64decode(raw_drm)
                pssh = raw_drm
            except Exception:
                pssh = ""
        if not pssh and kid:
            pssh = _make_wv_pssh(kid) if drm == "widevine" else _make_pr_pssh(kid)
        if require_kid and not kid:
            continue
        if not pssh:
            continue
        item = {
            "kid": kid,
            "pssh": pssh,
            "url": url,
            "license_url": license_url or "",
            "bitrate": stream.get("bitrate") or 0,
            "resW": stream.get("res_w") or stream.get("resW") or 0,
            "resH": stream.get("res_h") or stream.get("resH") or 0,
            "content_profile": stream.get("content_profile") or track.get("content_profile") or "",
        }
        key = (item["kid"], item["pssh"], item["url"])
        if key in seen:
            continue
        seen.add(key)
        tracks.append(item)
    return tracks


def _kid_variants(kid_hex):
    kid_hex = kid_hex.lower().replace("-", "")
    variants = {kid_hex}
    try:
        raw = bytes.fromhex(kid_hex)
        if len(raw) == 16:
            variants.add(uuid.UUID(bytes=raw).hex)
            variants.add(uuid.UUID(bytes_le=raw).hex)
    except Exception:
        pass
    return variants


def _extract_keys_generic(obj, out):
    if isinstance(obj, dict):
        kid = obj.get("kid") or obj.get("key_id") or obj.get("keyId")
        key = obj.get("key") or obj.get("k") or obj.get("contentKey")
        if isinstance(kid, str) and isinstance(key, str):
            kid_n = kid.replace("-", "").strip().lower()
            key_n = key.replace("-", "").strip()
            if re.fullmatch(r"[0-9a-fA-F]{32}", kid_n) and re.fullmatch(r"[0-9a-fA-F]{32}", key_n):
                out.setdefault(kid_n, key_n.lower())
        for v in obj.values():
            _extract_keys_generic(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _extract_keys_generic(v, out)


def _extract_keys_from_license_payload(payload):
    out = {}
    _extract_keys_generic(payload, out)
    return out


def _load_cdm(device_path, drm):
    if drm == "widevine":
        from pywidevine.cdm import Cdm as WidevineCdm
        from pywidevine.device import Device as WidevineDevice
        device = WidevineDevice.load(device_path)
        return WidevineCdm.from_device(device)
    from pyplayready.cdm import Cdm as PlayReadyCdm
    from pyplayready.device import Device as PlayReadyDevice
    device = PlayReadyDevice.load(device_path)
    return PlayReadyCdm.from_device(device)


def _service_cert(config=None):
    cert = os.environ.get("NETFLIX_SERVICE_CERTIFICATE") or os.environ.get("WIDEVINE_SERVICE_CERTIFICATE")
    if not cert and isinstance(config, dict):
        cert = _deep_get(config, "certificate") or _deep_get(config, "widevine", "certificate")
    if not cert:
        return None
    cert = cert.strip()
    if not cert:
        return None
    if os.path.exists(cert):
        try:
            with open(cert, "rb") as fh:
                raw = fh.read()
            if b"-----BEGIN" in raw:
                return raw
            try:
                txt = raw.decode("utf-8").strip()
                if re.fullmatch(r"[A-Za-z0-9+/=_-]+", txt):
                    return _safe_b64decode(txt)
            except Exception:
                pass
            return raw
        except Exception:
            return None
    try:
        return _safe_b64decode(cert)
    except Exception:
        return None


def _widevine_challenge(cdm, session_id, pssh_b64, cert):
    try:
        from pywidevine.pssh import PSSH
        pssh = PSSH(pssh_b64)
    except Exception:
        pssh = pssh_b64
    if cert:
        try:
            cdm.set_service_certificate(session_id, cert)
        except Exception:
            pass
    try:
        return cdm.get_license_challenge(session_id, pssh)
    except TypeError:
        return cdm.get_license_challenge(session_id, pssh, license_type=3)


def _parse_widevine_keys(cdm, session_id, license_bytes):
    cdm.parse_license(session_id, license_bytes)
    keys = []
    for key in cdm.get_keys(session_id):
        kid = getattr(key, "kid", None)
        key_val = getattr(key, "key", None)
        if kid is None or key_val is None:
            continue
        kid_hex = str(kid).replace("-", "").lower()
        if isinstance(key_val, (bytes, bytearray)):
            key_hex = bytes(key_val).hex()
        else:
            key_hex = str(key_val).replace("-", "").lower()
        if re.fullmatch(r"[0-9a-fA-F]{32}", kid_hex) and re.fullmatch(r"[0-9a-fA-F]{32}", key_hex):
            keys.append({"kid": kid_hex, "key": key_hex})
    return keys


def _playready_challenge(cdm, session_id, pssh_b64):
    from pyplayready.system.pssh import PSSH as PRPSSH
    pssh = PRPSSH(pssh_b64)
    try:
        challenge = cdm.get_license_challenge(session_id, pssh.wrm_headers[0])
    except Exception:
        challenge = cdm.get_license_challenge(session_id, pssh)
    if isinstance(challenge, str):
        return challenge.encode("utf-8")
    return challenge


def _parse_playready_keys(cdm, session_id, license_bytes):
    cdm.parse_license(session_id, license_bytes)
    keys = []
    for key in cdm.get_keys(session_id):
        kid = getattr(key, "key_id", None) or getattr(key, "kid", None)
        key_val = getattr(key, "key", None)
        if kid is None or key_val is None:
            continue
        kid_hex = str(kid).replace("-", "").lower()
        if isinstance(key_val, (bytes, bytearray)):
            key_hex = bytes(key_val).hex()
        else:
            key_hex = str(key_val).replace("-", "").lower()
        if re.fullmatch(r"[0-9a-fA-F]{32}", kid_hex) and re.fullmatch(r"[0-9a-fA-F]{32}", key_hex):
            keys.append({"kid": kid_hex, "key": key_hex})
    return keys


def _find_license_blob(value):
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("{") or text.startswith("["):
            try:
                return _find_license_blob(json.loads(text))
            except Exception:
                return None
        return None
    if isinstance(value, dict):
        for key in ("licenseResponseBase64", "licenseResponse", "license"):
            item = value.get(key)
            if not isinstance(item, str) or not item:
                continue
            if key == "license" and len(item) < 100:
                continue
            try:
                return _safe_b64decode(item)
            except Exception:
                return item.encode("utf-8")
        for item in value.values():
            found = _find_license_blob(item)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_license_blob(item)
            if found is not None:
                return found
    return None


def _decode_license_response(payload_data):
    blob = _find_license_blob(payload_data)
    if blob is not None:
        return blob
    if isinstance(payload_data, str):
        try:
            return _safe_b64decode(payload_data)
        except Exception:
            return payload_data.encode("utf-8")
    if isinstance(payload_data, bytes):
        return payload_data
    return _extract_keys_from_license_payload(payload_data)


def _fetch_manifest(client, title_id, esn, drm, config, challenge):
    endpoint = _deep_get(config, "endpoints", "manifest", default=DEFAULTS["endpoints"]["manifest"])
    if _browser_manifest_mode() == "unshackle":
        query = _unshackle_manifest_query()
        app_data = _unshackle_manifest_application_data(title_id, esn, drm, config, challenge)
    else:
        query = _manifest_query(title_id, drm, config)
        app_data = _manifest_application_data(title_id, esn, drm, config, challenge)
    _, payload = client.send(endpoint, query, app_data)
    if not isinstance(payload, dict):
        raise RuntimeError("Netflix manifest response was invalid")
    return payload


def _request_license(client, config, track, drm, challenge_bytes):
    endpoint = track.get("license_url") or _deep_get(config, "endpoints", "license", default=DEFAULTS["endpoints"]["license"])
    endpoint = urljoin("https://www.netflix.com", str(endpoint))
    session_id = base64.b64encode(get_random_bytes(16)).decode("utf-8")
    app_data = {
        "version": 2,
        "url": endpoint,
        "id": int(time.time() * 10000),
        "esn": client.sender,
        "languages": ["en-US"],
        "uiVersion": "shakti-v9dddfde5",
        "clientVersion": "6.0026.291.011",
        "params": [{
            "sessionId": session_id,
            "clientTime": int(time.time()),
            "challengeBase64": base64.b64encode(challenge_bytes).decode("utf-8"),
            "xid": str(int((int(time.time()) + 0.1612) * 1000)),
        }],
        "echo": "sessionId",
    }
    if _browser_manifest_mode() == "unshackle":
        app_data.pop("uiVersion", None)
    _, payload = client.send(endpoint, {"reqAttempt": 1, "reqName": "license"}, app_data)
    return _decode_license_response(payload)


def _match_keys(expected_kid, keys):
    expected = _kid_variants(expected_kid)
    matched = []
    seen = set()
    for item in keys or []:
        kid = str(item.get("kid", "")).replace("-", "").lower()
        key = str(item.get("key", "")).replace("-", "").lower()
        if not re.fullmatch(r"[0-9a-fA-F]{32}", kid) or not re.fullmatch(r"[0-9a-fA-F]{32}", key):
            continue
        if kid in expected or any(v in expected for v in _kid_variants(kid)):
            norm = uuid.UUID(hex=kid).hex
            pair = (norm, key)
            if pair not in seen:
                seen.add(pair)
                matched.append({"kid": norm, "key": key})
    return matched


PHONE_USER_AGENT = (
    "com.netflix.mediaclient/63988 (Linux; U; Android 15; en_US; "
    "SM-F711N; Build/AP3A.240905.015.A2; Cronet/143.0.7445.0)"
)


def _esn_prefix(esn):
    text = str(esn or "")
    parts = text.split("-")
    if text.startswith("NFANDROID") and len(parts) >= 3:
        return "-".join(parts[:3]) + "-"
    if len(parts) >= 2:
        return "-".join(parts[:2]) + "-"
    return "NFCDCH-02-"


def _phone_headers(request_name, esn, viewable_id=None):
    headers = {
        "User-Agent": PHONE_USER_AGENT,
        "Accept": "*/*",
        "Accept-Encoding": "gzip, deflate, br",
        "Content-Encoding": "msl_v1",
        "x-netflix.zuul.brotli.allowed": "true",
        "x-netflix.appver": "9.64.0",
        "x-netflix.clienttype": "samurai",
        "x-netflix.request.client.context": '{"appState":"foreground","appView":"playback"}',
        "x-netflix.esnprefix": _esn_prefix(esn),
        "x-netflix.request.uuid": str(uuid.uuid4()),
        "x-netflix.androidapi": "35",
        "x-netflix.deviceformfactor": "PHONE",
        "x-netflix.esn": esn,
        "x-netflix.client.ftl.esn": esn,
        "x-netflix.devicememorylevel": "HIGH",
        "x-netflix.request.attempt": "1",
        "x-netflix.request.id": uuid.uuid4().hex,
        "x-netflix.context.os-version": "35",
        "x-netflix.context.app-version": "9.64.0",
        "x-Netflix.context.locales": "en-US",
        "x-netflix.context.ui-flavor": "android",
        "x-netflix.context.form-factor": "phone",
        "x-netflix.request.client.languages": "en-US",
        "x-netflix.request.client.supportskidstop10": "true",
        "x-netflix.request.client.supportsgames": "true",
        "Content-Type": "application/json",
        "x-netflix.client.request.name": request_name,
        "x-netflix.request.routing": '{"path":"/nq/android/playback/~1.0.0/router"}',
    }
    if viewable_id is not None:
        headers["x-netflix.playback.main-content-viewable-id"] = str(viewable_id)
    return headers


def _phone_manifest_query():
    return {
        "method": "get",
        "responseFormat": "json",
        "progressive": "false",
        "ffbc": "phone",
        "appVersion": "9.64.0",
        "netflixClientPlatform": "androidNative",
        "landingOrigin": "https://www.netflix.com",
        "installType": "regular",
        "languages": "en-US",
        "dlEnabled": "true",
        "pathFormat": "hierarchical",
        "res": "high",
        "imgpref": "webp",
        "isPlayBillingEnabled": "true",
        "supportsGames": "true",
        "isAutomation": "false",
        "TAG": "PLAY_MANIFEST",
    }


def _phone_profiles(config):
    return sorted(set(_manifest_profiles(config)))


def _phone_manifest_payload(title_id, esn, config):
    mode = (os.environ.get("NETFLIX_PHONE_MODE") or "cadmium").strip().lower()
    profiles = _phone_profiles(config)
    if mode == "android":
        manifest_params = {
            "profiles": profiles,
            "cellularCap": "auto",
            "manifestVersion": "v4",
            "method": "licensedManifest",
            "flavor": "STANDARD",
            "useBetterTextUrls": True,
            "useHttpsStreams": True,
            "drmType": "widevine",
            "drmVersion": 25,
            "supportsWatermark": True,
            "supportsPreReleasePin": True,
            "requestEligibleABTests": True,
            "supportsUnequalizedDownloadables": True,
            "liveAdsCapability": "dynamic",
            "netType": "wifi",
            "osName": "android",
            "osVersion": "35",
            "application": "samurai",
            "clientVersion": "9.64.0",
            "uiVersion": "9.64.0",
            "uiPlatform": "android",
            "player": "streaming",
            "hardware": "lahaina",
            "uiContext": {
                "uiFlavor": "android",
                "clientAppVersion": "9.64.0",
                "deviceTier": "AndroidDeviceTier",
                "adCanvasUICapabilities": ["SlotBasedUI"],
            },
            "contentPlaygraph": ["v2"],
            "supportsAuxiliaryManifestDeduplication": True,
            "viewableId": str(title_id),
            "liveMetadataFormat": "INDEXED_SEGMENT_TEMPLATE",
            "showAllSubDubTracks": True,
            "prefersVerticalVideo": False,
            "supportsVideoTrackSwitching": False,
            "supportsNetflixMediaEvents": True,
        }
        return {
            "version": 2,
            "url": "/licensedManifest",
            "method": "licensedManifest",
            "id": int(time.time() * 1000),
            "languages": ["en-US"],
            "uiVersion": "9.64.0",
            "clientVersion": "9.64.0",
            "params": manifest_params,
        }

    base_profiles = [
        "heaac-2hq-dash",
        "heaac-2-dash",
        "heaac-5.1-dash",
        "ddplus-2.0-dash",
        "ddplus-5.1-dash",
        "ddplus-5.1hq-dash",
        "ddplus-atmos-dash",
        "dd-5.1-dash",
        "webvtt-lssdh-ios8",
        "webvtt-lssdh-ios8-hdr",
        "dfxp-ls-sdh",
        "simplesdh",
        "BIF240",
        "BIF320",
    ]
    video_profiles = [
        "playready-h264mpl30-dash",
        "playready-h264mpl31-dash",
        "playready-h264mpl40-dash",
        "playready-h264hpl30-dash",
        "playready-h264hpl31-dash",
        "playready-h264hpl40-dash",
    ]
    merged = []
    for item in base_profiles + video_profiles + list(profiles or []):
        if item and item not in merged:
            merged.append(item)
    return {
        "version": 2,
        "url": "/manifest",
        "id": int(time.time() * 1000000),
        "languages": ["en-US"],
        "params": {
            "type": "standard",
            "manifestVersion": "v2",
            "viewableId": str(title_id),
            "profiles": merged,
            "flavor": "STANDARD",
            "drmType": "widevine",
            "drmVersion": 25,
            "usePsshBox": True,
            "isBranching": False,
            "useHttpsStreams": True,
            "imageSubtitleHeight": 1080,
            "supportsPreReleasePin": True,
            "showAllSubDubTracks": True,
            "videoOutputInfo": [{
                "type": "DigitalVideoOutputDescriptor",
                "outputType": "unknown",
                "supportedHdcpVersions": ["2.2"],
                "isHdcpEngaged": True,
            }],
            "titleSpecificData": {str(title_id): {"unletterboxed": True}},
            "isUIAutoPlay": True,
            "isNonMember": False,
            "desiredVmaf": "plus_lts",
            "desiredSegmentVmaf": "plus_lts",
            "requestSegmentVmaf": False,
            "contentPlaygraph": ["v2"],
            "useBetterTextUrls": True,
        },
    }


def _phone_license_payload(license_path, challenge_bytes, esn):
    session_id = str(time.time()).replace(".", "")[:-2]
    client_time = int(time.time())
    license_xid = str(int((time.time() + 0.1612) * 1000))
    return {
        "version": 2,
        "url": license_path,
        "id": int(time.time() * 10000),
        "esn": esn,
        "languages": ["en-US"],
        "params": [{
            "sessionId": session_id,
            "clientTime": client_time,
            "challengeBase64": base64.b64encode(challenge_bytes).decode("utf-8"),
            "xid": license_xid,
        }],
        "echo": "drmsessionId",
        "clientVersion": "9.64.0",
        "uiVersion": "9.64.0",
    }


def _phone_device(device_path):
    from pywidevine.device import Device as WidevineDevice
    return WidevineDevice.load(device_path)


def _phone_esn(device, headers=None):
    env = (os.environ.get("NETFLIX_ESN") or "").strip()
    if env.startswith("NFANDROID"):
        return env
    for name in ("x-netflix-client-ftl-esn", "x-netflix.esn"):
        value = _pick_header(headers, name)
        if isinstance(value, str) and value.strip().startswith("NF"):
            return value.strip()
    try:
        from netflix_esn import generate_esn
    except Exception as exc:
        raise RuntimeError(f"Netflix phone ESN module is unavailable: {exc}")
    try:
        return generate_esn(device.client_id.SerializeToString())
    except Exception as exc:
        raise RuntimeError(f"Netflix phone ESN generation failed: {exc}")


def _phone_permission_name(value):
    text = str(value)
    if "_" in text or text.islower():
        return text.lower()
    return re.sub(r"(?<!^)(?=[A-Z])", "_", text).lower()


def _otp_enabled():
    return (os.environ.get("NETFLIX_OTP") or "").strip().lower() in ("1", "true", "yes", "on")


def _otp_cache_path(settings_dir):
    if not settings_dir:
        return None
    return Path(settings_dir) / "netflix_otp_cache.json"


def _netflix_cookie_pair(cookies):
    if not isinstance(cookies, dict):
        return False
    return bool(cookies.get("NetflixId")) and bool(cookies.get("SecureNetflixId"))


def _otp_cache_load(path, esn):
    if not path or not Path(path).exists():
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict) or str(data.get("esn") or "") != str(esn):
        return {}
    cookies = data.get("cookies")
    if not _netflix_cookie_pair(cookies):
        return {}
    return cookies


def _otp_cache_save(path, esn, cookies):
    if not path or not _netflix_cookie_pair(cookies):
        return
    names = (
        "NetflixId",
        "SecureNetflixId",
        "nfvdid",
        "gsid",
        "profilesNewSession",
        "flwssn",
    )
    payload = {
        "esn": str(esn),
        "savedAt": int(time.time()),
        "cookies": {name: cookies[name] for name in names if cookies.get(name)},
    }
    target = Path(path)
    temporary = target.with_suffix(target.suffix + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except Exception:
            pass
        os.replace(temporary, target)
    except Exception:
        try:
            if temporary.exists():
                temporary.unlink()
        except Exception:
            pass


def _phone_user_auth(cookies, config):
    email = (os.environ.get("NETFLIX_EMAIL") or "").strip() or str(
        _deep_get(config, "credentials", "email", default=config.get("email") if isinstance(config, dict) else "") or ""
    ).strip()
    password = os.environ.get("NETFLIX_PASSWORD") or str(
        _deep_get(config, "credentials", "password", default=config.get("password") if isinstance(config, dict) else "") or ""
    )
    if email and password:
        return {"email": email, "password": password}
    return cookies


def _phone_find_key(keys, key_id, permissions):
    needed = {_phone_permission_name(item) for item in permissions}
    permission_match = None
    kid_match = None
    operator_match = None
    for key in keys:
        if getattr(key, "type", "") != "OPERATOR_SESSION":
            continue
        if operator_match is None:
            operator_match = key
        kid = getattr(key, "kid", None)
        kid_hex = str(kid).replace("-", "").lower()
        matches_kid = getattr(kid, "bytes", b"") == key_id or kid_hex == key_id.hex()
        if matches_kid and kid_match is None:
            kid_match = key
        available = {_phone_permission_name(item) for item in getattr(key, "permissions", []) or []}
        if not needed <= available:
            continue
        if matches_kid:
            return bytes(getattr(key, "key", b""))
        if permission_match is None:
            permission_match = key
    for key in (permission_match, kid_match, operator_match):
        if key is not None:
            return bytes(getattr(key, "key", b""))
    return b""


def _phone_handshake(session, endpoint, esn, device, user_auth, config):
    from pywidevine.cdm import Cdm
    from pywidevine.pssh import PSSH
    cdm = Cdm.from_device(device)
    cdm_session = cdm.open()
    try:
        challenge = cdm.get_license_challenge(
            cdm_session,
            PSSH(b"\x0a\x7a\x00\x6c\x38\x2b"),
            privacy_mode=False,
        )
        message_id = random.randint(0, 2**52)
        header = {
            "sender": esn,
            "handshake": True,
            "nonreplayable": False,
            "capabilities": {
                "compressionalgos": ["GZIP"],
                "languages": ["en-US"],
                "encoderformats": ["JSON"],
            },
            "recipient": "Netflix",
            "renewable": True,
            "messageid": message_id,
            "keyrequestdata": [{
                "scheme": "WIDEVINE",
                "keydata": {"keyrequest": _b64encode(challenge)},
            }],
            "timestamp": int(time.time()),
        }
        headerdata = _b64encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        message = json.dumps({
            "entityauthdata": {
                "scheme": "NONE",
                "authdata": {"identity": esn},
            },
            "headerdata": headerdata,
            "signature": "",
        }, separators=(",", ":")) + json.dumps({
            "payload": _b64encode(json.dumps({
                "messageid": message_id,
                "data": "",
                "sequencenumber": 1,
                "endofmsg": True,
            }, separators=(",", ":")).encode("utf-8")),
            "signature": "",
        }, separators=(",", ":"))
        resp = session.post(endpoint, data=message, headers=_phone_headers("getProxyEsn", esn), timeout=30)
        if resp.status_code != 200:
            raise RuntimeError(f"Netflix MSL handshake HTTP {resp.status_code}")
        objects = MSLClient._split_json_objects(resp.text)
        if not objects:
            raise RuntimeError("Netflix MSL handshake response was not parseable")
        header_obj = json.loads(objects[0])
        if header_obj.get("errordata"):
            raise RuntimeError(MSLClient._decode_error(header_obj["errordata"]))
        header_data = json.loads(_safe_b64decode(header_obj["headerdata"]).decode("utf-8"))
        key_response = header_data.get("keyresponsedata") or {}
        if key_response.get("scheme") != "WIDEVINE":
            raise RuntimeError("Netflix MSL handshake did not return WIDEVINE keys")
        mastertoken = key_response.get("mastertoken")
        keydata = key_response.get("keydata") or {}
        if not mastertoken or not keydata.get("cdmkeyresponse"):
            raise RuntimeError("Netflix MSL handshake response is incomplete")
        cdm.parse_license(cdm_session, _safe_b64decode(keydata["cdmkeyresponse"]))
        keys = cdm.get_keys(cdm_session)
        encryption_key = _phone_find_key(
            keys,
            _safe_b64decode(keydata.get("encryptionkeyid", "")),
            ["AllowEncrypt", "AllowDecrypt"],
        )
        sign_key = _phone_find_key(
            keys,
            _safe_b64decode(keydata.get("hmackeyid", "")),
            ["AllowSign", "AllowSignatureVerify"],
        )
        if not encryption_key or not sign_key:
            details = "; ".join(
                f"{getattr(key, 'type', '')}:{str(getattr(key, 'kid', ''))[:8]}:{','.join(getattr(key, 'permissions', []) or [])}"
                for key in keys
            )
            raise RuntimeError(f"Netflix MSL handshake did not return operator keys ({details or 'no keys'})")
    finally:
        try:
            cdm.close(cdm_session)
        except Exception:
            pass
    playback_endpoint = _deep_get(
        config,
        "endpoints",
        "phone_playback",
        default=DEFAULTS["endpoints"]["phone_playback"],
    )
    client = MSLClient(
        session,
        playback_endpoint,
        esn,
        None,
        mastertoken,
        encryption_key,
        sign_key,
        message_id=message_id,
        user_auth=user_auth,
    )
    return client


def _phone_normalize_manifest(payload):
    if isinstance(payload, dict) and isinstance(payload.get("result"), (dict, list)):
        payload = payload["result"]
    if isinstance(payload, list):
        payload = next((
            item for item in payload
            if isinstance(item, dict) and (item.get("links") or item.get("videoTracks") or item.get("video_tracks"))
        ), None)
    if isinstance(payload, dict) and payload.get("errormsg"):
        raise RuntimeError(str(payload["errormsg"]))
    if not isinstance(payload, dict):
        raise RuntimeError("Netflix phone manifest response was invalid")
    return payload


def _phone_manifest_endpoint(config):
    override = os.environ.get("NETFLIX_PHONE_MANIFEST_ENDPOINT")
    if override:
        return override
    configured = _deep_get(config, "endpoints", "phone_manifest", default=None)
    if configured:
        return configured
    mode = (os.environ.get("NETFLIX_PHONE_MODE") or "cadmium").strip().lower()
    if mode == "android":
        return _deep_get(config, "endpoints", "phone_playback", default=DEFAULTS["endpoints"]["phone_playback"])
    return _deep_get(config, "endpoints", "license", default=DEFAULTS["endpoints"]["license"])


def _phone_manifest(client, title_id, esn, config):
    endpoint = _phone_manifest_endpoint(config)
    payload = _phone_manifest_payload(title_id, esn, config)
    mode = (os.environ.get("NETFLIX_PHONE_MODE") or "cadmium").strip().lower()
    params = {} if mode != "android" else _phone_manifest_query()
    _, result = client.send(
        endpoint,
        params,
        payload,
        headers=_phone_headers("licensedManifest", esn, title_id),
        compress=False,
    )
    return _phone_normalize_manifest(result)


def _license_error(payload):
    items = payload if isinstance(payload, list) else [payload]
    for item in items:
        if not isinstance(item, dict):
            continue
        error = item.get("error")
        if not error:
            continue
        code = ""
        if isinstance(error, dict):
            message = (
                error.get("display")
                or error.get("detail")
                or error.get("message")
                or error.get("code")
            )
            code = str(error.get("code") or "")
        else:
            message = str(error)
        params = item.get("errorParams")
        if not code and isinstance(params, dict):
            code = str(params.get("code") or params.get("errorCode") or "")
        text = re.sub(r" \(E3-[^)]+\)", "", str(message or ""))
        return text + (f" [{code}]" if code else "")
    return ""


def _phone_request_license(client, config, track, challenge_bytes, title_id, esn):
    endpoint = _phone_manifest_endpoint(config)
    license_path = track.get("license_url") or endpoint
    if str(license_path).startswith("/"):
        license_path = endpoint.rsplit("/nq/", 1)[0] + license_path if "/nq/" in endpoint else "https://www.netflix.com" + license_path
    payload = _phone_license_payload(license_path, challenge_bytes, esn)
    headers = _phone_headers("licensedManifest", esn, title_id)
    headers.update({
        "x-netflix.context.android.installer-source": "com.android.vending",
        "x-netflix.request.client.timezoneid": "America/New_York",
    })
    header, result = client.send(
        endpoint,
        _phone_manifest_query(),
        payload,
        headers=headers,
        compress=False,
    )
    error = _license_error(result)
    if error:
        raise RuntimeError(error)
    if isinstance(result, dict) and result.get("errormsg"):
        raise RuntimeError(str(result["errormsg"]))
    if isinstance(result, list) and result:
        first = result[0]
        if isinstance(first, dict) and first.get("errormsg"):
            raise RuntimeError(str(first["errormsg"]))
    decoded = _decode_license_response(result)
    if not decoded:
        header_keys = ",".join(sorted(header)) if isinstance(header, dict) else type(header).__name__
        result_kind = type(result).__name__
        result_keys = ",".join(sorted(result)) if isinstance(result, dict) else ""
        if isinstance(result, list):
            first_keys = (
                ",".join(sorted(result[0]))
                if result and isinstance(result[0], dict)
                else ""
            )
            result_kind = f"list[{len(result)}]"
            result_keys = first_keys
        raise RuntimeError(
            f"Netflix license response was empty (header: {header_keys or '-'}; result: {result_kind}{':' + result_keys if result_keys else ''})"
        )
    return decoded


def _build_phone_session(cookies, headers):
    session = requests.Session()
    session.cookies.update(cookies)
    session.headers.update({
        "User-Agent": PHONE_USER_AGENT,
        "Accept": "*/*",
        "Content-Type": "application/json",
    })
    return session


def _resolve_phone_keys(title_id, device_path, cookies, config, headers=None, settings_dir=None):
    device = _phone_device(device_path)
    otp_enabled = _otp_enabled()
    cache_path = _otp_cache_path(settings_dir) if otp_enabled else None
    user_auth = None if otp_enabled else _phone_user_auth(cookies, config)
    esn = _phone_esn(device, None if otp_enabled or user_auth.get("password") else headers)
    cached_cookies = _otp_cache_load(cache_path, esn) if otp_enabled else {}
    session_cookies = dict(cookies)
    if otp_enabled:
        session_cookies.pop("NetflixId", None)
        session_cookies.pop("SecureNetflixId", None)
    session = _build_phone_session(session_cookies, headers or {})
    endpoint = _deep_get(
        config,
        "endpoints",
        "phone_handshake",
        default=DEFAULTS["endpoints"]["phone_handshake"],
    )
    client = _phone_handshake(session, endpoint, esn, device, user_auth, config)
    if otp_enabled:
        if cached_cookies:
            session.cookies.update(cached_cookies)
            client.user_auth = cached_cookies
        else:
            from netflix_otp import NetflixOTPLogin
            previous_verify = session.verify
            session.verify = False
            try:
                otp_cookies = NetflixOTPLogin(session=session, msl=client).login()
            finally:
                session.verify = previous_verify
            session.cookies.update(otp_cookies)
            client.user_auth = otp_cookies
            _otp_cache_save(cache_path, esn, otp_cookies)
    manifest = _phone_manifest(client, title_id, esn, config)
    tracks = _extract_tracks(manifest, "widevine", require_kid=False)
    if not tracks:
        raise RuntimeError("Netflix phone manifest did not contain DRM tracks")
    from pywidevine.cdm import Cdm
    cdm = Cdm.from_device(device)
    resolved = []
    seen = set()
    failures = []
    for track in tracks:
        try:
            session_id = cdm.open()
            try:
                cert = _service_cert(config)
                challenge_bytes = _widevine_challenge(cdm, session_id, track["pssh"], cert)
                license_data = _phone_request_license(
                    client,
                    config,
                    track,
                    challenge_bytes,
                    title_id,
                    esn,
                )
                keys = (
                    _parse_widevine_keys(cdm, session_id, license_data)
                    if isinstance(license_data, (bytes, bytearray))
                    else _extract_keys_from_license_payload(license_data)
                )
            finally:
                try:
                    cdm.close(session_id)
                except Exception:
                    pass
        except Exception as exc:
            failures.append(str(exc) or exc.__class__.__name__)
            continue
        if not keys:
            kind = type(license_data).__name__
            size = len(license_data) if hasattr(license_data, "__len__") else "-"
            failures.append(f"empty license for kid={track.get('kid') or '-'} ({kind} {size})")
        matched = _match_keys(track["kid"], keys)
        if not matched:
            for item in keys or []:
                kid = str(item.get("kid", "")).replace("-", "").lower()
                key = str(item.get("key", "")).replace("-", "").lower()
                if re.fullmatch(r"[0-9a-fA-F]{32}", kid) and re.fullmatch(r"[0-9a-fA-F]{32}", key):
                    matched.append({"kid": uuid.UUID(hex=kid).hex, "key": key})
        if not matched and keys:
            failures.append(f"no key for kid={track.get('kid') or '-'}")
        for item in matched:
            pair = (item["kid"], item["key"])
            if pair in seen:
                continue
            seen.add(pair)
            resolved.append(item)
    if not resolved:
        detail = "; ".join(failures[-6:])
        raise RuntimeError("No Netflix phone keys were resolved" + (f": {detail}" if detail else ""))
    ordered = sorted(
        tracks,
        key=lambda t: (int(t.get("resH") or 0), int(t.get("resW") or 0), int(t.get("bitrate") or 0)),
        reverse=True,
    )
    resolved_kids = {item["kid"] for item in resolved}
    video_url = ""
    for track in ordered:
        track_kid = track.get("kid") or ""
        if not track_kid or not resolved_kids or uuid.UUID(hex=track_kid).hex in resolved_kids:
            video_url = track.get("url") or ""
            if video_url:
                break
    if not video_url:
        video_url = ordered[0].get("url") or ""
    return NetflixResolution(
        failures=failures,
        tracks=tracks,
        manifest=manifest,
        video_url=video_url,
        drm="widevine",
        esn=esn,
        title_id=str(title_id),
        keys=resolved,
    )


def _build_session(cookies, headers):
    session = requests.Session()
    session.cookies.update(cookies)
    default_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "Content-Type": "text/plain",
        "Origin": "https://www.netflix.com",
        "Referer": "https://www.netflix.com/",
    }
    for name in ("user-agent", "origin", "referer"):
        value = _pick_header(headers, name)
        if value:
            default_headers["User-Agent" if name == "user-agent" else name.capitalize()] = value
    session.headers.update(default_headers)
    return session


def _select_challenge_bytes(challenge_str):
    if not challenge_str:
        return b""
    try:
        return _safe_b64decode(challenge_str)
    except Exception:
        return str(challenge_str).encode("utf-8")


def resolve_netflix_keys(command, license_auth, device_path, settings_dir):
    failures = []
    config = _load_config(settings_dir)
    cookies = _parse_cookies(license_auth)
    user_auth = _phone_user_auth(cookies, config)
    if (
        not cookies.get("NetflixId") or not cookies.get("SecureNetflixId")
    ) and not user_auth.get("password") and not _otp_enabled():
        found = ", ".join(sorted(cookies)) or "none"
        raise RuntimeError(f"Netflix cookies are missing required tokens (found: {found})")
    command_values = []
    if isinstance(command, (list, tuple)):
        command_values.extend(list(command))
    elif isinstance(command, str):
        command_values.append(command)
    page_url = _get_auth_value(license_auth, "page_url") or _get_auth_value(license_auth, "pageUrl")
    title_hint = _get_auth_value(license_auth, "title_id") or _get_auth_value(license_auth, "titleId")
    title_id = detect_title_id(*command_values, page_url, title_hint)
    if not title_id:
        raise RuntimeError("Netflix title id was not found")
    if os.environ.get("NETFLIX_REMOTE_CDM", "1").strip().lower() not in ("0", "false", "no", "off"):
        try:
            from netflix_remote import resolve_remote_netflix_keys
        except ImportError:
            pass
        else:
            try:
                return NetflixResolution(resolve_remote_netflix_keys(str(title_id), device_path))
            except Exception as exc:
                if os.environ.get("NETFLIX_REMOTE_CDM_STRICT", "0").strip().lower() in ("1", "true", "yes", "on"):
                    raise RuntimeError(f"Netflix remote server_cdm failed: {exc}")
                failures.append(f"Remote server_cdm: {exc}")
    if not device_path:
        raise RuntimeError("Netflix device path is required")
    drm = _select_drm(device_path, config)
    flow = (os.environ.get("NETFLIX_FLOW") or "auto").strip().lower()
    if flow == "auto":
        flow = "phone" if _otp_enabled() or _phone_user_auth(cookies, config).get("password") else "browser"
    if drm == "widevine" and flow != "browser":
        try:
            return _resolve_phone_keys(
                title_id,
                device_path,
                cookies,
                config,
                _get_auth_value(license_auth, "headers") or {},
                settings_dir=settings_dir,
            )
        except Exception as exc:
            raise RuntimeError(f"Netflix phone MSL failed: {str(exc)}")
    auth_headers = _get_auth_value(license_auth, "headers") or {}
    esn = _select_esn(drm, config, auth_headers, device_path=device_path)
    session = _build_session(cookies, auth_headers)
    endpoint = _deep_get(config, "endpoints", "manifest", default=DEFAULTS["endpoints"]["manifest"])
    msl_user_auth = (
        {
            "NetflixId": cookies.get("NetflixId"),
            "SecureNetflixId": cookies.get("SecureNetflixId"),
        }
        if cookies.get("NetflixId") and cookies.get("SecureNetflixId")
        else None
    )
    try:
        client = _handshake(session, endpoint, esn, user_auth=msl_user_auth)
    except Exception as exc:
        raise RuntimeError(f"Netflix MSL handshake failed: {str(exc)}")
    challenge = _select_challenge(drm, config)
    try:
        manifest = _fetch_manifest(client, title_id, esn, drm, config, challenge)
    except Exception as exc:
        if not challenge:
            raise RuntimeError(f"Netflix manifest request failed: {exc}")
        try:
            manifest = _fetch_manifest(client, title_id, esn, drm, config, "")
        except Exception as retry_exc:
            raise RuntimeError(
                f"Netflix manifest request failed: {exc}; without challenge: {retry_exc}"
            )
    tracks = _extract_tracks(manifest, drm)
    if not tracks:
        raise RuntimeError("Netflix manifest did not contain DRM tracks")
    try:
        cdm = _load_cdm(device_path, drm)
    except Exception as exc:
        raise RuntimeError(str(exc))
    resolved = []
    seen = set()
    for track in tracks:
        try:
            session_id = cdm.open()
            try:
                if drm == "widevine":
                    cert = _service_cert(config)
                    challenge_bytes = _widevine_challenge(cdm, session_id, track["pssh"], cert)
                    license_data = _request_license(client, config, track, drm, challenge_bytes)
                    keys = _parse_widevine_keys(cdm, session_id, license_data) if isinstance(license_data, (bytes, bytearray)) else _extract_keys_from_license_payload(license_data)
                else:
                    challenge_bytes = _playready_challenge(cdm, session_id, track["pssh"])
                    license_data = _request_license(client, config, track, drm, challenge_bytes)
                    keys = _parse_playready_keys(cdm, session_id, license_data) if isinstance(license_data, (bytes, bytearray)) else _extract_keys_from_license_payload(license_data)
            finally:
                try:
                    cdm.close(session_id)
                except Exception:
                    pass
        except Exception:
            failures.append("License request failed")
            continue
        matched = _match_keys(track["kid"], keys)
        for item in matched:
            pair = (item["kid"], item["key"])
            if pair in seen:
                continue
            seen.add(pair)
            resolved.append(item)
    if not resolved:
        raise RuntimeError("No Netflix keys were resolved")
    ordered = sorted(tracks, key=lambda t: (int(t.get("resH") or 0), int(t.get("resW") or 0), int(t.get("bitrate") or 0)), reverse=True)
    video_url = ""
    resolved_kids = {item["kid"] for item in resolved}
    for track in ordered:
        if uuid.UUID(hex=track["kid"]).hex in resolved_kids:
            video_url = track.get("url") or ""
            if video_url:
                break
    if not video_url:
        video_url = ordered[0].get("url") or ""
    return NetflixResolution(
        failures=failures,
        tracks=tracks,
        manifest=manifest,
        video_url=video_url,
        drm=drm,
        esn=esn,
        title_id=str(title_id),
        keys=resolved,
    )
