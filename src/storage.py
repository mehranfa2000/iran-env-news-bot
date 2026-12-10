# src/storage.py
# ECO INTELLIGENCE v5.1 — لایه ذخیره‌سازی JSON
# Refactored: ساختار بهتر، thread-safe، atomic write، cache هوشمند

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple

from src.config import (
    ALERT_STATE_FILE,
    DEDUP_WINDOW_HOURS,
    MAX_NEWS_ITEMS,
    MAX_RUN_STATS,
    MAX_SEEN_UIDS,
    NEWS_FILE,
    NEWS_RETENTION_DAYS,
    RUN_STATS_FILE,
    SEEN_UIDS_FILE,
    SOURCE_HEALTH_FILE,
    TOPIC_CLUSTERS_FILE,
)
from src.models import NewsItem, RunStats, RunStatus
from src.utils import _parse_dt, _utcnow, hours_ago

log = logging.getLogger("eco.pipeline.storage")

# قفل سراسری برای نوشتن thread-safe
_WRITE_LOCK = threading.Lock()


# ══════════════════════════════════════════════════════════════════════
#  لایه I/O — پایین‌ترین سطح
# ══════════════════════════════════════════════════════════════════════

def _ensure_dir(path: str) -> None:
    """پوشه والد مسیر را می‌سازد."""
    os.makedirs(os.path.dirname(path), exist_ok=True)


def _read_json(path: str, default: Any) -> Any:
    """
    فایل JSON را می‌خواند.
    در صورت نبود فایل یا خطا مقدار پیش‌فرض برمی‌گرداند.
    """
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("خطا در خواندن %s: %s", path, exc)
        return default


