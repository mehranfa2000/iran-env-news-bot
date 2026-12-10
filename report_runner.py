#!/usr/bin/env python3
# report_runner.py
# ECO INTELLIGENCE v5.1 — اجراکننده گزارش‌های مدیریتی صبح و عصر

from __future__ import annotations

import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.logging_setup import setup_reports_logger
from src.utils import detect_report_session, now_shamsi, _utcnow

log = setup_reports_logger()


def _ensure_dirs() -> None:
    """پوشه‌های ضروری را می‌سازد."""
    from src.config import (
        DATA_DIR, LOGS_DIR, REPORTS_DIR,
        MORNING_DIR, EVENING_DIR,
    )
    for d in [DATA_DIR, LOGS_DIR, REPORTS_DIR, MORNING_DIR, EVENING_DIR]:
        os.makedirs(d, exist_ok=True)


def _log_report_start(session: str) -> None:
    log.info("╔═══════════════════════════════════════════════╗")
    log.info(
        "║   ECO INTELLIGENCE v5.1 — گزارش %-13s   ║",
        "صبح" if session == "morning" else "عصر",
    )
    log.info("╚═══════════════════════════════════════════════╝")
    log.info("زمان شروع: %s | شمسی: %s", _utcnow().isoformat(), now_shamsi())


def run_report(session: str) -> int:
    """
    گزارش مدیریتی را می‌سازد و ارسال می‌کند.

    Args:
        session: "morning" | "evening"

    Returns:
        0 موفق | 1 خطا
    """
    start = time.monotonic()
    _log_report_start(session)
    _ensure_dirs()

    # تأیید تنظیمات
    from src.config import validate_config
    missing = validate_config()
    if missing:
        log.error("تنظیمات ضروری موجود نیست: %s", ", ".join(missing))
        return 1

    pdf_path  = None
    word_path = None

    try:
        # ── مرحله ۱: ساخت داده گزارش ────────────────────────────────
        log.info("▶ مرحله ۱: ساخت داده گزارش")
        from src.report_builder import build_report
        report = build_report(session)
        log.info(
            "داده گزارش آماده: %d خبر | %d اولویت‌بالا",
            report.total_news,
            report.high_priority_count,
        )

        # ── مرحله ۲: تولید PDF ───────────────────────────────────────
        log.info("▶ مرحله ۲: تولید PDF")
        try:
            from src.pdf_generator import generate_pdf
            pdf_path = generate_pdf(report)
            if pdf_path:
                log.info("PDF: %s", pdf_path)
            else:
                log.warning("PDF تولید نشد")
        except Exception as exc:
            log.error("خطا در تولید PDF: %s", exc)

        # ── مرحله ۳: تولید Word ──────────────────────────────────────
        log.info("▶ مرحله ۳: تولید Word")
        try:
            from src.word_generator import generate_word
            word_path = generate_word(report)
            if word_path:
                log.info("Word: %s", word_path)
            else:
                log.warning("Word تولید نشد")
        except Exception as exc:
            log.error("خطا در تولید Word: %s", exc)

        # ── مرحله ۴: ارسال خلاصه به تلگرام ──────────────────────────
        log.info("▶ مرحله ۴: ارسال خلاصه به تلگرام")
        try:
            _send_summary_to_telegram(report, session)
        except Exception as exc:
            log.error("خطا در ارسال تلگرام: %s", exc)

        # ── مرحله ۵: ارسال فایل‌ها به تلگرام ────────────────────────
        log.info("▶ مرحله ۵: ارسال فایل‌ها")
        try:
            _send_files_to_telegram(pdf_path, word_path, session)
        except Exception as exc:
            log.error("خطا در ارسال فایل‌ها: %s", exc)

        # ── مرحله ۶: آرشیو ───────────────────────────────────────────
        log.info("▶ مرحله ۶: آرشیو")
        try:
            from src.archive import archive_report
            archive_report(
                pdf_path=pdf_path,
                word_path=word_path,
                session=session,
                report_meta={
                    "total_news":          report.total_news,
                    "high_priority_count": report.high_priority_count,
                },
            )
        except Exception as exc:
            log.warning("آرشیو خطا: %s", exc)

        # ── مرحله ۷: اطلاع‌رسانی ادمین ──────────────────────────────
        try:
            from src.admin_bot import notify_report_ready
            notify_report_ready(
                session=session,
                pdf_path=pdf_path  or "",
                word_path=word_path or "",
            )
        except Exception as exc:
            log.debug("admin_bot خطا: %s", exc)

        elapsed = time.monotonic() - start
        log.info(
            "✔ گزارش %s تمام شد | زمان: %.1fs | PDF=%s | Word=%s",
            session,
            elapsed,
            "✅" if pdf_path  else "❌",
            "✅" if word_path else "❌",
        )
        return 0

    except Exception as exc:
        log.error("خطای اصلی report_runner: %s", exc)
        log.error(traceback.format_exc())
        try:
            from src.admin_bot import notify_error
            notify_error(str(exc), source="report_runner")
        except Exception:
            pass
        return 1


