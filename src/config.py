# src/config.py
# ECO INTELLIGENCE v5.1 — سازمان حفاظت محیط زیست ایران
# تمام ثابت‌های سیستم از این فایل خوانده می‌شود

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional


# ─────────────────────────────────────────────
#  نسخه
# ─────────────────────────────────────────────
VERSION   = "5.1.0"
APP_NAME  = "ECO Intelligence"

# ─────────────────────────────────────────────
#  مسیرها
# ─────────────────────────────────────────────
BASE_DIR        = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR        = os.path.join(BASE_DIR, "data")
LOGS_DIR        = os.path.join(BASE_DIR, "logs")
ASSETS_DIR      = os.path.join(BASE_DIR, "assets")
REPORTS_DIR     = os.path.join(DATA_DIR, "reports")
MORNING_DIR     = os.path.join(REPORTS_DIR, "morning")
EVENING_DIR     = os.path.join(REPORTS_DIR, "evening")

NEWS_FILE            = os.path.join(DATA_DIR, "news.json")
RUN_STATS_FILE       = os.path.join(DATA_DIR, "run_stats.json")
SEEN_UIDS_FILE       = os.path.join(DATA_DIR, "seen_uids.json")
USAGE_FILE           = os.path.join(DATA_DIR, "usage.json")
SOURCE_HEALTH_FILE   = os.path.join(DATA_DIR, "source_health.json")
TOPIC_CLUSTERS_FILE  = os.path.join(DATA_DIR, "topic_clusters.json")
ALERT_STATE_FILE     = os.path.join(DATA_DIR, "alert_state.json")
ARCHIVE_INDEX_FILE   = os.path.join(REPORTS_DIR, "archive_index.json")

# ── Alias برای سازگاری با healthcheck.py و سایر ماژول‌ها ──────────────────
ALERT_STATE_PATH     = ALERT_STATE_FILE        # alias
SOURCE_HEALTH_PATH   = SOURCE_HEALTH_FILE      # alias
TOPIC_CLUSTERS_PATH  = TOPIC_CLUSTERS_FILE     # alias
ARCHIVE_INDEX_PATH   = ARCHIVE_INDEX_FILE      # alias

AGENT_LOG_FILE   = os.path.join(LOGS_DIR, "agent.log")
REPORTS_LOG_FILE = os.path.join(LOGS_DIR, "reports.log")

LOGO_PATH         = os.path.join(ASSETS_DIR, "logo.png")
FONT_REGULAR_PATH = os.path.join(ASSETS_DIR, "Vazirmatn-Regular.ttf")
FONT_BOLD_PATH    = os.path.join(ASSETS_DIR, "Vazirmatn-Bold.ttf")

# ─────────────────────────────────────────────
#  تنظیمات زمانی
# ─────────────────────────────────────────────
TIMEZONE              = "Asia/Tehran"
MORNING_HOUR_TEHRAN   = 6
EVENING_HOUR_TEHRAN   = 18
REPORT_WINDOW_MINUTES = 29   # پنجره تشخیص session

# ─────────────────────────────────────────────
#  تنظیمات AI
# ─────────────────────────────────────────────
# gemini-2.0-flash روی endpoint v1 پاسخ 404 می‌دهد
AI_MODEL              = "gemini-1.5-flash"
AI_TEMPERATURE        = 0.3
AI_MAX_OUTPUT_TOKENS  = 1024
AI_DAILY_TOKEN_BUDGET   = 500_000
AI_HOURLY_TOKEN_BUDGET  = 30_000

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# ─────────────────────────────────────────────
#  تنظیمات تلگرام
# ─────────────────────────────────────────────
TELEGRAM_BOT_TOKEN   = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHANNEL_ID  = os.getenv("TELEGRAM_CHANNEL_ID", "")
TELEGRAM_TOPIC_ID    = os.getenv("TELEGRAM_TOPIC_ID", "")