def _write_json(path: str, data: Any, indent: int = 2) -> bool:
    """
    داده را به صورت atomic به فایل JSON می‌نویسد.
    ابتدا در فایل موقت می‌نویسد، سپس جایگزین می‌کند.
    """
    _ensure_dir(path)
    tmp = path + ".tmp"
    try:
        with _WRITE_LOCK:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(
                    data, fh,
                    ensure_ascii=False,
                    indent=indent,
                    default=_json_default,
                )
            os.replace(tmp, path)
        return True
    except OSError as exc:
        log.error("خطا در نوشتن %s: %s", path, exc)
        # پاک‌سازی فایل موقت در صورت خطا
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def _json_default(obj: Any) -> Any:
    """Serializer برای اشیاء غیر-JSON."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, RunStatus):
        return obj.value
    raise TypeError(f"Type {type(obj).__name__} not JSON serializable")


# ══════════════════════════════════════════════════════════════════════
#  تبدیل NewsItem ↔ dict
# ══════════════════════════════════════════════════════════════════════

def _item_to_dict(item: NewsItem) -> Dict[str, Any]:
    """NewsItem را به dict قابل ذخیره تبدیل می‌کند."""
    return {
        "uid":              item.uid,
        "title":            item.title,
        "url":              item.url,
        "summary":          item.summary,
        "source_name":      item.source_name,
        "language":         item.language,
        "geo_scope":        item.geo_scope,
        "category":         item.category or [],
        "published_at":     item.published_at.isoformat() if item.published_at else None,
        "fetched_at":       item.fetched_at.isoformat()   if item.fetched_at   else None,
        "keyword_score":    item.keyword_score,
        "priority_score":   item.priority_score,
        "sentiment":        item.sentiment,
        "topics":           item.topics or [],
        "ai_analyzed":      item.ai_analyzed,
        "ai_summary":       item.ai_summary,
        "action_needed":    item.action_needed,
        "sent_to_telegram": item.sent_to_telegram,
    }


def _dict_to_item(d: Dict[str, Any]) -> NewsItem:
    """dict ذخیره‌شده را به NewsItem تبدیل می‌کند."""
    return NewsItem(
        uid=d.get("uid", ""),
        title=d.get("title", ""),
        url=d.get("url", ""),
        summary=d.get("summary", ""),
        source_name=d.get("source_name", ""),
        language=d.get("language", "fa"),
        geo_scope=d.get("geo_scope", "national"),
        category=d.get("category", []),
        published_at=_parse_dt(d.get("published_at")),
        fetched_at=_parse_dt(d.get("fetched_at")),
        keyword_score=float(d.get("keyword_score") or 0.0),
        priority_score=float(d.get("priority_score") or 0.0),
        sentiment=d.get("sentiment"),
        topics=d.get("topics", []),
        ai_analyzed=bool(d.get("ai_analyzed", False)),
        ai_summary=d.get("ai_summary"),
        action_needed=d.get("action_needed"),
        sent_to_telegram=bool(d.get("sent_to_telegram", False)),
    )


# ══════════════════════════════════════════════════════════════════════
#  تبدیل RunStats ↔ dict
# ══════════════════════════════════════════════════════════════════════

def _stats_to_dict(stats: RunStats) -> Dict[str, Any]:
    """RunStats را به dict قابل ذخیره تبدیل می‌کند."""
    return {
        "started_at":        stats.started_at.isoformat()  if stats.started_at  else None,
        "finished_at":       stats.finished_at.isoformat() if stats.finished_at else None,
        "duration_seconds":  stats.duration_seconds,
        "status":            stats.status.value if isinstance(stats.status, RunStatus) else str(stats.status),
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


# ══════════════════════════════════════════════════════════════════════
#  کلاس Storage
# ══════════════════════════════════════════════════════════════════════

class Storage:
    """
    مدیریت یکپارچه تمام فایل‌های داده سیستم.

    فایل‌ها:
      news.json         — اخبار ذخیره‌شده
      seen_uids.json    — شناسه‌های dedup
      run_stats.json    — آمار اجراها
      source_health.json — سلامت منابع
      topic_clusters.json — خوشه‌های موضوعی
      alert_state.json  — وضعیت هشدارها

    ویژگی‌ها:
      - atomic write (tmp → replace)
      - thread-safe با _WRITE_LOCK
      - cache در حافظه برای seen_uids
      - prune خودکار اخبار قدیمی
    """

    def __init__(self) -> None:
        # cache حافظه‌ای برای seen_uids
        self._seen_cache: Optional[Set[str]] = None

    # ──────────────────────────────────────────
    #  بخش ۱: Seen UIDs (dedup)
    # ──────────────────────────────────────────

    def _load_seen(self) -> Set[str]:
        """seen_uids را از cache یا فایل می‌خواند."""
        if self._seen_cache is not None:
            return self._seen_cache
        raw = _read_json(SEEN_UIDS_FILE, [])
        self._seen_cache = set(raw) if isinstance(raw, list) else set()
        return self._seen_cache

    def _flush_seen(self) -> None:
        """seen_uids را به فایل می‌نویسد (با trim)."""
        if self._seen_cache is None:
            return
        lst = list(self._seen_cache)
        if len(lst) > MAX_SEEN_UIDS:
            # فقط جدیدترین‌ها نگه داشته می‌شوند
            lst = lst[-MAX_SEEN_UIDS:]
            self._seen_cache = set(lst)
        _write_json(SEEN_UIDS_FILE, lst)

    def is_seen(self, uid: str) -> bool:
        """آیا این uid قبلاً پردازش شده؟"""
        return uid in self._load_seen()

    def mark_seen(self, uid: str) -> None:
        """uid را به عنوان پردازش‌شده علامت می‌زند (فقط در cache)."""
        self._load_seen().add(uid)

    def get_old_uids(self, dupes_set: bool = False) -> Set[str]:
        """
        مجموعه کامل uid های دیده‌شده را برمی‌گرداند.
        پارامتر dupes_set برای سازگاری با main.py نگه داشته شده.
        """
        return self._load_seen()

    # ──────────────────────────────────────────
    #  بخش ۲: اخبار (news.json)
    # ──────────────────────────────────────────

    def _load_raw_news(self) -> List[Dict[str, Any]]:
        """لیست خام dict های اخبار را از فایل می‌خواند."""
        data = _read_json(NEWS_FILE, [])
        return data if isinstance(data, list) else []

    def _save_raw_news(self, items: List[Dict[str, Any]]) -> None:
        """لیست خام را ذخیره می‌کند (با trim)."""
        if len(items) > MAX_NEWS_ITEMS:
            items = items[-MAX_NEWS_ITEMS:]
        _write_json(NEWS_FILE, items)

    def add_news_items(self, items: List[NewsItem]) -> Tuple[int, int]:
        """
        خبرهای جدید را بررسی و ذخیره می‌کند.

        Returns:
            (added, dupes): تعداد خبر اضافه‌شده و تکراری
        """
        seen     = self._load_seen()
        existing = self._load_raw_news()

        added = 0
        dupes = 0
        new_dicts: List[Dict[str, Any]] = []

        for item in items:
            uid = item.uid
            if not uid:
                log.debug("خبر بدون uid رد شد: %s", item.url)
                continue
            if uid in seen:
                dupes += 1
                continue
            seen.add(uid)
            new_dicts.append(_item_to_dict(item))
            added += 1

        if new_dicts:
            existing.extend(new_dicts)
            self._save_raw_news(existing)
            self._flush_seen()
            log.debug(
                "add_news_items: +%d جدید | %d تکراری | مجموع=%d",
                added, dupes, len(existing),
            )

        return added, dupes

    def get_recent_news(
        self,
        hours: float = 12.0,
        max_items: int = 500,
        source_name: Optional[str] = None,
        language: Optional[str] = None,
        geo_scope: Optional[str] = None,
        min_priority: Optional[float] = None,
        sent_only: bool = False,
        unsent_only: bool = False,
    ) -> List[NewsItem]:
        """
        اخبار N ساعت گذشته را با فیلترهای اختیاری برمی‌گرداند.

        Args:
            hours:        بازه زمانی (ساعت)
            max_items:    حداکثر تعداد نتیجه
            source_name:  فیلتر بر اساس نام منبع
            language:     فیلتر بر اساس زبان (fa/en)
            geo_scope:    فیلتر بر اساس محدوده جغرافیایی
            min_priority: حداقل امتیاز اولویت
            sent_only:    فقط ارسال‌شده به تلگرام
            unsent_only:  فقط ارسال‌نشده
        """
        raw    = self._load_raw_news()
        result: List[NewsItem] = []

        for d in raw:
            try:
                item = _dict_to_item(d)
            except Exception as exc:
                log.debug("خطا در تبدیل خبر: %s", exc)
                continue

            # فیلتر زمانی
            ref = item.published_at or item.fetched_at
            if ref is None or hours_ago(ref) > hours:
                continue

            # فیلترهای اختیاری
            if source_name  and item.source_name != source_name:
                continue
            if language     and item.language    != language:
                continue
            if geo_scope    and item.geo_scope   != geo_scope:
                continue
            if min_priority is not None and (item.priority_score or 0) < min_priority:
                continue
            if sent_only   and not item.sent_to_telegram:
                continue
            if unsent_only and item.sent_to_telegram:
                continue

            result.append(item)

        # مرتب‌سازی نزولی بر اساس زمان انتشار
        result.sort(
            key=lambda x: (
                x.published_at or x.fetched_at
                or datetime.min.replace(tzinfo=timezone.utc)
            ),
            reverse=True,
        )
        return result[:max_items]

    def get_all_news(self, max_items: int = MAX_NEWS_ITEMS) -> List[NewsItem]:
        """همه اخبار ذخیره‌شده را برمی‌گرداند (نزولی)."""
        raw    = self._load_raw_news()
        result = []
        for d in raw[-max_items:]:
            try:
                result.append(_dict_to_item(d))
            except Exception:
                pass
        result.reverse()
        return result

    def get_top_news(
        self,
        hours: float = 12.0,
        top_n: int = 5,
    ) -> List[NewsItem]:
        """برترین خبرها بر اساس priority_score در N ساعت گذشته."""
        items = self.get_recent_news(hours=hours, max_items=500)
        items.sort(key=lambda x: (x.priority_score or 0), reverse=True)
        return items[:top_n]

    def mark_sent(self, uids: List[str]) -> int:
        """
        خبرهای مشخص‌شده را به عنوان ارسال‌شده به تلگرام علامت می‌زند.

        Returns:
            تعداد رکوردهای به‌روز‌شده
        """
        uid_set  = set(uids)
        raw      = self._load_raw_news()
        updated  = 0

        for d in raw:
            if d.get("uid") in uid_set:
                d["sent_to_telegram"] = True
                updated += 1

        if updated:
            self._save_raw_news(raw)
            log.debug("mark_sent: %d خبر علامت‌گذاری شد", updated)

        return updated

    def prune_old_news(self) -> int:
        """
        اخبار قدیمی‌تر از NEWS_RETENTION_DAYS روز را حذف می‌کند.

        Returns:
            تعداد رکوردهای حذف‌شده
        """
        cutoff = NEWS_RETENTION_DAYS * 24.0
        raw    = self._load_raw_news()
        kept   = []
        removed = 0

        for d in raw:
            try:
                ref = _parse_dt(d.get("published_at") or d.get("fetched_at"))
                if ref and hours_ago(ref) > cutoff:
                    removed += 1
                    continue
            except Exception:
                pass
            kept.append(d)

        if removed:
            self._save_raw_news(kept)
            log.info("prune_old_news: %d خبر قدیمی حذف شد", removed)

        return removed

    def news_count(self) -> int:
        """تعداد کل اخبار ذخیره‌شده."""
        return len(self._load_raw_news())

    # ──────────────────────────────────────────
    #  بخش ۳: آمار اجرا (run_stats.json)
    # ──────────────────────────────────────────

    def save_run_stats(self, stats: RunStats) -> None:
        """آمار یک اجرا را اضافه می‌کند."""
        existing: List[dict] = _read_json(RUN_STATS_FILE, [])
        if not isinstance(existing, list):
            existing = []

        existing.append(_stats_to_dict(stats))

        if len(existing) > MAX_RUN_STATS:
            existing = existing[-MAX_RUN_STATS:]

        _write_json(RUN_STATS_FILE, existing)
        log.debug("run_stats ذخیره شد | status=%s", stats.status)

    def get_run_stats(self, last_n: int = 24) -> List[Dict[str, Any]]:
        """آخرین N آمار اجرا را برمی‌گرداند."""
        data = _read_json(RUN_STATS_FILE, [])
        if not isinstance(data, list):
            return []
        return data[-last_n:]

    def get_last_run(self) -> Optional[Dict[str, Any]]:
        """آخرین رکورد run_stats را برمی‌گرداند."""
        runs = self.get_run_stats(last_n=1)
        return runs[0] if runs else None

    def get_success_rate(self, last_n: int = 24) -> float:
        """نرخ موفقیت اجراهای اخیر (۰.۰ تا ۱.۰)."""
        runs = self.get_run_stats(last_n=last_n)
        if not runs:
            return 0.0
        ok = sum(
            1 for r in runs
            if r.get("status") in (RunStatus.SUCCESS.value, "success")
        )
        return ok / len(runs)

    # ──────────────────────────────────────────
    #  بخش ۴: سلامت منابع (source_health.json)
    # ──────────────────────────────────────────

    def load_source_health(self) -> Dict[str, Any]:
        """داده سلامت منابع را می‌خواند."""
        data = _read_json(SOURCE_HEALTH_FILE, {})
        return data if isinstance(data, dict) else {}

    def save_source_health(self, data: Dict[str, Any]) -> None:
        """داده سلامت منابع را ذخیره می‌کند."""
        _write_json(SOURCE_HEALTH_FILE, data)

    # ──────────────────────────────────────────
    #  بخش ۵: خوشه‌های موضوعی (topic_clusters.json)
    # ──────────────────────────────────────────

    def load_topic_clusters(self) -> Dict[str, Any]:
        """خوشه‌های موضوعی را می‌خواند."""
        data = _read_json(TOPIC_CLUSTERS_FILE, {})
        return data if isinstance(data, dict) else {}

    def save_topic_clusters(self, data: Dict[str, Any]) -> None:
        """خوشه‌های موضوعی را ذخیره می‌کند."""
        _write_json(TOPIC_CLUSTERS_FILE, data)

    # ──────────────────────────────────────────
    #  بخش ۶: وضعیت هشدارها (alert_state.json)
    # ──────────────────────────────────────────

    def load_alert_state(self) -> Dict[str, Any]:
        """وضعیت هشدارها را می‌خواند."""
        data = _read_json(ALERT_STATE_FILE, {})
        return data if isinstance(data, dict) else {}

    def save_alert_state(self, data: Dict[str, Any]) -> None:
        """وضعیت هشدارها را ذخیره می‌کند."""
        _write_json(ALERT_STATE_FILE, data)

    # ──────────────────────────────────────────
    #  بخش ۷: خلاصه وضعیت کلی
    # ──────────────────────────────────────────

    def get_stats_summary(self) -> Dict[str, Any]:
        """
        خلاصه وضعیت کلی storage را برمی‌گرداند.
        برای healthcheck و admin_bot استفاده می‌شود.
        """
        last_run = self.get_last_run()
        all_runs = _read_json(RUN_STATS_FILE, [])

        return {
            "total_news":        self.news_count(),
            "total_seen_uids":   len(self._load_seen()),
            "total_runs":        len(all_runs) if isinstance(all_runs, list) else 0,
            "success_rate_24h":  round(self.get_success_rate(24), 2),
            "last_run_at":       last_run.get("started_at")  if last_run else None,
            "last_run_status":   last_run.get("status")      if last_run else None,
            "last_run_sent":     last_run.get("articles_sent", 0) if last_run else 0,
            "storage_files": {
                "news":           os.path.exists(NEWS_FILE),
                "seen_uids":      os.path.exists(SEEN_UIDS_FILE),
                "run_stats":      os.path.exists(RUN_STATS_FILE),
                "source_health":  os.path.exists(SOURCE_HEALTH_FILE),
                "topic_clusters": os.path.exists(TOPIC_CLUSTERS_FILE),
                "alert_state":    os.path.exists(ALERT_STATE_FILE),
            },
        }

    def reset_seen_uids(self) -> None:
        """
        cache و فایل seen_uids را پاک می‌کند.
        فقط برای تست یا بازنشانی دستی استفاده شود.
        """
        self._seen_cache = set()
        _write_json(SEEN_UIDS_FILE, [])
        log.warning("seen_uids ریست شد")
