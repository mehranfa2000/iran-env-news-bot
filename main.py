# main.py
# ECO Intelligence v5.1 — نقطه ورود اصلی سامانه

from __future__ import annotations

import argparse
import sys
import time

from src.admin_bot import AdminBot
from src.alerts import AlertManager
from src.analyzer import analyze_items
from src.collector import collect_all_feeds
from src.config import (
    DATA_DIR,
    LOGS_DIR,
    REPORTS_DIR,
)
from src.filter import filter_items
from src.logging_setup import setup_pipeline_logger
from src.models import RunStats, RunStatus
from src.pdf_generator import PDFGenerator
from src.report_builder import ReportBuilder
from src.sender import send_items_batch
from src.source_health import SourceHealthTracker
from src.storage import Storage
from src.usage import UsageTracker
from src.utils import _utcnow

log = setup_pipeline_logger()


def check_environment() -> bool:
    """تست اولیه ساختار پوشه‌ها و دسترسی‌ها."""
    for d in [DATA_DIR, LOGS_DIR, REPORTS_DIR]:
        d.mkdir(parents=True, exist_ok=True)
    log.info("✅ چک کردن ساختار پوشه‌ها با موفقیت انجام شد.")
    return True


def run_pipeline() -> None:
    """اجرای اصلی پایپ‌لاین پایش، فیلتر، تحلیل و ارسال."""
    stats = RunStats(started_at=_utcnow())
    log.info("🌿 آغاز پایپ‌لاین پایش اخبار محیط‌زیست ECO Intelligence v5.1")

    storage = Storage()
    usage = UsageTracker()
    health = SourceHealthTracker()
    alert_mgr = AlertManager()

    try:
        # ۱. جمع‌آوری اخبار
        results = collect_all_feeds()
        stats.feeds_attempted = len(results)
        stats.feeds_successful = sum(1 for r in results if r["success"])

        all_fetched = []
        for r in results:
            health.record_fetch_result(r["feed_name"], r["success"], r.get("elapsed_ms", 0))
            if r["success"]:
                all_fetched.extend(r["items"])

        stats.articles_fetched = len(all_fetched)

        # ۲. فیلترینگ کلیدواژه‌ای
        filtered = filter_items(all_fetched)
        stats.articles_filtered = len(filtered)

        # ۳. ذخیره و جداسازی اخبار جدید
        new_items, dupes_count = storage.add_news_items(filtered)
        stats.articles_new = len(new_items)
        stats.articles_dupes = dupes_count

        # ۴. تحلیل با هوش مصنوعی / Fallback
        analyzed = analyze_items(new_items, usage)
        storage.mark_items_analyzed(analyzed)
        stats.articles_analyzed = len(analyzed)

        # ۵. بررسی هشدارها
        alert_mgr.process_items(analyzed)

        # ۶. ارسال به تلگرام
        unsent = storage.get_unsent_items(limit=10)
        sent_count = send_items_batch(unsent)
        if sent_count > 0:
            storage.mark_items_sent([i.uid for i in unsent[:sent_count]])
        stats.articles_sent = sent_count

        stats.status = RunStatus.SUCCESS
        log.info("🎉 پایپ‌لاین با موفقیت به پایان رسید.")

    except Exception as e:
        stats.status = RunStatus.FAILED
        stats.note = str(e)
        log.error("💥 خطای بحرانی در پایپ‌لاین: %s", e, exc_info=True)

    finally:
        stats.finished_at = _utcnow()
        if stats.started_at:
            stats.duration_seconds = (stats.finished_at - stats.started_at).total_seconds()
        storage.save_run_stats(stats)
        AdminBot().notify_run_completed(stats)


def run_report_generation(session: str = "morning") -> None:
    """تولید گزارش‌های مدیریتی (PDF/Word)."""
    log.info("📊 ساخت گزارش مدیریتی (%s)", session)
    builder = ReportBuilder()
    data = builder.build_report_data(session=session)
    pdf_gen = PDFGenerator()
    out_path = REPORTS_DIR / f"report_{session}_{data.shamsi_date.replace('/', '-')}.pdf"
    pdf_gen.generate(data, str(out_path))


def main() -> None:
    parser = argparse.ArgumentParser(description="ECO Intelligence v5.1 CLI")
    parser.add_argument("--run-pipeline", action="store_true", help="اجرای پایپ‌لاین پایش")
    parser.add_argument("--generate-report", action="store_true", help="ساخت گزارش مدیریتی")
    parser.add_argument("--session", choices=["morning", "evening"], default="morning")
    parser.add_argument("--check-env", action="store_true", help="تست زیرساخت")

    args = parser.parse_args()

    if args.check_env:
        check_environment()
    elif args.generate_report:
        run_report_generation(args.session)
    else:
        run_pipeline()


if __name__ == "__main__":
    main()
