# src/collector.py
# ECO INTELLIGENCE v5.1 — جمع‌آوری اخبار از RSS feeds

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import feedparser
import requests
from bs4 import BeautifulSoup

from src.config import (
    FEED_MAX_ITEMS_PER_RUN,
    FEED_TIMEOUT_SECONDS,
    USER_AGENT,
    FeedConfig,
)
from src.models import NewsItem
from src.utils import _utcnow, _parse_dt, clean_text, make_uid, normalize_persian

log = logging.getLogger("eco.pipeline.collector")

# هدر HTTP برای همه درخواست‌ها
_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept":     "application/rss+xml, application/xml, text/xml, */*",
    "Accept-Language": "fa,en;q=0.9",
}

# تعداد ثانیه انتظار بین درخواست‌های متوالی
_POLITE_DELAY = 0.5


# ══════════════════════════════════════════════════════════════════════
#  تابع اصلی — جمع‌آوری از همه فیدها
# ══════════════════════════════════════════════════════════════════════

def collect_all_feeds(
    feeds: List[FeedConfig],
) -> Tuple[List[NewsItem], Dict[str, dict]]:
    """
    از همه فیدهای داده‌شده خبر جمع‌آوری می‌کند.

    Args:
        feeds: لیست FeedConfig — معمولاً از get_all_feeds()

    Returns:
        (all_items, by_feed)
        - all_items: همه NewsItem های جمع‌آوری‌شده
        - by_feed: نتیجه هر فید به شکل dict با کلیدهای
                   ok / count / error / duration_ms
    """
    all_items: List[NewsItem] = []
    by_feed:   Dict[str, dict] = {}

    total = len(feeds)
    log.info("شروع جمع‌آوری از %d منبع", total)

    for idx, feed in enumerate(feeds, start=1):
        log.debug("[%d/%d] %s", idx, total, feed.name)

        t0 = time.monotonic()
        items, error = _fetch_feed(feed)
        elapsed_ms = int((time.monotonic() - t0) * 1000)

        if error:
            log.warning("❌ %s | %s | %dms", feed.name, error, elapsed_ms)
            by_feed[feed.name] = {
                "ok":          False,
                "count":       0,
                "error":       error,
                "duration_ms": elapsed_ms,
            }
        else:
            log.info(
                "✅ %-35s | %2d خبر | %dms",
                feed.name[:35], len(items), elapsed_ms,
            )
            all_items.extend(items)
            by_feed[feed.name] = {
                "ok":          True,
                "count":       len(items),
                "error":       None,
                "duration_ms": elapsed_ms,
            }

        # تأخیر مؤدبانه بین درخواست‌ها
        if idx < total:
            time.sleep(_POLITE_DELAY)

    successful = sum(1 for v in by_feed.values() if v["ok"])
    log.info(
        "جمع‌آوری تمام شد: %d/%d منبع موفق | %d خبر",
        successful, total, len(all_items),
    )
    return all_items, by_feed


# ══════════════════════════════════════════════════════════════════════
#  دریافت یک فید
# ══════════════════════════════════════════════════════════════════════

def _fetch_feed(
    feed: FeedConfig,
) -> Tuple[List[NewsItem], Optional[str]]:
    """
    محتوای یک فید RSS را دریافت و parse می‌کند.

    Returns:
        (items, error_string_or_None)
    """
    try:
        content = _download_feed(feed.url)
    except Exception as exc:
        return [], _short_error(exc)

    try:
        parsed = feedparser.parse(content)
    except Exception as exc:
        return [], f"feedparser error: {_short_error(exc)}"

    if not parsed.entries:
        # بررسی bozo (فید معیوب)
        if getattr(parsed, "bozo", False):
            bozo_exc = getattr(parsed, "bozo_exception", None)
            return [], f"bozo feed: {bozo_exc}"
        return [], "no entries"

    items = _parse_entries(parsed.entries, feed)
    return items, None


def _download_feed(url: str) -> bytes:
    """
    فید را با requests دانلود می‌کند.
    خطاهای شبکه را raise می‌کند.
    """
    resp = requests.get(
        url,
        headers=_HEADERS,
        timeout=FEED_TIMEOUT_SECONDS,
        allow_redirects=True,
        verify=True,
    )
    resp.raise_for_status()
    return resp.content


# ══════════════════════════════════════════════════════════════════════
#  تبدیل entries به NewsItem
# ══════════════════════════════════════════════════════════════════════

def _parse_entries(
    entries: list,
    feed: FeedConfig,
) -> List[NewsItem]:
    """لیست entry های feedparser را به NewsItem تبدیل می‌کند."""
    items: List[NewsItem] = []
    seen_urls: set[str] = set()

    for entry in entries[:FEED_MAX_ITEMS_PER_RUN]:
        try:
            item = _entry_to_news_item(entry, feed)
        except Exception as exc:
            log.debug("خطا در تبدیل entry: %s", exc)
            continue

        if not item:
            continue

        # حذف تکراری در سطح فید
        if item.url in seen_urls:
            continue
        seen_urls.add(item.url)

        items.append(item)

    return items


def _entry_to_news_item(
    entry,
    feed: FeedConfig,
) -> Optional[NewsItem]:
    """یک feedparser entry را به NewsItem تبدیل می‌کند."""

    # ── URL ───────────────────────────────────────────────────────────
    url = (
        getattr(entry, "link", None)
        or getattr(entry, "id",   None)
        or ""
    ).strip()

    if not url or not url.startswith("http"):
        return None

    # ── عنوان ────────────────────────────────────────────────────────
    title = normalize_persian(
        clean_text(getattr(entry, "title", "") or "", max_len=300)
    )
    if not title:
        return None

    # ── خلاصه ────────────────────────────────────────────────────────
    summary = _extract_summary(entry)

    # ── زمان انتشار ───────────────────────────────────────────────────
    published_at = _extract_published(entry)

    # ── شناسه یکتا ───────────────────────────────────────────────────
    uid = make_uid(url, title)

    return NewsItem(
        uid=uid,
        title=title,
        url=url,
        summary=summary,
        source_name=feed.name,
        language=feed.language,
        geo_scope=feed.geo_scope,
        category=list(feed.categories),
        published_at=published_at,
        fetched_at=_utcnow(),
        keyword_score=0.0,       # توسط filter.py محاسبه می‌شود
        priority_score=feed.weight_boost,
        sentiment=None,
        topics=[],
        ai_analyzed=False,
        ai_summary=None,
        action_needed=None,
        sent_to_telegram=False,
    )


def _extract_summary(entry) -> str:
    """بهترین خلاصه را از entry استخراج می‌کند."""
    # ترتیب اولویت: summary → content[0] → description
    raw = ""

    summary = getattr(entry, "summary", None) or ""
    if summary:
        raw = summary
    else:
        content = getattr(entry, "content", None)
        if content and isinstance(content, list):
            raw = content[0].get("value", "") if isinstance(content[0], dict) else ""
        if not raw:
            raw = getattr(entry, "description", "") or ""

    # پاک‌سازی HTML
    if raw and ("<" in raw):
        try:
            raw = BeautifulSoup(raw, "lxml").get_text(separator=" ")
        except Exception:
            pass

    return normalize_persian(clean_text(raw, max_len=500))


def _extract_published(entry) -> Optional[datetime]:
    """زمان انتشار را از entry استخراج می‌کند."""
    # feedparser معمولاً published_parsed (time.struct_time) دارد
    parsed_time = getattr(entry, "published_parsed", None)
    if parsed_time:
        try:
            return datetime(
                *parsed_time[:6],
                tzinfo=timezone.utc,
            )
        except Exception:
            pass

    # fallback: رشته published
    pub_str = getattr(entry, "published", None) or getattr(entry, "updated", None)
    if pub_str:
        return _parse_dt(pub_str)

    return None


# ══════════════════════════════════════════════════════════════════════
#  توابع کمکی
# ══════════════════════════════════════════════════════════════════════

def _short_error(exc: Exception) -> str:
    """پیام خطا را کوتاه می‌کند (حداکثر ۱۲۰ کاراکتر)."""
    msg = str(exc)
    exc_type = type(exc).__name__

    # پیام‌های رایج را ساده‌تر نمایش بده
    if "timeout" in msg.lower() or "timed out" in msg.lower():
        return "Timeout"
    if "name or service not known" in msg.lower() or "nodename" in msg.lower():
        return "DNS fail"
    if "ssl" in msg.lower() or "certificate" in msg.lower():
        return "SSL error"
    if "connection refused" in msg.lower():
        return "Connection refused"
    if "404" in msg:
        return "HTTP 404"
    if "403" in msg:
        return "HTTP 403"
    if "429" in msg:
        return "HTTP 429 (rate limit)"

    return f"{exc_type}: {msg[:80]}"


def get_feed_stats(by_feed: Dict[str, dict]) -> dict:
    """
    خلاصه آمار جمع‌آوری را از by_feed حساب می‌کند.

    Returns:
        dict با کلیدهای: total, successful, failed, total_items,
                         avg_duration_ms, failed_sources
    """
    total      = len(by_feed)
    successful = sum(1 for v in by_feed.values() if v["ok"])
    failed     = total - successful
    total_items = sum(v["count"] for v in by_feed.values())

    durations = [v["duration_ms"] for v in by_feed.values() if v["duration_ms"]]
    avg_duration = int(sum(durations) / len(durations)) if durations else 0

    failed_sources = [
        {"name": name, "error": v["error"]}
        for name, v in by_feed.items()
        if not v["ok"]
    ]

    return {
        "total":           total,
        "successful":      successful,
        "failed":          failed,
        "total_items":     total_items,
        "avg_duration_ms": avg_duration,
        "failed_sources":  failed_sources,
    }