def _send_summary_to_telegram(report, session: str) -> None:
    """خلاصه گزارش را به تلگرام ارسال می‌کند."""
    from src.sender import send_text_message

    session_label = "صبح ☀️" if session == "morning" else "عصر 🌙"

    neg_pct = (
        (report.negative_sentiment / report.total_news * 100)
        if report.total_news > 0 else 0
    )

    lines = [
        f"📋 <b>گزارش پایش رسانه‌ای {session_label}</b>",
        f"📅 {report.shamsi_datetime}",
        f"🏢 {report.organization_short}",
        "",
        f"<b>آمار:</b>",
        f"  📰 مجموع اخبار: {report.total_news}",
        f"  🔴 اولویت بالا: {report.high_priority_count}",
        f"  ⚠️ فضای منفی: {neg_pct:.0f}٪",
        "",
    ]

    if report.executive_summary:
        lines.append(f"<b>خلاصه:</b>")
        lines.append(report.executive_summary)
        lines.append("")

    if report.key_findings:
        lines.append("<b>یافته‌های کلیدی:</b>")
        for f in report.key_findings[:3]:
            lines.append(f"• {f}")
        lines.append("")

    if report.recommendations:
        lines.append("<b>پیشنهادات:</b>")
        for r in report.recommendations[:2]:
            lines.append(f"← {r}")

    send_text_message("\n".join(lines))


def _send_files_to_telegram(
    pdf_path: str | None,
    word_path: str | None,
    session: str,
) -> None:
    """فایل‌های PDF و Word را به تلگرام ارسال می‌کند."""
    from src.sender import send_document

    session_label = "صبح" if session == "morning" else "عصر"

    if pdf_path and os.path.exists(pdf_path):
        send_document(
            pdf_path,
            caption=f"📄 گزارش {session_label} — PDF",
        )

    if word_path and os.path.exists(word_path):
        send_document(
            word_path,
            caption=f"📝 گزارش {session_label} — Word",
        )


def main() -> int:
    # تشخیص session از آرگومان یا زمان تهران
    if len(sys.argv) > 1 and sys.argv[1] in ("morning", "evening"):
        session = sys.argv[1]
        log.info("session از آرگومان: %s", session)
    else:
        from src.config import MORNING_HOUR_TEHRAN, EVENING_HOUR_TEHRAN, REPORT_WINDOW_MINUTES
        session = detect_report_session(
            morning_hour=MORNING_HOUR_TEHRAN,
            evening_hour=EVENING_HOUR_TEHRAN,
            window_minutes=REPORT_WINDOW_MINUTES,
        )
        if not session:
            log.warning(
                "خارج از پنجره گزارش — اجرا با آرگومان morning یا evening"
            )
            return 0
        log.info("session تشخیص داده شد: %s", session)

    return run_report(session)


if __name__ == "__main__":
    sys.exit(main())
