# -*- coding: utf-8 -*-
"""Source bootstrap, image cache and sync orchestration."""
from __future__ import annotations

import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from hashlib import sha1
from pathlib import Path
from urllib.parse import urlsplit

from . import config, db, fetch
from .connectors import fetch_source

SYNC_LOCK = threading.Lock()
_STATE = {"running": False, "started_at": None, "last_finished": None,
          "last_counts": {}, "last_error": None}


def log(message: str) -> None:
    config.ensure_dirs()
    path = config.DATA_DIR / "server.log"
    try:
        if path.exists() and path.stat().st_size > 5 * 1024 * 1024:
            path.replace(path.with_suffix(".log.1"))
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now(timezone.utc).isoformat()} {message}\n")
    except OSError:
        pass


def bootstrap_sources() -> int:
    sources = config.sources_config()
    for src in sources:
        if src.get("id"):
            db.upsert_source(src)
    return len(sources)


def _download_image(image_url: str) -> str:
    if not image_url:
        return ""
    ext = Path(urlsplit(image_url).path).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        ext = ".jpg"
    name = sha1(image_url.encode("utf-8")).hexdigest()[:24] + ext
    target = config.MEDIA_DIR / name
    if target.exists() and target.stat().st_size > 0:
        return f"media/{name}"
    settings = config.settings()
    try:
        result = fetch.http_get(image_url, timeout=settings.get("timeout_seconds", 25),
                                headers={"Accept": "image/*,*/*;q=0.8"})
        body = result.body
        if not body or len(body) > int(settings.get("max_image_bytes") or 8 * 1024 * 1024):
            return ""
        ctype = str(result.headers.get("content-type") or "").lower()
        if ctype.startswith("image/png"):
            target = target.with_suffix(".png")
        elif ctype.startswith("image/webp"):
            target = target.with_suffix(".webp")
        elif ctype.startswith("image/gif"):
            target = target.with_suffix(".gif")
        target.write_bytes(body)
        return f"media/{target.name}"
    except Exception as exc:
        log(f"image failed {image_url}: {type(exc).__name__}: {exc}")
        return ""


def _fingerprint(source: dict, item) -> str:
    key = f"{source['id']}|{item.external_id}|{item.image_url}"
    return sha1(key.encode("utf-8")).hexdigest()


def _exists(fp: str) -> bool:
    with db.connect() as conn:
        return conn.execute("SELECT 1 FROM moments WHERE fingerprint=?", (fp,)).fetchone() is not None


def sync_source(source: dict, force: bool = False) -> tuple[str, int]:
    sid = source["id"]
    db.set_source_status(sid, "fetching")
    try:
        items, _ = fetch_source(source)
        inserted = 0
        for item in items:
            fp = _fingerprint(source, item)
            if _exists(fp):
                continue
            moment = {
                "source_id": sid,
                "source_name": source.get("name") or sid,
                "source_tier": source.get("tier") or "unknown",
                "external_id": item.external_id,
                "title": item.title,
                "description": item.description,
                "year": item.year,
                "date_text": item.date_text,
                "date_iso": item.date_iso,
                "date_precision": item.date_precision,
                "location": item.location,
                "country": item.country,
                "people": item.people,
                "tags": item.tags,
                "image_url": item.image_url,
                "image_credit": item.image_credit,
                "image_license": item.image_license,
                "media_type": item.media_type,
                "source_url": item.source_url,
                "verification": item.verification,
                "verification_note": item.verification_note,
                "confidence": item.confidence,
                "language": item.language,
                "fingerprint": fp,
                "published_at": item.published_at,
            }
            if db.same_content(moment):
                continue
            moment["image_path"] = _download_image(item.image_url)
            _, created = db.upsert_moment(moment)
            if created:
                inserted += 1
        db.set_source_status(sid, "ok", None, synced=True)
        log(f"sync {sid}: items={len(items)} new={inserted}")
        return "ok", inserted
    except fetch.FetchError as exc:
        db.set_source_status(sid, "error", str(exc), synced=True)
        log(f"sync {sid} failed: {exc}")
        return "error", 0
    except Exception as exc:
        db.set_source_status(sid, "error", f"{type(exc).__name__}: {exc}", synced=True)
        log(f"sync {sid} crashed: {traceback.format_exc(limit=2)}")
        return "error", 0


def _due(source: dict) -> bool:
    last = source.get("last_sync_at")
    if not last:
        return True
    try:
        dt = datetime.fromisoformat(str(last).replace("Z", "+00:00"))
    except ValueError:
        return True
    minutes = max(1, int(source.get("refresh_minutes") or 360))
    return datetime.now(timezone.utc) >= dt + timedelta(minutes=minutes)


def sync_due(force: bool = False, max_workers: int = 3) -> dict:
    if not SYNC_LOCK.acquire(blocking=False):
        return {"ok": False, "reason": "already_running"}
    _STATE.update(running=True, started_at=datetime.now(timezone.utc).isoformat(),
                  last_error=None, last_counts={})
    try:
        sources = db.get_sources(enabled_only=True)
        due = [s for s in sources if force or _due(s)]
        counts: dict[str, int] = {}
        errors: list[str] = []
        if due:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = {pool.submit(sync_source, s, force): s for s in due}
                for fut in as_completed(futures):
                    src = futures[fut]
                    try:
                        status, count = fut.result()
                        counts[src["id"]] = count
                        if status != "ok":
                            errors.append(f"{src['id']}:{status}")
                    except Exception as exc:
                        errors.append(f"{src['id']}:{exc}")
        _STATE["last_counts"] = counts
        _STATE["last_finished"] = datetime.now(timezone.utc).isoformat()
        _STATE["last_error"] = "; ".join(errors[:8]) or None
        return {"ok": True, "sources": len(due), "counts": counts, "errors": errors}
    finally:
        _STATE["running"] = False
        SYNC_LOCK.release()


def sync_one(source_id: str, force: bool = True) -> dict:
    source = db.get_source(source_id)
    if not source:
        return {"ok": False, "reason": "not_found"}
    status, count = sync_source(source, force=force)
    return {"ok": status == "ok", "status": status, "new": count}


def scheduler_loop(stop: threading.Event | None = None) -> None:
    tick = int(config.settings().get("scheduler_tick_seconds", 60))
    while True:
        if stop and stop.is_set():
            return
        try:
            sync_due()
        except Exception:
            log("scheduler error: " + traceback.format_exc(limit=2))
        time.sleep(max(20, tick))


def start_scheduler() -> threading.Thread:
    thread = threading.Thread(target=scheduler_loop, name="history-scheduler", daemon=True)
    thread.start()
    return thread


def state() -> dict:
    return dict(_STATE)
