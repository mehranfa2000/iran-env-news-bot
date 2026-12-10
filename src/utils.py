"""
src/utils.py
═══════════════════════════════════════════════════════════════════════════════
 سامانه پایش هوشمند رسانه‌ای — سازمان حفاظت محیط زیست ایران
 نسخه ۵.۱.۰ — آذر ۱۴۰۵

 مشکلات نسخه‌های قبلی:
   ❌ gregorian_to_shamsi از timezone سیستم استفاده می‌کرد (naive)
   ❌ parse_rss_date فقط ۶ فرمت را پشتیبانی می‌کرد
   ❌ هیچ تابعی برای بازه زمانی گزارش‌ها وجود نداشت
   ❌ تبدیل به وقت تهران جای‌وجا در کد پراکنده بود

 راه‌حل نسخه ۵.۱:
   ✅ همه datetime ها timezone-aware UTC یا Tehran
   ✅ تبدیل شمسی همیشه از UTC → Tehran → Jalali
   ✅ توابع اختصاصی برای بازه زمانی گزارش صبح/عصر
   ✅ parse_rss_date با ۱۵+ فرمت و fallback ایمن
   ✅ توابع کمکی برچسب‌گذاری فارسی زمان
   ✅ تابع تشخیص session گزارش (صبح یا عصر)

═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import re
import zoneinfo
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════════════════════
#  ثابت‌های تایم‌زون — از config نمی‌خوانیم تا circular import نشود
# ══════════════════════════════════════════════════════════════════════════════

UTC_TZ:    Final_tz = timezone.utc
TEHRAN_TZ: Final_tz = zoneinfo.ZoneInfo("Asia/Tehran")

# تایپ کمکی (فقط برای خوانایی)
Final_tz = zoneinfo.ZoneInfo | timezone


# ══════════════════════════════════════════════════════════════════════════════
#  ۱. توابع پایه‌ای زمان
# ══════════════════════════════════════════════════════════════════════════════

def utcnow() -> datetime:
    """
    زمان فعلی UTC با timezone-aware.
    همیشه از این تابع استفاده کنید — نه datetime.utcnow() که naive است.
    """
    return datetime.now(tz=UTC_TZ)


def tehran_now() -> datetime:
    """زمان فعلی به وقت تهران — timezone-aware."""
    return datetime.now(tz=TEHRAN_TZ)


def to_tehran(dt: datetime) -> datetime:
    """
    تبدیل هر datetime (UTC یا هر zone) به وقت تهران.
    اگر naive بود، UTC فرض می‌کند.
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC_TZ)
    return dt.astimezone(TEHRAN_TZ)


