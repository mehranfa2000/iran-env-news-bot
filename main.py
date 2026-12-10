#!/usr/bin/env python3
# main.py
# ECO INTELLIGENCE v5.1 — Pipeline ساعتی
# اجرا می‌شود هر ساعت توسط GitHub Actions

from __future__ import annotations

import sys
import time
import traceback
from datetime import datetime, timezone
from typing import Dict, List, Tuple

# ── اطمینان از path صحیح ──────────────────────────────────────────────────
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import (
    validate_config,
    get_all_feeds,
    PIPELINE_MAX_ANALYZE_ITEMS,
    PIPELINE_PRIORITY_HIGH_SCORE,
    PIPELINE_PRIORITY_MED_SCORE,
    SEND_MAX_PER_RUN,
    DATA_DIR,
    LOGS_DIR,
    REPORTS_DIR,
    MORNING_DIR,
    EVENING_DIR,
)
from src.logging_setup import setup_pipeline_logger
from src.models import NewsItem, RunStats, RunStatus
from src.utils import now_shamsi, _utcnow
from src.storage import Storage
from src.usage import UsageTracker
from src.collector import collect_all_feeds
from src.filter import filter_items
from src.analyzer import analyze_items
from src.sender import send_to_telegram
from src.source_health import SourceHealthTracker
from src.alerts import AlertManager
from src.topic_tracker import assign_topics


log = setup_pipeline_logger()


# ─────────────────────────────────────────────
#  ایجاد پوشه‌های ضروری
# ─────────────────────────────────────────────
def _ensure_dirs() -> None:
    for d in [DATA_DIR, LOGS_DIR, REPORTS_DIR, MORNING_DIR, EVENING_DIR]:
        os.makedirs(d, exist_ok=True)


