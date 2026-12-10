# main.py
# ECO Intelligence v5.1 — Pipeline ساعتی
# هر ساعت اجرا می‌شود: جمع‌آوری → فیلتر → ذخیره → تحلیل → ارسال

from __future__ import annotations

import sys
import time
from datetime import timezone
from typing import Dict, List

from src.config import (
    MAX_ANALYZE_PER_RUN,
    MAX_SEND_PER_RUN,
    MIN_PRIORITY_TO_SEND,
    SEND_RATE_LIMIT_MAX,
)
from src.logging_setup import setup_pipeline_logger
from src.models import NewsItem, RunStats, RunStatus
from src.utils import _utcnow, now_shamsi

log = setup_pipeline_logger()


# ─── pipeline ─────────────────────────────────────────────────────────────────

def _run_pipeline() -> RunStats:
    stats = RunStats(started_at=_utcnow())

    # واردسازی تنبل برای جلوگیری از خطاهای import circular
    from src.storage      import Storage
    from src.collector    import collect_all_feeds
    from src.filter       import filter_items
    from src.analyzer     import analyze_items
    from src.sender       import send_to_telegram
    from src.source_health import SourceHealthTracker
    from src.alerts       import AlertManager
    from src.topic_tracker import assign_topics
    from src.usage        import UsageTracker

    storage = Storage()
    health_tracker = SourceHealthTracker()
    alert_manager = AlertManager()
    usage_tracker = UsageTracker()

    # ── header ────────────────────────────────────────────────────────────────
    log.info("╔═══════════════════════════════════════════════╗")
    log.info("║   ECO INTELLIGENCE v5.1 — Pipeline ساعتی      ║")
    log.info("╚═══════════════════════════════════════════════╝")
    log.info("زمان: %s | شمسی: %s", _utcnow().isoformat(), now_shamsi())
    log.info("═" * 55)

    # ── مرحله ۱: جمع‌آوری ───────────────────────────────────────────────────
    log.info("▶ مرحله ۱: جمع‌آوری اخبار")
    feed_results = collect_all_feeds()

    all_items: List[NewsItem] = []
    by_feed: Dict[str, dict] = {}  # ← مقداردهی اولیه — جلوگیری از UnboundLocalError

    stats.feeds_attempted = len(feed_results)
    for result in feed_results:
        feed_name = result.get("feed_name", "unknown")
        success   = result.get("success", False)
        items     = result.get("items", [])
        error     = result.get("error", "")
        elapsed   = result.get("elapsed_ms", 0)

        by_feed[feed_name] = {
            "success":  success,
            "count":    len(items),
            "error":    error,
            "elapsed":  elapsed,
        }

        if success:
            stats.feeds_successful += 1
            all_items.extend(items)
            health_tracker.record_success(feed_name)
            log.info("✅ %s | %d خبر | %dms", feed_name, len(items), elapsed)
        else:
            health_tracker.record_failure(feed_name, error)
            log.warning("❌ %s | %s | %dms", feed_name, error, elapsed)

    stats.articles_fetched = len(all_items)
    log.info(
        "جمع‌آوری: %d خبر از %d/%d منبع",
        stats.articles_fetched, stats.feeds_successful, stats.feeds_attempted,
    )

    # ── مرحله ۲: فیلتر کلیدواژه ─────────────────────────────────────────────
    log.info("▶ مرحله ۲: فیلتر کلیدواژه")
    filtered_items = filter_items(all_items)
    stats.articles_filtered = len(filtered_items)
    log.info(
        "فیلتر: %d از %d خبر پذیرفته شد",
        stats.articles_filtered, stats.articles_fetched,
    )

    # ── مرحله ۳: ذخیره‌سازی و حذف تکراری ────────────────────────────────────
    log.info("▶ مرحله ۳: ذخیره‌سازی و حذف تکراری")
    # new_items = لیست واقعی خبرهای جدید (نه فقط تعداد)
    new_items, dupes = storage.add_news_items(filtered_items)
    stats.articles_new   = len(new_items)
    stats.articles_dupes = dupes
    log.info(
        "ذخیره: %d جدید، %d تکراری",
        stats.articles_new, stats.articles_dupes,
    )

    if not new_items:
        log.info("خبر جدیدی برای پردازش وجود ندارد")
        stats.status = RunStatus.SUCCESS
        stats.note   = "no_new_items"
        _finalize(stats, storage, alert_manager, health_tracker, by_feed)
        return stats

    # ── مرحله ۴: تخصیص موضوع ────────────────────────────────────────────────
    log.info("▶ مرحله ۴: تخصیص موضوع")
    try:
        updated = assign_topics(new_items)
        updated_count = len(updated) if isinstance(updated, dict) else int(updated or 0)
        log.info("موضوع‌بندی: %d خبر به‌روز شد", updated_count)
    except Exception as e:
        log.warning("خطا در موضوع‌بندی: %s", e)

    # ── مرحله ۵: تحلیل هوشمند ───────────────────────────────────────────────
    log.info("▶ مرحله ۵: تحلیل هوشمند (AI)")
    items_to_analyze = new_items[:MAX_ANALYZE_PER_RUN]

    if not usage_tracker.has_budget_for_run():
        log.warning("بودجه توکن روزانه تمام شده — تحلیل AI رد شد")
        analyzed_items: List[NewsItem] = []
    else:
        try:
            analyzed_items = analyze_items(items_to_analyze, usage_tracker)
            stats.articles_analyzed = len(analyzed_items)
            if analyzed_items:
                storage.mark_items_analyzed(analyzed_items)
            log.info("تحلیل: %d خبر تحلیل شد", stats.articles_analyzed)
        except Exception as e:
            log.error("خطا در تحلیل AI: %s", e)
            analyzed_items = []

    # ── مرحله ۶: ارسال به تلگرام ─────────────────────────────────────────────
    log.info("▶ مرحله ۶: ارسال به تلگرام")

    # اولویت‌بندی برای ارسال
    priority_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    min_p_order    = priority_order.get(MIN_PRIORITY_TO_SEND, 2)

    sendable = [
        i for i in new_items
        if priority_order.get(i.priority, 3) <= min_p_order
    ]
    sendable.sort(key=lambda i: priority_order.get(i.priority, 3))
    sendable = sendable[:MAX_SEND_PER_RUN]

    sent_uids: List[str] = []
    send_errors = 0

    for idx, item in enumerate(sendable):
        if send_errors >= SEND_RATE_LIMIT_MAX:
            log.warning("حد مجاز خطای ارسال (%d) رسید — توقف", SEND_RATE_LIMIT_MAX)
            break
        try:
            ok = send_to_telegram(item)
            if ok:
                sent_uids.append(item.uid)
                stats.articles_sent += 1
            else:
                send_errors += 1
        except Exception as e:
            log.error("خطا در ارسال خبر %s: %s", item.uid[:8], e)
            send_errors += 1

        # تأخیر کوچک برای جلوگیری از rate limit
        if idx < len(sendable) - 1:
            time.sleep(0.5)

    if sent_uids:
        storage.mark_items_sent(sent_uids)
    log.info("ارسال: %d خبر", stats.articles_sent)

    # ── مرحله ۷: هشدارها ─────────────────────────────────────────────────────
    log.info("▶ مرحله ۷: بررسی هشدارها")
    try:
        alert_manager.check_and_send(new_items, by_feed)
    except Exception as e:
        log.warning("خطا در بررسی هشدارها: %s", e)

    # ── پایان ────────────────────────────────────────────────────────────────
    stats.status = RunStatus.SUCCESS
    _finalize(stats, storage, alert_manager, health_tracker, by_feed)
    return stats


