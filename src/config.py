"""
src/config.py
═══════════════════════════════════════════════════════════════════════════════
 سامانه پایش هوشمند اخبار محیط‌زیست ایران — نسخه ۵.۰
 تنها منبع حقیقت (Single Source of Truth) برای کل پروژه
 آذر ۱۴۰۵
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import os
import sys
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

logger = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════════════════════
#  ۱. مسیرها
# ══════════════════════════════════════════════════════════════════════════════

ROOT: Final[Path] = Path(__file__).resolve().parent.parent
DATA_DIR: Final[Path] = ROOT / "data"
LOG_DIR: Final[Path] = ROOT / "logs"

# فایل‌های داده
NEWS_FILE: Final[Path]        = DATA_DIR / "news.json"
STATS_PATH: Final[Path]       = DATA_DIR / "run_stats.json"
ANALYSIS_FILE: Final[Path]    = DATA_DIR / "daily_analysis.json"
SEEN_UIDS_PATH: Final[Path]   = DATA_DIR / "seen_uids.json"
USAGE_PATH: Final[Path]       = DATA_DIR / "usage.json"
ALERT_STATE_PATH: Final[Path] = DATA_DIR / "alert_state.json"
SOURCE_HEALTH_PATH: Final[Path] = DATA_DIR / "source_health.json"
DB_PATH: Final[Path]          = DATA_DIR / "news.db"

# فایل لاگ
LOG_FILE: Final[Path] = LOG_DIR / "agent.log"

def _ensure_dirs() -> None:
    """ایجاد پوشه‌های لازم در اولین اجرا."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)


# ══════════════════════════════════════════════════════════════════════════════
#  ۲. کمک‌کننده‌های خواندن متغیرهای محیطی
# ══════════════════════════════════════════════════════════════════════════════

def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()

def _env_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, default))
    except (ValueError, TypeError):
        return default

def _env_float(key: str, default: float) -> float:
    try:
        return float(os.environ.get(key, default))
    except (ValueError, TypeError):
        return default

def _env_bool(key: str, default: bool = False) -> bool:
    val = os.environ.get(key, "").strip().lower()
    if val in ("1", "true", "yes"):
        return True
    if val in ("0", "false", "no"):
        return False
    return default


# ══════════════════════════════════════════════════════════════════════════════
#  ۳. کلیدهای API و رمزها (از متغیر محیطی — هرگز در کد ثابت نشوند)
# ══════════════════════════════════════════════════════════════════════════════

GEMINI_API_KEY: Final[str]      = _env("GEMINI_API_KEY")
TELEGRAM_BOT_TOKEN: Final[str]  = _env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHANNEL_ID: Final[str] = _env("TELEGRAM_CHANNEL_ID")
BALE_BOT_TOKEN: Final[str]      = _env("BALE_BOT_TOKEN")
BALE_CHANNEL_ID: Final[str]     = _env("BALE_CHANNEL_ID")
ADMIN_CHAT_IDS: Final[list[str]] = [
    cid.strip()
    for cid in _env("ADMIN_CHAT_IDS").split(",")
    if cid.strip()
]
ADMIN_USER_IDS: Final[list[str]] = [
    uid.strip()
    for uid in _env("ADMIN_USER_IDS").split(",")
    if uid.strip()
]


# ══════════════════════════════════════════════════════════════════════════════
#  ۴. تنظیمات هوش مصنوعی
# ══════════════════════════════════════════════════════════════════════════════

AI_MODEL: Final[str]               = _env("AI_MODEL", "gemini-2.0-flash")
AI_MAX_PER_RUN: Final[int]         = _env_int("AI_MAX_PER_RUN", 5)
AI_SUMMARY_MAX_PER_RUN: Final[int] = _env_int("AI_SUMMARY_MAX_PER_RUN", 5)
AI_MAX_PER_DAY: Final[int]         = _env_int("AI_MAX_PER_DAY", 20)
AI_ANALYSIS_MAX_TOKENS: Final[int] = _env_int("AI_ANALYSIS_MAX_TOKENS", 800)
AI_SUMMARY_MAX_TOKENS: Final[int]  = _env_int("AI_SUMMARY_MAX_TOKENS", 100)
AI_ANALYSIS_TEMP: Final[float]     = _env_float("AI_ANALYSIS_TEMP", 0.3)
AI_SUMMARY_TEMP: Final[float]      = _env_float("AI_SUMMARY_TEMP", 0.2)

