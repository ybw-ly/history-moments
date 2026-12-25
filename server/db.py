# -*- coding: utf-8 -*-
"""SQLite storage for History Moments."""
from __future__ import annotations

import json
import sqlite3
import threading
from hashlib import sha1
from typing import Any

from . import config
from .textutil import now_iso, parse_datetime

_local = threading.local()

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  url TEXT,
  homepage TEXT,
  license TEXT,
  attribution TEXT,
  tier TEXT,
  country TEXT,
  language TEXT,
  enabled INTEGER DEFAULT 1,
  refresh_minutes INTEGER DEFAULT 360,
  last_sync_at TEXT,
  last_status TEXT,
  last_error TEXT,
  config_json TEXT,
  created_at TEXT,
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS moments (
  id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  source_name TEXT,
  source_tier TEXT,
  external_id TEXT,
  title TEXT NOT NULL,
  description TEXT,
  year INTEGER,
  date_text TEXT,
  date_iso TEXT,
  date_precision TEXT,
  location TEXT,
  country TEXT,
  people_json TEXT,
  tags_json TEXT,
  image_url TEXT,
  image_path TEXT,
  image_credit TEXT,
  image_license TEXT,
  media_type TEXT DEFAULT 'photo',
  source_url TEXT,
  verification TEXT,
  verification_note TEXT,
  confidence REAL DEFAULT 0.5,
  language TEXT,
  fingerprint TEXT NOT NULL UNIQUE,
  published_at TEXT,
  fetched_at TEXT,
  created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_moments_year ON moments(year DESC);
CREATE INDEX IF NOT EXISTS idx_moments_source ON moments(source_id);
CREATE INDEX IF NOT EXISTS idx_moments_created ON moments(created_at DESC);

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
"""


def _published(value) -> str | None:
    """复用本项目的 UTC 日期约定。无效数据不能排在有发布日期的记录之前。"""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return parse_datetime(value)
    except (ValueError, OverflowError, OSError, TypeError):
        return None


def same_content(moment: dict, conn=None) -> str | None:
    """只合并同源、同年月标记、同标题、同描述、同图片的完整重复项。"""
    values = [moment.get(k) for k in ("source_id", "title", "description", "image_url")]
    if not all(isinstance(v, str) and v.strip() for v in values):
        return None
    conn = conn if conn is not None else connect()
    row = conn.execute(
        """SELECT id FROM moments WHERE source_id=? AND title=? AND description=? AND image_url=?
           AND year IS ? AND date_iso IS ? AND date_text IS ? ORDER BY id LIMIT 1""",
        (*values, moment.get("year"), moment.get("date_iso"), moment.get("date_text")),
    ).fetchone()
    return row["id"] if row is not None else None


def connect() -> sqlite3.Connection:
    config.ensure_dirs()
    path = str(config.DB_PATH)
    conn = getattr(_local, "conn", None)
    if conn is not None and getattr(_local, "path", None) == path:
        return conn
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.create_function("valid_time", 1, _published, deterministic=True)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA foreign_keys=ON")
    _local.conn = conn
    _local.path = path
    return conn


def reset_connection() -> None:
    conn = getattr(_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
    _local.conn = None
    _local.path = None


def init_db() -> None:
    config.ensure_dirs()
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.commit()
    _seed_demo()


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _loads(value, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def _moment_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["published_at"] = _published(d.get("published_at"))
    d["people"] = _loads(d.pop("people_json", None), [])
    d["tags"] = _loads(d.pop("tags_json", None), [])
    return d


def _source_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["config"] = _loads(d.pop("config_json", None), {})
    return d


def upsert_source(src: dict) -> None:
    now = now_iso()
    with connect() as conn:
        conn.execute(
            """INSERT INTO sources(id,name,kind,url,homepage,license,attribution,tier,
                 country,language,enabled,refresh_minutes,config_json,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET
                 name=excluded.name, kind=excluded.kind, url=excluded.url,
                 homepage=excluded.homepage, license=excluded.license,
                 attribution=excluded.attribution, tier=excluded.tier,
                 country=excluded.country, language=excluded.language,
                 enabled=excluded.enabled, refresh_minutes=excluded.refresh_minutes,
                 config_json=excluded.config_json, updated_at=excluded.updated_at""",
            (
                src["id"], src.get("name") or src["id"], src.get("kind"),
                src.get("url"), src.get("homepage"), src.get("license"),
                src.get("attribution"), src.get("tier"), src.get("country"),
                src.get("language"), 1 if src.get("enabled", True) else 0,
                int(src.get("refresh_minutes") or 360),
                _json(src.get("config") or {}), now, now,
            ),
        )
        conn.commit()


def get_sources(enabled_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM sources"
    if enabled_only:
        sql += " WHERE enabled=1"
    sql += " ORDER BY name"
    with connect() as conn:
        rows = conn.execute(sql).fetchall()
    return [_source_dict(r) for r in rows]


def get_source(source_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
    return _source_dict(row) if row else None


def set_source_status(source_id: str, status: str, error: str | None = None,
                      synced: bool = False) -> None:
    now = now_iso()
    with connect() as conn:
        if synced:
            conn.execute(
                "UPDATE sources SET last_status=?, last_error=?, last_sync_at=?, updated_at=? WHERE id=?",
                (status, (error or "")[:800], now, now, source_id),
            )
        else:
            conn.execute(
                "UPDATE sources SET last_status=?, last_error=?, updated_at=? WHERE id=?",
                (status, (error or "")[:800], now, source_id),
            )
        conn.commit()


def upsert_moment(moment: dict) -> tuple[str, bool]:
    fp = moment["fingerprint"]
    mid = moment.get("id") or ("hm_" + sha1(fp.encode("utf-8")).hexdigest()[:16])
    now = now_iso()
    with connect() as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        first = conn.execute("SELECT id FROM moments WHERE fingerprint=?", (fp,)).fetchone()
        existing = first["id"] if first is not None else same_content(moment, conn)
        if existing:
            return existing, False
        cur = conn.execute(
            """INSERT OR IGNORE INTO moments(
                 id,source_id,source_name,source_tier,external_id,title,description,
                 year,date_text,date_iso,date_precision,location,country,people_json,
                 tags_json,image_url,image_path,image_credit,image_license,media_type,
                 source_url,verification,verification_note,confidence,language,
                 fingerprint,published_at,fetched_at,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                mid, moment.get("source_id"), moment.get("source_name"),
                moment.get("source_tier"), moment.get("external_id"),
                moment.get("title") or "(untitled)", moment.get("description"),
                moment.get("year"), moment.get("date_text"), moment.get("date_iso"),
                moment.get("date_precision"), moment.get("location"), moment.get("country"),
                _json(moment.get("people") or []), _json(moment.get("tags") or []),
                moment.get("image_url"), moment.get("image_path"),
                moment.get("image_credit"), moment.get("image_license"),
                moment.get("media_type") or "photo", moment.get("source_url"),
                moment.get("verification"), moment.get("verification_note"),
                float(moment.get("confidence") or 0.5), moment.get("language"),
                fp, _published(moment.get("published_at")), now, now,
            ),
        )
        conn.commit()
        return mid, cur.rowcount > 0


def query_moments(q: str | None = None, year_from: int | None = None,
                  year_to: int | None = None, source_id: str | None = None,
                  has_image: bool = False, sort: str = "recent",
                  limit: int = 60, offset: int = 0) -> tuple[list[dict], int]:
    where = ["1=1"]
    params: list[Any] = []
    if q:
        like = f"%{q}%"
        where.append("(title LIKE ? OR description LIKE ? OR tags_json LIKE ? OR people_json LIKE ? OR location LIKE ?)")
        params.extend([like] * 5)
    if year_from is not None:
        where.append("year >= ?")
        params.append(int(year_from))
    if year_to is not None:
        where.append("year <= ?")
        params.append(int(year_to))
    if source_id:
        where.append("source_id=?")
        params.append(source_id)
    if has_image:
        where.append("image_path IS NOT NULL AND image_path!=''")
    order = {
        "recent": "valid_time(published_at) DESC, created_at DESC, id DESC",
        "year_desc": "COALESCE(year,0) DESC, valid_time(published_at) DESC, created_at DESC, id DESC",
        "year_asc": "COALESCE(year,9999) ASC, valid_time(published_at) DESC, created_at DESC, id DESC",
        "oldest": "created_at ASC",
    }.get(sort, "valid_time(published_at) DESC, created_at DESC, id DESC")
    sql_where = " AND ".join(where)
    with connect() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM moments WHERE {sql_where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM moments WHERE {sql_where} ORDER BY {order} LIMIT ? OFFSET ?",
            (*params, int(limit), int(offset)),
        ).fetchall()
    return [_moment_dict(r) for r in rows], total


def get_moment(moment_id: str) -> dict | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM moments WHERE id=?", (moment_id,)).fetchone()
    return _moment_dict(row) if row else None


def random_moment() -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM moments WHERE image_path IS NOT NULL AND image_path!='' ORDER BY RANDOM() LIMIT 1"
        ).fetchone()
    return _moment_dict(row) if row else None


