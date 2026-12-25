# -*- coding: utf-8 -*-
"""Wikipedia 'On This Day' selected anniversaries."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import quote

from .. import fetch
from ..textutil import sha1, strip_html, truncate
from .base import MomentItem


def _page_images(titles: list[str]) -> dict[str, str]:
    if not titles:
        return {}
    url = (
        "https://en.wikipedia.org/w/api.php?action=query&format=json&redirects=1"
        "&prop=pageimages&piprop=thumbnail&pithumbsize=900&titles="
        + quote("|".join(titles[:50]), safe="|")
    )
    try:
        data = fetch.fetch_json(url)
    except Exception:
        return {}
    out: dict[str, str] = {}
    for page in ((data.get("query") or {}).get("pages") or {}).values():
        thumb = (page.get("thumbnail") or {}).get("source")
        if page.get("title") and thumb:
            out[page["title"]] = thumb
    return out


def _dates(cfg: dict) -> list[tuple[int, int]]:
    raw = cfg.get("dates") or []
    out: list[tuple[int, int]] = []
    now = datetime.now(timezone.utc)
    for value in ["today", *raw]:
        if value == "today":
            mm, dd = now.month, now.day
        else:
            m = re.match(r"^(\d{1,2})[/-](\d{1,2})$", str(value))
            if not m:
                continue
            mm, dd = int(m.group(1)), int(m.group(2))
        if (mm, dd) not in out:
            out.append((mm, dd))
    return out[: int(cfg.get("max_dates") or 12)]


def fetch_moments(source: dict, state: dict | None = None) -> tuple[list[MomentItem], dict]:
    cfg = source.get("config") or {}
    max_items = min(max(int(cfg.get("max_items") or 60), 1), 200)
    dates = _dates(cfg)
    entries: list[dict] = []
    for mm, dd in dates:
        url = f"https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/selected/{mm:02d}/{dd:02d}"
        try:
            data = fetch.fetch_json(url)
        except Exception:
            continue
        for event in data.get("selected") or []:
            event["_mm"] = mm
            event["_dd"] = dd
            entries.append(event)
            if len(entries) >= max_items:
                break
        if len(entries) >= max_items:
            break

    titles: list[str] = []
    for event in entries:
        pages = event.get("pages") or []
        if pages and pages[0].get("title"):
            titles.append(pages[0]["title"].replace(" ", "_"))
    thumbs = _page_images(titles)

    out: list[MomentItem] = []
    for event in entries:
        text = strip_html(event.get("text") or "")
        year = event.get("year")
        if not text or not year:
            continue
        pages = event.get("pages") or []
        page = pages[0] if pages else {}
        page_title = page.get("title") or ""
        page_url = (page.get("content_urls") or {}).get("desktop", {}).get("page") or (
            f"https://en.wikipedia.org/wiki/{quote(page_title.replace(' ', '_'))}" if page_title else ""
        )
        image_url = thumbs.get(page_title.replace(" ", "_")) or thumbs.get(page_title) or ""
        mm, dd = event["_mm"], event["_dd"]
        out.append(MomentItem(
            external_id=f"otd:{year}:{sha1(text)[:12]}",
            title=truncate(text, 190),
            description=text,
            source_url=page_url,
            image_url=image_url,
            image_credit="Wikipedia / Wikimedia Commons",
            image_license="Wikimedia Commons; check the file page for the exact license",
            year=int(year),
            date_text=f"{year:04d}-{mm:02d}-{dd:02d}",
            date_iso=f"{year:04d}-{mm:02d}-{dd:02d}",
            date_precision="day",
            published_at=None,
            language="en",
            verification="archive",
            verification_note="维基百科 On This Day 条目；日期和表述可能有争议，请查看条目来源。",
            confidence=0.75,
            tags=["On this day", "history"],
            payload={"page": page_title, "month_day": f"{mm:02d}-{dd:02d}"},
        ))
    return out, {}
