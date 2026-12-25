# -*- coding: utf-8 -*-
"""Text, time, hashing and matching helpers (stdlib only)."""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")
URL_RE = re.compile(r"https?://\S+")
TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-']+")
CJK_RE = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
CYRILLIC_RE = re.compile(r"[Ѐ-ӿ]")
ARABIC_RE = re.compile(r"[؀-ۿ]")
HANGUL_RE = re.compile(r"[가-힯]")
KANA_RE = re.compile(r"[぀-ヿ]")
THAI_RE = re.compile(r"[฀-๿]")
HEBREW_RE = re.compile(r"[֐-׿]")
DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "for", "with",
    "at", "by", "from", "as", "is", "are", "was", "were", "be", "been", "being",
    "this", "that", "these", "those", "it", "its", "his", "her", "their", "our",
    "says", "said", "say", "after", "before", "over", "under", "into", "about",
    "new", "news", "report", "reports", "reported", "update", "updates", "live",
    "的", "了", "在", "是", "和", "与", "及", "对", "为", "从", "到", "中",
    "据", "报道", "消息", "新闻", "最新", "更新",
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().replace(microsecond=0).isoformat()


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def parse_datetime(value) -> str | None:
    """Parse RFC822 / ISO8601 / common date strings into UTC ISO."""
    if not value:
        return None
    if isinstance(value, datetime):
        return to_iso(value)
    s = str(value).strip()
    if not s:
        return None
    # GDELT DATEADDED: YYYYMMDDHHMMSS
    if re.fullmatch(r"\d{14}", s):
        try:
            return to_iso(datetime.strptime(s, "%Y%m%d%H%M%S"))
        except ValueError:
            pass
    # GDELT SQLDATE: YYYYMMDD
    if re.fullmatch(r"\d{8}", s):
        try:
            return to_iso(datetime.strptime(s, "%Y%m%d"))
        except ValueError:
            pass
    try:
        dt = parsedate_to_datetime(s)
        if dt:
            return to_iso(dt)
    except (TypeError, ValueError, IndexError):
        pass
    text = s.replace("Z", "+00:00")
    try:
        return to_iso(datetime.fromisoformat(text))
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d %b %Y %H:%M:%S"):
        try:
            return to_iso(datetime.strptime(s, fmt))
        except ValueError:
            continue
    return None


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    text = html.unescape(str(value))
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return normalize_space(text)


def normalize_space(value: str | None) -> str:
    if not value:
        return ""
    return SPACE_RE.sub(" ", str(value)).strip()


def normalize_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).lower()
    text = URL_RE.sub(" ", text)
    return normalize_space(text)


def normalize_title(value: str | None) -> str:
    text = normalize_text(value)
    text = re.sub(r"[^\w\s㐀-鿿Ѐ-ӿ؀-ۿ]", " ", text)
    return normalize_space(text)


def clean_url(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith(("utm_", "fbclid", "gclid", "mc_", "ref", "source"))]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def domain_of(url: str | None) -> str:
    if not url:
        return ""
    try:
        return urlsplit(url).netloc.lower().removeprefix("www.")
    except ValueError:
        return ""


def tokens(value: str | None) -> set[str]:
    text = normalize_text(value)
    out: set[str] = set()
    for word in TOKEN_RE.findall(text):
        if len(word) >= 3 and word not in STOPWORDS:
            out.add(word)
    for run in CJK_RE.findall(text):
        pass
    # CJK bigrams
    for seq in re.findall(r"[㐀-鿿]{2,}", text):
        for i in range(len(seq) - 1):
            bg = seq[i:i + 2]
            if bg not in STOPWORDS:
                out.add(bg)
    return out


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def phrase_in(text_lower: str, phrase: str) -> bool:
    """Boundary-aware phrase match for Latin; substring for other scripts."""
    p = normalize_text(phrase)
    if not p:
        return False
    if re.search(r"[a-z]", p):
        pattern = r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])"
        return re.search(pattern, text_lower) is not None
    return p in text_lower


def sha1(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8", "replace")).hexdigest()


def signal_id(source_id: str, external_id: str | None, url: str | None, published_at: str | None) -> str:
    key = "|".join([source_id or "", external_id or "", clean_url(url) or "", published_at or ""])
    return "sig_" + sha1(key)[:24]


def event_id_for(fingerprint: str) -> str:
    return "evt_" + sha1(fingerprint)[:24]


def time_bucket(occurred_at: str | None, precision: str = "day") -> str:
    if not occurred_at:
        return "unknown"
    try:
        dt = datetime.fromisoformat(str(occurred_at).replace("Z", "+00:00"))
    except ValueError:
        return str(occurred_at)[:10].replace("-", "")
    if precision == "minute":
        return dt.strftime("%Y%m%d%H%M")
    if precision == "hour":
        return dt.strftime("%Y%m%d%H")
    if precision == "month":
        return dt.strftime("%Y%m")
    return dt.strftime("%Y%m%d")


def event_fingerprint(domain: str, event_type: str, occurred_at: str | None,
                      precision: str, country: str | None, admin1: str | None,
                      city: str | None, actor_key: str, target_key: str,
                      discriminator: str = "") -> str:
    geo = "|".join([country or "", admin1 or "", city or ""]).lower()
    raw = "|".join([
        domain, event_type, time_bucket(occurred_at, precision), geo,
        actor_key.lower(), target_key.lower(), discriminator,
    ])
    return sha1(raw)


def detect_language(text: str | None) -> str:
    text = str(text or "")
    if not text.strip():
        return "unknown"
    counts = {
        "zh": len(CJK_RE.findall(text)),
        "ru": len(CYRILLIC_RE.findall(text)),
        "ar": len(ARABIC_RE.findall(text)),
        "ko": len(HANGUL_RE.findall(text)),
        "ja": len(KANA_RE.findall(text)),
        "th": len(THAI_RE.findall(text)),
        "he": len(HEBREW_RE.findall(text)),
        "hi": len(DEVANAGARI_RE.findall(text)),
    }
    best, count = max(counts.items(), key=lambda kv: kv[1])
    if count >= 4:
        return best
    return "en"


def truncate(value: str | None, n: int = 240) -> str:
    text = normalize_space(value)
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def safe_int(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def safe_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