def source_counts() -> dict[str, int]:
    with connect() as conn:
        return {r[0]: r[1] for r in conn.execute(
            "SELECT source_id, COUNT(*) FROM moments GROUP BY source_id")}


def stats() -> dict:
    with connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM moments").fetchone()[0]
        with_image = conn.execute(
            "SELECT COUNT(*) FROM moments WHERE image_path IS NOT NULL AND image_path!=''"
        ).fetchone()[0]
        sources = conn.execute("SELECT COUNT(*) FROM sources WHERE enabled=1").fetchone()[0]
        by_source = [dict(r) for r in conn.execute(
            "SELECT source_id, source_name, COUNT(*) n FROM moments GROUP BY source_id ORDER BY n DESC"
        )]
        by_decade = [dict(r) for r in conn.execute(
            """SELECT (year/10)*10 decade, COUNT(*) n FROM moments
               WHERE year IS NOT NULL GROUP BY decade ORDER BY decade DESC LIMIT 30"""
        )]
        years = conn.execute("SELECT MIN(year), MAX(year) FROM moments WHERE year IS NOT NULL").fetchone()
    return {
        "moments": total, "with_image": with_image, "sources": sources,
        "by_source": by_source, "by_decade": by_decade,
        "year_min": years[0], "year_max": years[1],
    }