# ─────────────────────────────────────────────
#  Pipeline اصلی
# ─────────────────────────────────────────────
def _run_pipeline() -> RunStats:
    start_time = time.monotonic()
    stats = RunStats(started_at=_utcnow())
    storage = Storage()
    usage = UsageTracker()
    health = SourceHealthTracker()
    alerts = AlertManager()

    # مقداردهی اولیه متغیرها
    by_feed: Dict[str, dict] = {}
    raw_items: List[NewsItem] = []
    filtered_items: List[NewsItem] = []
    analyzed_items: List[NewsItem] = []
    sent_count: int = 0

    try:
        # ── مرحله ۱: جمع‌آوری ───────────────────────────────────────────
        log.info("═" * 55)
        log.info("▶ مرحله ۱: جمع‌آوری اخبار")
        feeds = get_all_feeds()
        log.info("تعداد منابع فعال: %d", len(feeds))

        raw_items, by_feed = collect_all_feeds(feeds)
        stats.feeds_attempted  = len(feeds)
        stats.feeds_successful = sum(1 for v in by_feed.values() if v.get("ok"))
        stats.articles_fetched = len(raw_items)

        log.info(
            "جمع‌آوری: %d خبر از %d/%d منبع",
            stats.articles_fetched,
            stats.feeds_successful,
            stats.feeds_attempted,
        )

        # به‌روزرسانی سلامت منابع
        for feed_name, feed_result in by_feed.items():
            health.record(
                source_name=feed_name,
                success=feed_result.get("ok", False),
                item_count=feed_result.get("count", 0),
                error=feed_result.get("error"),
            )
        health.save()

        if not raw_items:
            log.warning("هیچ خبری دریافت نشد — pipeline متوقف می‌شود")
            stats.status = RunStatus.PARTIAL
            stats.note = "no_items_fetched"
            return stats

        # ── مرحله ۲: فیلتر + حذف تکراری ────────────────────────────────
        log.info("▶ مرحله ۲: فیلتر کلیدواژه")
        filtered_items = filter_items(raw_items)
        stats.articles_filtered = len(filtered_items)
        log.info(
            "فیلتر: %d از %d خبر پذیرفته شد",
            stats.articles_filtered,
            stats.articles_fetched,
        )

        # ── مرحله ۳: ذخیره‌سازی + dedup ─────────────────────────────────
        log.info("▶ مرحله ۳: ذخیره‌سازی و حذف تکراری")
        added, dupes = storage.add_news_items(filtered_items)
        stats.articles_new   = added
        stats.articles_dupes = dupes
        log.info(
            "ذخیره: %d جدید، %d تکراری",
            stats.articles_new,
            stats.articles_dupes,
        )

        # فقط آیتم‌های جدید برای ادامه pipeline
        new_items = [
            item for item in filtered_items
            if item.uid not in storage.get_old_uids(dupes_set=True)
        ]

        if not new_items:
            log.info("خبر جدیدی برای پردازش وجود ندارد")
            stats.status = RunStatus.SUCCESS
            stats.note = "no_new_items"
            return stats

        # ── مرحله ۴: تحلیل AI ────────────────────────────────────────────
        log.info("▶ مرحله ۴: تحلیل AI (حداکثر %d خبر)", PIPELINE_MAX_ANALYZE_ITEMS)
        to_analyze = new_items[:PIPELINE_MAX_ANALYZE_ITEMS]

        budget_ok = usage.has_budget_for_run()
        if not budget_ok:
            log.warning(
                "⚠ سهمیه AI تمام شده — تحلیل با rule-based انجام می‌شود"
            )

        analyzed_items = analyze_items(
            items=to_analyze,
            usage_tracker=usage,
            use_ai=budget_ok,
        )
        stats.articles_analyzed = len(analyzed_items)
        log.info("تحلیل: %d خبر پردازش شد", stats.articles_analyzed)

        # ── مرحله ۵: موضوع‌بندی (Topic Clustering) ──────────────────────
        log.info("▶ مرحله ۵: موضوع‌بندی")
        try:
            updated = assign_topics(analyzed_items)
            # assign_topics یک dict برمی‌گرداند نه int
            updated_count = (
                len(updated) if isinstance(updated, dict) else int(updated or 0)
            )
            log.info("TopicTracker: %d خوشه به‌روز شد", updated_count)
        except Exception as exc:
            log.warning("TopicTracker خطا: %s", exc)

        # ── مرحله ۶: هشدارها ─────────────────────────────────────────────
        log.info("▶ مرحله ۶: بررسی هشدارها")
        try:
            high_priority = [
                item for item in analyzed_items
                if (item.priority_score or 0) >= PIPELINE_PRIORITY_HIGH_SCORE
            ]
            if high_priority:
                alerts.check_and_fire(
                    items=high_priority,
                    health_summary=health.get_summary(),
                )
        except Exception as exc:
            log.warning("AlertManager خطا: %s", exc)

        # ── مرحله ۷: ارسال به تلگرام ─────────────────────────────────────
        log.info("▶ مرحله ۷: ارسال به تلگرام (حداکثر %d خبر)", SEND_MAX_PER_RUN)

        # مرتب‌سازی بر اساس امتیاز اولویت
        to_send = sorted(
            analyzed_items,
            key=lambda x: (x.priority_score or 0),
            reverse=True,
        )[:SEND_MAX_PER_RUN]

        sent_count = send_to_telegram(to_send)
        stats.articles_sent = sent_count
        log.info("ارسال: %d خبر به تلگرام ارسال شد", sent_count)

        # ── مرحله ۸: به‌روزرسانی Usage ──────────────────────────────────
        usage.save()

        # تعیین وضعیت نهایی
        if stats.articles_sent > 0 or stats.articles_new > 0:
            stats.status = RunStatus.SUCCESS
        else:
            stats.status = RunStatus.PARTIAL
            stats.note = "no_items_sent"

    except KeyboardInterrupt:
        log.warning("Pipeline با KeyboardInterrupt متوقف شد")
        stats.status = RunStatus.FAILED
        stats.note = "keyboard_interrupt"

    except Exception as exc:
        log.error("Pipeline خطای اصلی: %s", exc)
        log.error(traceback.format_exc())
        stats.status = RunStatus.FAILED
        stats.note = str(exc)[:200]

    finally:
        elapsed = time.monotonic() - start_time
        stats.finished_at = _utcnow()
        stats.duration_seconds = round(elapsed, 2)

        log.info("═" * 55)
        log.info(
            "✔ Pipeline تمام شد | وضعیت: %s | زمان: %.1fs",
            stats.status,
            elapsed,
        )
        log.info(
            "  منابع: %d/%d | دریافت: %d | فیلتر: %d | جدید: %d | ارسال: %d",
            stats.feeds_successful,
            stats.feeds_attempted,
            stats.articles_fetched,
            stats.articles_filtered,
            stats.articles_new,
            stats.articles_sent,
        )

        # ذخیره آمار اجرا
        try:
            storage.save_run_stats(stats)
        except Exception as exc:
            log.warning("ذخیره run_stats خطا: %s", exc)

    return stats


# ─────────────────────────────────────────────
#  نقطه ورود
# ─────────────────────────────────────────────
def main() -> int:
    log.info("╔═══════════════════════════════════════════════╗")
    log.info("║   ECO INTELLIGENCE v5.1 — Pipeline ساعتی      ║")
    log.info("╚═══════════════════════════════════════════════╝")
    log.info("زمان: %s | شمسی: %s", _utcnow().isoformat(), now_shamsi())

    # ایجاد پوشه‌های ضروری
    _ensure_dirs()

    # تأیید تنظیمات
    from src.config import validate_config
    missing = validate_config()
    if missing:
        log.error("تنظیمات ضروری موجود نیست: %s", ", ".join(missing))
        log.error("Pipeline بدون API keys اجرا نمی‌شود")
        return 1

    # اجرای pipeline
    stats = _run_pipeline()

    # کد خروجی
    if stats.status == RunStatus.SUCCESS:
        return 0
    elif stats.status == RunStatus.PARTIAL:
        return 0  # partial success — workflow نباید fail شود
    else:
        return 1


if __name__ == "__main__":
    sys.exit(main())
