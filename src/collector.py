# src/collector.py
# -*- coding: utf-8 -*-
"""
Collector (v5.1)
----------------
وظیفه: جمع‌آوری خبر از RSS/Atom و چند صفحه HTML سبک، نرمال‌سازی و تبدیل به RawArticle.

ویژگی‌های کلیدی:
- اجرای ساعتی (pipeline اصلی) → باید سریع، پایدار و قابل اتکا باشد.
- همزمانی با ThreadPoolExecutor برای چندین منبع RSS
- timeout و هندل خطا برای جلوگیری از گیرکردن اجرا
- استخراج تاریخ انتشار با parse_rss_date (timezone-aware → UTC)
- تمیزکاری متن (sanitize_html / normalize_whitespace)
- استخراج تصویر (media:content / enclosure / og:image در HTML)
- احترام به geo_scope و province و weight_boost هر فید (FeedConfig)
- خروجی این فایل: لیست RawArticle های خام برای مرحله filter/analyzer/storage

نکته:
- ما اینجا dedup نمی‌کنیم (UID در RawArticle از روی link ساخته می‌شود).
- dedup اصلی در StorageManager + SeenUIDs انجام می‌شود.
"""

from __future__ import annotations

import concurrent.futures as futures
import logging
import random
import time
from dataclasses import asdict
from typing import Iterable, Optional
from urllib.parse import urljoin

import feedparser
import requests
from bs4 import BeautifulSoup

from .config import (
    ALL_FEEDS,
    COLLECTOR_TIMEOUT,
    COLLECTOR_WORKERS,
    USER_AGENT,
)
from .models import RawArticle
from .utils import (
    ensure_utc,
    is_valid_url,
    normalize_whitespace,
    parse_rss_date,
    sanitize_html,
    utcnow,
)

logger = logging.getLogger(__name__)


# یک UA چرخشی سبک (همه رایگان؛ بدون وابستگی اضافی)
_UA_POOL = [
    USER_AGENT,
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
]


def _pick_user_agent() -> str:
    return random.choice(_UA_POOL)


def _requests_get(url: str, timeout: int) -> requests.Response:
    """
    دانلودگر استاندارد با timeout.
    ما verify را دستکاری نمی‌کنیم (امنیت).
    """
    headers = {
        "User-Agent": _pick_user_agent(),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "fa,en;q=0.8",
        "Connection": "close",
    }
    return requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)


def _extract_image_from_entry(entry: dict) -> str:
    """
    تلاش برای استخراج تصویر از آیتم RSS/Atom (media:content / enclosure / links).
    """
    # media_content (متداول در وردپرس و ...)
    media = entry.get("media_content") or entry.get("media_thumbnail")
    if isinstance(media, list) and media:
        for m in media:
            u = (m or {}).get("url")
            if u and is_valid_url(u):
                return u

    # enclosures
    enclosures = entry.get("enclosures") or []
    if isinstance(enclosures, list) and enclosures:
        for enc in enclosures:
            u = (enc or {}).get("href") or (enc or {}).get("url")
            if u and is_valid_url(u):
                return u

    # links with rel=enclosure
    links = entry.get("links") or []
    if isinstance(links, list) and links:
        for ln in links:
            rel = (ln or {}).get("rel", "")
            u = (ln or {}).get("href")
            if rel == "enclosure" and u and is_valid_url(u):
                return u

    # بعضی فیدها "image" یا "thumbnail" دارند
    for key in ("image", "thumbnail"):
        obj = entry.get(key)
        if isinstance(obj, dict):
            u = obj.get("href") or obj.get("url")
            if u and is_valid_url(u):
                return u
        if isinstance(obj, str) and is_valid_url(obj):
            return obj

    return ""


def _extract_summary_from_entry(entry: dict) -> str:
    """
    summary/description/content را تا حد ممکن تمیز می‌کنیم.
    """
    parts: list[str] = []

    # بعضی فیدها summary دارند
    for key in ("summary", "description"):
        v = entry.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v)

    # content معمولاً لیست دیکشنری است
    content = entry.get("content")
    if isinstance(content, list):
        for c in content:
            val = (c or {}).get("value")
            if isinstance(val, str) and val.strip():
                parts.append(val)

    # پاکسازی HTML
    text = "\n".join(parts).strip()
    text = sanitize_html(text)
    text = normalize_whitespace(text)
    return text


