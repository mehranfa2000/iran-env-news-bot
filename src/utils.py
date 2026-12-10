# src/utils.py
# ECO Intelligence v5.1 — توابع کمکی مشترک

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from typing import Optional, Tuple

from src.config import (
    REPORT_EVENING_HOUR,
    REPORT_MORNING_HOUR,
    TIMEZONE_TEHRAN,
)


def _utcnow() -> datetime:
    """زمان فعلی UTC با tzinfo."""
    return datetime.now(tz=timezone.utc)


get_now = _utcnow  # نام مستعار جهت همگام‌سازی با ماژول هشدارها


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
        return _utcnow()


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    """تبدیل تاریخ میلادی به شمسی با الگوریتم خالص پایتون."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        365 * gy
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        - 80
        + gd
        + g_d_m[gm - 1]
    )
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def now_shamsi() -> str:
    """تاریخ شمسی امروز به فرمت YYYY/MM/DD."""
    try:
        import jdatetime
        jd = jdatetime.datetime.now()
        return jd.strftime("%Y/%m/%d")
    except Exception:
        dt = now_tehran()
        jy, jm, jd = gregorian_to_jalali(dt.year, dt.month, dt.day)
        return f"{jy:04d}/{jm:02d}/{jd:02d}"


def now_shamsi_full() -> str:
    """تاریخ و ساعت شمسی به فرمت YYYY/MM/DD HH:MM."""
    try:
        import jdatetime
        jd = jdatetime.datetime.now()
        return jd.strftime("%Y/%m/%d %H:%M")
    except Exception:
        dt = now_tehran()
        jy, jm, jd = gregorian_to_jalali(dt.year, dt.month, dt.day)
        return f"{jy:04d}/{jm:02d}/{jd:02d} {dt.hour:02d}:{dt.minute:02d}"


def detect_report_session() -> str:
    """تشخیص نوبت گزارش (morning یا evening)."""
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
    """تبدیل اعداد انگلیسی به ارقام فارسی."""
    fa_digits = "۰۱۲۳۴۵۶۷۸۹"
    return "".join(fa_digits[int(d)] if d.isdigit() else d for d in str(n))


def truncate(text: str, max_len: int = 200, suffix: str = "...") -> str:
    """کوتاه‌کردن متن با حفظ مرز کلمات."""
    if not text or len(text) <= max_len:
        return text
    return text[:max_len - len(suffix)].rsplit(" ", 1)[0] + suffix


def clean_text(text: str) -> str:
    """پاک‌سازی متون فارسی و حذف فاصله/تاب‌های اضافی."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r", " ").replace("\t", " ")
    text = re.sub(r" +", " ", text)
    return text.strip()
