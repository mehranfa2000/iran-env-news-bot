# src/storage.py
# ECO INTELLIGENCE v5.1 — لایه ذخیره‌سازی JSON

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, Tuple

from src.config import (
    NEWS_FILE,
    RUN_STATS_FILE,
    SEEN_UIDS_FILE,
    SOURCE_HEALTH_FILE,
    TOPIC_CLUSTERS_FILE,
    ALERT_STATE_FILE,
    MAX_NEWS_ITEMS,
    MAX_RUN_STATS,
    MAX_SEEN_UIDS,
    NEWS_RETENTION_DAYS,
    DEDUP_WINDOW_HOURS,
)
from src.models import NewsItem, RunStats, RunStatus
from src.utils import _utcnow, _parse_dt, hours_ago

import logging
log = logging.getLogger("eco.pipeline.storage")

# قفل thread-safe برای نوشتن هم‌زمان
_lock = threading.Lock()


# ═════════════════════════════════════════════
#  توابع کمکی I/O
# ═════════════════════════════════════════════

def _read_json(path: str, default):
    """فایل JSON را می‌خواند؛ در صورت نبود یا خطا مقدار پیش‌فرض برمی‌گرداند."""
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("خطا در خواندن %s: %s", path, exc)
        return default


def _write_json(path: str, data, indent: int = 2) -> bool:
    """داده را به صورت atomic به فایل JSON می‌نویسد."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    try:
        with _lock:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=indent,
                          default=_json_default)
            os.replace(tmp_path, path)
        return True
    except OSError as exc:
        log.error("خطا در نوشتن %s: %s", path, exc)
        return False


def _json_default(obj):
    """برای اشیاء غیر-JSON-serializable."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, RunStatus):
        return str(obj.value)
    raise TypeError(f"Type {type(obj)} not serializable")


# ═════════════════════════════════════════════
#  کلاس Storage
# ═════════════════════════════════════════════