def to_utc(dt: datetime) -> datetime:
    """
    تبدیل هر datetime به UTC.
    اگر naive بود، UTC فرض می‌کند.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC_TZ)
    return dt.astimezone(UTC_TZ)


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """
    اطمینان از UTC بودن datetime.
    None → None برمی‌گرداند.
    """
    if dt is None:
        return None
    return to_utc(dt)


# ══════════════════════════════════════════════════════════════════════════════
#  ۲. تبدیل تاریخ شمسی
# ══════════════════════════════════════════════════════════════════════════════

def gregorian_to_shamsi(dt: datetime) -> str:
    """
    تبدیل datetime (هر timezone) به تاریخ شمسی.

    مشکل نسخه قبلی: از dt.astimezone() استفاده می‌کرد که
    به timezone سیستم (UTC در GitHub Actions) وابسته بود.

    راه‌حل: UTC → Tehran → Jalali

    Returns:
        "۱۴۰۳/۰۹/۱۵"  (با اعداد فارسی)
        "1403/09/15"   (با اعداد انگلیسی — بستگی به jdatetime)
        ""             (در صورت خطا)
    """
    try:
        import jdatetime
        # UTC → Tehran
        dt_tehran = to_tehran(dt)
        # Tehran (naive for jdatetime) → Jalali
        jd = jdatetime.datetime.fromgregorian(
            datetime=dt_tehran.replace(tzinfo=None)
        )
        return jd.strftime("%Y/%m/%d")
    except Exception as exc:
        logger.debug("gregorian_to_shamsi خطا برای %s: %s", dt, exc)
        return ""


def gregorian_to_shamsi_full(dt: datetime) -> str:
    """
    تبدیل datetime به تاریخ و ساعت شمسی کامل.

    Returns:
        "۱۴۰۳/۰۹/۱۵ — ۰۶:۱۲"
        ""  (در صورت خطا)
    """
    try:
        import jdatetime
        dt_tehran = to_tehran(dt)
        jd = jdatetime.datetime.fromgregorian(
            datetime=dt_tehran.replace(tzinfo=None)
        )
        date_str = jd.strftime("%Y/%m/%d")
        time_str = dt_tehran.strftime("%H:%M")
        return f"{date_str} — {time_str}"
    except Exception as exc:
        logger.debug("gregorian_to_shamsi_full خطا: %s", exc)
        return ""


def shamsi_month_name(month: int) -> str:
    """
    نام فارسی ماه شمسی.

    Args:
        month: عدد ماه ۱ تا ۱۲

    Returns:
        "فروردین" | "اردیبهشت" | ... | ""
    """
    names = [
        "", "فروردین", "اردیبهشت", "خرداد",
        "تیر", "مرداد", "شهریور",
        "مهر", "آبان", "آذر",
        "دی", "بهمن", "اسفند",
    ]
    if 1 <= month <= 12:
        return names[month]
    return ""


def now_shamsi() -> str:
    """
    تاریخ شمسی فعلی (به وقت تهران).

    Returns:
        "1403/09/15"
        ""  (در صورت خطا)
    """
    return gregorian_to_shamsi(utcnow())


def now_shamsi_full() -> str:
    """
    تاریخ و ساعت شمسی فعلی (به وقت تهران).

    Returns:
        "1403/09/15 — 06:12"
    """
    return gregorian_to_shamsi_full(utcnow())


def now_utc_iso() -> str:
    """
    زمان UTC فعلی به فرمت ISO 8601.

    Returns:
        "2024-12-05T02:42:00Z"
    """
    return utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")


def shamsi_date_label(dt: datetime) -> str:
    """
    برچسب فارسی کامل تاریخ شمسی برای استفاده در گزارش‌ها.

    Returns:
        "پنج‌شنبه ۱۵ آذر ۱۴۰۳"
        ""  (در صورت خطا)
    """
    weekday_names = [
        "دوشنبه", "سه‌شنبه", "چهارشنبه",
        "پنج‌شنبه", "جمعه", "شنبه", "یکشنبه",
    ]
    try:
        import jdatetime
        dt_tehran = to_tehran(dt)
        jd = jdatetime.datetime.fromgregorian(
            datetime=dt_tehran.replace(tzinfo=None)
        )
        weekday = weekday_names[dt_tehran.weekday()]
        month = shamsi_month_name(jd.month)
        return f"{weekday} {jd.day} {month} {jd.year}"
    except Exception as exc:
        logger.debug("shamsi_date_label خطا: %s", exc)
        return ""


def shamsi_time_str(dt: datetime) -> str:
    """
    ساعت و دقیقه به وقت تهران.

    Returns:
        "06:12"
    """
    return to_tehran(dt).strftime("%H:%M")


# ══════════════════════════════════════════════════════════════════════════════
#  ۳. تجزیه تاریخ از RSS و متن
# ══════════════════════════════════════════════════════════════════════════════

# فرمت‌های رایج در RSS فارسی و بین‌المللی
_RSS_DATE_FORMATS: list[str] = [
    # ISO 8601
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S",
    # RFC 2822 (استاندارد RSS)
    "%a, %d %b %Y %H:%M:%S %z",
    "%a, %d %b %Y %H:%M:%S %Z",
    # فرمت‌های متداول دیگر
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S%z",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y-%m-%d",
    "%d %b %Y %H:%M:%S %z",
    "%d %b %Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y",
]

# برخی feedها تاریخ را با timezone اشتباه می‌دهند
_BAD_TZ_PATTERN = re.compile(r"\+00:00$|\bGMT\b|\bUTC\b")


def parse_rss_date(raw: str | None) -> Optional[datetime]:
    """
    تجزیه تاریخ از متن RSS به datetime timezone-aware UTC.

    ویژگی‌ها:
      - پشتیبانی از ۱۵+ فرمت رایج
      - استفاده از email.utils.parsedate_to_datetime برای RFC 2822
      - همه خروجی‌ها UTC هستند
      - در صورت عدم موفقیت None برمی‌گرداند

    Args:
        raw: رشته تاریخ از RSS feed

    Returns:
        datetime timezone-aware UTC یا None
    """
    if not raw:
        return None

    raw = raw.strip()
    if not raw:
        return None

    # ── روش ۱: RFC 2822 با email.utils (مطمئن‌ترین برای RSS) ────────────────
    try:
        dt = parsedate_to_datetime(raw)
        return dt.astimezone(UTC_TZ)
    except Exception:
        pass

    # ── روش ۲: فرمت‌های ISO و متداول ─────────────────────────────────────────
    # پاکسازی برخی مقادیر غیراستاندارد
    cleaned = raw
    # حذف میلی‌ثانیه اضافی اگر بیش از ۶ رقم است
    cleaned = re.sub(r"(\.\d{6})\d+", r"\1", cleaned)
    # جایگزینی "Z" با "+00:00"
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"

    for fmt in _RSS_DATE_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            if dt.tzinfo is None:
                # اگر timezone نداشت، UTC فرض می‌کنیم
                dt = dt.replace(tzinfo=UTC_TZ)
            return dt.astimezone(UTC_TZ)
        except ValueError:
            continue

    # ── روش ۳: تلاش برای استخراج با regex ───────────────────────────────────
    # مثال: "Thu, 05 Dec 2024 06:30:00 +0330"
    _m = re.search(
        r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})",
        raw,
    )
    if _m:
        try:
            dt = datetime(
                int(_m.group(1)), int(_m.group(2)), int(_m.group(3)),
                int(_m.group(4)), int(_m.group(5)), int(_m.group(6)),
                tzinfo=UTC_TZ,
            )
            return dt
        except ValueError:
            pass

    logger.debug("parse_rss_date: نمی‌توان '%s' را تجزیه کرد.", raw[:80])
    return None


def parse_dt_or_now(raw: str | None) -> datetime:
    """
    مانند parse_rss_date اما به‌جای None، زمان حال برمی‌گرداند.
    برای مواردی که تاریخ اجباری است.
    """
    return parse_rss_date(raw) or utcnow()


# ══════════════════════════════════════════════════════════════════════════════
#  ۴. بازه‌های زمانی گزارش مدیریتی
# ══════════════════════════════════════════════════════════════════════════════

def get_report_window(
    session: str,
    reference_dt: Optional[datetime] = None,
) -> Tuple[datetime, datetime]:
    """
    محاسبه بازه زمانی UTC برای گزارش صبح یا عصر.

    منطق:
      گزارش صبحگاهی (morning):
        از ۱۸:۰۰ دیروز (تهران) تا ۰۶:۰۰ امروز (تهران)

      گزارش عصرگاهی (evening):
        از ۰۶:۰۰ امروز (تهران) تا ۱۸:۰۰ امروز (تهران)

    Args:
        session:      "morning" | "evening"
        reference_dt: مرجع زمانی (پیش‌فرض: زمان حال UTC)

    Returns:
        (start_utc, end_utc) — هر دو timezone-aware UTC

    Raises:
        ValueError: اگر session نامعتبر باشد
    """
    if reference_dt is None:
        reference_dt = utcnow()

    # تبدیل به وقت تهران برای محاسبه ساعت
    ref_tehran = to_tehran(reference_dt)

    if session == "morning":
        # پایان: ۰۶:۰۰ امروز تهران
        end_tehran = ref_tehran.replace(
            hour=6, minute=0, second=0, microsecond=0
        )
        # شروع: ۱۸:۰۰ دیروز تهران
        start_tehran = end_tehran - timedelta(hours=12)

    elif session == "evening":
        # شروع: ۰۶:۰۰ امروز تهران
        start_tehran = ref_tehran.replace(
            hour=6, minute=0, second=0, microsecond=0
        )
        # پایان: ۱۸:۰۰ امروز تهران
        end_tehran = ref_tehran.replace(
            hour=18, minute=0, second=0, microsecond=0
        )

    else:
        raise ValueError(
            f"session نامعتبر: '{session}'. "
            "مقادیر مجاز: 'morning' یا 'evening'"
        )

    return to_utc(start_tehran), to_utc(end_tehran)


def detect_report_session(
    reference_dt: Optional[datetime] = None,
    tolerance_minutes: int = 45,
) -> Optional[str]:
    """
    تشخیص اینکه الان باید گزارش صبح تولید شود یا عصر.

    اگر ساعت تهران در بازه [06:00 - tolerance, 06:00 + tolerance]
    باشد → "morning"
    اگر ساعت تهران در بازه [18:00 - tolerance, 18:00 + tolerance]
    باشد → "evening"
    در غیر این صورت → None (وقت تولید گزارش نیست)

    این تابع برای حل مشکل DST در cron GitHub Actions است:
    به‌جای اینکه کاملاً به cron تکیه کنیم، کد خودش زمان را
    تأیید می‌کند.

    Args:
        reference_dt:       مرجع زمانی (پیش‌فرض: زمان حال)
        tolerance_minutes:  تحمل تأخیر به دقیقه (پیش‌فرض ۴۵)

    Returns:
        "morning" | "evening" | None
    """
    if reference_dt is None:
        reference_dt = utcnow()

    now_teh = to_tehran(reference_dt)
    current_minutes = now_teh.hour * 60 + now_teh.minute

    morning_center = 6 * 60     # ۳۶۰ دقیقه از ابتدای روز
    evening_center = 18 * 60    # ۱۰۸۰ دقیقه از ابتدای روز

    if abs(current_minutes - morning_center) <= tolerance_minutes:
        return "morning"

    if abs(current_minutes - evening_center) <= tolerance_minutes:
        return "evening"

    return None


def is_in_report_window(
    dt: datetime,
    session: str,
    reference_dt: Optional[datetime] = None,
) -> bool:
    """
    آیا یک خبر در بازه زمانی گزارش مشخص قرار می‌گیرد؟

    Args:
        dt:           زمان انتشار خبر
        session:      "morning" | "evening"
        reference_dt: مرجع زمانی (پیش‌فرض: زمان حال)

    Returns:
        True اگر خبر در بازه باشد
    """
    try:
        start, end = get_report_window(session, reference_dt)
        dt_utc = to_utc(dt)
        return start <= dt_utc <= end
    except ValueError:
        return False


def filter_news_for_session(
    news_items: list,
    session: str,
    reference_dt: Optional[datetime] = None,
) -> list:
    """
    فیلتر کردن اخبار برای یک جلسه گزارش مشخص.

    Args:
        news_items:   لیست NewsItem
        session:      "morning" | "evening"
        reference_dt: مرجع زمانی

    Returns:
        لیست اخبار در بازه زمانی آن جلسه
    """
    if reference_dt is None:
        reference_dt = utcnow()

    try:
        start, end = get_report_window(session, reference_dt)
    except ValueError as exc:
        logger.error("filter_news_for_session: %s", exc)
        return []

    result = []
    for item in news_items:
        pub_dt = getattr(item, "published_dt", None)
        if pub_dt is None:
            continue
        pub_utc = to_utc(pub_dt)
        if start <= pub_utc <= end:
            result.append(item)

    logger.debug(
        "filter_news_for_session: session=%s → %d/%d خبر در بازه",
        session, len(result), len(news_items),
    )
    return result


def window_label_shamsi(
    session: str,
    reference_dt: Optional[datetime] = None,
) -> Tuple[str, str]:
    """
    برچسب شمسی شروع و پایان بازه گزارش.

    Returns:
        ("1403/09/14 — 18:00", "1403/09/15 — 06:00")  برای morning
        ("1403/09/15 — 06:00", "1403/09/15 — 18:00")  برای evening
        ("", "") در صورت خطا
    """
    try:
        start, end = get_report_window(session, reference_dt)
        start_label = gregorian_to_shamsi_full(start)
        end_label   = gregorian_to_shamsi_full(end)
        return start_label, end_label
    except (ValueError, Exception) as exc:
        logger.debug("window_label_shamsi خطا: %s", exc)
        return "", ""


# ══════════════════════════════════════════════════════════════════════════════
#  ۵. توابع کمکی زمان‌سنجی
# ══════════════════════════════════════════════════════════════════════════════

def age_hours(dt: datetime) -> float:
    """
    سن یک datetime نسبت به زمان حال (به ساعت).

    Args:
        dt: datetime (هر timezone)

    Returns:
        عدد اعشاری — مثال: 1.5 (یک و نیم ساعت پیش)
    """
    dt_utc = to_utc(dt)
    delta = utcnow() - dt_utc
    return delta.total_seconds() / 3600


def age_hours_str(dt: datetime) -> str:
    """
    سن یک datetime به صورت رشته فارسی خوانا.

    Returns:
        "۳ دقیقه پیش"
        "۲ ساعت پیش"
        "۱ روز و ۳ ساعت پیش"
    """
    total_seconds = max(0, (utcnow() - to_utc(dt)).total_seconds())
    minutes = int(total_seconds / 60)
    hours   = int(total_seconds / 3600)
    days    = int(total_seconds / 86400)

    if minutes < 1:
        return "همین لحظه"
    if minutes < 60:
        return f"{minutes} دقیقه پیش"
    if hours < 24:
        return f"{hours} ساعت پیش"
    remaining_hours = hours - days * 24
    if remaining_hours > 0:
        return f"{days} روز و {remaining_hours} ساعت پیش"
    return f"{days} روز پیش"


def is_recent(dt: datetime, max_hours: float) -> bool:
    """
    آیا یک datetime از بازه مشخص جدیدتر است؟

    Args:
        dt:        زمان مورد بررسی
        max_hours: حداکثر سن مجاز (ساعت)

    Returns:
        True اگر جدیدتر از max_hours ساعت پیش باشد
    """
    return age_hours(dt) <= max_hours


def hours_until(hour: int, tz=TEHRAN_TZ) -> float:
    """
    چند ساعت تا رسیدن به ساعت مشخص در روز باقی است؟

    مثال: اگر الان ۰۴:۰۰ تهران باشد و hour=6
    → 2.0 ساعت

    Args:
        hour: ساعت هدف (۰ تا ۲۳)
        tz:   تایم‌زون مقصد

    Returns:
        ساعت‌های باقیمانده (همیشه مثبت — اگر گذشت، به فردا حساب می‌کند)
    """
    now_local = datetime.now(tz=tz)
    target = now_local.replace(
        hour=hour, minute=0, second=0, microsecond=0
    )
    if target <= now_local:
        target += timedelta(days=1)
    return (target - now_local).total_seconds() / 3600


# ══════════════════════════════════════════════════════════════════════════════
#  ۶. توابع کمکی متن و فرمت
# ══════════════════════════════════════════════════════════════════════════════

def truncate(text: str, max_len: int, suffix: str = "…") -> str:
    """
    کوتاه کردن متن با حفظ کلمات کامل.

    Args:
        text:    متن ورودی
        max_len: حداکثر طول مجاز
        suffix:  پسوند انتهایی (پیش‌فرض: …)

    Returns:
        متن کوتاه‌شده
    """
    if not text or len(text) <= max_len:
        return text
    cut = max_len - len(suffix)
    if cut <= 0:
        return suffix[:max_len]
    # برگشت تا آخرین فاصله
    truncated = text[:cut]
    last_space = truncated.rfind(" ")
    if last_space > cut * 0.6:  # اگر فاصله در ۶۰٪ آخر بود
        truncated = truncated[:last_space]
    return truncated.rstrip() + suffix


def sanitize_html(text: str) -> str:
    """
    حذف تگ‌های HTML از متن.
    برای متن‌هایی که قرار است به صورت plain text نمایش داده شوند.
    """
    return re.sub(r"<[^>]+>", "", text).strip()


def normalize_whitespace(text: str) -> str:
    """
    نرمال‌سازی فاصله‌ها و خطوط در متن فارسی.
    """
    # یک‌کردن فاصله‌های متعدد
    text = re.sub(r"[ \t]+", " ", text)
    # حداکثر دو خط خالی پشت سرهم
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def persian_number(n: int | float) -> str:
    """
    تبدیل عدد انگلیسی به فارسی.

    Args:
        n: عدد ورودی

    Returns:
        "۱۲۳"
    """
    eastern = str(n).translate(
        str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    )
    return eastern


def fa_plural(n: int, singular: str, plural: str) -> str:
    """
    جمع‌بندی فارسی ساده.

    Args:
        n:        تعداد
        singular: مفرد (مثال: "خبر")
        plural:   جمع  (مثال: "خبر")  — در فارسی اغلب یکی است

    Returns:
        "۱ خبر" | "۵ خبر"
    """
    return f"{persian_number(n)} {singular if n == 1 else plural}"


def build_shamsi_report_id(
    session: str,
    reference_dt: Optional[datetime] = None,
) -> str:
    """
    ساخت شناسه یکتا برای گزارش.

    Returns:
        "1403-09-15_morning"
        "1403-09-15_evening"
    """
    if reference_dt is None:
        reference_dt = utcnow()
    date_str = gregorian_to_shamsi(reference_dt).replace("/", "-")
    if not date_str:
        # fallback به فرمت گرگوری
        date_str = reference_dt.strftime("%Y-%m-%d")
    return f"{date_str}_{session}"


# ══════════════════════════════════════════════════════════════════════════════
#  ۷. توابع کمکی امنیت
# ══════════════════════════════════════════════════════════════════════════════

# الگوی تشخیص توکن‌ها و کلیدها در متن
_SECRET_PATTERNS: list[re.Pattern] = [
    re.compile(r"(?i)(bot[-_]?token|api[-_]?key|secret|password)\s*[:=]\s*\S+"),
    re.compile(r"\b[0-9]{8,10}:[A-Za-z0-9_-]{35}\b"),          # Telegram token
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),                   # Google API key
    re.compile(r"\bghp_[A-Za-z0-9]{36}\b"),                     # GitHub PAT
    re.compile(r"\bsk-[A-Za-z0-9]{48}\b"),                      # OpenAI key
]


def redact_secrets(text: str) -> str:
    """
    حذف اطلاعات حساس از متن قبل از لاگ یا ارسال.

    Args:
        text: متن ورودی

    Returns:
        متن با اطلاعات حساس جایگزین‌شده با [REDACTED]
    """
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def escape_html(text: str) -> str:
    """
    Escape کاراکترهای HTML برای ارسال به تلگرام/بله.

    Args:
        text: متن خام

    Returns:
        متن ایمن برای HTML parse mode
    """
    return (
        text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


# ══════════════════════════════════════════════════════════════════════════════
#  ۸. توابع کمکی URL و لینک
# ══════════════════════════════════════════════════════════════════════════════

_URL_PATTERN = re.compile(
    r"https?://"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)"
    r"+[A-Za-z]{2,}"
    r"(?:/[^\s]*)?"
)

_IMAGE_EXTENSIONS = frozenset({
    ".jpg", ".jpeg", ".png", ".gif", ".webp",
    ".svg", ".bmp", ".tiff", ".tif",
})


def is_valid_url(url: str) -> bool:
    """
    آیا رشته یک URL معتبر است؟

    Args:
        url: رشته ورودی

    Returns:
        True اگر URL معتبر باشد
    """
    if not url or not isinstance(url, str):
        return False
    return bool(_URL_PATTERN.fullmatch(url.strip()))


def is_image_url(url: str) -> bool:
    """
    آیا URL به یک تصویر اشاره می‌کند (بر اساس پسوند)؟

    Args:
        url: آدرس URL

    Returns:
        True اگر پسوند تصویری داشته باشد
    """
    if not url:
        return False
    # حذف query string
    path = url.split("?")[0].lower()
    return any(path.endswith(ext) for ext in _IMAGE_EXTENSIONS)


def domain_of(url: str) -> str:
    """
    استخراج دامنه از URL.

    Args:
        url: "https://www.isna.ir/news/..."

    Returns:
        "isna.ir"
        ""  در صورت خطا
    """
    try:
        m = re.match(r"https?://(?:www\.)?([^/\s]+)", url)
        return m.group(1) if m else ""
    except Exception:
        return ""


# ══════════════════════════════════════════════════════════════════════════════
#  ۹. توابع کمکی آماری (برای گزارش مدیریتی)
# ══════════════════════════════════════════════════════════════════════════════

def top_n_sources(
    news_items: list,
    n: int = 10,
) -> list[dict]:
    """
    پیدا کردن n منبع پرخبرترین.

    Args:
        news_items: لیست NewsItem
        n:          تعداد منابع برتر

    Returns:
        [{"name": "ایسنا", "count": 12}, ...]
        مرتب‌شده از بیشترین به کمترین
    """
    counts: dict[str, int] = {}
    for item in news_items:
        name = getattr(item, "source_name", "نامشخص") or "نامشخص"
        counts[name] = counts.get(name, 0) + 1

    sorted_items = sorted(counts.items(), key=lambda x: x[1], reverse=True)
    return [{"name": k, "count": v} for k, v in sorted_items[:n]]


def count_by_field(news_items: list, field: str) -> dict[str, int]:
    """
    شمارش اخبار بر اساس مقدار یک فیلد.

    Args:
        news_items: لیست NewsItem
        field:      نام فیلد (مثال: "category", "geo_scope", "sentiment")

    Returns:
        {"air_pollution": 5, "water": 3, ...}
    """
    counts: dict[str, int] = {}
    for item in news_items:
        val = str(getattr(item, field, "") or "unknown")
        counts[val] = counts.get(val, 0) + 1
    return counts


def filter_by_priority(
    news_items: list,
    min_priority: str = "high",
) -> list:
    """
    فیلتر اخبار بر اساس حداقل اولویت.

    Args:
        news_items:   لیست NewsItem
        min_priority: "critical" | "high" | "medium" | "low"

    Returns:
        اخبار با اولویت >= min_priority
    """
    _order = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    min_val = _order.get(min_priority, 2)
    return [
        item for item in news_items
        if _order.get(getattr(item, "priority", "medium"), 2) >= min_val
    ]


def sort_news_by_priority(news_items: list) -> list:
    """
    مرتب‌سازی اخبار بر اساس اولویت (بحرانی اول) و سپس امتیاز.

    Args:
        news_items: لیست NewsItem

    Returns:
        لیست مرتب‌شده
    """
    _order = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    return sorted(
        news_items,
        key=lambda x: (
            _order.get(getattr(x, "priority", "medium"), 2),
            getattr(x, "score", 0.0),
        ),
        reverse=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۰. توابع export شده (برای راحتی import)
# ══════════════════════════════════════════════════════════════════════════════

__all__ = [
    # تایم‌زون‌ها
    "UTC_TZ",
    "TEHRAN_TZ",
    # توابع زمان پایه
    "utcnow",
    "tehran_now",
    "to_tehran",
    "to_utc",
    "ensure_utc",
    # تبدیل شمسی
    "gregorian_to_shamsi",
    "gregorian_to_shamsi_full",
    "shamsi_month_name",
    "shamsi_date_label",
    "shamsi_time_str",
    "now_shamsi",
    "now_shamsi_full",
    "now_utc_iso",
    # تجزیه تاریخ
    "parse_rss_date",
    "parse_dt_or_now",
    # بازه گزارش
    "get_report_window",
    "detect_report_session",
    "is_in_report_window",
    "filter_news_for_session",
    "window_label_shamsi",
    "build_shamsi_report_id",
    # زمان‌سنجی
    "age_hours",
    "age_hours_str",
    "is_recent",
    "hours_until",
    # متن
    "truncate",
    "sanitize_html",
    "normalize_whitespace",
    "persian_number",
    "fa_plural",
    # امنیت
    "redact_secrets",
    "escape_html",
    # URL
    "is_valid_url",
    "is_image_url",
    "domain_of",
    # آماری
    "top_n_sources",
    "count_by_field",
    "filter_by_priority",
    "sort_news_by_priority",
]