def _finalize(
    stats: RunStats,
    storage,
    alert_manager,
    health_tracker,
    by_feed: Dict[str, dict],
) -> None:
    stats.finished_at      = _utcnow()
    stats.duration_seconds = (
        (stats.finished_at - stats.started_at).total_seconds()
        if stats.started_at else 0.0
    )

    try:
        storage.save_run_stats(stats)
    except Exception as e:
        log.warning("خطا در ذخیره آمار: %s", e)

    try:
        health_tracker.save()
    except Exception as e:
        log.warning("خطا در ذخیره سلامت منابع: %s", e)

    log.info("═" * 55)
    log.info(
        "✔ Pipeline تمام شد | وضعیت: %s | زمان: %.1fs",
        stats.status, stats.duration_seconds,
    )
    log.info(
        "منابع: %d/%d | دریافت: %d | فیلتر: %d | جدید: %d | ارسال: %d",
        stats.feeds_successful, stats.feeds_attempted,
        stats.articles_fetched, stats.articles_filtered,
        stats.articles_new,     stats.articles_sent,
    )


# ─── entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    try:
        result = _run_pipeline()
        sys.exit(0 if result.status == RunStatus.SUCCESS else 1)
    except KeyboardInterrupt:
        log.warning("Pipeline با Ctrl+C متوقف شد")
        sys.exit(130)
    except Exception as exc:
        log.critical("خطای بحرانی در pipeline: %s", exc, exc_info=True)
        sys.exit(1)
