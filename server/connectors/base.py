# -*- coding: utf-8 -*-
"""Base types for History Moments connectors."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class MomentItem:
    external_id: str
    title: str
    description: str = ""
    source_url: str = ""
    image_url: str = ""
    image_credit: str = ""
    image_license: str = ""
    media_type: str = "photo"
    year: int | None = None
    date_text: str = ""
    date_iso: str | None = None
    date_precision: str = "unknown"
    location: str = ""
    country: str | None = None
    people: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    published_at: str | None = None
    language: str = "en"
    verification: str = "unverified"
    verification_note: str = ""
    confidence: float = 0.4
    payload: dict[str, Any] | None = None
