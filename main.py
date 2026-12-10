# main.py
# -*- coding: utf-8 -*-
"""
Main Pipeline (v5.1)
--------------------
وظیفه: اجرای چرخه ساعتی پایش هوشمند رسانه‌ای.

ترتیب اجرا:
  ۱. راه‌اندازی logging
  ۲. بارگذاری storage (news + seen_uids + run_stats)
  ۳. جمع‌آوری اخبار از همه منابع (collector)
  ۴. ثبت وضعیت سلامت منابع (source_health)
  ۵. فیلتر اخبار (filter)
  ۶. تحلیل اخبار (analyzer: sentiment / geo / priority)
  ۷. تخصیص موضوع (topic_tracker)
  ۸. ذخیره اخبار جدید (storage)
  ۹. ارسال به تلگرام (sender)
 ۱۰. اجرای هشدارها (alerts)
 ۱۱. ذخیره آمار اجرا (run_stats)
 ۱۲. پاک‌سازی دوره‌ای

نکات:
- هر مرحله در try/except جداگانه است تا خطای یک مرحله کل pipeline را متوقف نکند.
- RunStats در همه حالت‌ها (موفق/ناموفق) ذخیره می‌شود.
- timezone رسمی: Asia/Tehran (zoneinfo).
- همه ثابت‌ها از config.py.
"""

from __future__ import annotations

import logging
import os
import sys
import traceback
from typing import List

# ── اطمینان از وجود src در path ──────────────────────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import (
    DATA_DIR,
    LOG_FILE,
    MAX_NEWS_AGE_DAYS,
    MAX_STORED_NEWS,
    ORG_NAME,
    SEND_RATE_LIMIT_MAX,
)
from src.logging_setup import (
    log_pipeline_end,
    log_pipeline_start,
    setup_logging,
)
from src.models import NewsItem, RunStats, RunStatus
from src.storage import get_storage
from src.utils import utcnow


def _setup() -> logging.Logger:
    """
    راه‌اندازی اولیه: پوشه‌ها + logging.
    """
    os.makedirs(DATA_DIR, exist_ok=True)
    setup_logging(log_file=LOG_FILE)
    return logging.getLogger("main")


