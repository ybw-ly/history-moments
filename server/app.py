# -*- coding: utf-8 -*-
"""History Moments HTTP server (stdlib only)."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from server import config, db, ingest
else:
    from . import config, db, ingest

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
}
CSP = ("default-src 'self'; img-src 'self' https: data:; "
       "style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")


def log(message: str) -> None:
    ingest.log(message)


def _q1(qs: dict, key: str, default: str | None = None) -> str | None:
    values = qs.get(key)
    return values[0] if values else default


def _int(qs: dict, key: str, default: int) -> int:
    try:
        return int(_q1(qs, key, str(default)))
    except (TypeError, ValueError):
        return default


def _bool(qs: dict, key: str) -> bool:
    return (_q1(qs, key, "") or "").lower() in ("1", "true", "yes", "on")


class Handler(BaseHTTPRequestHandler):
    server_version = "HistoryMoments/0.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, body: bytes, status: int = 200, ctype: str = "application/json; charset=utf-8",
              extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, status: int = 200):
        self._send(json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"),
                   status, extra={"Cache-Control": "no-store"})

    def _error(self, message: str, status: int = 400):
        self._json({"error": message}, status)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 5_000_000))
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    def _static(self, path: str):
        rel = unquote(path.lstrip("/")) or "index.html"
        target = (config.WEB_DIR / rel).resolve()
        if os.path.commonpath([str(target), str(config.WEB_DIR.resolve())]) != str(config.WEB_DIR.resolve()):
            return self._error("forbidden", 403)
        if not target.exists() or not target.is_file():
            return self._error("not found", 404)
        self._send(target.read_bytes(), 200,
                   MIME.get(target.suffix.lower(), "application/octet-stream"),
                   {"Cache-Control": "no-cache"})

    def _media(self, path: str):
        rel = unquote(path[len("/media/"):])
        target = (config.MEDIA_DIR / rel).resolve()
        if os.path.commonpath([str(target), str(config.MEDIA_DIR.resolve())]) != str(config.MEDIA_DIR.resolve()):
            return self._error("forbidden", 403)
        if not target.exists() or not target.is_file():
            return self._error("not found", 404)
        self._send(target.read_bytes(), 200,
                   MIME.get(target.suffix.lower(), "application/octet-stream"),
                   {"Cache-Control": "public, max-age=86400"})

    def do_OPTIONS(self):
        self._send(b"", 204)

    def do_GET(self):
        try:
            parts = urlsplit(self.path)
            path, qs = parts.path, parse_qs(parts.query)
            if path == "/api/health":
                return self._json({
                    "ok": True, "service": "history-moments", "db": str(config.DB_PATH), "stats": db.stats(),
                    "sync": ingest.state(),
                })
            if path == "/api/stats":
                return self._json(db.stats())
            if path == "/api/sources":
                counts = db.source_counts()
                items = []
                for src in db.get_sources():
                    item = dict(src)
                    item["moment_count"] = counts.get(src["id"], 0)
                    items.append(item)
                return self._json({"items": items})
            if path == "/api/moments":
                items, total = db.query_moments(
                    q=_q1(qs, "q"),
                    year_from=(_int(qs, "year_from", 0) or None),
                    year_to=(_int(qs, "year_to", 0) or None),
                    source_id=_q1(qs, "source"),
                    has_image=_bool(qs, "has_image"),
                    sort=_q1(qs, "sort", "recent") or "recent",
                    limit=min(max(_int(qs, "limit", 60), 1), 300),
                    offset=max(_int(qs, "offset", 0), 0),
                )
                return self._json({"items": items, "total": total})
            if path == "/api/random":
                moment = db.random_moment()
                return self._json(moment) if moment else self._error("no moments", 404)
            m = re.match(r"^/api/moments/([^/]+)$", path)
            if m:
                moment = db.get_moment(unquote(m.group(1)))
                return self._json(moment) if moment else self._error("moment not found", 404)
            if path.startswith("/media/"):
                return self._media(path)
            if path in ("/", ""):
                return self._static("index.html")
            if path.startswith("/api/"):
                return self._error("not found", 404)
            return self._static(path)
        except Exception:
            log(traceback.format_exc(limit=4))
            return self._error("internal error", 500)

    def do_POST(self):
        try:
            path = urlsplit(self.path).path
            body = self._body()
            if path in ("/api/refresh", "/api/sync"):
                sid = body.get("source_id")
                force = bool(body.get("force", True))

                def run():
                    if sid:
                        ingest.sync_one(sid, force=force)
                    else:
                        ingest.sync_due(force=force)

                threading.Thread(target=run, daemon=True).start()
                return self._json({"ok": True, "started": True, "source_id": sid})
            return self._error("not found", 404)
        except Exception:
            log(traceback.format_exc(limit=4))
            return self._error("internal error", 500)


def _bind(host: str, port: int) -> ThreadingHTTPServer:
    try:
        return ThreadingHTTPServer((host, port), Handler)
    except OSError:
        if port == 0:
            raise
        return ThreadingHTTPServer((host, 0), Handler)


def main():
    parser = argparse.ArgumentParser(description="History Moments")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8790")))
    parser.add_argument("--no-fetch", action="store_true",
                        default=os.environ.get("HISTORY_NO_FETCH") == "1")
    args = parser.parse_args()

    config.ensure_dirs()
    db.init_db()
    n = ingest.bootstrap_sources()
    print(f"History Moments: {n} sources, db={config.DB_PATH}")
    if not args.no_fetch:
        ingest.start_scheduler()
        threading.Thread(target=ingest.sync_due, daemon=True).start()
    httpd = _bind(args.host, args.port)
    host, port = httpd.server_address[0], httpd.server_address[1]
    print(f"Listening on http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
