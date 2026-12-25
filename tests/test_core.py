# -*- coding: utf-8 -*-
"""Offline tests for History Moments."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from server import config

_TMP = Path(tempfile.mkdtemp(prefix="history_moments_test_"))
config.DATA_DIR = _TMP
config.MEDIA_DIR = _TMP / "media"
config.DB_PATH = _TMP / "moments.db"
config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)

from server import db  # noqa: E402
from server.connectors import commons, fxtwitter, wikipedia  # noqa: E402


def setUpModule():
    db.reset_connection()
    db.init_db()


class FxTwitterTests(unittest.TestCase):
    def test_parse_photo_and_skip_reply(self):
        data = {
            "code": 200,
            "results": [
                {
                    "id": "1", "url": "https://x.com/HistoryInMemes/status/1",
                    "text": "In 1969, Apollo 11 landed on the Moon. #history",
                    "author": {"screen_name": "HistoryInMemes", "name": "History in Memes"},
                    "created_at": "Tue Oct 28 12:00:00 +0000 2026",
                    "lang": "en", "likes": 10,
                    "media": {"photos": [{"type": "photo", "url": "https://example.com/a.jpg"}]},
                },
                {
                    "id": "2", "text": "reply", "replying_to": "someone",
                    "media": {"photos": [{"type": "photo", "url": "https://example.com/b.jpg"}]},
                },
            ],
        }
        source = {"id": "x-test", "config": {"handle": "HistoryInMemes"}}
        items = fxtwitter.parse_statuses(data, source)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].year, 1969)
        self.assertEqual(items[0].media_type, "photo")
        self.assertIn("Apollo 11", items[0].title)
        self.assertEqual(items[0].verification, "social")

    def test_video_uses_thumbnail(self):
        data = {"results": [{
            "id": "3", "text": "A 1945 newsreel.", "url": "https://x.com/a/status/3",
            "author": {"name": "Past Pixels"},
            "media": {"all": [{"type": "video", "thumbnail_url": "https://example.com/t.jpg"}]},
        }]}
        items = fxtwitter.parse_statuses(data, {"id": "x", "config": {"handle": "x"}})
        self.assertEqual(items[0].image_url, "https://example.com/t.jpg")
        self.assertEqual(items[0].media_type, "video")
        self.assertEqual(items[0].year, 1945)


class CommonsTests(unittest.TestCase):
    def test_year_extraction(self):
        self.assertEqual(commons._year("1914-08-02", "Munich"), 1914)
        self.assertEqual(commons._year("unknown", "Apollo 11 (1969)"), 1969)
        self.assertIsNone(commons._year("no date", "portrait"))


class WikipediaTests(unittest.TestCase):
    def test_dates_include_today(self):
        dates = wikipedia._dates({"dates": ["08/02", "07/20"], "max_dates": 3})
        self.assertIn((8, 2), dates)
        self.assertIn((7, 20), dates)
        self.assertLessEqual(len(dates), 3)


class StorageTests(unittest.TestCase):
    def test_upsert_and_query(self):
        moment = {
            "source_id": "test", "source_name": "Test", "source_tier": "archive",
            "external_id": "1", "title": "Moon landing", "description": "Apollo 11",
            "year": 1969, "tags": ["space"], "verification": "archive",
            "fingerprint": "test:1", "image_path": "media/x.jpg",
        }
        mid, created = db.upsert_moment(moment)
        self.assertTrue(created)
        _, created2 = db.upsert_moment(moment)
        self.assertFalse(created2)
        rows, total = db.query_moments(q="Moon", limit=10)
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["id"], mid)
        rows, _ = db.query_moments(year_from=1960, year_to=1970, has_image=True)
        self.assertEqual(len(rows), 1)
        self.assertIsNotNone(db.get_moment(mid))

    def test_stats(self):
        db.upsert_moment({
            "source_id": "test2", "source_name": "Test 2", "external_id": "2",
            "title": "Berlin Wall", "year": 1989, "fingerprint": "test:2",
        })
        s = db.stats()
        self.assertGreaterEqual(s["moments"], 1)
        self.assertGreaterEqual(len(s["by_source"]), 1)


if __name__ == "__main__":
    unittest.main()
