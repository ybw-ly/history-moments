# -*- coding: utf-8 -*-
"""Connector registry for History Moments."""
from __future__ import annotations

from . import commons, fxtwitter, wikipedia
from .base import MomentItem

CONNECTORS = {
    "fxtwitter": fxtwitter.fetch_moments,
    "wikipedia": wikipedia.fetch_moments,
    "commons": commons.fetch_moments,
}


def fetch_source(source: dict, state: dict | None = None):
    fn = CONNECTORS.get(source.get("kind"))
    if not fn:
        raise ValueError(f"unknown connector kind: {source.get('kind')}")
    return fn(source, state or {})


__all__ = ["MomentItem", "CONNECTORS", "fetch_source"]