def _seed_demo() -> None:
    """Seed the user's example so the gallery is not empty on first run."""
    image_path = config.MEDIA_DIR / "sample-hitler-1914.png"
    if not image_path.exists():
        return
    with connect() as conn:
        if conn.execute("SELECT 1 FROM meta WHERE key='demo_seeded'").fetchone():
            return
    fp = "demo:hitler-odeonsplatz:1914-08-02"
    moment = {
        "id": "hm_demo_hitler_1914",
        "source_id": "demo",
        "source_name": "示例 · 网络流传照片",
        "source_tier": "unverified",
        "external_id": "demo-hitler-1914",
        "title": "1914 年慕尼黑音乐厅广场：人群中的年轻希特勒？",
        "description": (
            "常见说法：1914 年 8 月 2 日，25 岁的阿道夫·希特勒（Adi）在慕尼黑音乐厅广场"
            "庆祝第一次世界大战爆发。\n\n"
            "这张照片在网络上流传很广，但照片中人物是否为希特勒、具体拍摄日期和地点"
            "仍存在争议。它适合作为“历史照片需要核实”的示例，不应直接当作确定事实引用。"
        ),
        "year": 1914,
        "date_text": "1914-08-02",
        "date_iso": "1914-08-02",
        "date_precision": "day",
        "location": "慕尼黑音乐厅广场（Odeonsplatz）",
        "country": "DE",
        "people": ["Adolf Hitler"],
        "tags": ["一战", "历史照片", "争议", "慕尼黑"],
        "image_path": "media/sample-hitler-1914.png",
        "image_credit": "用户提供的示例图片",
        "image_license": "unknown / historical photograph",
        "media_type": "photo",
        "source_url": "",
        "verification": "disputed",
        "verification_note": "人物身份与拍摄日期存在争议；请以档案馆或历史研究为准。",
        "confidence": 0.25,
        "language": "zh",
        "fingerprint": fp,
        "published_at": now_iso(),
    }
    upsert_moment(moment)
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('demo_seeded','1')")
        conn.commit()
