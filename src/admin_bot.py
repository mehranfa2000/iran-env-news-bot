import logging
import requests
from typing import List, Optional
from src.config import (
    TELEGRAM_BOT_TOKEN, TELEGRAM_ADMIN_IDS, 
    ORGANIZATION_NAME, REPORT_VERSION
)
from src.models import RunStats

logger = logging.getLogger("ECO-Intelligence")

class AdminBot:
    """
    بات مدیریت جهت ارسال گزارش‌های سیستمی و هشدارها به ادمین‌ها.
    این کلاس مستقیماً از Telegram Bot API استفاده می‌کند.
    """

    def __init__(self):
        self.token = TELEGRAM_BOT_TOKEN
        self.admin_ids = TELEGRAM_ADMIN_IDS
        self.api_url = f"https://api.telegram.org/bot{self.token}"

    def _send_request(self, method: str, payload: dict, files: dict = None) -> bool:
        """ارسال درخواست به تلگرام با مدیریت خطا."""
        if not self.token or not self.admin_ids:
            return False
            
        try:
            url = f"{self.api_url}/{method}"
            response = requests.post(url, data=payload, files=files, timeout=20)
            return response.status_code == 200
        except Exception as e:
            logger.error(f"AdminBot API error ({method}): {e}")
            return False

    def send_admin_message(self, text: str):
        """ارسال پیام متنی به تمام ادمین‌ها."""
        for admin_id in self.admin_ids:
            payload = {
                "chat_id": admin_id,
                "text": text,
                "parse_mode": "HTML"
            }
            self._send_request("sendMessage", payload)

    def send_run_report(self, stats: RunStats):
        """ارسال گزارش فنی پایان اجرای خط‌لوله."""
        status_emoji = "✅" if stats.status == "SUCCESS" else "⚠️"
        message = (
            f"{status_emoji} <b>گزارش فنی سیستم</b>\n\n"
            f"وضعیت: {stats.status}\n"
            f"اخبار جدید: {stats.articles_new}\n"
            f"تحلیل AI: {stats.articles_analyzed}\n"
            f"مدت زمان: {stats.duration_seconds} ثانیه\n"
            f"منابع موفق: {stats.feeds_successful}/{stats.feeds_attempted}\n"
            f"نکته: {stats.note}\n\n"
            f"🤖 v{REPORT_VERSION}"
        )
        self.send_admin_message(message)

    def send_critical_alert(self, alert_type: str, details: str):
        """ارسال هشدار فوری (مانند قطع شدن منبع مهم یا خطای API)."""
        message = (
            f"🚨 <b>هشدار سیستمی بحرانی</b>\n\n"
            f"نوع: {alert_type}\n"
            f"جزئیات: {details}\n"
            f"زمان: {logging.Formatter('%Y-%m-%d %H:%M:%S')}"
        )
        self.send_admin_message(message)

    def send_document_to_admins(self, file_path: str, caption: str):
        """ارسال فایل (گزارش PDF یا لاگ) به ادمین‌ها."""
        path = Path(file_path)
        if not path.exists():
            return

        for admin_id in self.admin_ids:
            try:
                with open(path, "rb") as f:
                    files = {"document": f}
                    payload = {
                        "chat_id": admin_id,
                        "caption": caption,
                        "parse_mode": "HTML"
                    }
                    self._send_request("sendDocument", payload, files)
            except Exception as e:
                logger.error(f"Failed to send document to admin {admin_id}: {e}")

    def notify_token_low(self, remaining: int):
        """هشدار در صورت نزدیک شدن به اتمام بودجه توکن."""
        message = f"⚠️ <b>هشدار بودجه AI</b>\nباقیمانده توکن‌های امروز: {remaining}"
        self.send_admin_message(message)
