"""
src/config.py
═══════════════════════════════════════════════════════════════════════════════
 سامانه پایش هوشمند رسانه‌ای — سازمان حفاظت محیط زیست ایران
 نسخه ۵.۱.۰ — آذر ۱۴۰۵

 این فایل تنها منبع حقیقت (Single Source of Truth) کل پروژه است.
 هیچ فایل دیگری مقدار ثابت مستقیم ندارد — همه از اینجا import می‌کنند.

 بخش‌ها:
   ۱.  مسیرها و پوشه‌ها
   ۲.  کمک‌کننده‌های متغیر محیطی
   ۳.  کلیدهای API و رمزها
   ۴.  تایم‌زون و زمان‌بندی
   ۵.  تنظیمات هوش مصنوعی
   ۶.  تنظیمات لاگ
   ۷.  تنظیمات ذخیره‌سازی
   ۸.  تنظیمات جمع‌آوری
   ۹.  تنظیمات ارسال (تلگرام / بله)
   ۱۰. تنظیمات سلامت منابع
   ۱۱. تنظیمات هشدار و ادمین
   ۱۲. تنظیمات healthcheck
   ۱۳. تنظیمات گزارش مدیریتی
   ۱۴. مشخصات سازمانی
   ۱۵. User-Agentها
   ۱۶. تعریف منابع RSS (پایه + استانی + بین‌المللی)
   ۱۷. دسته‌بندی‌های اخبار
   ۱۸. کلمات کلیدی با وزن
   ۱۹. بلک‌لیست
   ۲۰. اعتبارسنجی در زمان import
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import os
import sys
import logging
import zoneinfo
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱. مسیرها و پوشه‌ها
# ══════════════════════════════════════════════════════════════════════════════

ROOT: Final[Path] = Path(__file__).resolve().parent.parent
DATA_DIR: Final[Path]   = ROOT / "data"
LOG_DIR: Final[Path]    = ROOT / "logs"
ASSETS_DIR: Final[Path] = ROOT / "assets"

# ── فایل‌های داده اصلی ───────────────────────────────────────────────────────
NEWS_FILE: Final[Path]          = DATA_DIR / "news.json"
STATS_PATH: Final[Path]         = DATA_DIR / "run_stats.json"
ANALYSIS_FILE: Final[Path]      = DATA_DIR / "daily_analysis.json"
SEEN_UIDS_PATH: Final[Path]     = DATA_DIR / "seen_uids.json"
USAGE_PATH: Final[Path]         = DATA_DIR / "usage.json"
ALERT_STATE_PATH: Final[Path]   = DATA_DIR / "alert_state.json"
SOURCE_HEALTH_PATH: Final[Path] = DATA_DIR / "source_health.json"
TOPIC_CLUSTERS_PATH: Final[Path] = DATA_DIR / "topic_clusters.json"
DB_PATH: Final[Path]            = DATA_DIR / "news.db"

# ── پوشه گزارش‌های مدیریتی ──────────────────────────────────────────────────
REPORTS_DIR: Final[Path]         = DATA_DIR / "reports"
MORNING_REPORTS_DIR: Final[Path] = REPORTS_DIR / "morning"
EVENING_REPORTS_DIR: Final[Path] = REPORTS_DIR / "evening"
ARCHIVE_INDEX_PATH: Final[Path]  = REPORTS_DIR / "archive_index.json"

# ── لاگ ──────────────────────────────────────────────────────────────────────
LOG_FILE: Final[Path] = LOG_DIR / "agent.log"

# ── دارایی‌ها ─────────────────────────────────────────────────────────────────
ORG_LOGO_PATH: Final[Path] = ASSETS_DIR / "logo.png"


def _ensure_dirs() -> None:
    """ایجاد تمام پوشه‌های لازم در اولین اجرا."""
    for d in (
        DATA_DIR, LOG_DIR, ASSETS_DIR,
        REPORTS_DIR, MORNING_REPORTS_DIR, EVENING_REPORTS_DIR,
    ):
        d.mkdir(parents=True, exist_ok=True)


# ══════════════════════════════════════════════════════════════════════════════
#  ۲. کمک‌کننده‌های متغیر محیطی
# ══════════════════════════════════════════════════════════════════════════════

def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()

def _env_int(key: str, default: int) -> int:
    try:
        return int(os.environ.get(key, str(default)))
    except (ValueError, TypeError):
        return default

def _env_float(key: str, default: float) -> float:
    try:
        return float(os.environ.get(key, str(default)))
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
#  ۳. کلیدهای API و رمزها
# ══════════════════════════════════════════════════════════════════════════════

GEMINI_API_KEY: Final[str]       = _env("GEMINI_API_KEY")
TELEGRAM_BOT_TOKEN: Final[str]   = _env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHANNEL_ID: Final[str]  = _env("TELEGRAM_CHANNEL_ID")
BALE_BOT_TOKEN: Final[str]       = _env("BALE_BOT_TOKEN")
BALE_CHANNEL_ID: Final[str]      = _env("BALE_CHANNEL_ID")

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

# گیرندگان گزارش مدیریتی (کانال تلگرام/بله یا ایمیل)
REPORT_RECIPIENTS: Final[list[str]] = [
    r.strip()
    for r in _env("REPORT_RECIPIENTS", "").split(",")
    if r.strip()
]


# ══════════════════════════════════════════════════════════════════════════════
#  ۴. تایم‌زون و زمان‌بندی
# ══════════════════════════════════════════════════════════════════════════════

# تایم‌زون رسمی ایران — UTC+3:30 زمستان / UTC+4:30 تابستان
TEHRAN_TZ: Final = zoneinfo.ZoneInfo("Asia/Tehran")
UTC_TZ:    Final = zoneinfo.ZoneInfo("UTC")

# ساعت تولید گزارش‌ها (به وقت تهران)
MORNING_REPORT_HOUR: Final[int] = 6    # ۰۶:۰۰ تهران
EVENING_REPORT_HOUR: Final[int] = 18   # ۱۸:۰۰ تهران

# بازه زمانی هر گزارش
# گزارش صبح: از ۱۸:۰۰ دیروز تا ۰۶:۰۰ امروز (۱۲ ساعت)
# گزارش عصر: از ۰۶:۰۰ تا ۱۸:۰۰ همان روز (۱۲ ساعت)
MORNING_REPORT_WINDOW_H: Final[int] = 12
EVENING_REPORT_WINDOW_H: Final[int] = 12

# تحمل تأخیر — اگر workflow دیر اجرا شد، تا چند دقیقه قبول می‌شود
REPORT_SCHEDULE_TOLERANCE_MIN: Final[int] = _env_int(
    "REPORT_SCHEDULE_TOLERANCE_MIN", 45
)


# ══════════════════════════════════════════════════════════════════════════════
#  ۵. تنظیمات هوش مصنوعی
# ══════════════════════════════════════════════════════════════════════════════

AI_MODEL: Final[str]               = _env("AI_MODEL", "gemini-2.0-flash")
AI_MAX_PER_RUN: Final[int]         = _env_int("AI_MAX_PER_RUN", 5)
AI_SUMMARY_MAX_PER_RUN: Final[int] = _env_int("AI_SUMMARY_MAX_PER_RUN", 5)
AI_MAX_PER_DAY: Final[int]         = _env_int("AI_MAX_PER_DAY", 30)

# توکن و دما برای تحلیل خبر
AI_ANALYSIS_MAX_TOKENS: Final[int] = _env_int("AI_ANALYSIS_MAX_TOKENS", 800)
AI_SUMMARY_MAX_TOKENS: Final[int]  = _env_int("AI_SUMMARY_MAX_TOKENS", 100)
AI_ANALYSIS_TEMP: Final[float]     = _env_float("AI_ANALYSIS_TEMP", 0.3)
AI_SUMMARY_TEMP: Final[float]      = _env_float("AI_SUMMARY_TEMP", 0.2)

# توکن و دما برای گزارش مدیریتی (نیاز به متن طولانی‌تر دارد)
AI_REPORT_MAX_TOKENS: Final[int]   = _env_int("AI_REPORT_MAX_TOKENS", 2000)
AI_REPORT_TEMP: Final[float]       = _env_float("AI_REPORT_TEMP", 0.4)

# قیمت تخمینی (دلار / میلیون توکن) برای گزارش مصرف
GEMINI_PRICE_IN_PER_M: Final[float]  = _env_float("GEMINI_PRICE_IN_PER_M",  0.10)
GEMINI_PRICE_OUT_PER_M: Final[float] = _env_float("GEMINI_PRICE_OUT_PER_M", 0.40)


# ══════════════════════════════════════════════════════════════════════════════
#  ۶. تنظیمات لاگ
# ══════════════════════════════════════════════════════════════════════════════

LOG_MAX_BYTES: Final[int]     = _env_int("LOG_MAX_BYTES", 5 * 1024 * 1024)  # 5MB
LOG_BACKUP_COUNT: Final[int]  = _env_int("LOG_BACKUP_COUNT", 3)
LOG_FILE_LEVEL: Final[str]    = _env("LOG_FILE_LEVEL", "DEBUG").upper()
LOG_CONSOLE_LEVEL: Final[str] = _env("LOG_CONSOLE_LEVEL", "INFO").upper()


# ══════════════════════════════════════════════════════════════════════════════
#  ۷. تنظیمات ذخیره‌سازی
# ══════════════════════════════════════════════════════════════════════════════

MAX_STORED_NEWS: Final[int]           = _env_int("MAX_STORED_NEWS", 2000)
MAX_NEWS_PER_RUN: Final[int]          = _env_int("MAX_NEWS_PER_RUN", 50)
MAX_NEWS_AGE_DAYS: Final[int]         = _env_int("MAX_NEWS_AGE_DAYS", 30)
SEEN_UIDS_RETENTION_DAYS: Final[int]  = _env_int("SEEN_UIDS_RETENTION_DAYS", 60)
SEEN_UIDS_HARD_CAP: Final[int]        = _env_int("SEEN_UIDS_HARD_CAP", 20_000)
MAX_RUN_STATS: Final[int]             = _env_int("MAX_RUN_STATS", 168)
USAGE_RETENTION_DAYS: Final[int]      = _env_int("USAGE_RETENTION_DAYS", 90)
EXPORT_JSON: Final[bool]              = _env_bool("EXPORT_JSON", True)
MAX_REPORT_ARCHIVE_DAYS: Final[int]   = _env_int("MAX_REPORT_ARCHIVE_DAYS", 90)


# ══════════════════════════════════════════════════════════════════════════════
#  ۸. تنظیمات جمع‌آوری
# ══════════════════════════════════════════════════════════════════════════════

COLLECTOR_WORKERS: Final[int]   = _env_int("COLLECTOR_WORKERS", 8)
COLLECTOR_TIMEOUT: Final[int]   = _env_int("COLLECTOR_TIMEOUT", 20)
COLLECTOR_MAX_AGE_H: Final[int] = _env_int("COLLECTOR_MAX_AGE_H", 25)


# ══════════════════════════════════════════════════════════════════════════════
#  ۹. تنظیمات ارسال (تلگرام / بله)
# ══════════════════════════════════════════════════════════════════════════════

SEND_DELAY_SECONDS: Final[float] = _env_float("SEND_DELAY_SECONDS", 4.0)
SEND_MAX_RETRIES: Final[int]     = _env_int("SEND_MAX_RETRIES", 3)
SEND_RETRY_BASE: Final[float]    = _env_float("SEND_RETRY_BASE", 2.0)
SEND_RATE_LIMIT_MAX: Final[int]  = _env_int("SEND_RATE_LIMIT_MAX", 5)
CAPTION_MAX_LEN: Final[int]      = _env_int("CAPTION_MAX_LEN", 1024)
MESSAGE_MAX_LEN: Final[int]      = _env_int("MESSAGE_MAX_LEN", 4096)

BOT_SIGNATURE: Final[str] = _env(
    "BOT_SIGNATURE",
    "\n\n🌿 <i>سامانه پایش رسانه‌ای — سازمان حفاظت محیط زیست</i>",
)

TELEGRAM_API_BASE: Final[str] = "https://api.telegram.org/bot"
BALE_API_BASE: Final[str]     = "https://tapi.bale.ai/bot"


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۰. تنظیمات سلامت منابع
# ══════════════════════════════════════════════════════════════════════════════

SOURCE_FAIL_THRESHOLD: Final[int]       = _env_int("SOURCE_FAIL_THRESHOLD", 3)
SOURCE_COOLDOWN_HOURS: Final[float]     = _env_float("SOURCE_COOLDOWN_HOURS", 1.0)
SOURCE_MAX_COOLDOWN_HOURS: Final[float] = _env_float("SOURCE_MAX_COOLDOWN_HOURS", 48.0)
SOURCE_EMA_ALPHA: Final[float]          = _env_float("SOURCE_EMA_ALPHA", 0.3)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۱. تنظیمات هشدار و ادمین
# ══════════════════════════════════════════════════════════════════════════════

ALERT_REPEAT_SUPPRESS_H: Final[float] = _env_float("ALERT_REPEAT_SUPPRESS_H", 4.0)
ADMIN_MAX_PAUSE_HOURS: Final[float]   = _env_float("ADMIN_MAX_PAUSE_HOURS", 168.0)
ADMIN_CMD_MAX_AGE_S: Final[int]       = _env_int("ADMIN_CMD_MAX_AGE_S", 60)
ADMIN_REPLY_MAX_LEN: Final[int]       = _env_int("ADMIN_REPLY_MAX_LEN", 3500)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۲. تنظیمات healthcheck
# ══════════════════════════════════════════════════════════════════════════════

HEALTH_MIN_DISK_MB: Final[int]          = _env_int("HEALTH_MIN_DISK_MB", 200)
HEALTH_MAX_RUN_AGE_H: Final[float]      = _env_float("HEALTH_MAX_RUN_AGE_H", 2.0)
HEALTH_MAX_REPORT_AGE_H: Final[float]   = _env_float("HEALTH_MAX_REPORT_AGE_H", 13.0)
HEALTH_MAX_FAIL_RATIO: Final[float]     = _env_float("HEALTH_MAX_FAIL_RATIO", 0.5)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۳. تنظیمات گزارش مدیریتی
# ══════════════════════════════════════════════════════════════════════════════

REPORT_MIN_WORDS: Final[int]        = _env_int("REPORT_MIN_WORDS", 350)
REPORT_MAX_WORDS: Final[int]        = _env_int("REPORT_MAX_WORDS", 500)
REPORT_TOP_NEWS_COUNT: Final[int]   = _env_int("REPORT_TOP_NEWS_COUNT", 5)
REPORT_FOLLOWUP_MAX: Final[int]     = _env_int("REPORT_FOLLOWUP_MAX", 3)
REPORT_MIN_NEWS_FOR_AI: Final[int]  = _env_int("REPORT_MIN_NEWS_FOR_AI", 3)

# حداقل اخبار هر گزارش — اگر کمتر بود، گزارش «اخبار کافی یافت نشد» می‌دهد
REPORT_MIN_NEWS_THRESHOLD: Final[int] = _env_int("REPORT_MIN_NEWS_THRESHOLD", 1)

# تعداد روزهایی که موضوعات مهم «پیگیری» می‌شوند
TOPIC_FOLLOWUP_DAYS: Final[int] = _env_int("TOPIC_FOLLOWUP_DAYS", 3)

# آستانه امتیاز برای «خبر مهم»
PRIORITY_HIGH_THRESHOLD: Final[float]     = _env_float("PRIORITY_HIGH_THRESHOLD", 4.0)
PRIORITY_CRITICAL_THRESHOLD: Final[float] = _env_float("PRIORITY_CRITICAL_THRESHOLD", 6.0)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۴. مشخصات سازمانی (برای هدر PDF و Word)
# ══════════════════════════════════════════════════════════════════════════════

ORG_NAME: Final[str]         = "سازمان حفاظت محیط زیست"
ORG_SUBTITLE: Final[str]     = "دفتر روابط عمومی و آموزش همگانی"
ORG_REPORT_TITLE: Final[str] = "گزارش پایش و تحلیل رسانه‌ای"
ORG_CONFIDENTIAL: Final[str] = "محرمانه — جهت استفاده ریاست محترم سازمان"

# فونت فارسی برای PDF — باید در assets/ باشد
PDF_FONT_REGULAR: Final[Path] = ASSETS_DIR / "Vazirmatn-Regular.ttf"
PDF_FONT_BOLD: Final[Path]    = ASSETS_DIR / "Vazirmatn-Bold.ttf"


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۵. User-Agentها برای درخواست‌های HTTP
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
#  ۱۶. تعریف منابع RSS
# ══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class FeedConfig:
    name: str
    url: str
    dedicated: bool = False        # اگر True: فقط اخبار محیط‌زیست
    weight_boost: float = 1.0      # ضریب امتیاز این منبع
    language: str = "fa"
    geo_scope: str = "national"    # national | provincial | international
    province: str = ""             # مثال: "خوزستان" — فقط برای استانی


# ── ۱. منابع اختصاصی محیط زیست (ملی) ──────────────────────────────────────
_FEEDS_DEDICATED: Final[list[FeedConfig]] = [
    FeedConfig(
        name="پایگاه رسمی سازمان محیط زیست (DOE)",
        url="https://www.doe.ir/portal/home/rss.aspx",
        dedicated=True,
        weight_boost=2.5,
        geo_scope="national",
    ),
    FeedConfig(
        name="ایسنا — محیط‌زیست",
        url="https://www.isna.ir/rss/tp/8",
        dedicated=True,
        weight_boost=1.8,
        geo_scope="national",
    ),
    FeedConfig(
        name="ایرنا — محیط‌زیست",
        url="https://www.irna.ir/rss/tp/8",
        dedicated=True,
        weight_boost=1.8,
        geo_scope="national",
    ),
    FeedConfig(
        name="مهر — محیط‌زیست",
        url="https://www.mehrnews.com/rss/tp/16",
        dedicated=True,
        weight_boost=1.6,
        geo_scope="national",
    ),
    FeedConfig(
        name="فارس — محیط‌زیست",
        url="https://www.farsnews.ir/rss/tp/environment",
        dedicated=True,
        weight_boost=1.6,
        geo_scope="national",
    ),
    FeedConfig(
        name="تسنیم — محیط‌زیست",
        url="https://www.tasnimnews.com/fa/rss/feed/0/8/0",
        dedicated=True,
        weight_boost=1.5,
        geo_scope="national",
    ),
    FeedConfig(
        name="شانا — شبکه اطلاع‌رسانی آب و محیط‌زیست",
        url="https://www.shana.ir/rss",
        dedicated=True,
        weight_boost=1.6,
        geo_scope="national",
    ),
    FeedConfig(
        name="اقتصاد سبز",
        url="https://www.greeneconomy.ir/feed",
        dedicated=True,
        weight_boost=1.4,
        geo_scope="national",
    ),
    FeedConfig(
        name="انرژی امروز",
        url="https://www.energytoday.ir/feed",
        dedicated=True,
        weight_boost=1.3,
        geo_scope="national",
    ),
]

# ── ۲. منابع عمومی ملی ──────────────────────────────────────────────────────
_FEEDS_NATIONAL: Final[list[FeedConfig]] = [
    FeedConfig(
        name="ایسنا — عمومی",
        url="https://www.isna.ir/rss",
        dedicated=False,
        weight_boost=1.1,
        geo_scope="national",
    ),
    FeedConfig(
        name="ایرنا — عمومی",
        url="https://www.irna.ir/rss",
        dedicated=False,
        weight_boost=1.1,
        geo_scope="national",
    ),
    FeedConfig(
        name="مهر — عمومی",
        url="https://www.mehrnews.com/rss",
        dedicated=False,
        weight_boost=1.0,
        geo_scope="national",
    ),
    FeedConfig(
        name="فارس — عمومی",
        url="https://www.farsnews.ir/rss",
        dedicated=False,
        weight_boost=1.0,
        geo_scope="national",
    ),
    FeedConfig(
        name="تسنیم — عمومی",
        url="https://www.tasnimnews.com/fa/rss/feed",
        dedicated=False,
        weight_boost=1.0,
        geo_scope="national",
    ),
    FeedConfig(
        name="خبرآنلاین",
        url="https://www.khabaronline.ir/rss",
        dedicated=False,
        weight_boost=0.9,
        geo_scope="national",
    ),
    FeedConfig(
        name="دیده‌بان ایران",
        url="https://didebaniiran.ir/feed",
        dedicated=False,
        weight_boost=0.9,
        geo_scope="national",
    ),
    FeedConfig(
        name="عصر ایران",
        url="https://www.asriran.com/rss",
        dedicated=False,
        weight_boost=0.8,
        geo_scope="national",
    ),
]

# ── ۳. منابع استانی ──────────────────────────────────────────────────────────
_FEEDS_PROVINCIAL: Final[list[FeedConfig]] = [
    FeedConfig(
        name="فارس — خوزستان",
        url="https://www.farsnews.ir/rss/tp/khuzestan",
        dedicated=False,
        weight_boost=1.3,
        geo_scope="provincial",
        province="خوزستان",
    ),
    FeedConfig(
        name="فارس — آذربایجان غربی (ارومیه)",
        url="https://www.farsnews.ir/rss/tp/westazarbaijan",
        dedicated=False,
        weight_boost=1.4,     # دریاچه ارومیه اهمیت بالاتر
        geo_scope="provincial",
        province="آذربایجان غربی",
    ),
    FeedConfig(
        name="فارس — اصفهان",
        url="https://www.farsnews.ir/rss/tp/isfahan",
        dedicated=False,
        weight_boost=1.2,
        geo_scope="provincial",
        province="اصفهان",
    ),
    FeedConfig(
        name="فارس — مازندران",
        url="https://www.farsnews.ir/rss/tp/mazandaran",
        dedicated=False,
        weight_boost=1.2,
        geo_scope="provincial",
        province="مازندران",
    ),
    FeedConfig(
        name="فارس — خراسان رضوی",
        url="https://www.farsnews.ir/rss/tp/razaviKhorasan",
        dedicated=False,
        weight_boost=1.1,
        geo_scope="provincial",
        province="خراسان رضوی",
    ),
    FeedConfig(
        name="مهر — سیستان و بلوچستان",
        url="https://www.mehrnews.com/rss/tp/sistan",
        dedicated=False,
        weight_boost=1.2,
        geo_scope="provincial",
        province="سیستان و بلوچستان",
    ),
    FeedConfig(
        name="فارس — کرمان",
        url="https://www.farsnews.ir/rss/tp/kerman",
        dedicated=False,
        weight_boost=1.1,
        geo_scope="provincial",
        province="کرمان",
    ),
    FeedConfig(
        name="فارس — البرز",
        url="https://www.farsnews.ir/rss/tp/alborz",
        dedicated=False,
        weight_boost=1.0,
        geo_scope="provincial",
        province="البرز",
    ),
    FeedConfig(
        name="فارس — گیلان",
        url="https://www.farsnews.ir/rss/tp/guilan",
        dedicated=False,
        weight_boost=1.1,
        geo_scope="provincial",
        province="گیلان",
    ),
    FeedConfig(
        name="فارس — هرمزگان",
        url="https://www.farsnews.ir/rss/tp/hormozgan",
        dedicated=False,
        weight_boost=1.1,
        geo_scope="provincial",
        province="هرمزگان",
    ),
]

# ── ۴. منابع بین‌المللی (فارسی‌زبان) ───────────────────────────────────────
_FEEDS_INTERNATIONAL: Final[list[FeedConfig]] = [
    FeedConfig(
        name="بی‌بی‌سی فارسی",
        url="https://feeds.bbci.co.uk/persian/rss.xml",
        dedicated=False,
        weight_boost=1.0,
        language="fa",
        geo_scope="international",
    ),
    FeedConfig(
        name="رادیو فردا",
        url="https://www.radiofarda.com/api/zrqosqpurq",
        dedicated=False,
        weight_boost=0.8,
        language="fa",
        geo_scope="international",
    ),
    FeedConfig(
        name="دویچه‌وله فارسی",
        url="https://rss.dw.com/rdf/rss-fa-all",
        dedicated=False,
        weight_boost=0.8,
        language="fa",
        geo_scope="international",
    ),
]

# ── لیست نهایی همه منابع ─────────────────────────────────────────────────────
ALL_FEEDS: Final[list[FeedConfig]] = (
    _FEEDS_DEDICATED
    + _FEEDS_NATIONAL
    + _FEEDS_PROVINCIAL
    + _FEEDS_INTERNATIONAL
)


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۷. دسته‌بندی‌های اخبار
# ══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class CategoryConfig:
    key: str             # کلید انگلیسی (در دیتابیس و JSON)
    label_fa: str        # برچسب فارسی برای نمایش
    emoji: str           # ایموجی
    critical: bool = False
    keywords: list[str] = field(default_factory=list)


CATEGORIES: Final[list[CategoryConfig]] = [
    CategoryConfig(
        key="air_pollution",
        label_fa="آلودگی هوا",
        emoji="🌫️",
        critical=True,
        keywords=[
            "آلودگی هوا", "ذرات معلق", "PM2.5", "PM10", "AQI",
            "شاخص کیفیت هوا", "اوزون", "دی‌اکسیدگوگرد",
            "مونوکسیدکربن", "هوای ناسالم", "آلاینده هوا",
        ],
    ),
    CategoryConfig(
        key="water",
        label_fa="آب و خشکسالی",
        emoji="💧",
        critical=True,
        keywords=[
            "خشکسالی", "بحران آب", "دریاچه ارومیه", "هامون",
            "سدها", "سیلاب", "فرسایش", "آبخوان", "آبخیز",
            "تالاب", "کم‌آبی", "آب‌وهوا", "منابع آب",
        ],
    ),
    CategoryConfig(
        key="deforestation",
        label_fa="جنگل و منابع طبیعی",
        emoji="🌲",
        critical=False,
        keywords=[
            "جنگل‌زدایی", "قطع درخت", "منابع طبیعی", "مرتع",
            "بیابان‌زایی", "فرسایش خاک", "آتش‌سوزی جنگل",
            "جنگل‌های هیرکانی", "بلوط", "زاگرس",
        ],
    ),
    CategoryConfig(
        key="wildlife",
        label_fa="حیات وحش",
        emoji="🐆",
        critical=False,
        keywords=[
            "یوزپلنگ", "پلنگ ایرانی", "گرگ", "خرس",
            "گونه در معرض خطر", "شکار غیرمجاز", "حیات وحش",
            "تنوع زیستی", "گونه بومی", "پرنده‌نگری",
            "قاچاق حیوانات", "CITES",
        ],
    ),
    CategoryConfig(
        key="climate",
        label_fa="تغییر اقلیم",
        emoji="🌡️",
        critical=True,
        keywords=[
            "تغییر اقلیم", "گرمایش زمین", "گازهای گلخانه‌ای",
            "انرژی تجدیدپذیر", "پنل خورشیدی", "توربین بادی",
            "کربن", "COP", "پاریس", "اهداف اقلیمی",
        ],
    ),
    CategoryConfig(
        key="pollution",
        label_fa="آلودگی محیط‌زیست",
        emoji="☣️",
        critical=True,
        keywords=[
            "آلودگی", "پسماند", "زباله", "فاضلاب", "سموم",
            "مواد شیمیایی", "آلاینده", "نشت نفت",
            "ریزگرد", "گردوغبار", "آلودگی صوتی",
            "آلودگی خاک", "پلاستیک",
        ],
    ),
    CategoryConfig(
        key="policy",
        label_fa="قوانین و سیاست‌گذاری",
        emoji="📋",
        critical=False,
        keywords=[
            "قانون", "مصوبه", "دستورالعمل", "وزارت نیرو",
            "سازمان محیط‌زیست", "دولت", "بودجه", "طرح",
            "برنامه ششم", "برنامه هفتم", "قرارداد بین‌المللی",
        ],
    ),
    CategoryConfig(
        key="org_performance",
        label_fa="عملکرد سازمان",
        emoji="🏛️",
        critical=False,
        keywords=[
            "سازمان حفاظت محیط زیست", "رئیس سازمان", "معاونت",
            "اداره کل", "عملکرد", "گزارش عملکرد",
            "بازرسی", "پروانه محیط زیستی", "ارزیابی اثرات",
            "EIA", "مجوز محیط زیستی",
        ],
    ),
    CategoryConfig(
        key="disaster",
        label_fa="بحران و حوادث",
        emoji="🚨",
        critical=True,
        keywords=[
            "فاجعه زیست‌محیطی", "نشت", "انفجار", "آلودگی اضطراری",
            "حادثه زیست‌محیطی", "بحران", "اضطرار",
            "زلزله", "سیل", "آتش‌سوزی اضطراری",
        ],
    ),
]

# نگاشت سریع کلید → CategoryConfig
CATEGORY_MAP: Final[dict[str, CategoryConfig]] = {c.key: c for c in CATEGORIES}

# دسته پیش‌فرض
DEFAULT_CATEGORY: Final[str] = "policy"


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۸. کلمات کلیدی با وزن — تنها تعریف در کل پروژه
# ══════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Keyword:
    word: str
    weight: float = 1.0
    critical: bool = False
    related_to_org: bool = False   # مرتبط با عملکرد سازمان


KEYWORDS: Final[list[Keyword]] = [
    # ── بحرانی — وزن بالا ────────────────────────────────────────────────────
    Keyword("آلودگی هوا",           weight=3.0, critical=True),
    Keyword("بحران آب",             weight=3.0, critical=True),
    Keyword("فاجعه زیست‌محیطی",    weight=3.5, critical=True),
    Keyword("نشت نفت",              weight=3.5, critical=True),
    Keyword("آلودگی اضطراری",       weight=3.5, critical=True),
    Keyword("حادثه زیست‌محیطی",    weight=3.0, critical=True),
    Keyword("خشکسالی",              weight=2.5, critical=True),
    Keyword("سیلاب",                weight=2.5, critical=True),
    Keyword("آتش‌سوزی جنگل",       weight=2.5, critical=True),
    Keyword("ذرات معلق",            weight=2.5, critical=True),
    Keyword("PM2.5",                weight=2.5, critical=True),
    Keyword("ریزگرد",               weight=2.0, critical=True),
    Keyword("گردوغبار",             weight=2.0, critical=True),
    Keyword("فرونشست",              weight=2.5, critical=True),
    Keyword("آلودگی آب",            weight=2.5, critical=True),
    Keyword("سم",                   weight=2.0, critical=True),

    # ── مرتبط با سازمان ──────────────────────────────────────────────────────
    Keyword("سازمان حفاظت محیط زیست", weight=3.0, related_to_org=True),
    Keyword("سازمان محیط زیست",       weight=2.5, related_to_org=True),
    Keyword("رئیس سازمان",            weight=2.0, related_to_org=True),
    Keyword("معاونت محیط زیست",       weight=2.0, related_to_org=True),
    Keyword("اداره کل محیط زیست",     weight=2.0, related_to_org=True),
    Keyword("ارزیابی اثرات محیط زیست", weight=1.8, related_to_org=True),
    Keyword("EIA",                    weight=1.5, related_to_org=True),
    Keyword("مجوز محیط زیستی",        weight=1.8, related_to_org=True),
    Keyword("پروانه محیط زیستی",      weight=1.5, related_to_org=True),

    # ── محیط‌زیستی — وزن متوسط ───────────────────────────────────────────────
    Keyword("محیط‌زیست",             weight=2.0),
    Keyword("دریاچه ارومیه",         weight=2.5),
    Keyword("تالاب",                 weight=1.8),
    Keyword("هامون",                 weight=2.0),
    Keyword("جنگل",                  weight=1.5),
    Keyword("جنگل‌های هیرکانی",      weight=2.0),
    Keyword("زاگرس",                 weight=1.8),
    Keyword("مرتع",                  weight=1.5),
    Keyword("بیابان‌زایی",           weight=2.0),
    Keyword("فرسایش خاک",            weight=1.5),
    Keyword("منابع طبیعی",           weight=1.5),
    Keyword("حیات وحش",              weight=1.8),
    Keyword("یوزپلنگ",               weight=2.5),
    Keyword("پلنگ ایرانی",           weight=2.5),
    Keyword("گونه در معرض خطر",      weight=2.0),
    Keyword("شکار غیرمجاز",          weight=2.0),
    Keyword("تنوع زیستی",            weight=1.5),
    Keyword("تغییر اقلیم",           weight=2.0),
    Keyword("گرمایش زمین",           weight=2.0),
    Keyword("گازهای گلخانه‌ای",      weight=1.5),
    Keyword("انرژی تجدیدپذیر",       weight=1.5),
    Keyword("پنل خورشیدی",           weight=1.0),
    Keyword("توربین بادی",           weight=1.0),
    Keyword("آبخوان",                weight=1.5),
    Keyword("کم‌آبی",               weight=2.0),
    Keyword("پسماند",                weight=1.5),
    Keyword("بازیافت",               weight=1.0),
    Keyword("فاضلاب",                weight=1.5),
    Keyword("آلاینده",               weight=2.0),
    Keyword("کربن",                  weight=1.5),
    Keyword("اکوسیستم",              weight=1.5),
    Keyword("زیست‌بوم",              weight=1.5),
    Keyword("وزارت نیرو",            weight=1.0),
    Keyword("سد",                    weight=1.0),
    Keyword("کویر",                  weight=1.0),
    Keyword("AQI",                   weight=2.0),
    Keyword("زباله",                 weight=1.0),
    Keyword("پلاستیک",               weight=1.0),
    Keyword("آلودگی صوتی",           weight=1.0),
    Keyword("قاچاق حیوانات",         weight=1.8),
    Keyword("آتش",                   weight=1.0),
    Keyword("زلزله",                 weight=1.5),
    Keyword("سیل",                   weight=1.5),

    # ── کوتاه اما مهم (نیاز به مرز کلمه دارند) ──────────────────────────────
    Keyword("آب",   weight=0.5),
    Keyword("خاک",  weight=0.5),
    Keyword("هوا",  weight=0.5),
]

# کلمات مرتبط با سازمان (برای تشخیص related_to_org)
ORG_RELATED_KEYWORDS: Final[list[str]] = [
    kw.word for kw in KEYWORDS if kw.related_to_org
]

# کلمات بحرانی (برای تشخیص is_critical_news)
CRITICAL_KEYWORDS: Final[list[str]] = [
    kw.word for kw in KEYWORDS if kw.critical
]


# ══════════════════════════════════════════════════════════════════════════════
#  ۱۹. بلک‌لیست — اگر در عنوان بود، خبر حذف می‌شود
# ══════════════════════════════════════════════════════════════════════════════

BLACKLIST: Final[list[str]] = [
    # اقتصادی
    "بورس", "سهام", "ارز", "دلار", "طلا", "بازار سرمایه",
    "فارکس", "کریپتو", "بیت‌کوین", "رمزارز", "نرخ ارز",
    # ورزشی
    "فوتبال", "والیبال", "بسکتبال", "ورزش", "لیگ",
    "جام جهانی", "المپیک", "فدراسیون", "باشگاه",
    # سیاسی (غیرمرتبط)
    "انتخابات", "نمایندگان", "رأی", "صندوق رأی",
    "کاندیدا", "حوزه انتخابیه",
    # سرگرمی
    "سریال", "فیلم", "سینما", "موسیقی", "کنسرت",
    "بازیگر", "کارگردان", "جشنواره فیلم",
    # مد و زیبایی
    "مد", "فشن", "آرایش", "زیبایی", "کرم",
    # فناوری غیرمرتبط
    "دانلود", "هک", "بازی", "گیم", "اپلیکیشن",
    # تبلیغات
    "تبلیغات", "آگهی", "فروش ویژه", "تخفیف",
]


# ══════════════════════════════════════════════════════════════════════════════
#  ۲۰. تنظیمات فیلتر
# ══════════════════════════════════════════════════════════════════════════════

FILTER_MIN_TITLE_LEN: Final[int]       = _env_int("FILTER_MIN_TITLE_LEN", 10)
FILTER_MIN_SCORE: Final[float]         = _env_float("FILTER_MIN_SCORE", 1.0)
FILTER_DEDICATED_BOOST: Final[float]   = _env_float("FILTER_DEDICATED_BOOST", 1.3)
FILTER_CRITICAL_THRESHOLD: Final[float] = _env_float("FILTER_CRITICAL_THRESHOLD", 5.0)
FILTER_ORG_BOOST: Final[float]         = _env_float("FILTER_ORG_BOOST", 1.4)


# ══════════════════════════════════════════════════════════════════════════════
#  ۲۱. اعتبارسنجی در زمان import
# ══════════════════════════════════════════════════════════════════════════════

def _validate() -> None:
    """
    اعتبارسنجی تنظیمات ضروری.
    خطای بحرانی  → sys.exit(1)
    هشدار         → فقط log
    """
    _ensure_dirs()

    errors: list[str]   = []
    warnings: list[str] = []

    # ── کلید Gemini اجباری است ───────────────────────────────────────────────
    if not GEMINI_API_KEY:
        errors.append("GEMINI_API_KEY تنظیم نشده است.")

    # ── حداقل یک کانال ارسال باید کامل باشد ─────────────────────────────────
    pairs = [
        ("TELEGRAM_BOT_TOKEN", TELEGRAM_BOT_TOKEN,
         "TELEGRAM_CHANNEL_ID", TELEGRAM_CHANNEL_ID),
        ("BALE_BOT_TOKEN", BALE_BOT_TOKEN,
         "BALE_CHANNEL_ID", BALE_CHANNEL_ID),
    ]
    active_channels = 0
    for tok_name, tok_val, cid_name, cid_val in pairs:
        if tok_val and cid_val:
            active_channels += 1
        elif tok_val and not cid_val:
            warnings.append(f"{tok_name} تنظیم شده اما {cid_name} خالی است.")
        elif cid_val and not tok_val:
            warnings.append(f"{cid_name} تنظیم شده اما {tok_name} خالی است.")

    if active_channels == 0:
        warnings.append(
            "هیچ کانال ارسالی (تلگرام یا بله) به‌طور کامل تنظیم نشده — "
            "خبری ارسال نخواهد شد."
        )

    # ── تناسب محدودیت‌های روزانه/اجرایی AI ──────────────────────────────────
    if AI_MAX_PER_DAY < AI_MAX_PER_RUN:
        warnings.append(
            f"AI_MAX_PER_DAY ({AI_MAX_PER_DAY}) کمتر از "
            f"AI_MAX_PER_RUN ({AI_MAX_PER_RUN}) است."
        )

    # ── فونت PDF وجود دارد؟ ───────────────────────────────────────────────────
    if not PDF_FONT_REGULAR.exists():
        warnings.append(
            f"فونت PDF یافت نشد: {PDF_FONT_REGULAR} — "
            "فایل Vazirmatn-Regular.ttf را در پوشه assets/ قرار دهید."
        )

    # ── گزارش ─────────────────────────────────────────────────────────────────
    for w in warnings:
        logger.warning("⚠️  config: %s", w)

    if errors:
        for e in errors:
            logger.critical("🔴 config: %s", e)
        sys.exit(1)


_validate()