# قیمت تخمینی برای گزارش مصرف (دلار به ازای هر میلیون توکن)
GEMINI_PRICE_IN_PER_M: Final[float]  = _env_float("GEMINI_PRICE_IN_PER_M",  0.10)
GEMINI_PRICE_OUT_PER_M: Final[float] = _env_float("GEMINI_PRICE_OUT_PER_M", 0.40)


# ══════════════════════════════════════════════════════════════════════════════
#  ۵. تنظیمات لاگ
# ══════════════════════════════════════════════════════════════════════════════

LOG_MAX_BYTES: Final[int]     = _env_int("LOG_MAX_BYTES", 5 * 1024 * 1024)  # 5MB
LOG_BACKUP_COUNT: Final[int]  = _env_int("LOG_BACKUP_COUNT", 3)
LOG_FILE_LEVEL: Final[str]    = _env("LOG_FILE_LEVEL", "DEBUG").upper()
LOG_CONSOLE_LEVEL: Final[str] = _env("LOG_CONSOLE_LEVEL", "INFO").upper()


# ══════════════════════════════════════════════════════════════════════════════
#  ۶. تنظیمات ذخیره‌سازی
# ══════════════════════════════════════════════════════════════════════════════

MAX_STORED_NEWS: Final[int]          = _env_int("MAX_STORED_NEWS", 1000)
MAX_NEWS_PER_RUN: Final[int]         = _env_int("MAX_NEWS_PER_RUN", 30)
MAX_NEWS_AGE_DAYS: Final[int]        = _env_int("MAX_NEWS_AGE_DAYS", 30)
SEEN_UIDS_RETENTION_DAYS: Final[int] = _env_int("SEEN_UIDS_RETENTION_DAYS", 60)
SEEN_UIDS_HARD_CAP: Final[int]       = _env_int("SEEN_UIDS_HARD_CAP", 20_000)
MAX_RUN_STATS: Final[int]            = _env_int("MAX_RUN_STATS", 168)  # ۷ روز × ۲۴ ساعت

# خروجی JSON برای داشبورد وب (کنار SQLite)
EXPORT_JSON: Final[bool] = _env_bool("EXPORT_JSON", True)


# ══════════════════════════════════════════════════════════════════════════════
#  ۷. تنظیمات جمع‌آوری
# ══════════════════════════════════════════════════════════════════════════════

COLLECTOR_WORKERS: Final[int]  = _env_int("COLLECTOR_WORKERS", 6)
COLLECTOR_TIMEOUT: Final[int]  = _env_int("COLLECTOR_TIMEOUT", 15)
COLLECTOR_MAX_AGE_H: Final[int] = _env_int("COLLECTOR_MAX_AGE_H", 25)


# ══════════════════════════════════════════════════════════════════════════════
#  ۸. تنظیمات ارسال (تلگرام / بله)
# ══════════════════════════════════════════════════════════════════════════════

SEND_DELAY_SECONDS: Final[float]  = _env_float("SEND_DELAY_SECONDS", 4.0)
SEND_MAX_RETRIES: Final[int]      = _env_int("SEND_MAX_RETRIES", 3)
SEND_RETRY_BASE: Final[float]     = _env_float("SEND_RETRY_BASE", 2.0)
SEND_RATE_LIMIT_MAX: Final[int]   = _env_int("SEND_RATE_LIMIT_MAX", 5)  # حداکثر تلاش مجدد برای ۴۲۹
CAPTION_MAX_LEN: Final[int]       = _env_int("CAPTION_MAX_LEN", 1024)
MESSAGE_MAX_LEN: Final[int]       = _env_int("MESSAGE_MAX_LEN", 4096)
BOT_SIGNATURE: Final[str]         = _env(
    "BOT_SIGNATURE",
    "\n\n🌿 <i>سامانه پایش اخبار محیط‌زیست ایران</i>"
)