SEND_RATE_LIMIT_DELAY = 2.5    # ثانیه بین هر پیام
SEND_RATE_LIMIT_MAX   = 5      # حداکثر retry — جلوگیری از infinite loop 429
SEND_MAX_PER_RUN      = 30     # حداکثر خبر ارسالی در هر اجرا

# ─────────────────────────────────────────────
#  تنظیمات جمع‌آوری
# ─────────────────────────────────────────────
FEED_TIMEOUT_SECONDS    = 15
FEED_MAX_ITEMS_PER_RUN  = 50
DEDUP_WINDOW_HOURS      = 48
NEWS_RETENTION_DAYS     = 30

USER_AGENT = (
    "ECO-Intelligence/5.1 "
    "(Iran DOE Media Monitor; +https://github.com/eco-intelligence)"
)

# ─────────────────────────────────────────────
#  فیلتر کلیدواژه
# ─────────────────────────────────────────────
FILTER_MIN_SCORE       = 2
FILTER_KEYWORDS_BOOST  = 1.5

KEYWORDS_ENVIRONMENT_FA: List[str] = [
    "محیط زیست", "محیط‌زیست", "آلودگی", "آلودگی هوا", "آلودگی آب",
    "جنگل", "جنگل‌زدایی", "بیابان‌زایی", "فرسایش خاک", "خاک",
    "آب", "منابع آبی", "خشکسالی", "سیل", "رودخانه", "دریاچه",
    "دریای خزر", "خلیج فارس", "دریاچه ارومیه", "تالاب",
    "حیات وحش", "حیوانات", "گونه‌های در معرض خطر", "یوزپلنگ",
    "پلنگ", "عقاب", "پرندگان مهاجر",
    "تغییر اقلیم", "گرمایش زمین", "کربن", "انتشار گازهای گلخانه‌ای",
    "انرژی تجدیدپذیر", "انرژی خورشیدی", "انرژی بادی",
    "پسماند", "زباله", "بازیافت", "پلاستیک",
    "سازمان محیط زیست", "دو", "DOE", "سازمان حفاظت",
    "پارک ملی", "منطقه حفاظت‌شده", "ذخیره‌گاه زیست‌کره",
    "کشاورزی پایدار", "آفت‌کش", "سم", "شیمیایی",
    "معدن", "استخراج", "آلاینده", "ذرات معلق", "PM2.5", "PM10",
    "اوزون", "اسید", "نیتروژن", "گوگرد",
    "توسعه پایدار", "اکوسیستم", "تنوع زیستی", "بیوسفر",
]

KEYWORDS_ENVIRONMENT_EN: List[str] = [
    "environment", "environmental", "pollution", "climate", "climate change",
    "forest", "deforestation", "wildlife", "biodiversity", "ecosystem",
    "water", "drought", "flood", "wetland", "lake", "river",
    "air quality", "carbon", "emission", "greenhouse", "renewable energy",
    "waste", "recycling", "plastic", "soil", "erosion",
    "protected area", "national park", "species", "endangered",
    "sustainability", "sustainable", "ozone", "toxic",
]

KEYWORDS_NEGATIVE_FA: List[str] = [
    "فوتبال", "والیبال", "بسکتبال", "ورزش", "لیگ",
    "انتخابات", "نامزد", "رأی", "مجلس", "پارلمان",
    "بورس", "سهام", "ارز", "دلار", "بازار",
    "سینما", "فیلم", "موسیقی", "کنسرت",
    "آشپزی", "غذا", "رستوران",
]

# ─────────────────────────────────────────────
#  تنظیمات گزارش
# ─────────────────────────────────────────────
REPORT_TOP_NEWS_COUNT     = 5
REPORT_LOOKBACK_HOURS     = 12
REPORT_ORGANIZATION_NAME  = "سازمان حفاظت محیط زیست ایران"
REPORT_ORGANIZATION_SHORT = "سازمان محیط زیست"

