# src/utils.py
# ECO INTELLIGENCE v5.1 — توابع کمکی مشترک

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from typing import Optional
from zoneinfo import ZoneInfo   # Python ≥ 3.9 داخلی است

try:
    import jdatetime
    _JDATETIME_OK = True
except ImportError:
    _JDATETIME_OK = False


# ─────────────────────────────────────────────
#  ثابت‌های زمانی
# ─────────────────────────────────────────────
_TZ_TEHRAN = ZoneInfo("Asia/Tehran")
_TZ_UTC    = timezone.utc


# ═════════════════════════════════════════════
#  توابع زمانی
# ═════════════════════════════════════════════

def _utcnow() -> datetime:
    """زمان فعلی UTC با tzinfo."""
    return datetime.now(_TZ_UTC)


def utcnow() -> datetime:
    """نام عمومی — مترادف _utcnow."""
    return _utcnow()


def now_tehran() -> datetime:
    """زمان فعلی به وقت تهران با tzinfo."""
    return datetime.now(_TZ_TEHRAN)


def now_shamsi(fmt: str = "%Y/%m/%d") -> str:
    """
    تاریخ شمسی امروز را به صورت رشته برمی‌گرداند.

    پیش‌فرض: «۱۴۰۵/۰۹/۱۹»
    اگر jdatetime نصب نباشد، تاریخ میلادی برمی‌گردد.
    """
    if _JDATETIME_OK:
        try:
            return jdatetime.datetime.now(
                tz=_TZ_TEHRAN
            ).strftime(fmt)
        except Exception:
            pass
    # fallback میلادی
    return datetime.now(_TZ_TEHRAN).strftime(fmt)


def now_shamsi_full() -> str:
    """تاریخ و ساعت شمسی: «۱۴۰۵/۰۹/۱۹ — ۰۶:۳۰»"""
    if _JDATETIME_OK:
        try:
            return jdatetime.datetime.now(tz=_TZ_TEHRAN).strftime(
                "%Y/%m/%d — %H:%M"
            )
        except Exception:
            pass
    return datetime.now(_TZ_TEHRAN).strftime("%Y/%m/%d — %H:%M")


def shamsi_date_of(dt: datetime) -> str:
    """
    یک datetime دلخواه را به تاریخ شمسی تبدیل می‌کند.
    اگر dt بدون tzinfo باشد UTC فرض می‌شود.
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_TZ_UTC)
    dt_tehran = dt.astimezone(_TZ_TEHRAN)

    if _JDATETIME_OK:
        try:
            return jdatetime.datetime.fromgregorian(
                datetime=dt_tehran
            ).strftime("%Y/%m/%d")
        except Exception:
            pass
    return dt_tehran.strftime("%Y/%m/%d")


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    """
    رشته ISO 8601 را به datetime با tzinfo تبدیل می‌کند.
    در صورت خطا None برمی‌گرداند.
    """
    if not value:
        return None
    try:
        # Python 3.11+ از fromisoformat کامل پشتیبانی می‌کند
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_TZ_UTC)
        return dt
    except (ValueError, TypeError):
        pass

    # fallback: تلاش با چند فرمت رایج
    _FMTS = [
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S GMT",
    ]
    for fmt in _FMTS:
        try:
            dt = datetime.strptime(value, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_TZ_UTC)
            return dt
        except ValueError:
            continue
    return None


def hours_ago(dt: datetime) -> float:
    """تعداد ساعت‌های گذشته از dt تا الان."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_TZ_UTC)
    delta = _utcnow() - dt
    return delta.total_seconds() / 3600


def is_within_hours(dt: datetime, hours: float) -> bool:
    """آیا dt در بازه hours ساعت گذشته قرار دارد؟"""
    return hours_ago(dt) <= hours


# ═════════════════════════════════════════════
#  توابع متن فارسی
# ═════════════════════════════════════════════