class Storage:
    """
    مدیریت تمام فایل‌های داده سیستم.

    فایل‌ها:
      - news.json          — اخبار ذخیره‌شده
      - seen_uids.json     — شناسه‌های دیده‌شده (dedup)
      - run_stats.json     — آمار اجراها
      - source_health.json — سلامت منابع
    """

    def __init__(self) -> None:
        self._seen_uids: Optional[Set[str]] = None   # cache

    # ─────────────────────────────────────────
    #  seen_uids (dedup)
    # ─────────────────────────────────────────

    def _load_seen_uids(self) -> Set[str]:
        if self._seen_uids is not None:
            return self._seen_uids
        data = _read_json(SEEN_UIDS_FILE, [])
        self._seen_uids = set(data) if isinstance(data, list) else set()
        return self._seen_uids

    def _save_seen_uids(self) -> None:
        if self._seen_uids is None:
            return
        # نگه داشتن آخرین MAX_SEEN_UIDS شناسه
        uids_list = list(self._seen_uids)
        if len(uids_list) > MAX_SEEN_UIDS:
            uids_list = uids_list[-MAX_SEEN_UIDS:]
            self._seen_uids = set(uids_list)
        _write_json(SEEN_UIDS_FILE, uids_list)

    def is_seen(self, uid: str) -> bool:
        """آیا این uid قبلاً دیده شده؟"""
        return uid in self._load_seen_uids()

    def mark_seen(self, uid: str) -> None:
        """uid را به عنوان دیده‌شده ثبت می‌کند."""
        self._load_seen_uids().add(uid)

    def get_old_uids(self, dupes_set: bool = False) -> Set[str]:
        """
        مجموعه uid های قبلاً ذخیره‌شده را برمی‌گرداند.
        پارامتر dupes_set فقط برای سازگاری امضا است.
        """
        return self._load_seen_uids()

    # ─────────────────────────────────────────
    #  news items
    # ─────────────────────────────────────────

    def _load_news(self) -> List[dict]:
        data = _read_json(NEWS_FILE, [])
        return data if isinstance(data, list) else []

    def _save_news(self, items: List[dict]) -> None:
        # نگه داشتن آخرین MAX_NEWS_ITEMS خبر
        if len(items) > MAX_NEWS_ITEMS:
            items = items[-MAX_NEWS_ITEMS:]
        _write_json(NEWS_FILE, items)

    def add_news_items(
        self, items: List[NewsItem]
    ) -> Tuple[int, int]:
        """
        خبرهای جدید را ذخیره می‌کند.

        Returns:
            (added, dupes) — تعداد اضافه‌شده و تکراری
        """
        seen     = self._load_seen_uids()
        existing = self._load_news()

        added = 0
        dupes = 0

        new_dicts: List[dict] = []
        for item in items:
            uid = item.uid
            if uid in seen:
                dupes += 1
                continue
            seen.add(uid)
            new_dicts.append(_news_item_to_dict(item))
            added += 1

        if new_dicts:
            existing.extend(new_dicts)
            self._save_news(existing)
            self._save_seen_uids()

        log.debug("add_news_items: added=%d dupes=%d", added, dupes)
        return added, dupes

    def get_recent_news(
        self,
        hours: float = 12.0,
        max_items: int = 200,
    ) -> List[NewsItem]:
        """اخبار N ساعت گذشته را برمی‌گرداند."""
        raw = self._load_news()
        result: List[NewsItem] = []

        for d in raw:
            try:
                item = _dict_to_news_item(d)
                pub = item.published_at or item.fetched_at
                if pub and hours_ago(pub) <= hours:
                    result.append(item)
            except Exception as exc:
                log.debug("خطا در تبدیل خبر: %s", exc)

        # مرتب‌سازی نزولی بر اساس زمان
        result.sort(
            key=lambda x: (x.published_at or x.fetched_at or datetime.min.replace(tzinfo=timezone.utc)),
            reverse=True,
        )
        return result[:max_items]

    def get_all_news(self, max_items: int = MAX_NEWS_ITEMS) -> List[NewsItem]:
        """همه اخبار ذخیره‌شده را برمی‌گرداند."""
        raw = self._load_news()
        result: List[NewsItem] = []
        for d in raw[-max_items:]:
            try:
                result.append(_dict_to_news_item(d))
            except Exception:
                pass
        return result

    def prune_old_news(self) -> int:
        """اخبار قدیمی‌تر از NEWS_RETENTION_DAYS روز را حذف می‌کند."""
        raw = self._load_news()
        cutoff_hours = NEWS_RETENTION_DAYS * 24.0
        kept = []
        removed = 0

        for d in raw:
            try:
                item = _dict_to_news_item(d)
                ref_dt = item.published_at or item.fetched_at
                if ref_dt and hours_ago(ref_dt) > cutoff_hours:
                    removed += 1
                    continue
            except Exception:
                pass
            kept.append(d)

        if removed:
            self._save_news(kept)
            log.info("prune_old_news: %d خبر قدیمی حذف شد", removed)

        return removed

    # ─────────────────────────────────────────
    #  run_stats
    # ─────────────────────────────────────────

    def save_run_stats(self, stats: RunStats) -> None:
        """آمار یک اجرا را به run_stats.json اضافه می‌کند."""
        existing: List[dict] = _read_json(RUN_STATS_FILE, [])
        if not isinstance(existing, list):
            existing = []

        existing.append(_run_stats_to_dict(stats))

        # نگه داشتن آخرین MAX_RUN_STATS رکورد
        if len(existing) > MAX_RUN_STATS:
            existing = existing[-MAX_RUN_STATS:]

        _write_json(RUN_STATS_FILE, existing)
        log.debug("run_stats ذخیره شد: status=%s", stats.status)

    def get_run_stats(self, last_n: int = 24) -> List[dict]:
        """آخرین N آمار اجرا را برمی‌گرداند."""
        data = _read_json(RUN_STATS_FILE, [])
        if not isinstance(data, list):
            return []
        return data[-last_n:]

    def get_last_run(self) -> Optional[dict]:
        """آخرین رکورد run_stats را برمی‌گرداند."""
        stats = self.get_run_stats(last_n=1)
        return stats[0] if stats else None

    # ─────────────────────────────────────────
    #  وضعیت کلی
    # ─────────────────────────────────────────

    def get_stats_summary(self) -> dict:
        """خلاصه وضعیت storage را برمی‌گرداند."""
        news    = self._load_news()
        seen    = self._load_seen_uids()
        runs    = self.get_run_stats(last_n=10)
        last_run = self.get_last_run()

        return {
            "total_news":   len(news),
            "total_seen":   len(seen),
            "total_runs":   len(_read_json(RUN_STATS_FILE, [])),
            "last_run_at":  last_run.get("started_at") if last_run else None,
            "last_run_status": last_run.get("status") if last_run else None,
            "recent_runs":  len(runs),
        }


