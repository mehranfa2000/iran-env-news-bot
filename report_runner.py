"""
Smart Media Monitoring System v5.1.0
File: report_runner.py
Description: Management report generator — morning (06:00) and evening (18:00) Tehran time.

Usage:
    python report_runner.py --session morning
    python report_runner.py --session evening
    python report_runner.py --session morning --force
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

# ── path setup ───────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.config import (
    DATA_DIR,
    LOG_DIR,
    MORNING_REPORT_HOUR,
    EVENING_REPORT_HOUR,
    ORG_NAME,
)
from src.logging_setup import setup_logging, setup_report_logging, log_report_start, log_report_end
from src.models import RunStats, RunStatus, ReportData
from src.utils import (
    detect_report_session,
    get_report_window,
    now_shamsi,
    now_shamsi_full,
    tehran_now,
    utcnow,
)


# ══════════════════════════════════════════════════════════════
# تنظیم لاگ
# ══════════════════════════════════════════════════════════════
def _setup() -> logging.Logger:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "reports" / "morning").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "reports" / "evening").mkdir(parents=True, exist_ok=True)

    setup_logging()
    setup_report_logging(LOG_DIR / "reports.log")
    return logging.getLogger("report_runner")


# ══════════════════════════════════════════════════════════════
# تشخیص session
# ══════════════════════════════════════════════════════════════
def _resolve_session(forced: Optional[str], log: logging.Logger) -> str:
    if forced:
        log.info("Session از آرگومان: %s", forced)
        return forced

    detected = detect_report_session(reference_dt=tehran_now(), tolerance_minutes=45)
    if detected:
        log.info("Session تشخیص داده شد: %s", detected)
        return detected

    # fallback بر اساس ساعت تهران
    hour = tehran_now().hour
    session = "morning" if hour < 12 else "evening"
    log.info("Session fallback بر اساس ساعت %d تهران: %s", hour, session)
    return session


# ══════════════════════════════════════════════════════════════
# بررسی پنجره زمانی
# ══════════════════════════════════════════════════════════════
def _in_time_window(session: str, force: bool, log: logging.Logger) -> bool:
    if force:
        log.info("--force فعال است — بررسی پنجره زمانی نادیده گرفته می‌شود.")
        return True

    now_hr = tehran_now().hour
    if session == "morning":
        in_window = (MORNING_REPORT_HOUR - 1) <= now_hr <= (MORNING_REPORT_HOUR + 1)
    else:
        in_window = (EVENING_REPORT_HOUR - 1) <= now_hr <= (EVENING_REPORT_HOUR + 1)

    if not in_window:
        log.info(
            "خارج از پنجره زمانی گزارش %s (ساعت تهران: %d) — خروج بدون خطا.",
            session,
            now_hr,
        )
    return in_window


# ══════════════════════════════════════════════════════════════
# پیام خلاصه تلگرام
# ══════════════════════════════════════════════════════════════
def _build_summary_message(data: ReportData) -> str:
    session_fa  = "صبح" if data.session == "morning" else "عصر"
    ai_icon     = "🤖" if data.ai_used else "📝"
    stats       = data.stats

    # ۲ پیشنهاد اقدام اول
    actions     = data.management_actions or ""
    action_lines = [
        line.strip() for line in actions.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ][:2]
    actions_text = "\n".join(f"  • {a}" for a in action_lines) if action_lines else "  —"

    return (
        f"{ai_icon} <b>خلاصه گزارش مدیریتی {session_fa}</b>\n"
        f"📅 {data.shamsi_date} — {data.shamsi_time}\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"📰 کل اخبار: <b>{stats.total_news}</b>  |  "
        f"🚨 بحرانی: <b>{stats.critical_news}</b>  |  "
        f"📉 منفی: <b>{stats.negative_news}</b>\n"
        f"💚 مثبت: <b>{stats.positive_news}</b>  |  "
        f"🏛 سازمانی: <b>{stats.org_related_news}</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"💡 <b>پیشنهاد اقدام:</b>\n{actions_text}\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"🕐 بازه: {data.window_start_shamsi} ← {data.window_end_shamsi}"
    )


# ══════════════════════════════════════════════════════════════
# اجرای اصلی گزارش
# ══════════════════════════════════════════════════════════════
def _run_report(session: str, log: logging.Logger) -> ReportData:
    ref = tehran_now()

    # ── log شروع ────────────────────────────────────────────
    log_report_start(log, session, now_shamsi())

    # ── ۱. ساخت گزارش ───────────────────────────────────────
    from src.report_builder import build_report
    from src.storage import get_storage

    storage = get_storage()
    log.info("▶ build_report session=%s", session)
    data = build_report(session=session, reference_dt=ref, storage=storage)
    log.info("✔ build_report — اخبار: %d | AI: %s", data.stats.total_news, data.ai_used)

    # ── ۲. PDF ──────────────────────────────────────────────
    pdf_ok = False
    try:
        from src.pdf_generator import generate_pdf
        from src.config import MORNING_REPORTS_DIR, EVENING_REPORTS_DIR

        out_dir  = MORNING_REPORTS_DIR if session == "morning" else EVENING_REPORTS_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = out_dir / f"{data.report_id}.pdf"

        data.pdf_path = generate_pdf(data, str(pdf_path))
        pdf_ok = True
        log.info("✔ PDF ساخته شد: %s", data.pdf_path)
    except Exception as e:
        log.error("PDF خطا: %s\n%s", e, traceback.format_exc())

    # ── ۳. Word ─────────────────────────────────────────────
    docx_ok = False
    try:
        from src.word_generator import generate_docx
        from src.config import MORNING_REPORTS_DIR, EVENING_REPORTS_DIR

        out_dir   = MORNING_REPORTS_DIR if session == "morning" else EVENING_REPORTS_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        docx_path = out_dir / f"{data.report_id}.docx"

        data.docx_path = generate_docx(data, str(docx_path))
        docx_ok = True
        log.info("✔ Word ساخته شد: %s", data.docx_path)
    except Exception as e:
        log.error("Word خطا: %s\n%s", e, traceback.format_exc())

    # ── ۴. ثبت در آرشیو ─────────────────────────────────────
    try:
        from src.archive import register_report, refresh_report_files
        register_report(data)
        refresh_report_files(data.report_id)
        log.info("✔ آرشیو ثبت شد: %s", data.report_id)
    except Exception as e:
        log.error("Archive خطا: %s", e)

    # ── ۵. ارسال PDF به تلگرام ──────────────────────────────
    if pdf_ok and data.pdf_path:
        try:
            from src.sender import send_document
            session_fa = "صبح" if session == "morning" else "عصر"
            caption    = (
                f"📋 گزارش مدیریتی {session_fa}\n"
                f"📅 {data.shamsi_date} — {data.shamsi_time}\n"
                f"🏛 {ORG_NAME}"
            )
            filename = f"report_{data.report_id}.pdf"
            ok = send_document(data.pdf_path, caption=caption, filename=filename)
            log.info("ارسال PDF: %s", "✔ موفق" if ok else "✗ ناموفق")
        except Exception as e:
            log.error("ارسال PDF خطا: %s", e)

    # ── ۶. ارسال Word به تلگرام ─────────────────────────────
    if docx_ok and data.docx_path:
        try:
            from src.sender import send_document
            session_fa = "صبح" if session == "morning" else "عصر"
            caption    = (
                f"📄 نسخه Word — گزارش {session_fa}\n"
                f"📅 {data.shamsi_date}"
            )
            filename = f"report_{data.report_id}.docx"
            ok = send_document(data.docx_path, caption=caption, filename=filename)
            log.info("ارسال Word: %s", "✔ موفق" if ok else "✗ ناموفق")
        except Exception as e:
            log.error("ارسال Word خطا: %s", e)

    # ── ۷. ارسال خلاصه متنی ─────────────────────────────────
    try:
        from src.sender import send_text
        summary_msg = _build_summary_message(data)
        ok = send_text(summary_msg)
        log.info("ارسال خلاصه متنی: %s", "✔ موفق" if ok else "✗ ناموفق")
    except Exception as e:
        log.error("ارسال خلاصه خطا: %s", e)

    # ── ذخیره run stats ──────────────────────────────────────
    try:
        run_stats         = RunStats.new()
        run_stats.run_id  = f"report_{data.report_id}"
        run_stats.finish(RunStatus.SUCCESS if not data.error_message else RunStatus.PARTIAL)
        storage.save_run_stats(run_stats)
    except Exception as e:
        log.error("ذخیره run_stats خطا: %s", e)

    # ── log پایان ───────────────────────────────────────────
    log_report_end(log, session, data.stats.total_news, data.ai_used)

    return data


# ══════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════
def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=f"{ORG_NAME} — تولید گزارش مدیریتی v5.1"
    )
    p.add_argument(
        "--session",
        choices=["morning", "evening"],
        default=None,
        help="نوع گزارش: morning یا evening",
    )
    p.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="اجبار به تولید گزارش حتی خارج از پنجره زمانی",
    )
    return p.parse_args()


def main() -> int:
    log = _setup()

    log.info("═" * 60)
    log.info("▶ %s — تولید گزارش مدیریتی", ORG_NAME)
    log.info("═" * 60)

    args    = _parse_args()
    session = _resolve_session(args.session, log)

    # بررسی پنجره زمانی
    if not _in_time_window(session, args.force, log):
        return 0

    try:
        data = _run_report(session=session, log=log)

        # exit code: 1 اگر هیچ فایلی تولید نشد و خطا داشت
        if data.error_message and not data.pdf_path and not data.docx_path:
            log.error("گزارش بدون فایل خروجی — exit 1")
            return 1

        log.info("✅ گزارش %s با موفقیت تولید شد: %s", session, data.report_id)
        return 0

    except Exception as e:
        log.critical("Report runner crash: %s\n%s", e, traceback.format_exc())

        # هشدار تلگرام
        try:
            from src.sender import send_text
            send_text(
                f"🚨 <b>خطا در تولید گزارش {session}</b>\n"
                f"<code>{str(e)[:300]}</code>"
            )
        except Exception:
            pass

        return 1


if __name__ == "__main__":
    sys.exit(main())
