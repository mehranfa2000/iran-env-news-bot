# src/utils.py
# ECO Intelligence v6.0 — توابع کمکی زمان، تاریخ شمسی، نرمال‌ساز فارسی و امنیت شبکه/وب

from __future__ import annotations

import html
import ipaddress
import re
from datetime import datetime, timezone
from typing import Optional, Tuple, Union
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import jdatetime
from bs4 import BeautifulSoup

from src.config import (
    REPORT_EVENING_HOUR,
    REPORT_MORNING_HOUR,
    TIMEZONE_TEHRAN,
)

# ══════════════════════════════════════════════════════
#  ۱. توابع زمان و تاریخ (سازگار با تمام ماژول‌ها)
# ══════════════════════════════════════════════════════


def _utcnow() -> datetime:
    """زمان فعلی UTC با tzinfo."""
    return datetime.now(tz=timezone.utc)


def get_now() -> datetime:
    """نام مستعار استاندارد برای دریافت زمان فعلی UTC با tzinfo."""
    return _utcnow()


def _parse_dt(val: Union[str, datetime, None]) -> Optional[datetime]:
    """پارس ایمن رشته datetime یا شیء datetime به شیء دارای UTC tzinfo."""
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str):
        cleaned = val.strip()
        if not cleaned:
            return None
        try:
            if cleaned.endswith("Z"):
                cleaned = cleaned[:-1] + "+00:00"
            dt = datetime.fromisoformat(cleaned)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return None
    return None


def ensure_datetime(
    val: Union[str, datetime, None],
    fallback_now: bool = False,
) -> Optional[datetime]:
    """تضمین تبدیل ورودی به شیء datetime (با امکان بازگشت زمان فعلی در صورت None بودن)."""
    dt = _parse_dt(val)
    if dt is None and fallback_now:
        return _utcnow()
    return dt