# ═════════════════════════════════════════════
#  تبدیل NewsItem ↔ dict
# ═════════════════════════════════════════════

def _news_item_to_dict(item: NewsItem) -> dict:
    return {
        "uid":           item.uid,
        "title":         item.title,
        "url":           item.url,
        "summary":       item.summary,
        "source_name":   item.source_name,
        "language":      item.language,
        "geo_scope":     item.geo_scope,
        "published_at":  item.published_at.isoformat() if item.published_at else None,
        "fetched_at":    item.fetched_at.isoformat()   if item.fetched_at   else None,
        "keyword_score": item.keyword_score,
        "priority_score": item.priority_score,
        "sentiment":     item.sentiment,
        "topics":        item.topics or [],
        "sent_to_telegram": item.sent_to_telegram,
        "ai_analyzed":   item.ai_analyzed,
        "ai_summary":    item.ai_summary,
        "action_needed": item.action_needed,
        "category":      item.category or [],
    }


def _dict_to_news_item(d: dict) -> NewsItem:
    return NewsItem(
        uid=d.get("uid", ""),
        title=d.get("title", ""),
        url=d.get("url", ""),
        summary=d.get("summary", ""),
        source_name=d.get("source_name", ""),
        language=d.get("language", "fa"),
        geo_scope=d.get("geo_scope", "national"),
        published_at=_parse_dt(d.get("published_at")),
        fetched_at=_parse_dt(d.get("fetched_at")),
        keyword_score=d.get("keyword_score", 0.0),
        priority_score=d.get("priority_score", 0.0),
        sentiment=d.get("sentiment"),
        topics=d.get("topics", []),
        sent_to_telegram=d.get("sent_to_telegram", False),
        ai_analyzed=d.get("ai_analyzed", False),
        ai_summary=d.get("ai_summary"),
        action_needed=d.get("action_needed"),
        category=d.get("category", []),
    )


# ═════════════════════════════════════════════
#  تبدیل RunStats ↔ dict
# ═════════════════════════════════════════════

def _run_stats_to_dict(stats: RunStats) -> dict:
    status_val = (
        stats.status.value
        if isinstance(stats.status, RunStatus)
        else str(stats.status)
    )
    return {
        "started_at":        stats.started_at.isoformat() if stats.started_at else None,
        "finished_at":       stats.finished_at.isoformat() if stats.finished_at else None,
        "duration_seconds":  stats.duration_seconds,
        "status":            status_val,
        "note":              stats.note,
        "feeds_attempted":   stats.feeds_attempted,
        "feeds_successful":  stats.feeds_successful,
        "articles_fetched":  stats.articles_fetched,
        "articles_filtered": stats.articles_filtered,
        "articles_new":      stats.articles_new,
        "articles_dupes":    stats.articles_dupes,
        "articles_analyzed": stats.articles_analyzed,
        "articles_sent":     stats.articles_sent,
    }
