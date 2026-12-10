# src/collector.py
# ECO Intelligence v5.1 — جمع‌آوری اخبار از همه منابع RSS

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import feedparser
import requests

from src.config import (
    FEED_TIMEOUT_SECONDS,
    HTTP_HEADERS,
    MAX_ITEMS_PER_FEED,
    get_all_feeds,
)
from src.models import NewsItem
from src.utils import _utcnow

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


# ─── helpers ──────────────────────────────────────────────────────────────────

def _make_uid(url: str, title: str) -> str:
    """ساخت شناسه یکتا از URL و عنوان خبر."""
    raw = f"{url.strip()}::{title.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _parse_datetime(entry: Any) -> Optional[datetime]:
    """استخراج زمان انتشار از entry فیدپارسر."""
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        val = getattr(entry, attr, None)
        if val:
            try:
                dt = datetime(*val[:6], tzinfo=timezone.utc)
                return dt
            except Exception:
                pass
    return None


def _entry_to_item(entry: Any, feed_name: str, lang: str) -> Optional[NewsItem]:
    """تبدیل یک entry فیدپارسر به NewsItem."""
    try:
        title = getattr(entry, "title", "").strip()
        url   = getattr(entry, "link",  "").strip()

        if not title or not url:
            return None

        # خلاصه خبر
        summary = ""
        if hasattr(entry, "summary"):
            summary = entry.summary.strip()
        elif hasattr(entry, "description"):
            summary = entry.description.strip()

        # پاک‌سازی تگ‌های HTML از خلاصه
        if summary:
            try:
                from bs4 import BeautifulSoup
                summary = BeautifulSoup(summary, "lxml").get_text(separator=" ").strip()
            except Exception:
                pass
        # کوتاه‌کردن خلاصه
        if len(summary) > 500:
            summary = summary[:497] + "..."

        uid          = _make_uid(url, title)
        published_at = _parse_datetime(entry)
        fetched_at   = _utcnow()

        item = NewsItem(
            uid=uid,
            title=title,
            url=url,
            source_name=feed_name,
            language=lang,
            published_at=published_at,
            fetched_at=fetched_at,
            summary=summary,
            full_text="",
            keywords=[],
            sentiment="neutral",
            priority="medium",
            geo_scope="national",
            topics=[],
            ai_analyzed=False,
            sent_at=None,
        )
        item.keyword_score = 0
        return item

    except Exception as e:
        log.debug("خطا در تبدیل entry: %s", e)
        return None


# ─── single feed collector ────────────────────────────────────────────────────

def _fetch_feed(feed_cfg: dict) -> dict:
    """
    دریافت یک فید RSS و برگرداندن dict نتیجه.

    Returns
    -------
    {
        "feed_name": str,
        "success":   bool,
        "items":     List[NewsItem],
        "error":     str,
        "elapsed_ms": int,
    }
    """
    feed_name = feed_cfg.get("name", "unknown")
    url       = feed_cfg.get("url", "")
    lang      = feed_cfg.get("lang", "fa")

    start = time.monotonic()

    if not url:
        return {
            "feed_name":  feed_name,
            "success":    False,
            "items":      [],
            "error":      "URL خالی است",
            "elapsed_ms": 0,
        }

    try:
        # دریافت محتوای خام با requests (برای کنترل بهتر timeout و header)
        resp = requests.get(
            url,
            headers=HTTP_HEADERS,
            timeout=FEED_TIMEOUT_SECONDS,
            allow_redirects=True,
        )

        elapsed_ms = int((time.monotonic() - start) * 1000)

        if resp.status_code != 200:
            return {
                "feed_name":  feed_name,
                "success":    False,
                "items":      [],
                "error":      f"HTTP {resp.status_code}",
                "elapsed_ms": elapsed_ms,
            }

        # پارس RSS با feedparser
        parsed = feedparser.parse(resp.content)

        entries = parsed.get("entries", [])
        if not entries:
            # گاهی feedparser مستقیم از URL بهتر کار می‌کند
            parsed   = feedparser.parse(url)
            entries  = parsed.get("entries", [])

        items: List[NewsItem] = []
        for entry in entries[:MAX_ITEMS_PER_FEED]:
            item = _entry_to_item(entry, feed_name, lang)
            if item:
                items.append(item)

        log.info(
            "✅ %s | %d خبر | %dms",
            feed_name, len(items), elapsed_ms,
        )
        return {
            "feed_name":  feed_name,
            "success":    True,
            "items":      items,
            "error":      "",
            "elapsed_ms": elapsed_ms,
        }

    except requests.exceptions.Timeout:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        log.warning("❌ %s | Timeout | %dms", feed_name, elapsed_ms)
        return {
            "feed_name":  feed_name,
            "success":    False,
            "items":      [],
            "error":      "Timeout",
            "elapsed_ms": elapsed_ms,
        }

    except requests.exceptions.SSLError as e:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        log.warning("❌ %s | SSL Error: %s | %dms", feed_name, e, elapsed_ms)
        return {
            "feed_name":  feed_name,
            "success":    False,
            "items":      [],
            "error":      f"SSL: {e}",
            "elapsed_ms": elapsed_ms,
        }

    except requests.exceptions.ConnectionError as e:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        log.warning("❌ %s | Connection Error: %s | %dms", feed_name, e, elapsed_ms)
        return {
            "feed_name":  feed_name,
            "success":    False,
            "items":      [],
            "error":      f"Connection: {e}",
            "elapsed_ms": elapsed_ms,
        }

    except Exception as e:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        log.warning("❌ %s | خطا: %s | %dms", feed_name, e, elapsed_ms)
        return {
            "feed_name":  feed_name,
            "success":    False,
            "items":      [],
            "error":      str(e),
            "elapsed_ms": elapsed_ms,
        }


# ─── main collector ───────────────────────────────────────────────────────────

def collect_all_feeds() -> List[dict]:
    """
    جمع‌آوری از همه منابع تعریف‌شده در config.

    Returns
    -------
    List[dict] — هر dict نتیجه یک فید است (ساختار مطابق _fetch_feed)
    """
    all_feeds = get_all_feeds()
    log.info("تعداد منابع فعال: %d", len(all_feeds))
    log.info("شروع جمع‌آوری از %d منبع", len(all_feeds))

    results: List[dict] = []
    for feed_cfg in all_feeds:
        result = _fetch_feed(feed_cfg)
        results.append(result)

    successful = sum(1 for r in results if r["success"])
    total_items = sum(len(r["items"]) for r in results)
    log.info(
        "جمع‌آوری تمام شد: %d/%d منبع موفق | %d خبر",
        successful, len(all_feeds), total_items,
    )

    return results
