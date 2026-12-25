# -*- coding: utf-8 -*-
"""Small HTTP client with gzip, conditional GET and proxy support."""
from __future__ import annotations

import gzip
import io
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass

from . import config


class FetchError(Exception):
    def __init__(self, message: str, status: int | None = None, retry_after: int = 0):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


@dataclass
class FetchResult:
    status: int
    body: bytes
    headers: dict
    url: str
    not_modified: bool = False


# GDELT redirects HTTP to HTTPS on a host whose certificate revocation check
# fails behind the local VPN proxy. It is reachable directly.
BYPASS_PROXY_HOSTS = {"data.gdeltproject.org"}


def _opener(url: str = "") -> urllib.request.OpenerDirector:
    # ProxyHandler() with no args uses urllib.request.getproxies(), which reads
    # environment variables and (on Windows) the registry proxy settings.
    host = urllib.parse.urlsplit(url).hostname or ""
    proxy = urllib.request.ProxyHandler({}) if host in BYPASS_PROXY_HOSTS \
        else urllib.request.ProxyHandler()
    return urllib.request.build_opener(
        proxy,
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )


def http_get(url: str, timeout: int | None = None, headers: dict | None = None,
             etag: str | None = None, last_modified: str | None = None) -> FetchResult:
    settings = config.settings()
    timeout = int(timeout or settings.get("timeout_seconds", 25))
    hdrs = {
        "User-Agent": settings.get("user_agent", "EventTracker/0.1"),
        "Accept": "*/*",
        "Accept-Encoding": "gzip, deflate",
        "Accept-Language": "en,zh;q=0.8,ru;q=0.6,es;q=0.5,ar;q=0.4",
    }
    if headers:
        hdrs.update(headers)
    if etag:
        hdrs["If-None-Match"] = etag
    if last_modified:
        hdrs["If-Modified-Since"] = last_modified
    req = urllib.request.Request(url, headers=hdrs)
    # TLS resets and 502/503/504 are common behind flaky proxies and CDNs.
    # Retry only those; 403/404/429 are deliberate responses and must not be
    # hammered.
    attempts = 3
    for attempt in range(attempts):
        try:
            with _opener(url).open(req, timeout=timeout) as resp:
                raw = resp.read()
                encoding = (resp.headers.get("Content-Encoding") or "").lower()
                if encoding == "gzip":
                    raw = gzip.decompress(raw)
                elif encoding == "deflate":
                    try:
                        raw = zlib.decompress(raw)
                    except zlib.error:
                        raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                return FetchResult(
                    status=resp.status,
                    body=raw,
                    headers={k.lower(): v for k, v in resp.headers.items()},
                    url=resp.geturl(),
                )
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return FetchResult(304, b"", {k.lower(): v for k, v in exc.headers.items()}, url, True)
            retry_after = 0
            try:
                retry_after = int(exc.headers.get("Retry-After") or 0)
            except (TypeError, ValueError):
                pass
            if exc.code in (502, 503, 504) and attempt < attempts - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise FetchError(f"HTTP {exc.code} for {url}", exc.code, retry_after) from exc
        except (urllib.error.URLError, TimeoutError, ssl.SSLError, OSError) as exc:
            if attempt < attempts - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise FetchError(f"{type(exc).__name__}: {exc}") from exc
    raise FetchError(f"request failed for {url}")


def fetch_text(url: str, **kwargs) -> str:
    result = http_get(url, **kwargs)
    # Prefer strict UTF-8: most feeds/APIs are UTF-8 even when they declare a
    # legacy charset, and decoding UTF-8 as Latin-1 produces "ï¿½" mojibake.
    try:
        return result.body.decode("utf-8")
    except UnicodeDecodeError:
        pass
    charset = "utf-8"
    ctype = result.headers.get("content-type", "")
    if "charset=" in ctype:
        charset = ctype.split("charset=", 1)[1].split(";", 1)[0].strip()
    try:
        return result.body.decode(charset, "replace")
    except LookupError:
        return result.body.decode("utf-8", "replace")


def fetch_json(url: str, **kwargs):
    return json.loads(fetch_text(url, **kwargs))


def fetch_bytes(url: str, **kwargs) -> bytes:
    return http_get(url, **kwargs).body


def open_zip_member(data: bytes, suffix: str = ".csv") -> tuple[str, bytes]:
    import zipfile
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith(suffix)]
        if not names:
            names = zf.namelist()
        name = names[0]
        return name, zf.read(name)
