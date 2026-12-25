# -*- coding: utf-8 -*-
"""X/Twitter historical accounts via the public FxTwitter bridge."""
from __future__ import annotations

import re
from urllib.parse import quote

from .. import fetch
from ..textutil import detect_language, parse_datetime, truncate
from .base import MomentItem

YEAR_RE = re.compile(r"\b(1[5-9]\d{2}|20[0-2]\d)\b")
HASHTAG_RE = re.compile(r"#([\wÀ-ɏ]{2,40})")


def _pick_media(media: dict) -> tuple[str, str]:
    photos = media.get("photos") or []
    if photos:
        return photos[0].get("url") or "", "photo"
    all_media = media.get("all") or []
    for item in all_media:
        if item.get("type") == "photo" and item.get("url"):
            return item["url"], "photo"
    for item in all_media:
        if item.get("type") == "video" and item.get("thumbnail_url"):
            return item["thumbnail_url"], "video"
    return "", "photo"


def _year(text: str) -> int | None:
    m = YEAR_RE.search(text or "")
    return int(m.group(1)) if m else None


def parse_statuses(data: dict, source: dict) -> list[MomentItem]:
    cfg = source.get("config") or {}
    handle = str(cfg.get("handle") or source.get("handle") or "").lstrip("@")
    include_replies = bool(cfg.get("include_replies"))
    include_retweets = bool(cfg.get("include_retweets"))
    out: list[MomentItem] = []
    for item in data.get("results") or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        if item.get("replying_to") and not include_replies:
            continue
        if item.get("reposted_by") and not include_retweets:
            continue
        if text.startswith("RT @") and not include_retweets:
            continue
        image_url, media_type = _pick_media(item.get("media") or {})
        if not image_url:
            continue
        author = item.get("author") or {}
        name = author.get("name") or author.get("screen_name") or handle
        first = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
        title = truncate(first.replace("\n", " "), 180)
        tags = [h.strip() for h in HASHTAG_RE.findall(text)[:8]]
        out.append(MomentItem(
            external_id=str(item.get("id") or item.get("url") or ""),
            title=title or truncate(text, 180),
            description=text,
            source_url=item.get("url") or "",
            image_url=image_url,
            image_credit=f"{name} / X",
            image_license="social-public; link to original",
            media_type=media_type,
            year=_year(text),
            date_text="",
            date_precision="unknown",
            published_at=parse_datetime(item.get("created_at")),
            language=item.get("lang") or detect_language(text),
            verification="social",
            verification_note="社交媒体历史账号；标题、人物身份和日期可能不准确，请点原文核实。",
            confidence=0.4,
            tags=tags,
            payload={
                "handle": author.get("screen_name") or handle,
                "likes": item.get("likes"), "reposts": item.get("reposts"),
                "views": item.get("views"),
            },
        ))
    return out


def fetch_moments(source: dict, state: dict | None = None) -> tuple[list[MomentItem], dict]:
    cfg = source.get("config") or {}
    handle = str(cfg.get("handle") or source.get("handle") or "").lstrip("@")
    if not handle:
        raise ValueError("fxtwitter source needs config.handle")
    count = min(max(int(cfg.get("count") or 30), 1), 100)
    url = f"https://api.fxtwitter.com/2/profile/{quote(handle)}/statuses?count={count}"
    data = fetch.fetch_json(url, headers={"Accept": "application/json"})
    if not isinstance(data, dict) or data.get("code") not in (None, 200):
        raise fetch.FetchError(f"FxTwitter error: {data!r}"[:300])
    return parse_statuses(data, source), {}
