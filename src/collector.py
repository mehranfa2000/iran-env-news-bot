# src/collector.py
# ECO Intelligence v5.1 — جمع‌آوری اخبار از همه منابع RSS

from __future__ import annotations

import hashlib
import time
from datetime import datetime, timezone
from typing import List, Optional

import feedparser
import requests
from bs4 import BeautifulSoup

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
    """ساخت شناسه یکتا از URL و عنوان."""
    raw = f"{url.strip()}::{title.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _parse_dt(entry) -> Optional[datetime]:
    """استخراج زمان انتشار از entry فیدپارسر."""
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        val = getattr(entry, attr, None)
        if val:
            try:
                return datetime(*val[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    return None


def _clean_html(text: str) -> str:
    """پاک‌سازی تگ‌های HTML."""
    if not text:
        return ""
    try:
        return BeautifulSoup(text, "lxml").get_text(separator=" ").strip()
    except Exception:
        return text


def _entry_to_item(
    entry,
    feed_name: str,
    lang: str,
) -> Optional[NewsItem]:
    """تبدیل یک entry فیدپارسر به NewsItem."""
    try:
        title = getattr(entry, "title", "").strip()
        url   = getattr(entry, "link",  "").strip()

        if not title or not url:
            return None

        # استخراج خلاصه
        summary = ""
        for attr in ("summary", "description", "content"):
            raw = getattr(entry, attr, None)
            if raw:
                if isinstance(raw, list) and raw:
                    raw = raw[0].get("value", "")
                summary = _clean_html(str(raw))
                if summary:
                    break

        # کوتاه‌کردن خلاصه
        if len(summary) > 500:
            summary = summary[:497] + "..."

        return NewsItem(
            uid=_make_uid(url, title),
            title=title,
            url=url,
            source_name=feed_name,
            language=lang,
            published_at=_parse_dt(entry),
            fetched_at=_utcnow(),
            summary=summary,
            full_text="",
            keywords=[],
            sentiment="neutral",
            priority="medium",
            geo_scope="national",
            topics=[],
            ai_analyzed=False,
            sent_at=None,
            keyword_score=0,
        )
    except Exception as e:
        log.debug("خطا در تبدیل entry به NewsItem: %s", e)
        return None


# ─── single feed ──────────────────────────────────────────────────────────────

def _fetch_feed(feed_cfg: dict) -> dict:
    """
    دریافت یک فید RSS.

    Returns
    -------
    {
        feed_name  : str,
        success    : bool,
        items      : List[NewsItem],
        error      : str,
        elapsed_ms : int,
    }
    """
    feed_name = feed_cfg.get("name", "unknown")
    url       = feed_cfg.get("url",  "")
    lang      = feed_cfg.get("lang", "fa")
    start     = time.monotonic()

    if not url:
        return {
            "feed_name":  feed_name,
            "success":    False,
            "items":      [],
            "error":      "URL خالی",
            "elapsed_ms": 0,
        }

    try:
        resp = requests.get(
            url,
            headers=HTTP_HEADERS,
            timeout=FEED_TIMEOUT_SECONDS,
            allow_redirects=True,
        )
        elapsed_ms = int((time.monotonic() - start) * 1000)

        if resp.status_code != 200:
            log.warning("❌ %s | HTTP %s | %dms", feed_name, resp.status_code, elapsed_ms)
            return {
                "feed_name":  feed_name,
                "success":    False,
                "items":      [],
                "error":      f"HTTP {resp.status_code}",
                "elapsed_ms": elapsed_ms,
            }

        parsed  = feedparser.parse(resp.content)
        entries = parsed.get("entries", [])

        # اگر feedparser از محتوای خام چیزی پیدا نکرد، مستقیم از URL امتحان کن
        if not entries:
            parsed  = feedparser.parse(url)
            entries = parsed.get("entries", [])

        items: List[NewsItem] = []
        for entry in entries[:MAX_ITEMS_PER_FEED]:
            item = _entry_to_item(entry, feed_name, lang)
            if item:
                items.append(item)

        log.info("✅ %s | %d خبر | %dms", feed_name, len(items), elapsed_ms)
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
        return {"feed_name": feed_name, "success": False, "items": [],
                "error": "Timeout", "elapsed_ms": elapsed_ms}

    except requests.exceptions.SSLError as e:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        log.warning("❌ %s | SSL: %s | %dms", feed_name, e, elapsed_ms)
        return {"feed_name": feed_name, "success": False, "items": [],
                "error": f"SSL: {e}", "elapsed_ms": elapsed_ms}

    except requests.exceptions.ConnectionError as e:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        log.warning("❌ %s | Connection: %s | %dms", feed_name, e, elapsed_ms)
        return {"feed_name": feed_name, "success": False, "items": [],
                "error": f"Connection: {e}", "elapsed_ms": elapsed_ms}

    except Exception as e:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        log.warning("❌ %s | %s | %dms", feed_name, e, elapsed_ms)
        return {"feed_name": feed_name, "success": False, "items": [],
                "error": str(e), "elapsed_ms": elapsed_ms}


# ─── main ─────────────────────────────────────────────────────────────────────

def collect_all_feeds() -> List[dict]:
    """
    جمع‌آوری از همه منابع config.

    Returns
    -------
    List[dict] — هر dict نتیجه یک فید
    """
    all_feeds = get_all_feeds()
    log.info("تعداد منابع فعال: %d", len(all_feeds))
    log.info("شروع جمع‌آوری از %d منبع", len(all_feeds))

    results: List[dict] = []
    for feed_cfg in all_feeds:
        results.append(_fetch_feed(feed_cfg))

    successful  = sum(1 for r in results if r["success"])
    total_items = sum(len(r["items"]) for r in results)
    log.info(
        "جمع‌آوری تمام شد: %d/%d منبع موفق | %d خبر",
        successful, len(all_feeds), total_items,
    )
    return results
