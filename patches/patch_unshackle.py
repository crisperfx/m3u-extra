import os
from pathlib import Path

SITE_PACKAGES = Path(
    os.environ.get(
        "UNSHACKLE_SITE_PACKAGES",
        "/opt/unshackle/lib/python3.12/site-packages",
    )
)
UNSHACKLE_DIR = SITE_PACKAGES / "unshackle"
TRACK_FILE = Path(
    os.environ.get(
        "UNSHACKLE_TRACK_FILE",
        UNSHACKLE_DIR / "core/tracks/track.py",
    )
)
URL_FILE = Path(
    os.environ.get(
        "UNSHACKLE_URL_FILE",
        UNSHACKLE_DIR / "core/manifests/url.py",
    )
)

TRACK_OLD = '''        else:
            size_test = unrecorded(session, "head", url)
            if "Content-Length" in size_test.headers:
                content_length_header = int(size_test.headers["Content-Length"])
                if content_length_header > 0:
                    content_length = min(content_length_header, maximum_size)
            range_test = unrecorded(session, "head", url, headers={"Range": "bytes=0-1"})
            if range_test.status_code == 206:
                byte_range = f"0-{content_length - 1}"
'''

TRACK_NEW = '''        else:
            probe = unrecorded(session, "get", url, headers={"Range": "bytes=0-1"}, stream=True)
            try:
                if probe.status_code == 206:
                    content_range = probe.headers.get("Content-Range", "")
                    if "/" in content_range:
                        try:
                            total = int(content_range.rsplit("/", 1)[1])
                            if total > 0:
                                content_length = min(total, maximum_size)
                        except ValueError:
                            pass
                    byte_range = f"0-{content_length - 1}"
                elif "Content-Length" in probe.headers:
                    content_length_header = int(probe.headers["Content-Length"])
                    if content_length_header > 0:
                        content_length = min(content_length_header, maximum_size)
            finally:
                probe.close()
'''

URL_OLD = '        track_kid = track.get_key_id(session=session) if drm and not own_cipher(drm) else None\n'

URL_NEW = '''        have_keys = bool(getattr(drm, "content_keys", None))
        track_kid = (
            track.get_key_id(session=session)
            if drm and not own_cipher(drm) and not have_keys
            else None
        )
'''

READ_OLD = 'READ_TIMEOUT = 30\n'
READ_NEW = 'READ_TIMEOUT = 120\n'

REQUESTS_OLD = '        kwargs.setdefault("timeout", (CONNECT_TIMEOUT, READ_TIMEOUT))\n'

REQUESTS_NEW = '''        read_timeout = config.network.get("read_timeout") or READ_TIMEOUT
        kwargs.setdefault("timeout", (CONNECT_TIMEOUT, read_timeout))
'''

PROBE_OLD = '''    headers = {**(kwargs.get("headers") or {}), "Range": "bytes=0-0"}
    if not any(str(k).lower() == "accept-encoding" for k in headers):
        headers["Accept-Encoding"] = "identity"
    rest = {k: v for k, v in kwargs.items() if k != "headers"}
    try:
        resp = transport_for(session).get(url, headers=headers, **rest)
'''

PROBE_NEW = '''    headers = {**(kwargs.get("headers") or {}), "Range": "bytes=0-1"}
    if not any(str(k).lower() == "accept-encoding" for k in headers):
        headers["Accept-Encoding"] = "identity"
    rest = {k: v for k, v in kwargs.items() if k != "headers"}
    rest["timeout"] = (10, 10)
    try:
        resp = transport_for(session).get(url, headers=headers, **rest)
'''


def apply(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old in text:
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
    elif new not in text:
        raise SystemExit(f"{label}: target block not found")
    print(f"{label}: ok")


apply(TRACK_FILE, TRACK_OLD, TRACK_NEW, "get_init_segment")
apply(URL_FILE, URL_OLD, URL_NEW, "download_track")
apply(Path(os.environ.get("UNSHACKLE_REQUESTS_FILE", UNSHACKLE_DIR / "core/downloaders/requests.py")), READ_OLD, READ_NEW, "read_timeout_default")
apply(Path(os.environ.get("UNSHACKLE_REQUESTS_FILE", UNSHACKLE_DIR / "core/downloaders/requests.py")), REQUESTS_OLD, REQUESTS_NEW, "requests_transport_timeout")
apply(Path(os.environ.get("UNSHACKLE_REQUESTS_FILE", UNSHACKLE_DIR / "core/downloaders/requests.py")), PROBE_OLD, PROBE_NEW, "probe_ranged")
