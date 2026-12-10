"""
Smart Media Monitoring System v5.1.0
File: src/config.py
Description: Central configuration — single source of truth.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
from zoneinfo import ZoneInfo

# ══════════════════════════════════════════════════════════════
# نسخه
# ══════════════════════════════════════════════════════════════
VERSION = "5.1.0"

# ══════════════════════════════════════════════════════════════
# مسیرها
# ══════════════════════════════════════════════════════════════
ROOT       = Path(__file__).resolve().parent.parent
DATA_DIR   = ROOT / "data"
LOG_DIR    = ROOT / "logs"
ASSETS_DIR = ROOT / "assets"

NEWS_FILE          = DATA_DIR / "news.json"
STATS_PATH         = DATA_DIR / "run_stats.json"
ANALYSIS_FILE      = DATA_DIR / "analysis.json"
SEEN_UIDS_PATH     = DATA_DIR / "seen_uids.json"
USAGE_PATH         = DATA_DIR / "usage.json"
ALERT_STATE_PATH   = DATA_DIR / "alert_state.json"
SOURCE_HEALTH_PATH = DATA_DIR / "source_health.json"
TOPIC_CLUSTERS_PATH= DATA_DIR / "topic_clusters.json"
DB_PATH            = DATA_DIR / "db.sqlite3"
LOG_FILE           = LOG_DIR  / "agent.log"
REPORTS_DIR        = DATA_DIR / "reports"
MORNING_REPORTS_DIR= REPORTS_DIR / "morning"
EVENING_REPORTS_DIR= REPORTS_DIR / "evening"
ARCHIVE_INDEX_PATH = REPORTS_DIR / "archive_index.json"
ORG_LOGO_PATH      = ASSETS_DIR / "logo.png"
RUN_STATS_PATH     = STATS_PATH

PDF_FONT_REGULAR   = ASSETS_DIR / "Vazirmatn-Regular.ttf"
PDF_FONT_BOLD      = ASSETS_DIR / "Vazirmatn-Bold.ttf"

# ══════════════════════════════════════════════════════════════
# Timezone
# ══════════════════════════════════════════════════════════════
TEHRAN_TZ = ZoneInfo("Asia/Tehran")
UTC_TZ    = ZoneInfo("UTC")

# ══════════════════════════════════════════════════════════════
# زمان‌بندی گزارش
# ══════════════════════════════════════════════════════════════
MORNING_REPORT_HOUR = 6
EVENING_REPORT_HOUR = 18

# ══════════════════════════════════════════════════════════════
# هوش مصنوعی
# ══════════════════════════════════════════════════════════════
AI_MODEL             = "gemini-2.0-flash"
AI_MAX_PER_DAY       = 30
AI_REPORT_MAX_TOKENS = 2000

GEMINI_PRICE_IN_PER_M  = 0.10   # دلار به ازای هر میلیون توکن ورودی
GEMINI_PRICE_OUT_PER_M = 0.40   # دلار به ازای هر میلیون توکن خروجی

# ══════════════════════════════════════════════════════════════
# ذخیره‌سازی
# ══════════════════════════════════════════════════════════════
MAX_STORED_NEWS    = 2000
MAX_NEWS_AGE_DAYS  = 30
SEEN_UIDS_HARD_CAP = 20_000

# ══════════════════════════════════════════════════════════════
# Collector
# ══════════════════════════════════════════════════════════════
COLLECTOR_WORKERS = 8
COLLECTOR_TIMEOUT = 20

# ══════════════════════════════════════════════════════════════
# Sender
# ══════════════════════════════════════════════════════════════
SEND_RATE_LIMIT_MAX = 5

# ══════════════════════════════════════════════════════════════
# User Agent
# ══════════════════════════════════════════════════════════════
USER_AGENT = (
    "Mozilla/5.0 (compatible; EPO-MediaMonitor/5.1; +https://doe.ir)"
)

# ══════════════════════════════════════════════════════════════
# خروجی
# ══════════════════════════════════════════════════════════════
EXPORT_JSON = True

# ══════════════════════════════════════════════════════════════
# سازمان
# ══════════════════════════════════════════════════════════════
ORG_NAME         = "سازمان حفاظت محیط زیست"
ORG_REPORT_TITLE = "گزارش پایش و تحلیل رسانه‌ای"

# ══════════════════════════════════════════════════════════════
# فیلتر
# ══════════════════════════════════════════════════════════════
FILTER_ORG_BOOST = 1.4

# ══════════════════════════════════════════════════════════════
# کلیدهای API و تلگرام (از محیط)
# ══════════════════════════════════════════════════════════════
GEMINI_API_KEY      = os.getenv("GEMINI_API_KEY", "")
TELEGRAM_BOT_TOKEN  = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "")

_topic_raw = os.getenv("TELEGRAM_TOPIC_ID", "").strip()
TELEGRAM_TOPIC_ID: Optional[int] = int(_topic_raw) if _topic_raw.isdigit() else None

# ══════════════════════════════════════════════════════════════
# دسته‌بندی‌ها
# ══════════════════════════════════════════════════════════════
@dataclass
class CategoryConfig:
    key:        str
    label_fa:   str
    emoji:      str
    critical:   bool
    keywords:   List[str] = field(default_factory=list)


CATEGORY_MAP: dict[str, CategoryConfig] = {
    "org_performance": CategoryConfig(
        key="org_performance", label_fa="عملکرد سازمان", emoji="🏛",
        critical=False,
        keywords=["سازمان حفاظت", "محیط زیست", "دوی", "رییس سازمان", "معاونت"]
    ),
    "disaster": CategoryConfig(
        key="disaster", label_fa="بلایا و حوادث", emoji="🚨",
        critical=True,
        keywords=["سیل", "زلزله", "آتش‌سوزی", "خشکسالی", "طوفان", "فاجعه"]
    ),
    "pollution": CategoryConfig(
        key="pollution", label_fa="آلودگی", emoji="🏭",
        critical=True,
        keywords=["آلودگی", "هوا", "آب", "خاک", "فاضلاب", "پسماند", "زباله"]
    ),
    "wildlife": CategoryConfig(
        key="wildlife", label_fa="حیات وحش", emoji="🐆",
        critical=False,
        keywords=["یوزپلنگ", "پلنگ", "گرگ", "خرس", "شکار", "حیوان", "گونه"]
    ),
    "policy": CategoryConfig(
        key="policy", label_fa="قوانین و سیاست", emoji="📋",
        critical=False,
        keywords=["قانون", "مصوبه", "لایحه", "آیین‌نامه", "بودجه", "طرح"]
    ),
    "water": CategoryConfig(
        key="water", label_fa="منابع آب", emoji="💧",
        critical=True,
        keywords=["دریاچه", "رودخانه", "سد", "آب", "تالاب", "خشک شدن"]
    ),
    "forest": CategoryConfig(
        key="forest", label_fa="جنگل و مراتع", emoji="🌲",
        critical=False,
        keywords=["جنگل", "درخت", "مرتع", "بیابان‌زایی", "فرسایش"]
    ),
    "climate": CategoryConfig(
        key="climate", label_fa="تغییر اقلیم", emoji="🌡",
        critical=False,
        keywords=["تغییر اقلیم", "گرمایش", "گازهای گلخانه‌ای", "کربن", "انرژی"]
    ),
    "international": CategoryConfig(
        key="international", label_fa="بین‌المللی", emoji="🌍",
        critical=False,
        keywords=["یونپ", "سازمان ملل", "پیمان", "معاهده", "cop", "کنوانسیون"]
    ),
}

DEFAULT_CATEGORY = "policy"


# ══════════════════════════════════════════════════════════════
# کلیدواژه‌ها
# ══════════════════════════════════════════════════════════════
@dataclass
class Keyword:
    word:          str
    weight:        float = 1.0
    critical:      bool  = False
    related_to_org:bool  = False


KEYWORDS: List[Keyword] = [
    # سازمانی
    Keyword("سازمان حفاظت محیط زیست", 3.0, False, True),
    Keyword("محیط زیست",              2.0, False, True),
    Keyword("دوی",                    2.5, False, True),
    Keyword("معاونت محیط زیست",       2.5, False, True),

    # بحران و حوادث
    Keyword("سیل",          2.0, True,  False),
    Keyword("زلزله",        2.0, True,  False),
    Keyword("آتش‌سوزی",    2.0, True,  False),
    Keyword("خشکسالی",     1.8, True,  False),
    Keyword("طوفان",        1.8, True,  False),
    Keyword("فاجعه زیست‌محیطی", 2.5, True, False),

    # آلودگی
    Keyword("آلودگی هوا",   2.0, True,  False),
    Keyword("آلودگی آب",    2.0, True,  False),
    Keyword("آلودگی خاک",   1.8, False, False),
    Keyword("پسماند",       1.5, False, False),
    Keyword("فاضلاب",       1.5, False, False),

    # حیات وحش
    Keyword("یوزپلنگ",      2.5, True,  False),
    Keyword("پلنگ ایرانی",  2.0, True,  False),
    Keyword("گونه در خطر",  2.0, True,  False),
    Keyword("شکار غیرمجاز", 2.0, True,  False),

    # آب
    Keyword("دریاچه ارومیه", 2.5, True, False),
    Keyword("تالاب",         1.8, True, False),
    Keyword("بحران آب",      2.0, True, False),
    Keyword("سد",            1.5, False, False),

    # جنگل
    Keyword("جنگل‌های هیرکانی", 2.0, True, False),
    Keyword("جنگل‌زدایی",       2.0, True, False),
    Keyword("بیابان‌زایی",      1.8, True, False),

    # اقلیم
    Keyword("تغییر اقلیم",      1.8, False, False),
    Keyword("گرمایش زمین",      1.5, False, False),
    Keyword("انرژی تجدیدپذیر",  1.5, False, False),

    # بین‌المللی
    Keyword("کنوانسیون",    1.5, False, False),
    Keyword("یونپ",         2.0, False, False),
    Keyword("cop",          1.5, False, False),
]

# مشتق‌ها
ORG_RELATED_KEYWORDS: List[str] = [
    kw.word for kw in KEYWORDS if kw.related_to_org
]
CRITICAL_KEYWORDS: List[str] = [
    kw.word for kw in KEYWORDS if kw.critical
]

# ══════════════════════════════════════════════════════════════
# Blacklist
# ══════════════════════════════════════════════════════════════
BLACKLIST: List[str] = [
    "تبلیغ",
    "آگهی",
    "فروش ویژه",
    "تخفیف",
    "بازی",
    "فوتبال",
    "ورزش",
    "سینما",
    "موسیقی",
]

# ══════════════════════════════════════════════════════════════
# منابع خبری
# ══════════════════════════════════════════════════════════════
@dataclass
class FeedConfig:
    name:         str
    url:          str
    dedicated:    bool          = False
    weight_boost: float         = 1.0
    language:     str           = "fa"
    geo_scope:    str           = "national"
    province:     Optional[str] = None


_FEEDS_DEDICATED: List[FeedConfig] = [
    FeedConfig(
        name="پایگاه خبری سازمان محیط زیست",
        url="https://www.doe.ir/portal/home/?rss/1960516/1960574",
        dedicated=True, weight_boost=2.0,
    ),
    FeedConfig(
        name="خبرگزاری محیط زیست ایران",
        url="https://www.ien.ir/rss.xml",
        dedicated=True, weight_boost=1.8,
    ),
    FeedConfig(
        name="محیط‌بان",
        url="https://www.mohitban.ir/feed",
        dedicated=True, weight_boost=1.8,
    ),
]

_FEEDS_NATIONAL: List[FeedConfig] = [
    FeedConfig(name="ایرنا",   url="https://www.irna.ir/rss/environment.xml",   weight_boost=1.5),
    FeedConfig(name="ایسنا",   url="https://www.isna.ir/rss/", weight_boost=1.4),
    FeedConfig(name="مهر",     url="https://www.mehrnews.com/rss", weight_boost=1.3),
    FeedConfig(name="تسنیم",   url="https://www.tasnimnews.com/fa/rss/feed/0/8/0/", weight_boost=1.3),
    FeedConfig(name="فارس",    url="https://www.farsnews.ir/rss", weight_boost=1.3),
    FeedConfig(name="ایران",   url="https://www.iran-newspaper.com/rss", weight_boost=1.2),
    FeedConfig(name="همشهری", url="https://www.hamshahrionline.ir/rss/environment", weight_boost=1.2),
]

_FEEDS_PROVINCIAL: List[FeedConfig] = [
    FeedConfig(name="خبر جنوب",    url="https://www.khabarjonoob.ir/feed", geo_scope="provincial", province="فارس"),
    FeedConfig(name="خراسان",      url="https://khorasannews.com/feed",    geo_scope="provincial", province="خراسان رضوی"),
    FeedConfig(name="نسیم خوزستان",url="https://nasimekh.ir/feed",         geo_scope="provincial", province="خوزستان"),
    FeedConfig(name="آذرخبر",      url="https://azarkhabar.com/feed",      geo_scope="provincial", province="آذربایجان شرقی"),
    FeedConfig(name="گیلان ما",    url="https://gilanema.com/feed",        geo_scope="provincial", province="گیلان"),
]

_FEEDS_INTERNATIONAL: List[FeedConfig] = [
    FeedConfig(name="UNEP",        url="https://www.unep.org/news-and-stories/feed", language="en", geo_scope="international"),
    FeedConfig(name="BBC Persian", url="https://feeds.bbci.co.uk/persian/rss.xml",   language="fa", geo_scope="international"),
    FeedConfig(name="DW Persian",  url="https://rss.dw.com/rdf/rss-per-all",         language="fa", geo_scope="international"),
]

ALL_FEEDS: List[FeedConfig] = (
    _FEEDS_DEDICATED
    + _FEEDS_NATIONAL
    + _FEEDS_PROVINCIAL
    + _FEEDS_INTERNATIONAL
)


# ══════════════════════════════════════════════════════════════
# اعتبارسنجی در زمان import
# ══════════════════════════════════════════════════════════════
def _validate() -> None:
    if not PDF_FONT_REGULAR.exists():
        print(
            f"⚠️ config: فونت PDF یافت نشد: {PDF_FONT_REGULAR}"
            " — فایل Vazirmatn-Regular.ttf را در پوشه assets/ قرار دهید.",
            file=sys.stderr,
        )
    if not GEMINI_API_KEY:
        print("❌ config: GEMINI_API_KEY تنظیم نشده — سیستم متوقف می‌شود.", file=sys.stderr)
        sys.exit(1)
    if not TELEGRAM_BOT_TOKEN:
        print("⚠️ config: TELEGRAM_BOT_TOKEN تنظیم نشده.", file=sys.stderr)
    if not TELEGRAM_CHANNEL_ID:
        print("⚠️ config: TELEGRAM_CHANNEL_ID تنظیم نشده.", file=sys.stderr)


_validate()