def _extract_published_dt(entry: dict) -> Optional[object]:
    """
    استخراج تاریخ انتشار از entry با fallback های رایج.
    خروجی: datetime آگاه (UTC) یا None
    """
    # feedparser معمولا published / updated و ... می‌دهد
    for k in ("published", "updated", "created"):
        raw = entry.get(k)
        if isinstance(raw, str) and raw.strip():
            dt = parse_rss_date(raw)
            if dt is not None:
                return ensure_utc(dt)

    # برخی مواقع ساختار time_struct دارد
    for k in ("published_parsed", "updated_parsed", "created_parsed"):
        st = entry.get(k)
        if st:
            try:
                dt = ensure_utc(feedparser._parse_date(st))  # type: ignore[attr-defined]
                return dt
            except Exception:
                pass

    return None


def _extract_link(entry: dict, feed_url: str) -> str:
    """
    لینک خبر: در صورت نسبی بودن به feed_url join می‌شود.
    """
    link = entry.get("link") or ""
    if not isinstance(link, str):
        link = ""

    link = link.strip()
    if not link:
        return ""

    # اگر نسبی بود
    if link.startswith("/"):
        try:
            return urljoin(feed_url, link)
        except Exception:
            return link

    return link


def _parse_feed(feed_url: str, timeout: int) -> feedparser.FeedParserDict:
    """
    پارس RSS/Atom با feedparser.
    - اگر محتوا فشرده/بدفرمت باشد feedparser معمولاً بهتر از پارس دستی عمل می‌کند.
    - با این حال ما ابتدا bytes را با requests می‌گیریم تا کنترل timeout و UA داشته باشیم.
    """
    resp = _requests_get(feed_url, timeout=timeout)
    resp.raise_for_status()
    return feedparser.parse(resp.content)


def _entry_to_raw(entry: dict, feed_cfg) -> Optional[RawArticle]:
    """
    تبدیل یک entry از feedparser به RawArticle.
    """
    link = _extract_link(entry, feed_cfg.url)
    if not link or not is_valid_url(link):
        return None

    title = entry.get("title") or ""
    if not isinstance(title, str):
        title = ""
    title = normalize_whitespace(sanitize_html(title))

    summary = _extract_summary_from_entry(entry)

    published_dt = _extract_published_dt(entry)
    if published_dt is None:
        # اگر تاریخ نبود، الان را می‌گذاریم تا pipeline نخوابد
        published_dt = utcnow()

    image_url = _extract_image_from_entry(entry)

    return RawArticle(
        link=link,
        title=title,
        source_name=feed_cfg.name,
        source_url=feed_cfg.url,
        summary=summary,
        published_dt=published_dt,
        image_url=image_url,
        language=feed_cfg.language,
        feed_dedicated=bool(feed_cfg.dedicated),
        feed_weight_boost=float(feed_cfg.weight_boost),
        feed_geo_scope=str(feed_cfg.geo_scope),
        feed_province=str(feed_cfg.province or ""),
    )


def _collect_one_feed(feed_cfg, timeout: int) -> tuple[str, list[RawArticle], Optional[str], float]:
    """
    خروجی: (feed_name, articles, error_message, duration_seconds)
    """
    t0 = time.time()
    try:
        parsed = _parse_feed(feed_cfg.url, timeout=timeout)

        # اگر feedparser خطای parse جدی بدهد
        bozo = bool(getattr(parsed, "bozo", False))
        if bozo:
            exc = getattr(parsed, "bozo_exception", None)
            logger.warning(
                "Feed bozo (malformed) but continuing: %s | %s",
                feed_cfg.url,
                str(exc)[:300],
            )

        entries = list(getattr(parsed, "entries", []) or [])
        out: list[RawArticle] = []
        for e in entries:
            try:
                raw = _entry_to_raw(e, feed_cfg)
                if raw:
                    out.append(raw)
            except Exception as ex:
                logger.debug("Entry parse failed: %s | %s", feed_cfg.url, ex, exc_info=True)

        dt = time.time() - t0
        return feed_cfg.name, out, None, dt

    except Exception as ex:
        dt = time.time() - t0
        return feed_cfg.name, [], f"{type(ex).__name__}: {ex}", dt


def _extract_og_image_from_html(html: str, base_url: str) -> str:
    """
    استخراج og:image به عنوان fallback زمانی که feed تصویر ندهد.
    """
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")

    tag = soup.find("meta", attrs={"property": "og:image"}) or soup.find("meta", attrs={"name": "og:image"})
    if not tag:
        tag = soup.find("meta", attrs={"property": "twitter:image"}) or soup.find(
            "meta", attrs={"name": "twitter:image"}
        )
    if not tag:
        return ""

    content = tag.get("content")
    if not content:
        return ""

    content = str(content).strip()
    if not content:
        return ""

    if content.startswith("/"):
        try:
            content = urljoin(base_url, content)
        except Exception:
            pass

    return content if is_valid_url(content) else ""


