# -*- coding: utf-8 -*-
"""Configuration loader for History Moments."""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
MEDIA_DIR = DATA_DIR / "media"
WEB_DIR = ROOT / "web"
DB_PATH = Path(os.environ.get("HISTORY_DB", str(DATA_DIR / "moments.db")))

_cache: dict[str, tuple[float, object]] = {}


def load_json(name: str, default=None):
    path = CONFIG_DIR / name
    if not path.exists():
        return default
    mtime = path.stat().st_mtime
    hit = _cache.get(name)
    if hit and hit[0] == mtime:
        return hit[1]
    with open(path, "r", encoding="utf-8") as f:
        value = json.load(f)
    _cache[name] = (mtime, value)
    return value


def settings() -> dict:
    base = {
        "user_agent": "HistoryMoments/0.1 (personal local archive)",
        "timeout_seconds": 25,
        "max_image_bytes": 8 * 1024 * 1024,
        "scheduler_tick_seconds": 60,
        "default_limit": 60,
    }
    base.update((load_json("settings.json", {}) or {}))
    return base


def sources_config() -> list[dict]:
    return (load_json("sources.json", {"sources": []}) or {}).get("sources", [])


def ensure_dirs() -> None:
    for p in (DATA_DIR, MEDIA_DIR):
        p.mkdir(parents=True, exist_ok=True)