# آدرس پایه APIها
TELEGRAM_API_BASE: Final[str] = "https://api.telegram.org/bot"
BALE_API_BASE: Final[str]     = "https://tapi.bale.ai/bot"


# ══════════════════════════════════════════════════════════════════════════════
#  ۹. تنظیمات سلامت منابع
# ══════════════════════════════════════════════════════════════════════════════

SOURCE_FAIL_THRESHOLD: Final[int]      = _env_int("SOURCE_FAIL_THRESHOLD", 3)
SOURCE_COOLDOWN_HOURS: Final[float]    = _env_float("SOURCE_COOLDOWN_HOURS", 1.0)
SOURCE_MAX_COOLDOWN_HOURS: Final[float] = _env_float("SOURCE_MAX_COOLDOWN_HOURS", 48.0)
SOURCE_EMA_ALPHA: Final[float]         = _env_float("SOURCE_EMA_ALPHA", 0.3)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۰. تنظیمات هشدار و ادمین
# ══════════════════════════════════════════════════════════════════════════════

ALERT_REPEAT_SUPPRESS_H: Final[float] = _env_float("ALERT_REPEAT_SUPPRESS_H", 4.0)
ADMIN_MAX_PAUSE_HOURS: Final[float]   = _env_float("ADMIN_MAX_PAUSE_HOURS", 168.0)  # ۷ روز
ADMIN_CMD_MAX_AGE_S: Final[int]       = _env_int("ADMIN_CMD_MAX_AGE_S", 60)
ADMIN_REPLY_MAX_LEN: Final[int]       = _env_int("ADMIN_REPLY_MAX_LEN", 3500)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۱. تنظیمات healthcheck
# ══════════════════════════════════════════════════════════════════════════════

HEALTH_MIN_DISK_MB: Final[int]   = _env_int("HEALTH_MIN_DISK_MB", 100)
HEALTH_MAX_RUN_AGE_H: Final[float] = _env_float("HEALTH_MAX_RUN_AGE_H", 2.0)
HEALTH_MAX_REPORT_AGE_H: Final[float] = _env_float("HEALTH_MAX_REPORT_AGE_H", 25.0)
HEALTH_MAX_FAIL_RATIO: Final[float] = _env_float("HEALTH_MAX_FAIL_RATIO", 0.5)

USAGE_RETENTION_DAYS: Final[int] = _env_int("USAGE_RETENTION_DAYS", 90)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۲. تنظیمات فیلتر
# ══════════════════════════════════════════════════════════════════════════════

FILTER_MIN_TITLE_LEN: Final[int]      = _env_int("FILTER_MIN_TITLE_LEN", 10)
FILTER_MIN_SCORE: Final[float]        = _env_float("FILTER_MIN_SCORE", 1.0)
FILTER_DEDICATED_BOOST: Final[float]  = _env_float("FILTER_DEDICATED_BOOST", 1.3)
FILTER_CRITICAL_THRESHOLD: Final[float] = _env_float("FILTER_CRITICAL_THRESHOLD", 5.0)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۳. User-Agentها برای درخواست‌های HTTP
# ══════════════════════════════════════════════════════════════════════════════

USER_AGENTS: Final[list[str]] = [
    "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
    "Feedfetcher-Google; (+http://www.google.com/feedfetcher.html)",
    "python-requests/2.32.3",
]


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۴. تعریف منابع RSS
# ══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class FeedConfig:
    name: str
    url: str
    dedicated: bool = False   # اگر True: فقط اخبار محیط‌زیست
    weight_boost: float = 1.0 # ضریب امتیاز برای این منبع
    language: str = "fa"      # زبان پیش‌فرض