def _enrich_missing_images(raw_items: list[RawArticle], timeout: int, max_fetch: int = 10) -> int:
    """
    برای تعداد محدودی از خبرها که image ندارند، صفحه را واکشی می‌کنیم تا og:image را استخراج کنیم.
    برای جلوگیری از کند شدن اجرای ساعتی، سقف داریم.
    خروجی: تعداد آیتم‌هایی که تصویرشان تکمیل شد.
    """
    candidates = [r for r in raw_items if (not r.image_url) and is_valid_url(r.link)]
    if not candidates:
        return 0

    candidates = candidates[: max_fetch if max_fetch > 0 else 0]
    fixed = 0

    for r in candidates:
        try:
            resp = _requests_get(r.link, timeout=timeout)
            if resp.status_code >= 400:
                continue
            img = _extract_og_image_from_html(resp.text, r.link)
            if img:
                r.image_url = img  # RawArticle dataclass است و فیلدها mutable هستند
                fixed += 1
        except Exception:
            continue

    return fixed


def collect_all_feeds(
    timeout: int = COLLECTOR_TIMEOUT,
    workers: int = COLLECTOR_WORKERS,
    enrich_images: bool = True,
    enrich_max_fetch: int = 10,
) -> tuple[list[RawArticle], dict]:
    """
    جمع‌آوری همه منابع تعریف‌شده در config.ALL_FEEDS

    خروجی:
      - articles: لیست RawArticle
      - meta: دیکشنری آمار (برای RunStats و healthcheck)
    """
    started = utcnow()
    feed_total = len(ALL_FEEDS)

    meta = {
        "started_utc": started.isoformat(),
        "feeds_total": feed_total,
        "feeds_ok": 0,
        "feeds_failed": 0,
        "failed": [],  # list[dict]
        "durations": {},  # name -> seconds
        "articles_total": 0,
        "image_enriched": 0,
    }

    all_items: list[RawArticle] = []

    # ThreadPool برای I/O bound مناسب است
    with futures.ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
        futs = [ex.submit(_collect_one_feed, fc, timeout) for fc in ALL_FEEDS]

        for f in futures.as_completed(futs):
            name, items, err, dt = f.result()
            meta["durations"][name] = round(float(dt), 3)

            if err:
                meta["feeds_failed"] += 1
                meta["failed"].append({"name": name, "error": err})
                logger.warning("Feed failed: %s | %s", name, err)
                continue

            meta["feeds_ok"] += 1
            all_items.extend(items)

    meta["articles_total"] = len(all_items)

    # enrichment اختیاری برای تصویر (og:image)
    if enrich_images and all_items:
        try:
            fixed = _enrich_missing_images(all_items, timeout=timeout, max_fetch=enrich_max_fetch)
            meta["image_enriched"] = int(fixed)
        except Exception as ex:
            logger.debug("Image enrichment failed: %s", ex, exc_info=True)

    finished = utcnow()
    meta["finished_utc"] = finished.isoformat()
    meta["duration_seconds"] = round((finished - started).total_seconds(), 2)

    # لاگ خلاصه
    logger.info(
        "Collector done | feeds=%s ok=%s failed=%s | articles=%s | image_enriched=%s | duration=%.2fs",
        meta["feeds_total"],
        meta["feeds_ok"],
        meta["feeds_failed"],
        meta["articles_total"],
        meta["image_enriched"],
        meta["duration_seconds"],
    )

    return all_items, meta


def collector_debug_dump(articles: Iterable[RawArticle], limit: int = 5) -> list[dict]:
    """
    برای debug/healthcheck: نمونه‌ای از خروجی Collector را قابل مشاهده می‌کند
    (بدون اینکه full text یا داده حساس تولید شود).
    """
    out: list[dict] = []
    for i, a in enumerate(articles):
        if i >= limit:
            break
        out.append(
            {
                "uid": a.uid,
                "title": a.title[:160],
                "source": a.source_name,
                "published_utc": getattr(a.published_dt, "isoformat", lambda: "")(),
                "link": a.link,
                "has_summary": bool(a.summary),
                "has_image": bool(a.image_url),
                "feed_geo_scope": a.feed_geo_scope,
                "feed_province": a.feed_province,
                "weight_boost": a.feed_weight_boost,
            }
        )
    return out