def now_tehran() -> datetime:
    """زمان فعلی به وقت رسمی تهران (Asia/Tehran)."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(tz=ZoneInfo(TIMEZONE_TEHRAN))
    except Exception:
        return _utcnow()


def get_shamsi_date(dt: Optional[datetime] = None) -> str:
    """تبدیل یک زمان مشخص (یا زمان فعلی) به تاریخ شمسی با فرمت YYYY/MM/DD."""
    try:
        target = dt
        if target is not None:
            parsed = _parse_dt(target)
            if parsed is not None:
                try:
                    from zoneinfo import ZoneInfo
                    parsed = parsed.astimezone(ZoneInfo(TIMEZONE_TEHRAN))
                except Exception:
                    pass
                jd = jdatetime.datetime.fromgregorian(datetime=parsed)
                return jd.strftime("%Y/%m/%d")
        jd = jdatetime.datetime.fromgregorian(datetime=now_tehran())
        return jd.strftime("%Y/%m/%d")
    except Exception:
        return _utcnow().strftime("%Y-%m-%d")


def now_shamsi() -> str:
    """تاریخ شمسی امروز به فرمت YYYY/MM/DD."""
    return get_shamsi_date()


def now_shamsi_full(dt: Optional[datetime] = None) -> str:
    """تاریخ و ساعت شمسی به فرمت YYYY/MM/DD HH:MM."""
    try:
        target = _parse_dt(dt) if dt else now_tehran()
        if target is not None:
            try:
                from zoneinfo import ZoneInfo
                target = target.astimezone(ZoneInfo(TIMEZONE_TEHRAN))
            except Exception:
                pass
            jd = jdatetime.datetime.fromgregorian(datetime=target)
            return jd.strftime("%Y/%m/%d %H:%M")
        return jdatetime.datetime.now().strftime("%Y/%m/%d %H:%M")
    except Exception:
        return _utcnow().strftime("%Y-%m-%d %H:%M")


def detect_report_session() -> str:
    """
    تشخیص نوبت گزارش بر اساس ساعت فعلی تهران.

    Returns
    -------
    "morning" یا "evening"
    """
    now = now_tehran()
    hour = now.hour
    morning_distance = abs(hour - REPORT_MORNING_HOUR)
    evening_distance = abs(hour - REPORT_EVENING_HOUR)
    return "morning" if morning_distance <= evening_distance else "evening"


# ══════════════════════════════════════════════════════
#  ۲. پردازش و نرمال‌سازی متن فارسی
# ══════════════════════════════════════════════════════

_ARABIC_TO_PERSIAN_MAP = str.maketrans({
    "ي": "ی",
    "ى": "ی",
    "ئ": "ی",
    "ك": "ک",
    "ة": "ه",
    "ؤ": "و",
    "إ": "ا",
    "أ": "ا",
    "ٱ": "ا",
    "\u0640": "",     # کشیده عربی (تطویل)
    "\u200b": "\u200c",  # تبدیل Zero-Width Space به نیم‌فاصله استاندارد
})

_MULTI_SPACE_RE = re.compile(r"[ \t\r\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_MULTI_ZWNJ_RE = re.compile(r"\u200c{2,}")


def normalize_persian_text(text: str) -> str:
    """
    نرمال‌سازی استاندارد متون فارسی و عربی:
    - یکسان‌سازی حروف ی و ک عربی به فارسی
    - حذف کشیده (ـ) و اصلاح نیم‌فاصله‌ها
    - حذف فاصله‌های تکراری
    """
    if not text:
        return ""
    cleaned = str(text).translate(_ARABIC_TO_PERSIAN_MAP)
    cleaned = _MULTI_ZWNJ_RE.sub("\u200c", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def persian_number(n: Union[int, float, str]) -> str:
    """تبدیل ارقام انگلیسی و عربی به ارقام فارسی."""
    fa_digits = "۰۱۲۳۴۵۶۷۸۹"
    ar_digits = "٠١٢٣٤٥٦٧٨٩"
    result = []
    for ch in str(n):
        if "0" <= ch <= "9":
            result.append(fa_digits[int(ch)])
        elif ch in ar_digits:
            result.append(fa_digits[ar_digits.index(ch)])
        else:
            result.append(ch)
    return "".join(result)


def truncate(text: str, max_len: int = 200, suffix: str = "...") -> str:
    """کوتاه‌کردن متن با حفظ مرز کلمات."""
    if not text or len(text) <= max_len:
        return text or ""
    if max_len <= len(suffix):
        return suffix[:max_len]
    cut = text[: max_len - len(suffix)]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut + suffix


# ══════════════════════════════════════════════════════
#  ۳. پاک‌سازی HTML و امنیت محتوا (ضد XSS و ضد تزریق)
# ══════════════════════════════════════════════════════


def clean_html_text(raw_html: str) -> str:
    """
    حذف کامل تگ‌های HTML، اسکریپت‌ها و استایل‌ها از متن خبر
    و اعمال نرمال‌سازی فارسی.
    """
    if not raw_html:
        return ""
    try:
        soup = BeautifulSoup(str(raw_html), "lxml")
        for tag in soup(["script", "style", "iframe", "object", "embed", "noscript"]):
            tag.decompose()
        plain = soup.get_text(separator=" ")
    except Exception:
        plain = re.sub(r"<[^>]+>", " ", str(raw_html))
    plain = html.unescape(plain)
    return normalize_persian_text(plain)


def escape_html_safe(text: str) -> str:
    """Escape ایمن کاراکترهای خاص HTML برای ارسال به تلگرام یا نمایش در وب."""
    if not text:
        return ""
    return html.escape(str(text), quote=True)


# ══════════════════════════════════════════════════════
#  ۴. نرمال‌سازی URL و سپر امنیتی ضد SSRF
# ══════════════════════════════════════════════════════

_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "fbclid", "gclid", "yclid", "mc_cid", "mc_eid", "ref", "source",
}


def normalize_url(url: str) -> str:
    """
    نرمال‌سازی آدرس خبر (Canonical URL):
    حذف پارامترهای ردیابی تبلیغاتی (utm_*, fbclid و ...) و بخش fragment
    برای جلوگیری از ثبت تکراری یک خبر با لینک‌های ردیابی متفاوت.
    """
    if not url or not isinstance(url, str):
        return ""
    raw = url.strip()
    try:
        parsed = urlparse(raw)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return raw
        scheme = parsed.scheme.lower()
        netloc = parsed.netloc.lower()
        if netloc.endswith(":80") and scheme == "http":
            netloc = netloc[:-3]
        elif netloc.endswith(":443") and scheme == "https":
            netloc = netloc[:-4]

        path = re.sub(r"/{2,}", "/", parsed.path or "/")
        if len(path) > 1 and path.endswith("/"):
            path = path.rstrip("/")

        query_pairs = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if k.lower() not in _TRACKING_PARAMS
        ]
        query_pairs.sort()
        clean_query = urlencode(query_pairs)

        return urlunparse((scheme, netloc, path, "", clean_query, ""))
    except Exception:
        return raw


def is_safe_feed_url(url: str) -> Tuple[bool, str]:
    """
    اعتبارسنجی امنیتی URL برای جلوگیری از حملات SSRF (Server-Side Request Forgery):
    - فقط پروتکل‌های http و https مجازند.
    - مسدودسازی localhost، آدرس‌های خصوصی، loopback و metadata ابری (169.254.169.254).
    """
    if not url or not isinstance(url, str):
        return False, "آدرس URL خالی یا نامعتبر است"

    try:
        parsed = urlparse(url.strip())
    except Exception as e:
        return False, f"خطا در تجزیه URL: {e}"

    if parsed.scheme.lower() not in ("http", "https"):
        return False, f"پروتکل غیرمجاز: {parsed.scheme}"

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return False, "نام میزبان (Hostname) در URL یافت نشد"

    blocked_hosts = {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "169.254.169.254",
    }
    if hostname in blocked_hosts or hostname.endswith(".local") or hostname.endswith(".internal"):
        return False, f"میزبان داخلی غیرمجاز (SSRF Protection): {hostname}"

    # اگر hostname یک آدرس IP مستقیم باشد، خصوصی یا رزرو نبودن آن بررسی می‌شود
    try:
        ip_obj = ipaddress.ip_address(hostname)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            return False, f"آدرس IP خصوصی یا رزروشده غیرمجاز است: {hostname}"
    except ValueError:
        # hostname یک دامنه متنی معتبر است (نه IP مستقیم)
        pass

    return True, "OK"