PDF_PAGE_SIZE      = "A4"
PDF_FONT_SIZE_BODY  = 11
PDF_FONT_SIZE_TITLE = 16
PDF_FONT_SIZE_H1    = 14
PDF_FONT_SIZE_H2    = 12

# ─────────────────────────────────────────────
#  تنظیمات ذخیره‌سازی
# ─────────────────────────────────────────────
MAX_NEWS_ITEMS            = 5000
MAX_RUN_STATS             = 200
MAX_SEEN_UIDS             = 20000
SOURCE_HEALTH_WINDOW_RUNS = 10

# ─────────────────────────────────────────────
#  تنظیمات موضوع‌بندی
# ─────────────────────────────────────────────
TOPIC_MIN_CLUSTER_SIZE      = 2
TOPIC_SIMILARITY_THRESHOLD  = 0.65
TOPIC_MAX_CLUSTERS          = 50

# ─────────────────────────────────────────────
#  تنظیمات هشدار
# ─────────────────────────────────────────────
ALERT_HIGH_PRIORITY_THRESHOLD  = 3     # تعداد خبر high priority برای هشدار
ALERT_SOURCE_FAILURE_THRESHOLD = 0.7   # نسبت منابع fail برای هشدار
ALERT_COOLDOWN_HOURS           = 4