def _run_pipeline(log: logging.Logger) -> RunStats:
    """
    اجرای کامل pipeline.
    خروجی: RunStats (همیشه؛ حتی در صورت خطا)
    """
    stats = RunStats.new()
    log_pipeline_start(log, stats.run_id)

    storage = get_storage()

    # ══════════════════════════════════════════
    # مرحله ۱: جمع‌آوری
    # ══════════════════════════════════════════
    raw_articles = []
    collect_meta: dict = {}
    try:
        from src.collector import collect_all_feeds
        raw_articles, collect_meta = collect_all_feeds()

        stats.feeds_total  = collect_meta.get("feeds_total", 0)
        stats.feeds_ok     = collect_meta.get("feeds_ok",    0)
        stats.feeds_failed = collect_meta.get("feeds_failed", 0)
        stats.articles_raw = collect_meta.get("articles_total", 0)

        log.info(
            "Collector: feeds=%s ok=%s fail=%s | raw=%s",
            stats.feeds_total, stats.feeds_ok, stats.feeds_failed, stats.articles_raw,
        )
    except Exception as e:
        log.error("Collector خطا: %s", e, exc_info=True)
        stats.error_message = f"collector: {e}"

    # ══════════════════════════════════════════
    # مرحله ۲: ثبت سلامت منابع
    # ══════════════════════════════════════════
    try:
        from src.source_health import get_health_manager
        from src.collector import collect_all_feeds as _c  # noqa: F401

        # health events از collector_meta استخراج می‌شوند
        # (در این طراحی health event ها از طریق collect_all_feeds
        #  مستقیم برنمی‌گردند؛ source_health از وضعیت feeds_ok/failed استنتاج می‌کند)
        hm = get_health_manager()

        # ساخت health event های ساده از متریک collector
        from src.models import HealthEvent, HealthEventType
        health_events: List[HealthEvent] = []
        by_feed: dict = collect_meta.get("by_feed", {})
        for feed_name, fmeta in by_feed.items():
            if isinstance(fmeta, dict):
                if fmeta.get("ok"):
                    health_events.append(HealthEvent(
                        source_name  = feed_name,
                        event_type   = HealthEventType.OK,
                        message      = f"OK ({fmeta.get('count', 0)} خبر)",
                        occurred_utc = utcnow(),
                        cooldown_h   = 0,
                    ))
                else:
                    health_events.append(HealthEvent(
                        source_name  = feed_name,
                        event_type   = HealthEventType.FAILED,
                        message      = fmeta.get("error", "unknown"),
                        occurred_utc = utcnow(),
                        cooldown_h   = 6,
                    ))

        hm.record_events(health_events)
        hm.save_and_prune()
        log.debug("SourceHealth: %s رویداد ثبت شد", len(health_events))

    except Exception as e:
        log.warning("SourceHealth خطا: %s", e, exc_info=True)

    # ══════════════════════════════════════════
    # مرحله ۳: فیلتر
    # ══════════════════════════════════════════
    filter_results = []
    try:
        from src.filter import filter_many
        filter_results, filter_meta = filter_many(raw_articles)

        passed_count   = filter_meta.get("passed",   0)
        rejected_count = filter_meta.get("rejected", 0)

        log.info(
            "Filter: raw=%s passed=%s rejected=%s",
            len(raw_articles), passed_count, rejected_count,
        )
    except Exception as e:
        log.error("Filter خطا: %s", e, exc_info=True)
        if not stats.error_message:
            stats.error_message = f"filter: {e}"

    # ══════════════════════════════════════════
    # مرحله ۴: تحلیل
    # ══════════════════════════════════════════
    analyzed_items: List[NewsItem] = []
    try:
        from src.analyzer import analyze_many
        analyzed_items, analyze_meta = analyze_many(filter_results)

        stats.ai_analysis_done = int(analyze_meta.get("analyzed_total", 0))

        log.info(
            "Analyzer: analyzed=%s | sentiment=%s",
            stats.ai_analysis_done,
            analyze_meta.get("by_sentiment", {}),
        )
    except Exception as e:
        log.error("Analyzer خطا: %s", e, exc_info=True)
        if not stats.error_message:
            stats.error_message = f"analyzer: {e}"

    # ══════════════════════════════════════════
    # مرحله ۵: تخصیص موضوع
    # ══════════════════════════════════════════
    try:
        from src.topic_tracker import assign_topics
        topic_counts = assign_topics(analyzed_items)
        log.info("TopicTracker: %s خوشه به‌روز شد", len(topic_counts))
    except Exception as e:
        log.warning("TopicTracker خطا: %s", e, exc_info=True)

    # ══════════════════════════════════════════
    # مرحله ۶: ذخیره‌سازی
    # ══════════════════════════════════════════
    new_items:   List[NewsItem] = []
    dupe_count   = 0
    try:
        added, dupes = storage.add_news_items(analyzed_items)
        new_items    = added
        dupe_count   = dupes

        stats.articles_new       = len(new_items)
        stats.articles_duplicate = dupe_count

        # mark seen
        storage.mark_seen_many([it.uid for it in new_items])
        storage.save_news(export_json=True)
        storage.save_seen_uids()

        log.info(
            "Storage: new=%s dupes=%s | total_stored=%s",
            len(new_items), dupe_count, storage.count_news(),
        )
    except Exception as e:
        log.error("Storage خطا: %s", e, exc_info=True)
        if not stats.error_message:
            stats.error_message = f"storage: {e}"

    # ══════════════════════════════════════════
    # مرحله ۷: ارسال به تلگرام
    # ══════════════════════════════════════════
    try:
        from src.sender import send_many
        sent_ok, sent_fail = send_many(new_items)

        stats.sent_ok   = sent_ok
        stats.sent_fail = sent_fail

        # به‌روزرسانی وضعیت ارسال در storage
        for item in new_items:
            if item.sent_ok:
                storage.update_news_item(item)
        storage.save_news(export_json=True)

        log.info("Sender: sent_ok=%s sent_fail=%s", sent_ok, sent_fail)
    except Exception as e:
        log.error("Sender خطا: %s", e, exc_info=True)
        if not stats.error_message:
            stats.error_message = f"sender: {e}"

    # ══════════════════════════════════════════
    # مرحله ۸: هشدارها
    # ══════════════════════════════════════════
    try:
        from src.alerts import run_all_alerts
        from src.source_health import get_health_manager
        from src.usage import ai_quota_remaining

        health_summary = get_health_manager().summary()
        down_sources     = health_summary.get("down_sources",     [])
        degraded_sources = health_summary.get("degraded_sources", [])

        # خطاهای اخیر منابع
        source_errors: dict = {}
        for feed_name, fmeta in by_feed.items():
            if isinstance(fmeta, dict) and not fmeta.get("ok"):
                source_errors[feed_name] = fmeta.get("error", "")

        alert_result = run_all_alerts(
            new_items        = new_items,
            stats            = stats,
            down_sources     = down_sources,
            degraded_sources = degraded_sources,
            source_errors    = source_errors,
            quota_remaining  = ai_quota_remaining(),
        )
        log.info("Alerts: %s", alert_result)

    except Exception as e:
        log.warning("Alerts خطا: %s", e, exc_info=True)

    # ══════════════════════════════════════════
    # مرحله ۹: پاک‌سازی دوره‌ای
    # ══════════════════════════════════════════
    try:
        prune_stats = storage.prune_all()
        log.debug("Prune: %s", prune_stats)
    except Exception as e:
        log.warning("Prune خطا: %s", e, exc_info=True)

    # ══════════════════════════════════════════
    # پایان‌بندی RunStats
    # ══════════════════════════════════════════
    try:
        from src.usage import tracker as _usage_tracker, ai_quota_remaining
        from src.config import USAGE_PATH
        ut = _usage_tracker(USAGE_PATH)
        today = ut.today_stats()

        stats.ai_used_today      = today.get("calls_total",       0)
        stats.quota_remaining    = ai_quota_remaining()

        # وضعیت منابع فعال/غیرفعال
        hm = get_health_manager()
        h_summary = hm.summary()
        stats.sources_active   = h_summary.get("by_status", {}).get("healthy",  0)
        stats.sources_disabled = h_summary.get("by_status", {}).get("down",     0)

    except Exception as e:
        log.debug("UsageStats خطا: %s", e)

    # تعیین وضعیت نهایی
    final_status = RunStatus.SUCCESS
    if stats.error_message:
        # اگر خطا بود ولی خبر هم ارسال کردیم → partial
        if stats.sent_ok > 0 or stats.articles_new > 0:
            final_status = RunStatus.PARTIAL
        else:
            final_status = RunStatus.FAILED

    stats.finish(status=final_status)

    # ذخیره RunStats
    try:
        storage.append_run_stats(stats)
        storage.save_run_stats()
    except Exception as e:
        log.error("RunStats ذخیره ناموفق: %s", e, exc_info=True)

    log_pipeline_end(
        log,
        run_id   = stats.run_id,
        status   = final_status.value,
        duration = stats.duration_seconds or 0.0,
        sent     = stats.sent_ok,
        new      = stats.articles_new,
    )
    return stats


