"""
Smart Media Monitoring System v5.1.0
File: main.py
Description: Hourly monitoring pipeline entry point.
"""

from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path
from typing import Dict, List, Optional

# ── path setup ───────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.config import (
    DATA_DIR,
    LOG_DIR,
    ORG_NAME,
)
from src.logging_setup import (
    log_pipeline_end,
    log_pipeline_start,
    setup_logging,
)
from src.models import NewsItem, RunStats, RunStatus
from src.utils import now_shamsi_full, utcnow


# ══════════════════════════════════════════════════════════════
# setup
# ══════════════════════════════════════════════════════════════
def _setup() -> logging.Logger:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "reports" / "morning").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "reports" / "evening").mkdir(parents=True, exist_ok=True)

    setup_logging()
    return logging.getLogger("main")


# ══════════════════════════════════════════════════════════════
# pipeline
# ══════════════════════════════════════════════════════════════
def _run_pipeline(log: logging.Logger) -> RunStats:
    stats   = RunStats.new()
    by_feed: Dict[str, dict] = {}          # مقداردهی اولیه — جلوگیری از UnboundLocalError

    log_pipeline_start(log, stats.run_id)

    # ── ۱. Collector ─────────────────────────────────────────
    raw_articles = []
    try:
        from src.collector import collect_all_feeds
        raw_articles, collect_meta = collect_all_feeds()
        by_feed = collect_meta.get("by_feed", {})

        stats.feeds_total  = collect_meta.get("feeds_total", 0)
        stats.feeds_ok     = collect_meta.get("feeds_ok",    0)
        stats.feeds_failed = collect_meta.get("feeds_failed", 0)
        stats.articles_raw = collect_meta.get("articles_total", 0)

        log.info(
            "Collector: feeds=%d ok=%d fail=%d | raw=%d",
            stats.feeds_total, stats.feeds_ok, stats.feeds_failed, stats.articles_raw,
        )
    except Exception as e:
        log.error("Collector خطا: %s\n%s", e, traceback.format_exc())

    # ── ۲. Source Health ──────────────────────────────────────
    down_sources:     List[str] = []
    degraded_sources: List[str] = []
    source_errors:    Dict[str, str] = {}
    try:
        from src.source_health import get_health_manager
        from src.models import HealthEvent, HealthEventType

        hm     = get_health_manager()
        events = []
        for feed_name, fmeta in by_feed.items():
            if fmeta.get("ok"):
                events.append(HealthEvent(
                    source_name=feed_name,
                    event_type=HealthEventType.OK,
                    message=f"ok count={fmeta.get('count', 0)}",
                ))
            else:
                err = fmeta.get("error", "unknown error")
                events.append(HealthEvent(
                    source_name=feed_name,
                    event_type=HealthEventType.FAIL,
                    message=str(err)[:200],
                ))
                source_errors[feed_name] = str(err)[:200]

        hm.record_events(events)
        hm.save_and_prune()

        h_summary        = hm.summary()
        down_sources     = h_summary.get("down_sources",     [])
        degraded_sources = h_summary.get("degraded_sources", [])
        stats.sources_active  = h_summary.get("healthy_count", 0)
        stats.sources_disabled = h_summary.get("down_count",   0)

    except Exception as e:
        log.warning("SourceHealth خطا: %s\n%s", e, traceback.format_exc())

    # ── ۳. Filter ─────────────────────────────────────────────
    filter_results = []
    try:
        from src.filter import filter_many
        filter_results, filter_metrics = filter_many(raw_articles)
        log.info(
            "Filter: raw=%d passed=%d rejected=%d",
            filter_metrics.get("raw",      0),
            filter_metrics.get("passed",   0),
            filter_metrics.get("rejected", 0),
        )
    except Exception as e:
        log.error("Filter خطا: %s\n%s", e, traceback.format_exc())

    # ── ۴. Analyzer ───────────────────────────────────────────
    analyzed_items: List[NewsItem] = []
    try:
        from src.analyzer import analyze_many
        analyzed_items, analyzer_metrics = analyze_many(filter_results)
        log.info(
            "Analyzer: analyzed=%d | sentiment=%s",
            len(analyzed_items),
            analyzer_metrics.get("sentiments", {}),
        )
    except Exception as e:
        log.error("Analyzer خطا: %s\n%s", e, traceback.format_exc())

    # ── ۵. Topic Tracker ──────────────────────────────────────
    try:
        from src.topic_tracker import assign_topics
        updated = assign_topics(analyzed_items)
        log.info("TopicTracker: %d خوشه به‌روز شد", updated)
    except Exception as e:
        log.warning("TopicTracker خطا: %s", e)

    # ── ۶. Storage ────────────────────────────────────────────
    new_items: List[NewsItem] = []
    try:
        from src.storage import get_storage
        storage = get_storage()

        added, dupes = storage.add_news_items(analyzed_items)

        # استخراج لیست واقعی اخبار جدید (is_sent=False)
        new_items = [
            item for item in analyzed_items
            if not item.sent_ok
        ][:added]  # حداکثر به تعداد added

        stats.articles_new       = added
        stats.articles_duplicate = dupes

        storage.save_news()
        log.info(
            "Storage: added=%d dupes=%d | total=%d",
            added, dupes, storage.count_news(),
        )
    except Exception as e:
        log.error("Storage خطا: %s\n%s", e, traceback.format_exc())

    # ── ۷. Sender ─────────────────────────────────────────────
    try:
        from src.sender import send_many
        sent_ok, sent_fail = send_many(new_items)
        stats.sent_ok   = sent_ok
        stats.sent_fail = sent_fail
        log.info("Sender: sent_ok=%d sent_fail=%d", sent_ok, sent_fail)

        # به‌روزرسانی وضعیت ارسال در storage
        from src.storage import get_storage as _gs
        _st = _gs()
        for item in new_items:
            if item.sent_ok:
                _st.update_news_item(item)
        _st.save_news()

    except Exception as e:
        log.error("Sender خطا: %s\n%s", e, traceback.format_exc())

    # ── ۸. Alerts ─────────────────────────────────────────────
    try:
        from src.alerts import run_all_alerts
        from src.usage import ai_quota_remaining

        alert_result = run_all_alerts(
            new_items        = new_items,
            stats            = stats,
            down_sources     = down_sources,
            degraded_sources = degraded_sources,
            source_errors    = source_errors,
            quota_remaining  = ai_quota_remaining(),
            daily_limit      = 30,
        )
        log.info("Alerts: %s", alert_result)
    except Exception as e:
        log.warning("Alerts خطا: %s\n%s", e, traceback.format_exc())

    # ── ۹. Prune ──────────────────────────────────────────────
    try:
        from src.storage import get_storage as _gs2
        prune_result = _gs2().prune_all()
        log.info("Prune: %s", prune_result)
    except Exception as e:
        log.warning("Prune خطا: %s", e)

    # ── وضعیت نهایی ───────────────────────────────────────────
    if stats.feeds_ok == 0 and stats.feeds_total > 0:
        final_status = RunStatus.FAILED
    elif stats.feeds_failed > stats.feeds_ok:
        final_status = RunStatus.PARTIAL
    else:
        final_status = RunStatus.SUCCESS

    stats.finish(final_status)

    # ── ذخیره RunStats ────────────────────────────────────────
    try:
        from src.storage import get_storage as _gs3
        _gs3().save_run_stats(stats)
        log.info("RunStats ذخیره شد: %s", stats.run_id)
    except Exception as e:
        log.error("RunStats ذخیره ناموفق: %s", e)

    # ── log پایان ─────────────────────────────────────────────
    try:
        log_pipeline_end(
            log,
            stats.run_id,
            stats.status,
            stats.articles_new,
            stats.sent_ok,
        )
    except Exception as e:
        log.warning("log_pipeline_end خطا: %s", e)
        log.info(
            "Pipeline تمام شد | status=%s | new=%d | sent=%d",
            stats.status, stats.articles_new, stats.sent_ok,
        )

    return stats


# ══════════════════════════════════════════════════════════════
# main
# ══════════════════════════════════════════════════════════════
def main() -> int:
    log = _setup()

    log.info("═" * 60)
    log.info("▶ %s — پایش ساعتی شروع شد", ORG_NAME)
    log.info("═" * 60)

    try:
        stats = _run_pipeline(log)

        if stats.status == RunStatus.FAILED:
            log.error("Pipeline با وضعیت FAILED تمام شد.")
            return 1

        log.info("✅ Pipeline با موفقیت تمام شد | %s", now_shamsi_full())
        return 0

    except Exception as e:
        log.critical("Pipeline crash: %s\n%s", e, traceback.format_exc())

        try:
            from src.sender import send_text
            send_text(
                f"🚨 <b>Pipeline crash</b>\n"
                f"<code>{str(e)[:300]}</code>"
            )
        except Exception:
            pass

        try:
            crash_stats = RunStats.new()
            crash_stats.error_message = str(e)[:500]
            crash_stats.finish(RunStatus.FAILED)
            from src.storage import get_storage
            get_storage().save_run_stats(crash_stats)
        except Exception:
            pass

        return 1


if __name__ == "__main__":
    sys.exit(main())
