# src/admin_bot.py
# ECO INTELLIGENCE v5.1 — ربات ادمین تلگرام

from __future__ import annotations

import logging
from typing import Any, Dict, List

from src.config import (
    TELEGRAM_ADMIN_IDS,
    TELEGRAM_BOT_TOKEN,
    VERSION,
)
from src.utils import now_shamsi_full, _utcnow

log = logging.getLogger("eco.pipeline.admin_bot")


# ══════════════════════════════════════════════════════════════════════
#  توابع اصلی
# ══════════════════════════════════════════════════════════════════════

def send_admin_message(text: str, parse_mode: str = "HTML") -> bool:
    """
    پیام را به همه ادمین‌ها می‌فرستد.

    Returns:
        True اگر حداقل یک ادمین پیام را دریافت کرد
    """
    if not TELEGRAM_ADMIN_IDS:
        log.debug("TELEGRAM_ADMIN_IDS خالی است")
        return False

    if not TELEGRAM_BOT_TOKEN:
        log.error("TELEGRAM_BOT_TOKEN تنظیم نشده")
        return False

    import requests

    success = False
    for admin_id in TELEGRAM_ADMIN_IDS:
        try:
            url  = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            resp = requests.post(
                url,
                json={
                    "chat_id":    admin_id,
                    "text":       text,
                    "parse_mode": parse_mode,
                    "disable_web_page_preview": True,
                },
                timeout=10,
            )
            if resp.status_code == 200:
                success = True
                log.debug("پیام ادمین ارسال شد به %d", admin_id)
            else:
                log.warning(
                    "ارسال به ادمین %d خطا: %d",
                    admin_id, resp.status_code,
                )
        except Exception as exc:
            log.error("ارسال به ادمین %d exception: %s", admin_id, exc)

    return success


def notify_pipeline_start() -> None:
    """اطلاع‌رسانی شروع pipeline به ادمین‌ها."""
    msg = (
        f"▶️ <b>Pipeline شروع شد</b>\n"
        f"🕐 {now_shamsi_full()}\n"
        f"📦 نسخه {VERSION}"
    )
    send_admin_message(msg)


def notify_pipeline_end(stats: Any) -> None:
    """اطلاع‌رسانی پایان pipeline به ادمین‌ها."""
    from src.models import RunStatus

    status = getattr(stats, "status", None)
    icon   = "✅" if status == RunStatus.SUCCESS else (
             "⚠️" if status == RunStatus.PARTIAL else "❌"
    )

    msg = (
        f"{icon} <b>Pipeline تمام شد</b>\n"
        f"🕐 {now_shamsi_full()}\n"
        f"📊 وضعیت: {status}\n"
        f"📰 جمع‌آوری: {getattr(stats, 'articles_fetched', 0)}\n"
        f"✅ جدید: {getattr(stats, 'articles_new', 0)}\n"
        f"📤 ارسال: {getattr(stats, 'articles_sent', 0)}\n"
        f"⏱ زمان: {getattr(stats, 'duration_seconds', 0):.1f}s"
    )
    send_admin_message(msg)


def notify_report_ready(
    session: str,
    pdf_path: str = "",
    word_path: str = "",
    stats: Optional[Any] = None,
) -> None:
    """اطلاع‌رسانی آماده بودن گزارش مدیریتی."""
    from typing import Optional

    session_label = "صبح ☀️" if session == "morning" else "عصر 🌙"

    lines = [
        f"📋 <b>گزارش {session_label} آماده شد</b>",
        f"🕐 {now_shamsi_full()}",
    ]

    if pdf_path:
        lines.append(f"📄 PDF: ✅")
    if word_path:
        lines.append(f"📝 Word: ✅")

    if stats:
        lines.append(
            f"📰 {getattr(stats, 'total_news', 0)} خبر | "
            f"🔴 {getattr(stats, 'high_priority_count', 0)} اولویت بالا"
        )

    send_admin_message("\n".join(lines))


def notify_error(error_msg: str, source: str = "") -> None:
    """اطلاع‌رسانی خطای بحرانی."""
    msg = (
        f"🚨 <b>خطای بحرانی</b>\n"
        f"🕐 {now_shamsi_full()}\n"
    )
    if source:
        msg += f"📍 منبع: {source}\n"
    msg += f"❗ {str(error_msg)[:300]}"

    send_admin_message(msg)


def send_system_status() -> None:
    """وضعیت کامل سیستم را به ادمین‌ها می‌فرستد."""
    try:
        from src.storage import Storage
        from src.usage import UsageTracker
        from src.source_health import SourceHealthTracker

        storage = Storage()
        usage   = UsageTracker()
        health  = SourceHealthTracker()

        storage_summary = storage.get_stats_summary()
        usage_summary   = usage.get_summary()
        health_summary  = health.get_summary()

        msg = (
            f"📊 <b>وضعیت سیستم ECO Intelligence v{VERSION}</b>\n"
            f"🕐 {now_shamsi_full()}\n\n"

            f"<b>📰 اخبار:</b>\n"
            f"  • کل: {storage_summary.get('total_news', 0)}\n"
            f"  • آخرین اجرا: {storage_summary.get('last_run_at', 'نامشخص')}\n"
            f"  • وضعیت آخرین اجرا: "
            f"{storage_summary.get('last_run_status', 'نامشخص')}\n\n"

            f"<b>🤖 AI:</b>\n"
            f"  • مصرف روزانه: "
            f"{usage_summary.get('daily_tokens', 0):,} token\n"
            f"  • باقی‌مانده: "
            f"{usage_summary.get('daily_remaining', 0):,} token\n"
            f"  • سهمیه: "
            f"{'✅' if usage_summary.get('has_budget') else '❌'}\n\n"

            f"<b>📡 منابع:</b>\n"
            f"  • سالم: {health_summary.get('healthy', 0)}"
            f"/{health_summary.get('total_sources', 0)}\n"
            f"  • نرخ شکست: "
            f"{health_summary.get('failure_rate', 0)*100:.0f}%\n"
        )

        send_admin_message(msg)

    except Exception as exc:
        log.error("send_system_status خطا: %s", exc)
        send_admin_message(f"❌ خطا در دریافت وضعیت: {exc}")