def normalize_persian(text: str) -> str:
    """
    نرمال‌سازی متن فارسی:
    - یکسان‌سازی کاف/یاء عربی و فارسی
    - حذف اعراب
    - فاصله‌های اضافه
    """
    if not text:
        return ""

    # یکسان‌سازی کاف عربی → کاف فارسی
    text = text.replace("ك", "ک")
    # یکسان‌سازی یاء عربی → یاء فارسی
    text = text.replace("ي", "ی")
    # حذف اعراب (diacritics)
    text = "".join(
        ch for ch in unicodedata.normalize("NFD", text)
        if unicodedata.category(ch) != "Mn"
    )
    # فاصله ZWNJ و فاصله‌های متعدد
    text = re.sub(r"\s+", " ", text).strip()
    return text


def truncate(text: str, max_len: int = 300, suffix: str = "…") -> str:
    """متن را به حداکثر max_len کاراکتر کوتاه می‌کند."""
    if not text:
        return ""
    text = text.strip()
    if len(text) <= max_len:
        return text
    return text[:max_len - len(suffix)] + suffix


def strip_html(html: str) -> str:
    """تگ‌های HTML را از متن حذف می‌کند."""
    if not html:
        return ""
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&amp;",  "&", text)
    text = re.sub(r"&lt;",   "<", text)
    text = re.sub(r"&gt;",   ">", text)
    text = re.sub(r"&quot;", '"', text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def clean_text(text: str, max_len: int = 500) -> str:
    """HTML حذف + نرمال‌سازی + کوتاه‌سازی."""
    text = strip_html(text)
    text = normalize_persian(text)
    return truncate(text, max_len)


# ═════════════════════════════════════════════
#  توابع هش و شناسه
# ═════════════════════════════════════════════

def make_uid(url: str, title: str = "") -> str:
    """
    شناسه یکتا برای یک خبر بر اساس URL و عنوان.
    خروجی: md5 hex 32 کاراکتری
    """
    raw = f"{url.strip()}|{normalize_persian(title.strip())}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def make_short_uid(url: str) -> str:
    """نسخه کوتاه (8 کاراکتر) شناسه یکتا — فقط بر اساس URL."""
    return hashlib.md5(url.strip().encode("utf-8")).hexdigest()[:8]


# ═════════════════════════════════════════════
#  توابع امتیازدهی کلیدواژه
# ═════════════════════════════════════════════

def keyword_score(
    text: str,
    keywords_pos: list[str],
    keywords_neg: list[str] | None = None,
    boost: float = 1.0,
) -> float:
    """
    امتیاز کلیدواژه را برای یک متن حساب می‌کند.

    - هر کلیدواژه مثبت: +1 × boost
    - هر کلیدواژه منفی: −1
    مقدار منفی ممکن است.
    """
    text_lower = normalize_persian(text).lower()
    score = 0.0

    for kw in keywords_pos:
        if normalize_persian(kw).lower() in text_lower:
            score += boost

    if keywords_neg:
        for kw in keywords_neg:
            if normalize_persian(kw).lower() in text_lower:
                score -= 1.0

    return score


# ═════════════════════════════════════════════
#  توابع تشخیص session گزارش
# ═════════════════════════════════════════════

def detect_report_session(
    morning_hour: int = 6,
    evening_hour: int = 18,
    window_minutes: int = 29,
) -> Optional[str]:
    """
    تشخیص می‌دهد که آیا الان وقت گزارش صبح یا عصر است.

    خروجی: "morning" | "evening" | None
    """
    now = datetime.now(_TZ_TEHRAN)
    hour   = now.hour
    minute = now.minute

    # محاسبه دقیقه‌های گذشته از ابتدای ساعت صبح یا عصر
    def _minutes_since(h: int) -> int:
        total_now    = hour * 60 + minute
        total_target = h    * 60
        return total_now - total_target

    diff_morning = _minutes_since(morning_hour)
    diff_evening = _minutes_since(evening_hour)

    if 0 <= diff_morning <= window_minutes:
        return "morning"
    if 0 <= diff_evening <= window_minutes:
        return "evening"
    return None


def format_duration(seconds: float) -> str:
    """تبدیل ثانیه به رشته خوانا: «۲ دقیقه ۳۵ ثانیه»"""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} ثانیه"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} دقیقه {secs} ثانیه"
    hours, mins = divmod(minutes, 60)
    return f"{hours} ساعت {mins} دقیقه"
