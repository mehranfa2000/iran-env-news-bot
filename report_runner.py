# report_runner.py
# -*- coding: utf-8 -*-
"""
Report Runner (v5.1)
--------------------
وظیفه: اجرای چرخه تولید گزارش مدیریتی (صبح ۰۶:۰۰ / عصر ۱۸:۰۰ تهران).

ترتیب اجرا:
  ۱. راه‌اندازی logging
  ۲. تشخیص session (morning / evening) با detect_report_session()
  ۳. ساخت ReportData از report_builder
  ۴. تولید PDF از pdf_generator
  ۵. تولید DOCX از word_generator
  ۶. ثبت در آرشیو (archive)
  ۷. ارسال PDF + DOCX به تلگرام (sender)
  ۸. ارسال خلاصه متنی به تلگرام
  ۹. به‌روزرسانی usage و run_stats

نکات:
- اگر session تشخیص داده نشد (خارج از پنجره ±۴۵ دقیقه)، با آرگومان --session اجرا می‌شود.
- هر مرحله در try/except مستقل است تا خطای یک مرحله کل گزارش را متوقف نکند.
- گزارش در هر صورت (با یا بدون AI، با یا بدون PDF) تولید می‌شود.
- timezone رسمی: Asia/Tehran.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import traceback

# ── اطمینان از وجود src در path ──────────────────────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import (
    DATA_DIR,
    LOG_FILE,
    ORG_NAME,
    ORG_REPORT_TITLE,
    REPORTS_DIR,
)
from src.logging_setup import (
    log_report_end,
    log_report_start,
    setup_logging,
    setup_report_logging,
)
from src.models import ReportData, ReportSession
from src.utils import (
    detect_report_session,
    gregorian_to_shamsi_full,
    now_shamsi,
    utcnow,
)


# ─────────────────────────────────────────────
# راه‌اندازی
# ─────────────────────────────────────────────

def _setup() -> logging.Logger:
    os.makedirs(DATA_DIR,    exist_ok=True)
    os.makedirs(REPORTS_DIR, exist_ok=True)
    setup_logging(log_file=LOG_FILE)
    setup_report_logging()
    return logging.getLogger("report_runner")


# ─────────────────────────────────────────────
# تشخیص session
# ─────────────────────────────────────────────

def _resolve_session(forced: str | None, log: logging.Logger) -> str:
    """
    تعیین session با این اولویت:
    1. آرگومان خط فرمان (--session morning/evening)
    2. detect_report_session() با tolerance=45 دقیقه
    3. fallback: evening
    """
    if forced in (ReportSession.MORNING.value, ReportSession.EVENING.value):
        log.info("Session از آرگومان: %s", forced)
        return forced

    detected = detect_report_session(utcnow(), tolerance_minutes=45)
    if detected:
        log.info("Session تشخیص داده شد: %s", detected)
        return detected

    log.warning("Session خارج از پنجره زمانی است — پیش‌فرض: evening")
    return ReportSession.EVENING.value


# ─────────────────────────────────────────────
# ساخت پیام خلاصه تلگرام
# ─────────────────────────────────────────────

def _build_summary_message(data: ReportData) -> str:
    """
    پیام متنی HTML برای ارسال خلاصه گزارش به تلگرام.
    """
    session_fa = "صبح (۰۶:۰۰)" if data.session == "morning" else "عصر (۱۸:۰۰)"
    s = data.stats

    # آمار کمی
    neg_pct = round(s.negative_news / s.total_news * 100) if s.total_news else 0
    pos_pct = round(s.positive_news / s.total_news * 100) if s.total_news else 0

    # برچسب وضعیت کلی
    if s.critical_news >= 3 or neg_pct >= 60:
        overall_icon = "🔴"
        overall_lbl  = "وضعیت نگران‌کننده"
    elif neg_pct >= 40:
        overall_icon = "🟠"
        overall_lbl  = "وضعیت نیازمند توجه"
    elif pos_pct >= 50:
        overall_icon = "🟢"
        overall_lbl  = "وضعیت مطلوب"
    else:
        overall_icon = "🔵"
        overall_lbl  = "وضعیت متعادل"

    ai_note = "🤖 تحلیل هوشمند" if data.ai_used else "⚙️ تحلیل الگوریتمی"

    lines = [
        f"📊 <b>{ORG_REPORT_TITLE}</b>",
        f"🕐 گزارش {session_fa} — {data.shamsi_date}",
        f"📅 بازه: {data.window_start_shamsi} تا {data.window_end_shamsi}",
        "━━━━━━━━━━━━━━━━",
        f"{overall_icon} <b>{overall_lbl}</b>",
        "",
        f"📰 کل اخبار: <b>{s.total_news}</b>",
        f"✅ مثبت: {s.positive_news} ({pos_pct}٪)  "
        f"⚠️ منفی: {s.negative_news} ({neg_pct}٪)",
    ]

    if s.critical_news:
        lines.append(f"🚨 بحرانی: <b>{s.critical_news}</b>")
    if s.org_related_news:
        lines.append(f"🏛 مرتبط با سازمان: {s.org_related_news}")
    if s.opportunity_news:
        lines.append(f"💡 فرصت: {s.opportunity_news}")

    lines.append("")
    lines.append("━━━━━━━━━━━━━━━━")

    # خلاصه مدیریتی (۳ خط اول)
    if data.executive_summary:
        summary_lines = [
            ln.strip()
            for ln in data.executive_summary.splitlines()
            if ln.strip()
        ][:3]
        if summary_lines:
            lines.append("📋 <b>خلاصه مدیریتی:</b>")
            lines.extend(summary_lines)
            lines.append("")

    # پیشنهاد اقدام (۲ مورد اول)
    if data.management_actions:
        action_lines = [
            ln.strip()
            for ln in data.management_actions.splitlines()
            if ln.strip()
        ][:2]
        if action_lines:
            lines.append("📌 <b>پیشنهاد اقدام:</b>")
            lines.extend(action_lines)
            lines.append("")

    lines.append(f"{ai_note}  |  <code>{data.report_id}</code>")

    return "\n".join(lines)


# ─────────────────────────────────────────────
# اجرای اصلی
# ─────────────────────────────────────────────

def _run_report(session: str, log: logging.Logger) -> ReportData:
    """
    اجرای کامل چرخه تولید گزارش.
    خروجی: ReportData (همیشه؛ حتی در صورت خطا در مراحل اختیاری)
    """
    log_report_start(log, session)
    ref = utcnow()

    # ══════════════════════════════════════════
    # مرحله ۱: ساخت ReportData
    # ══════════════════════════════════════════
    data: ReportData | None = None
    try:
        from src.report_builder import build_report
        data = build_report(session=session, reference_dt=ref)
        log.info(
            "ReportBuilder: id=%s | news=%s | ai=%s | fallback=%s",
            data.report_id,
            data.stats.total_news if data.stats else 0,
            data.ai_used,
            data.fallback_used,
        )
    except Exception as e:
        log.error("ReportBuilder خطا: %s", e, exc_info=True)
        # ساخت ReportData خالی برای ادامه مراحل
        from src.models import ReportStats
        from src.utils import (
            build_shamsi_report_id,
            shamsi_date_label,
            shamsi_time_str,
            window_label_shamsi,
        )
        start_lbl, end_lbl = window_label_shamsi(session, ref)
        data = ReportData(
            report_id           = build_shamsi_report_id(session, ref),
            session             = session,
            generated_utc       = ref.isoformat(),
            shamsi_date         = shamsi_date_label(ref),
            shamsi_time         = shamsi_time_str(ref),
            window_start_utc    = ref.isoformat(),
            window_end_utc      = ref.isoformat(),
            window_start_shamsi = start_lbl,
            window_end_shamsi   = end_lbl,
            stats               = ReportStats(
                total_news=0, positive_news=0, negative_news=0,
                neutral_news=0, org_related_news=0, critical_news=0,
                disaster_news=0, national_news=0, provincial_news=0,
                high_priority=0, opportunity_news=0,
                top_sources=[], by_category={}, by_province={},
            ),
            executive_summary    = "",
            qualitative_analysis = "",
            management_actions   = "",
            top_news             = [],
            followup_topics      = [],
            json_path            = "",
            pdf_path             = "",
            docx_path            = "",
            ai_used              = False,
            fallback_used        = True,
            error_message        = f"report_builder_error: {e}",
        )

    # ══════════════════════════════════════════
    # مرحله ۲: تولید PDF
    # ══════════════════════════════════════════
    pdf_ok = False
    try:
        from src.pdf_generator import generate_pdf
        pdf_path = generate_pdf(data)
        data.pdf_path = pdf_path
        pdf_ok = True
        log.info("PDF: ✅ %s", pdf_path)
    except Exception as e:
        log.error("PDF خطا: %s", e, exc_info=True)
        if not data.error_message:
            data.error_message = f"pdf: {e}"

    # ══════════════════════════════════════════
    # مرحله ۳: تولید DOCX
    # ══════════════════════════════════════════
    docx_ok = False
    try:
        from src.word_generator import generate_docx
        docx_path = generate_docx(data)
        data.docx_path = docx_path
        docx_ok = True
        log.info("DOCX: ✅ %s", docx_path)
    except Exception as e:
        log.error("DOCX خطا: %s", e, exc_info=True)
        if not data.error_message:
            data.error_message = f"docx: {e}"

    # ══════════════════════════════════════════
    # مرحله ۴: ثبت در آرشیو
    # ══════════════════════════════════════════
    try:
        from src.archive import register_report, refresh_report_files
        register_report(data)
        refresh_report_files(data.report_id)
        log.info("Archive: گزارش %s ثبت شد", data.report_id)
    except Exception as e:
        log.warning("Archive خطا: %s", e, exc_info=True)

    # ══════════════════════════════════════════
    # مرحله ۵: ارسال فایل‌ها به تلگرام
    # ══════════════════════════════════════════
    session_fa = "صبح" if session == ReportSession.MORNING.value else "عصر"

    # PDF
    if pdf_ok and data.pdf_path:
        try:
            from src.sender import send_document
            caption = (
                f"📄 گزارش مدیریتی {session_fa} — {data.shamsi_date}\n"
                f"📰 {data.stats.total_news if data.stats else 0} خبر | "
                f"🚨 {data.stats.critical_news if data.stats else 0} بحرانی"
            )
            ok = send_document(
                file_path = data.pdf_path,
                caption   = caption,
                filename  = f"report_{data.report_id}.pdf",
            )
            log.info("ارسال PDF: %s", "✅" if ok else "❌")
        except Exception as e:
            log.warning("ارسال PDF خطا: %s", e, exc_info=True)

    # DOCX
    if docx_ok and data.docx_path:
        try:
            from src.sender import send_document
            caption = (
                f"📝 گزارش مدیریتی {session_fa} (Word) — {data.shamsi_date}"
            )
            ok = send_document(
                file_path = data.docx_path,
                caption   = caption,
                filename  = f"report_{data.report_id}.docx",
            )
            log.info("ارسال DOCX: %s", "✅" if ok else "❌")
        except Exception as e:
            log.warning("ارسال DOCX خطا: %s", e, exc_info=True)

    # ══════════════════════════════════════════
    # مرحله ۶: ارسال خلاصه متنی
    # ══════════════════════════════════════════
    try:
        from src.sender import send_text
        summary_msg = _build_summary_message(data)
        ok = send_text(summary_msg, disable_preview=True)
        log.info("ارسال خلاصه متنی: %s", "✅" if ok else "❌")
    except Exception as e:
        log.warning("ارسال خلاصه متنی خطا: %s", e, exc_info=True)

    # ══════════════════════════════════════════
    # مرحله ۷: ذخیره در run_stats
    # ══════════════════════════════════════════
    try:
        from src.models import RunStats, RunStatus
        from src.storage import get_storage

        report_run_stats = RunStats.new()
        report_run_stats.run_id = f"report_{data.report_id}"

        # آمار از ReportData
        if data.stats:
            report_run_stats.articles_raw = data.stats.total_news
            report_run_stats.articles_new = data.stats.total_news

        report_run_stats.ai_analysis_done = 1 if data.ai_used else 0
        report_run_stats.error_message    = data.error_message or ""

        final_status = (
            RunStatus.FAILED
            if (not pdf_ok and not docx_ok and data.error_message)
            else RunStatus.SUCCESS
        )
        report_run_stats.finish(status=final_status)

        storage = get_storage()
        storage.append_run_stats(report_run_stats)
        storage.save_run_stats()

    except Exception as e:
        log.warning("RunStats ذخیره ناموفق: %s", e, exc_info=True)

    # ══════════════════════════════════════════
    # پایان
    # ══════════════════════════════════════════
    log_report_end(
        log,
        session  = session,
        report_id= data.report_id,
        pdf_ok   = pdf_ok,
        docx_ok  = docx_ok,
        ai_used  = data.ai_used,
        news_count = data.stats.total_news if data.stats else 0,
    )

    return data


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=f"{ORG_NAME} — تولید گزارش مدیریتی",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--session",
        choices=["morning", "evening"],
        default=None,
        help=(
            "جلسه گزارش:\n"
            "  morning → گزارش صبح (۰۶:۰۰ تهران)\n"
            "  evening → گزارش عصر (۱۸:۰۰ تهران)\n"
            "  (پیش‌فرض: تشخیص خودکار)"
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=False,
        help="اجرای اجباری حتی خارج از پنجره زمانی",
    )
    return parser.parse_args()


# ─────────────────────────────────────────────
# نقطه ورودی
# ─────────────────────────────────────────────

def main() -> int:
    """
    نقطه ورودی اصلی.
    خروجی: exit code (0 = موفق، 1 = خطای جدی)
    """
    args = _parse_args()
    log  = _setup()

    log.info("═" * 60)
    log.info("▶  %s — تولید گزارش مدیریتی", ORG_NAME)
    log.info("═" * 60)

    # تشخیص session
    ref = utcnow()
    if args.force and not args.session:
        # در حالت force بدون session، evening را انتخاب می‌کنیم
        session = ReportSession.EVENING.value
        log.info("حالت force: session=evening (پیش‌فرض)")
    else:
        session = _resolve_session(args.session, log)

    # بررسی پنجره زمانی (اگر force نبود)
    if not args.force and not args.session:
        detected = detect_report_session(ref, tolerance_minutes=45)
        if not detected:
            log.warning(
                "خارج از پنجره زمانی گزارش. "
                "برای اجرای اجباری از --force استفاده کنید."
            )
            return 0  # exit موفق (نه خطا) چون این حالت عادی است

    try:
        data = _run_report(session=session, log=log)
    except KeyboardInterrupt:
        log.warning("Report runner با KeyboardInterrupt متوقف شد")
        return 0
    except Exception as e:
        log.critical("Report runner crash: %s\n%s", e, traceback.format_exc())

        # آخرین تلاش: هشدار تلگرام
        try:
            from src.sender import send_text
            send_text(
                f"❌ <b>خطای بحرانی تولید گزارش {session}</b>\n"
                f"<code>{str(e)[:300]}</code>"
            )
        except Exception:
            pass

        return 1

    # exit code
    if data.error_message and not data.pdf_path and not data.docx_path:
        log.error("گزارش بدون فایل خروجی تولید شد: %s", data.error_message)
        return 1

    log.info(
        "✅ گزارش کامل شد | id=%s | pdf=%s | docx=%s",
        data.report_id,
        "✅" if data.pdf_path and os.path.isfile(data.pdf_path)  else "❌",
        "✅" if data.docx_path and os.path.isfile(data.docx_path) else "❌",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