FEEDS: Final[list[FeedConfig]] = [
    # ── خبرگزاری‌های اختصاصی محیط‌زیست ──────────────────────────────────────
    FeedConfig(
        name="خبرگزاری محیط‌زیست (ایسنا - محیط‌زیست)",
        url="https://www.isna.ir/rss/tp/8",
        dedicated=True,
        weight_boost=1.5,
    ),
    FeedConfig(
        name="ایرنا - محیط‌زیست",
        url="https://www.irna.ir/rss/tp/8",
        dedicated=True,
        weight_boost=1.5,
    ),
    FeedConfig(
        name="مهر - محیط‌زیست",
        url="https://www.mehrnews.com/rss/tp/16",
        dedicated=True,
        weight_boost=1.4,
    ),
    FeedConfig(
        name="فارس - محیط‌زیست",
        url="https://www.farsnews.ir/rss/tp/environment",
        dedicated=True,
        weight_boost=1.4,
    ),
    FeedConfig(
        name="تسنیم - محیط‌زیست",
        url="https://www.tasnimnews.com/fa/rss/feed/0/8/0",
        dedicated=True,
        weight_boost=1.3,
    ),
    FeedConfig(
        name="شبکه اطلاع‌رسانی آب و محیط‌زیست (شانا)",
        url="https://www.shana.ir/rss",
        dedicated=True,
        weight_boost=1.4,
    ),
    # ── خبرگزاری‌های عمومی ───────────────────────────────────────────────────
    FeedConfig(
        name="ایسنا - عمومی",
        url="https://www.isna.ir/rss",
        dedicated=False,
        weight_boost=1.0,
    ),
    FeedConfig(
        name="ایرنا - عمومی",
        url="https://www.irna.ir/rss",
        dedicated=False,
        weight_boost=1.0,
    ),
    FeedConfig(
        name="مهر - عمومی",
        url="https://www.mehrnews.com/rss",
        dedicated=False,
        weight_boost=1.0,
    ),
    FeedConfig(
        name="فارس - عمومی",
        url="https://www.farsnews.ir/rss",
        dedicated=False,
        weight_boost=1.0,
    ),
    FeedConfig(
        name="تسنیم - عمومی",
        url="https://www.tasnimnews.com/fa/rss/feed",
        dedicated=False,
        weight_boost=1.0,
    ),
    FeedConfig(
        name="خبرآنلاین",
        url="https://www.khabaronline.ir/rss",
        dedicated=False,
        weight_boost=0.9,
    ),
    FeedConfig(
        name="دیده‌بان ایران",
        url="https://didebaniiran.ir/feed",
        dedicated=False,
        weight_boost=0.9,
    ),
]


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۵. دسته‌بندی‌های اخبار
# ══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class CategoryConfig:
    key: str           # کلید انگلیسی (در دیتابیس)
    label_fa: str      # برچسب فارسی
    emoji: str         # ایموجی
    keywords: list[str] = field(default_factory=list)
    critical: bool = False  # آیا این دسته بحرانی است؟


CATEGORIES: Final[list[CategoryConfig]] = [
    CategoryConfig(
        key="air_pollution",
        label_fa="آلودگی هوا",
        emoji="🌫️",
        critical=True,
        keywords=["آلودگی هوا", "ذرات معلق", "PM2.5", "PM10", "شاخص کیفیت هوا",
                  "AQI", "اوزون", "دی‌اکسیدگوگرد", "مونوکسیدکربن", "کربن"],
    ),
    CategoryConfig(
        key="water",
        label_fa="آب و خشکسالی",
        emoji="💧",
        critical=True,
        keywords=["خشکسالی", "بحران آب", "دریاچه ارومیه", "هامون", "سدها",
                  "آب‌وهوا", "سیلاب", "فرسایش", "آبخوان", "آبخیز", "تالاب"],
    ),
    CategoryConfig(
        key="deforestation",
        label_fa="جنگل و منابع طبیعی",
        emoji="🌲",
        critical=False,
        keywords=["جنگل‌زدایی", "قطع درخت", "منابع طبیعی", "مرتع",
                  "بیابان‌زایی", "فرسایش خاک", "آتش‌سوزی جنگل"],
    ),
    CategoryConfig(
        key="wildlife",
        label_fa="حیات وحش",
        emoji="🐆",
        critical=False,
        keywords=["یوزپلنگ", "پلنگ", "گرگ", "خرس", "گونه در معرض خطر",
                  "شکار غیرمجاز", "حیات وحش", "تنوع زیستی", "گونه"],
    ),
    CategoryConfig(
        key="climate",
        label_fa="تغییر اقلیم",
        emoji="🌡️",
        critical=True,
        keywords=["تغییر اقلیم", "گرمایش زمین", "گازهای گلخانه‌ای",
                  "کربن", "انرژی تجدیدپذیر", "سیاره", "دما"],
    ),
    CategoryConfig(
        key="pollution",
        label_fa="آلودگی محیط‌زیست",
        emoji="☣️",
        critical=True,
        keywords=["آلودگی", "پسماند", "زباله", "فاضلاب", "سموم",
                  "مواد شیمیایی", "آلاینده", "نشت"],
    ),
    CategoryConfig(
        key="policy",
        label_fa="قوانین و سیاست‌گذاری",
        emoji="📋",
        critical=False,
        keywords=["قانون", "مصوبه", "دستورالعمل", "وزارت نیرو",
                  "سازمان محیط‌زیست", "دولت", "بودجه"],
    ),
]

