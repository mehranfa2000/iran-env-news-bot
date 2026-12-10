# src/admin_bot.py
# ECO Intelligence v5.1 — ربات اعلان به مدیران

from __future__ import annotations

from src.config import TELEGRAM_ADMIN_IDS
from src.models import RunStats
from src.sender import send_text_message

class AdminBot:
    def notify_run_completed(self, stats: RunStats):
        if not TELEGRAM_ADMIN_IDS:
            return
        msg = (
            f"⚙️ <b>گزارش اجرای سیستم</b>\n\n"
            f"وضعیت: {stats.status.value}\n"
            f"اخبار دریافت شده: {stats.articles_fetched}\n"
            f"اخبار جدید: {stats.articles_new}\n"
            f"ارسال شده: {stats.articles_sent}\n"
            f"زمان اجرا: {stats.duration_seconds:.1f} ثانیه"
        )
        for admin_id in TELEGRAM_ADMIN_IDS:
            send_text_message(msg, chat_id=str(admin_id))
