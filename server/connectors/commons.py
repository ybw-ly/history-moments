# -*- coding: utf-8 -*-
"""Wikimedia Commons historical image search."""
from __future__ import annotations

import re
from urllib.parse import quote

from .. import fetch
from ..textutil import detect_language, strip_html, truncate
from .base import MomentItem

YEAR_RE = re.compile(r"\b(1[5-9]\d{2}|20[0-2]\d)\b")


def _meta(ext: dict, key: str) -> str:
    value = (ext.get(key) or {}).get("value") or ""
    return strip_html(str(value)).strip()


def _year(*values) -> int | None:
    for value in values:
        m = YEAR_RE.search(str(value or ""))
        if m:
            return int(m.group(1))
    return None


def fetch_moments(source: dict, state: dict | None = None) -> tuple[list[MomentItem], dict]:
    cfg = source.get("config") or {}
    queries = [q for q in (cfg.get("queries") or []) if q]
    per_query = min(max(int(cfg.get("per_query") or 8), 1), 30)
    max_items = min(max(int(cfg.get("max_items") or 50), 1), 150)
    seen: set[str] = set()
    out: list[MomentItem] = []
    for query in queries:
        params = (
            "https://commons.wikimedia.org/w/api.php?action=query&format=json"
            "&generator=search&gsrnamespace=6&gsrlimit=%d&gsrsearch=%s"
            "&prop=imageinfo&iiprop=url|extmetadata&iiurlwidth=1000"
            % (per_query, quote(query))
        )
        try:
            data = fetch.fetch_json(params)
        except Exception:
            continue
        pages = ((data.get("query") or {}).get("pages") or {}).values()
        for page in pages:
            info = (page.get("imageinfo") or [{}])[0]
            ext = info.get("extmetadata") or {}
            image_url = info.get("thumburl") or info.get("url") or ""
            title = str(page.get("title") or "").removeprefix("File:")
            if not image_url or not title:
                continue
            key = str(page.get("pageid") or title)
            if key in seen:
                continue
            seen.add(key)
            desc = _meta(ext, "ImageDescription") or title
            date_text = _meta(ext, "DateTimeOriginal")
            artist = _meta(ext, "Artist") or "Wikimedia Commons"
            license_name = _meta(ext, "LicenseShortName") or "see file page"
            categories = _meta(ext, "Categories")
            tags = [c.strip() for c in re.split(r"[|,;]", categories) if c.strip()][:8]
            year = _year(date_text, title, desc)
            out.append(MomentItem(
                external_id=key,
                title=truncate(desc, 190),
                description=desc,
                source_url=info.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/{quote(page.get('title',''))}",
                image_url=image_url,
                image_credit=truncate(artist, 200),
                image_license=license_name,
                year=year,
                date_text=date_text,
                date_iso=date_text[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", date_text) else None,
                date_precision="day" if date_text else ("year" if year else "unknown"),
                language=detect_language(desc),
                verification="archive",
                verification_note="Wikimedia Commons 文件；请查看文件页的许可和来源说明。",
                confidence=0.85,
                tags=tags,
                payload={"query": query, "file_title": title},
            ))
            if len(out) >= max_items:
                return out, {}
    return out, {}