# نگاشت سریع کلید → CategoryConfig
CATEGORY_MAP: Final[dict[str, CategoryConfig]] = {c.key: c for c in CATEGORIES}

# دسته پیش‌فرض
DEFAULT_CATEGORY: Final[str] = "policy"


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۶. کلمات کلیدی با وزن (تنها تعریف در کل پروژه)
# ══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Keyword:
    word: str
    weight: float = 1.0
    critical: bool = False   # اگر True: خبر را بحرانی علامت می‌زند


KEYWORDS: Final[list[Keyword]] = [
    # ── بحرانی (وزن بالا) ─────────────────────────────────────────────────
    Keyword("آلودگی هوا",         weight=3.0, critical=True),
    Keyword("بحران آب",           weight=3.0, critical=True),
    Keyword("خشکسالی",            weight=2.5, critical=True),
    Keyword("سیلاب",              weight=2.5, critical=True),
    Keyword("آتش‌سوزی",           weight=2.5, critical=True),
    Keyword("ذرات معلق",          weight=2.5, critical=True),
    Keyword("PM2.5",              weight=2.5, critical=True),
    Keyword("فاجعه زیست‌محیطی",   weight=3.0, critical=True),
    Keyword("آلودگی آب",          weight=2.5, critical=True),
    Keyword("نشت نفت",            weight=3.0, critical=True),
    Keyword("ریزگرد",             weight=2.0, critical=True),
    Keyword("گردوغبار",           weight=2.0, critical=True),
    Keyword("فرونشست",            weight=2.5, critical=True),
    Keyword("زلزله",              weight=2.0, critical=True),
    Keyword("سونامی",             weight=2.5, critical=True),

    # ── محیط‌زیستی (وزن متوسط) ────────────────────────────────────────────
    Keyword("محیط‌زیست",          weight=2.0),
    Keyword("دریاچه ارومیه",      weight=2.0),
    Keyword("تالاب",              weight=1.5),
    Keyword("جنگل",               weight=1.5),
    Keyword("مرتع",               weight=1.5),
    Keyword("بیابان‌زایی",        weight=2.0),
    Keyword("فرسایش خاک",         weight=1.5),
    Keyword("منابع طبیعی",        weight=1.5),
    Keyword("حیات وحش",           weight=1.5),
    Keyword("یوزپلنگ",            weight=2.0),
    Keyword("پلنگ ایرانی",        weight=2.0),
    Keyword("گونه در معرض خطر",   weight=2.0),
    Keyword("شکار غیرمجاز",       weight=2.0),
    Keyword("تنوع زیستی",         weight=1.5),
    Keyword("تغییر اقلیم",        weight=2.0),
    Keyword("گرمایش زمین",        weight=2.0),
    Keyword("گازهای گلخانه‌ای",   weight=1.5),
    Keyword("انرژی تجدیدپذیر",    weight=1.5),
    Keyword("پنل خورشیدی",        weight=1.0),
    Keyword("توربین بادی",        weight=1.0),
    Keyword("آبخوان",             weight=1.5),
    Keyword("کم‌آبی",             weight=2.0),
    Keyword("پسماند",             weight=1.5),
    Keyword("زباله",              weight=1.0),
    Keyword("بازیافت",            weight=1.0),
    Keyword("فاضلاب",             weight=1.5),
    Keyword("آلاینده",            weight=2.0),
    Keyword("کربن",               weight=1.5),
    Keyword("اکوسیستم",           weight=1.5),
    Keyword("زیست‌بوم",           weight=1.5),
    Keyword("سازمان محیط‌زیست",   weight=1.5),
    Keyword("وزارت نیرو",         weight=1.0),
    Keyword("سد",                 weight=1.0),
    Keyword("آبخیز",              weight=1.5),
    Keyword("کویر",               weight=1.0),

    # ── کوتاه اما مهم (نیاز به مرز کلمه دارند) ──────────────────────────
    Keyword("آب",   weight=0.5),
    Keyword("خاک",  weight=0.5),
    Keyword("هوا",  weight=0.5),
    Keyword("سم",   weight=1.0, critical=True),
    Keyword("آتش",  weight=1.0),
]

