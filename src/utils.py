# src/utils.py
# ECO Intelligence v5.1 — توابع کمکی مشترک

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import jdatetime

from src.config import (
    REPORT_EVENING_HOUR,
    REPORT_MORNING_HOUR,
    TIMEZONE_TEHRAN,
)


def _utcnow() -> datetime:
    """زمان فعلی UTC با tzinfo."""
    return datetime.now(tz=timezone.utc)


def _parse_dt(val: Optional[str]) -> Optional[datetime]:
    """پارس رشته datetime به شیء datetime با UTC tzinfo."""
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def now_tehran() -> datetime:
    """زمان فعلی به وقت تهران."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(tz=ZoneInfo(TIMEZONE_TEHRAN))
    except Exception:
        # fallback UTC
        return _utcnow()


def now_shamsi() -> str:
    """تاریخ شمسی امروز به فرمت YYYY/MM/DD."""
    try:
        jd = jdatetime.datetime.now()
        return jd.strftime("%Y/%m/%d")
    except Exception:
        return _utcnow().strftime("%Y-%m-%d")


def now_shamsi_full() -> str:
    """تاریخ و ساعت شمسی به فرمت YYYY/MM/DD HH:MM."""
    try:
        jd = jdatetime.datetime.now()
        return jd.strftime("%Y/%m/%d %H:%M")
    except Exception:
        return _utcnow().strftime("%Y-%m-%d %H:%M")


def detect_report_session() -> str:
    """
    تشخیص اینکه الان نوبت گزارش صبح است یا عصر.

    Returns
    -------
    "morning" یا "evening"
    """
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(tz=ZoneInfo(TIMEZONE_TEHRAN))
        hour = now.hour
    except Exception:
        hour = _utcnow().hour

    morning_distance = abs(hour - REPORT_MORNING_HOUR)
    evening_distance = abs(hour - REPORT_EVENING_HOUR)
    return "morning" if morning_distance <= evening_distance else "evening"


def persian_number(n: int) -> str:
    """تبدیل عدد به فارسی."""
    fa_digits = "۰۱۲۳۴۵۶۷۸۹"
    return "".join(fa_digits[int(d)] if d.isdigit() else d for d in str(n))


def truncate(text: str, max_len: int = 200, suffix: str = "...") -> str:
    """کوتاه‌کردن متن با حفظ کلمات."""
    if not text or len(text) <= max_len:
        return text
    return text[:max_len - len(suffix)].rsplit(" ", 1)[0] + suffix