# ─────────────────────────────────────────────
#  تنظیمات ادمین بات
# ─────────────────────────────────────────────
TELEGRAM_ADMIN_IDS: List[int] = [
    int(x.strip())
    for x in os.getenv("TELEGRAM_ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
]

# ─────────────────────────────────────────────
#  تنظیمات pipeline
# ─────────────────────────────────────────────
PIPELINE_MAX_ANALYZE_ITEMS  = 20   # حداکثر آیتم برای آنالیز AI در هر اجرا
PIPELINE_PRIORITY_HIGH_SCORE = 7   # امتیاز لازم برای اولویت بالا
PIPELINE_PRIORITY_MED_SCORE  = 4

# ─────────────────────────────────────────────
#  مدل FeedConfig
# ─────────────────────────────────────────────
@dataclass
class FeedConfig:
    name: str
    url: str
    language: str = "fa"
    geo_scope: str = "national"
    weight_boost: float = 1.0
    reliability: str = "B"
    categories: List[str] = field(default_factory=list)
    enabled: bool = True


# ─────────────────────────────────────────────
#  منابع داخلی — رسمی (Tier A)
# ─────────────────────────────────────────────
_FEEDS_OFFICIAL: List[FeedConfig] = [
    FeedConfig(
        name="خبرگزاری مهر — محیط زیست",
        url="https://www.mehrnews.com/rss/tp/64",
        language="fa", geo_scope="national",
        weight_boost=1.5, reliability="A",
        categories=["environment", "pollution", "wildlife"],
    ),
    FeedConfig(
        name="ایرنا — محیط زیست",
        url="https://www.irna.ir/rss/tp/40",
        language="fa", geo_scope="national",
        weight_boost=1.5, reliability="A",
        categories=["environment", "climate", "water"],
    ),
    FeedConfig(
        name="صداوسیما — محیط زیست",
        url="https://www.iribnews.ir/fa/rss/7/39",
        language="fa", geo_scope="national",
        weight_boost=1.4, reliability="A",
        categories=["environment"],
    ),
    FeedConfig(
        name="صداوسیما — آب و انرژی",
        url="https://www.iribnews.ir/fa/rss/6/46",
        language="fa", geo_scope="national",
        weight_boost=1.3, reliability="A",
        categories=["water", "energy"],
    ),
    FeedConfig(
        name="صداوسیما — جامعه و شهری",
        url="https://www.iribnews.ir/fa/rss/7/37",
        language="fa", geo_scope="national",
        weight_boost=1.2, reliability="A",
        categories=["society", "urban", "environment"],
    ),
    FeedConfig(
        name="باشگاه خبرنگاران جوان — محیط زیست",
        url="https://yjc.ir/fa/rss/5/74",
        language="fa", geo_scope="national",
        weight_boost=1.3, reliability="A",
        categories=["environment"],
    ),
]

# ─────────────────────────────────────────────
#  منابع داخلی — رسانه‌ای (Tier B)
# ─────────────────────────────────────────────
_FEEDS_DOMESTIC: List[FeedConfig] = [
    FeedConfig(
        name="ایسنا — همه اخبار",
        url="https://www.isna.ir/rss",
        language="fa", geo_scope="national",
        weight_boost=1.2, reliability="A",
        categories=["environment", "science", "society"],
    ),
    FeedConfig(
        name="خبرآنلاین — محیط زیست",
        url="https://www.khabaronline.ir/rss/tp/44",
        language="fa", geo_scope="national",
        weight_boost=1.1, reliability="B",
        categories=["environment", "society"],
    ),
    FeedConfig(
        name="ایمنا — محیط زیست",
        url="https://www.imna.ir/rss/tp/153",
        language="fa", geo_scope="national",
        weight_boost=1.0, reliability="B",
        categories=["environment", "urban"],
    ),
    FeedConfig(
        name="روزنامه اطلاعات — گردشگری و محیط زیست",
        url="https://www.ettelaat.com/rss/tp/65",
        language="fa", geo_scope="national",
        weight_boost=1.0, reliability="B",
        categories=["environment", "tourism"],
    ),
    FeedConfig(
        name="ایرنا — همه اخبار",
        url="https://www.irna.ir/rss/",
        language="fa", geo_scope="national",
        weight_boost=1.0, reliability="A",
        categories=["general"],
    ),
    FeedConfig(
        name="همشهری آنلاین",
        url="https://www.hamshahrionline.ir/rss",
        language="fa", geo_scope="national",
        weight_boost=0.9, reliability="B",
        categories=["society", "environment"],
    ),
]

# ─────────────────────────────────────────────
#  منابع استانی
# ─────────────────────────────────────────────
_FEEDS_PROVINCIAL: List[FeedConfig] = [
    FeedConfig(
        name="ایمنا — اصفهان",
        url="https://www.imna.ir/rss/tp/153",
        language="fa", geo_scope="provincial",
        weight_boost=1.0, reliability="B",
        categories=["environment", "urban"],
    ),
]

# ─────────────────────────────────────────────
#  منابع بین‌المللی
#  ─ BBC فارسی و DW فارسی (همه اخبار) جایگزین شدند
#    با فیدهای تخصصی محیط‌زیست تایید‌شده
# ─────────────────────────────────────────────
_FEEDS_INTERNATIONAL: List[FeedConfig] = [
    # BBC Persian Science — فقط علم (شامل محیط زیست)
    FeedConfig(
        name="BBC Persian Science",
        url="https://feeds.bbci.co.uk/persian/science/rss.xml",
        language="fa", geo_scope="international",
        weight_boost=1.0, reliability="A",
        categories=["science", "environment"],
    ),
    # BBC English Science & Environment — تایید‌شده اکتبر ۲۰۲۶
    FeedConfig(
        name="BBC Science & Environment",
        url="https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        language="en", geo_scope="international",
        weight_boost=0.9, reliability="A",
        categories=["science", "environment", "climate"],
    ),
    # DW Persian — کاهش وزن، فیلتر کلیدواژه سخت‌گیرانه
    FeedConfig(
        name="DW Persian",
        url="https://rss.dw.com/rdf/rss-per-all",
        language="fa", geo_scope="international",
        weight_boost=0.8, reliability="B",
        categories=["environment", "general"],
    ),
    # UNEP — URL تایید‌شده (نه rss.xml که 404 می‌دهد)
    FeedConfig(
        name="UNEP News",
        url="https://www.unep.org/news-and-stories/rss.xml",
        language="en", geo_scope="international",
        weight_boost=1.1, reliability="A",
        categories=["environment", "climate", "biodiversity"],
    ),
    # UNEP Finance Initiative
    FeedConfig(
        name="UNEP Finance Initiative",
        url="https://www.unepfi.org/feed/",
        language="en", geo_scope="international",
        weight_boost=0.8, reliability="B",
        categories=["environment", "finance", "sustainability"],
    ),
    # EU Commission Environment — تایید‌شده
    FeedConfig(
        name="EU Environment News",
        url="https://environment.ec.europa.eu/node/686/rss_en",
        language="en", geo_scope="international",
        weight_boost=0.9, reliability="A",
        categories=["environment", "policy", "climate"],
    ),
    # Tehran Times Society (شامل اخبار DOE به انگلیسی)
    FeedConfig(
        name="Tehran Times — Society",
        url="https://www.tehrantimes.com/rss/tp/696",
        language="en", geo_scope="national",
        weight_boost=1.0, reliability="B",
        categories=["environment", "society"],
    ),
]

# ─────────────────────────────────────────────
#  منابع غیرفعال (Disabled) — URL نامعتبر
# ─────────────────────────────────────────────
_FEEDS_DISABLED: List[FeedConfig] = [
    FeedConfig(
        name="سازمان محیط زیست — doe.ir",
        url="https://www.doe.ir/portal/home/?news/rss",
        language="fa", geo_scope="national",
        weight_boost=2.0, reliability="A",
        categories=["environment"],
        enabled=False,   # Timeout مداوم
    ),
    FeedConfig(
        name="ien.ir",
        url="https://ien.ir/rss",
        language="fa", geo_scope="national",
        weight_boost=1.0, reliability="B",
        categories=["environment"],
        enabled=False,   # DNS fail
    ),
    FeedConfig(
        name="mohitban.ir",
        url="https://mohitban.ir/feed",
        language="fa", geo_scope="national",
        weight_boost=1.0, reliability="B",
        categories=["environment"],
        enabled=False,   # DNS fail
    ),
    FeedConfig(
        name="خبرگزاری فارس",
        url="https://www.farsnews.ir/rss",
        language="fa", geo_scope="national",
        weight_boost=1.1, reliability="B",
        categories=["general", "environment"],
        enabled=False,   # SSL mismatch — TLS untrusted
    ),
    FeedConfig(
        name="روزنامه خراسان",
        url="https://www.khorasannews.com/rss",
        language="fa", geo_scope="provincial",
        weight_boost=0.9, reliability="B",
        categories=["environment"],
        enabled=False,   # 404
    ),
]


# ─────────────────────────────────────────────
#  لیست نهایی همه فیدهای فعال
# ─────────────────────────────────────────────
def get_all_feeds() -> List[FeedConfig]:
    """همه فیدهای فعال را برمی‌گرداند."""
    all_feeds = (
        _FEEDS_OFFICIAL
        + _FEEDS_DOMESTIC
        + _FEEDS_PROVINCIAL
        + _FEEDS_INTERNATIONAL
    )
    return [f for f in all_feeds if f.enabled]


def get_feeds_by_scope(scope: str) -> List[FeedConfig]:
    """فیدها را بر اساس geo_scope فیلتر می‌کند."""
    return [f for f in get_all_feeds() if f.geo_scope == scope]


# ─────────────────────────────────────────────
#  تأیید تنظیمات بحرانی در زمان import
# ─────────────────────────────────────────────
def validate_config() -> List[str]:
    """لیست تنظیمات ضروری که خالی هستند را برمی‌گرداند."""
    missing = []
    if not GEMINI_API_KEY:
        missing.append("GEMINI_API_KEY")
    if not TELEGRAM_BOT_TOKEN:
        missing.append("TELEGRAM_BOT_TOKEN")
    if not TELEGRAM_CHANNEL_ID:
        missing.append("TELEGRAM_CHANNEL_ID")
    return missing