def main() -> int:
    """
    نقطه ورودی اصلی.
    خروجی: exit code (0 = موفق، 1 = خطای جدی)
    """
    log = _setup()
    log.info("═" * 60)
    log.info("▶  %s — پایش ساعتی شروع شد", ORG_NAME)
    log.info("═" * 60)

    try:
        stats = _run_pipeline(log)
    except KeyboardInterrupt:
        log.warning("Pipeline با KeyboardInterrupt متوقف شد")
        return 0
    except Exception as e:
        # خطای کاملاً پیش‌بینی‌نشده
        log.critical("Pipeline crash: %s\n%s", e, traceback.format_exc())

        # آخرین تلاش: ثبت در run_stats
        try:
            storage = get_storage()
            crash_stats = RunStats.new()
            crash_stats.error_message = f"crash: {e}"
            crash_stats.finish(status=RunStatus.FAILED)
            storage.append_run_stats(crash_stats)
            storage.save_run_stats()
        except Exception:
            pass

        # آخرین تلاش: هشدار تلگرام
        try:
            from src.sender import send_text
            send_text(f"❌ <b>خطای بحرانی pipeline</b>\n<code>{str(e)[:300]}</code>")
        except Exception:
            pass

        return 1

    # exit code بر اساس وضعیت
    if stats.status == RunStatus.FAILED.value:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