# کلمات بلک‌لیست — اگر در عنوان بود، خبر حذف می‌شود
BLACKLIST: Final[list[str]] = [
    "بورس", "سهام", "ارز", "دلار", "طلا", "بازار سرمایه",
    "فوتبال", "والیبال", "بسکتبال", "ورزش", "لیگ",
    "انتخابات", "مجلس", "نمایندگان", "رأی", "انتخاب",
    "سریال", "فیلم", "سینما", "موسیقی", "کنسرت",
    "مد", "فشن", "آرایش", "زیبایی",
    "کریپتو", "بیت‌کوین", "رمزارز",
    "تبلیغات", "آگهی", "فروش ویژه",
    "دانلود", "هک", "بازی",
]


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۷. اعتبارسنجی در زمان import
# ══════════════════════════════════════════════════════════════════════════════

_REQUIRED_SECRETS: Final[list[tuple[str, str]]] = [
    ("GEMINI_API_KEY", GEMINI_API_KEY),
]

_REQUIRED_CHANNEL_PAIRS: Final[list[tuple[str, str, str, str]]] = [
    ("TELEGRAM_BOT_TOKEN", TELEGRAM_BOT_TOKEN,
     "TELEGRAM_CHANNEL_ID", TELEGRAM_CHANNEL_ID),
    ("BALE_BOT_TOKEN",    BALE_BOT_TOKEN,
     "BALE_CHANNEL_ID",   BALE_CHANNEL_ID),
]


def _validate() -> None:
    """
    اعتبارسنجی تنظیمات ضروری.
    در صورت مشکل بحرانی: sys.exit(1).
    در صورت مشکل هشداری: فقط log می‌زند.
    """
    _ensure_dirs()
    errors: list[str] = []
    warnings: list[str] = []

    # کلید Gemini اجباری است
    if not GEMINI_API_KEY:
        errors.append("GEMINI_API_KEY تنظیم نشده است.")

    # حداقل یک کانال ارسال باید کامل باشد
    active_channels = 0
    for tok_name, tok_val, cid_name, cid_val in _REQUIRED_CHANNEL_PAIRS:
        if tok_val and cid_val:
            active_channels += 1
        elif tok_val and not cid_val:
            warnings.append(f"{tok_name} تنظیم شده اما {cid_name} خالی است.")
        elif cid_val and not tok_val:
            warnings.append(f"{cid_name} تنظیم شده اما {tok_name} خالی است.")

    if active_channels == 0:
        warnings.append(
            "هیچ کانال ارسالی (تلگرام یا بله) به‌طور کامل تنظیم نشده است. "
            "خبری ارسال نخواهد شد."
        )

    # مقادیر عددی معتبر
    if AI_MAX_PER_DAY < AI_MAX_PER_RUN:
        warnings.append(
            f"AI_MAX_PER_DAY ({AI_MAX_PER_DAY}) کمتر از "
            f"AI_MAX_PER_RUN ({AI_MAX_PER_RUN}) است."
        )

    # گزارش
    for w in warnings:
        logger.warning("⚠️  config: %s", w)

    if errors:
        for e in errors:
            logger.critical("🔴 config: %s", e)
        sys.exit(1)


_validate()
