# src/config.py
# ECO Intelligence v5.1 — تمام ثابت‌های سیستم
# همه فایل‌های دیگر باید از اینجا import کنند — بدون تعریف موازی

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ══════════════════════════════════════════════════════
#  ۱. مسیرها
# ══════════════════════════════════════════════════════

BASE_DIR   = Path(__file__).resolve().parent.parent
DATA_DIR   = BASE_DIR / "data"
ASSETS_DIR = BASE_DIR / "assets"
LOGS_DIR   = BASE_DIR / "logs"

# فایل‌های اصلی داده
NEWS_FILE            = DATA_DIR / "news.json"
RUN_STATS_FILE       = DATA_DIR / "run_stats.json"
SEEN_UIDS_FILE       = DATA_DIR / "seen_uids.json"
USAGE_FILE           = DATA_DIR / "usage.json"
SOURCE_HEALTH_FILE   = DATA_DIR / "source_health.json"
TOPIC_CLUSTERS_FILE  = DATA_DIR / "topic_clusters.json"
ALERT_STATE_FILE     = DATA_DIR / "alert_state.json"
ARCHIVE_INDEX_FILE   = DATA_DIR / "archive_index.json"

# پوشه گزارش‌ها
REPORTS_DIR         = DATA_DIR / "reports"
MORNING_REPORTS_DIR = REPORTS_DIR / "morning"
EVENING_REPORTS_DIR = REPORTS_DIR / "evening"

# فونت‌ها و لوگو
FONT_REGULAR = ASSETS_DIR / "Vazirmatn-Regular.ttf"
FONT_BOLD    = ASSETS_DIR / "Vazirmatn-Bold.ttf"
LOGO_PATH    = ASSETS_DIR / "logo.png"

# لاگ‌ها
PIPELINE_LOG_FILE = LOGS_DIR / "agent.log"
REPORTS_LOG_FILE  = LOGS_DIR / "reports.log"

# ══════════════════════════════════════════════════════
#  ۲. اعتبارنامه‌ها (از Environment Variables)
# ══════════════════════════════════════════════════════

GEMINI_API_KEY      = os.environ.get("GEMINI_API_KEY", "")
TELEGRAM_BOT_TOKEN  = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHANNEL_ID = os.environ.get("TELEGRAM_CHANNEL_ID", "")
TELEGRAM_TOPIC_ID   = os.environ.get("TELEGRAM_TOPIC_ID", "")

_admin_raw          = os.environ.get("TELEGRAM_ADMIN_IDS", "")
TELEGRAM_ADMIN_IDS: list[int] = [
    int(x.strip()) for x in _admin_raw.split(",") if x.strip().isdigit()
]

# ══════════════════════════════════════════════════════
#  ۳. مدل هوش مصنوعی
# ══════════════════════════════════════════════════════

AI_MODEL             = "gemini-1.5-flash"   # gemini-2.0-flash روی v1 → 404
AI_TEMPERATURE       = 0.3
AI_MAX_OUTPUT_TOKENS = 1024

# ══════════════════════════════════════════════════════
#  ۴. محدودیت توکن روزانه / ساعتی
# ══════════════════════════════════════════════════════

DAILY_TOKEN_BUDGET  = 500_000
HOURLY_TOKEN_BUDGET = 50_000
MIN_TOKENS_PER_RUN  = 2_000

# ══════════════════════════════════════════════════════
#  ۵. Pipeline — جمع‌آوری و پردازش
# ══════════════════════════════════════════════════════

FEED_TIMEOUT_SECONDS = 15
MAX_ITEMS_PER_FEED   = 50
MAX_NEWS_ITEMS       = 5_000
MAX_ANALYZE_PER_RUN  = 30
MAX_SEND_PER_RUN     = 10
MIN_PRIORITY_TO_SEND = "medium"
SEND_RATE_LIMIT_MAX  = 5

# ══════════════════════════════════════════════════════
#  ۶. HTTP / Collector
# ══════════════════════════════════════════════════════

USER_AGENT = (
    "Mozilla/5.0 (compatible; ECOIntelligence/5.1; "
    "+https://github.com/iran-env-news-bot)"
)

HTTP_HEADERS: dict = {
    "User-Agent":      USER_AGENT,
    "Accept":          "application/rss+xml, application/xml, text/xml, */*",
    "Accept-Language": "fa,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection":      "keep-alive",
}

HTTP_TIMEOUT         = FEED_TIMEOUT_SECONDS   # alias ساده
HTTP_MAX_RETRIES     = 2
HTTP_RETRY_BACKOFF   = 2.0                    # ضریب تأخیر بین retry ها (ثانیه)

# ══════════════════════════════════════════════════════
#  ۷. فیلتر کلیدواژه
# ══════════════════════════════════════════════════════

MIN_KEYWORD_SCORE = 1

KEYWORDS_FA: list[str] = [
    "محیط زیست", "محیط‌زیست", "آلودگی", "آلودگی هوا", "آلودگی آب",
    "جنگل", "جنگل‌زدایی", "بیابان‌زایی", "بیابان‌زدایی", "فرسایش خاک",
    "دریاچه", "دریاچه ارومیه", "تالاب", "رودخانه", "سیل", "خشکسالی",
    "گرد و غبار", "ریزگرد", "گرمایش زمین", "تغییر اقلیم", "اقلیم",
    "انرژی تجدیدپذیر", "انرژی خورشیدی", "انرژی بادی", "پنل خورشیدی",
    "پسماند", "زباله", "بازیافت", "پلاستیک", "آب", "منابع آبی",
    "حفاظت", "حیات وحش", "گونه در معرض خطر", "پارک ملی", "منطقه حفاظت‌شده",
    "سازمان محیط زیست", "سازمان حفاظت محیط زیست", "دوی محیط زیست",
    "آب‌وهوا", "اکوسیستم", "تنوع زیستی", "زیست‌محیطی",
    "کربن", "انتشار کربن", "گازهای گلخانه‌ای", "پروتکل کیوتو",
    "توسعه پایدار", "سبز", "کشاورزی پایدار", "آبیاری",
    "مه‌دود", "دود", "صنعت", "معدن", "نفت", "پالایشگاه",
    "فاضلاب", "تصفیه‌خانه", "آب زیرزمینی", "سفره آب",
    "زلزله", "بهمن", "آتش‌سوزی جنگل", "سوختن جنگل",
    "ایران", "تهران", "اصفهان", "مشهد", "خوزستان", "سیستان",
    "دریای خزر", "خلیج فارس", "دریای عمان",
]

KEYWORDS_EN: list[str] = [
    "environment", "environmental", "pollution", "air quality",
    "climate change", "climate crisis", "global warming", "greenhouse gas",
    "carbon", "carbon emission", "carbon neutral", "net zero",
    "renewable energy", "solar", "wind energy", "clean energy",
    "deforestation", "biodiversity", "ecosystem", "wildlife",
    "water", "drought", "flood", "desertification",
    "waste", "recycling", "plastic", "sustainability", "sustainable",
    "Iran", "Persian Gulf", "Caspian Sea", "UNEP", "COP",
    "endangered species", "national park", "protected area",
    "dust storm", "wetland", "lake Urmia", "Urmia",
]

# ══════════════════════════════════════════════════════
#  ۸. منابع خبری
# ══════════════════════════════════════════════════════

FEEDS_FA: list[dict] = [
    {
        "name": "خبرگزاری مهر — محیط زیست",
        "url":  "https://www.mehrnews.com/rss/tp/64",
        "lang": "fa",
    },
    {
        "name": "ایرنا — محیط زیست",
        "url":  "https://www.irna.ir/rss/tp/40",
        "lang": "fa",
    },
    {
        "name": "صداوسیما — محیط زیست",
        "url":  "https://www.iribnews.ir/fa/rss/7/39",
        "lang": "fa",
    },
    {
        "name": "صداوسیما — آب و انرژی",
        "url":  "https://www.iribnews.ir/fa/rss/6/46",
        "lang": "fa",
    },
    {
        "name": "صداوسیما — جامعه و شهری",
        "url":  "https://www.iribnews.ir/fa/rss/7/37",
        "lang": "fa",
    },
    {
        "name": "باشگاه خبرنگاران جوان — محیط زیست",
        "url":  "https://www.yjc.ir/fa/rss/5/74",
        "lang": "fa",
    },
    {
        "name": "ایسنا — همه اخبار",
        "url":  "https://www.isna.ir/rss",
        "lang": "fa",
    },
    {
        "name": "خبرآنلاین — محیط زیست",
        "url":  "https://www.khabaronline.ir/rss/tp/44",
        "lang": "fa",
    },
    {
        "name": "ایمنا — محیط زیست",
        "url":  "https://www.imna.ir/rss/tp/153",
        "lang": "fa",
    },
    {
        "name": "روزنامه اطلاعات — گردشگری و محیط زی",
        "url":  "https://www.ettelaat.com/rss/tp/65",
        "lang": "fa",
    },
    {
        "name": "ایرنا — همه اخبار",
        "url":  "https://www.irna.ir/rss",
        "lang": "fa",
    },
    {
        "name": "همشهری آنلاین",
        "url":  "https://www.hamshahrionline.ir/rss",
        "lang": "fa",
    },
    {
        "name": "ایمنا — اصفهان",
        "url":  "https://www.imna.ir/rss/tp/1",
        "lang": "fa",
    },
]

FEEDS_EN: list[dict] = [
    {
        "name": "BBC Persian Science",
        "url":  "https://feeds.bbci.co.uk/persian/science/rss.xml",
        "lang": "fa",
    },
    {
        "name": "BBC Science & Environment",
        "url":  "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        "lang": "en",
    },
    {
        "name": "DW Persian",
        "url":  "https://rss.dw.com/rdf/rss-per-all",
        "lang": "fa",
    },
    {
        "name": "UNEP News",
        "url":  "https://www.unep.org/news-and-stories/rss.xml",
        "lang": "en",
    },
    {
        "name": "UNEP Finance Initiative",
        "url":  "https://www.unepfi.org/feed/",
        "lang": "en",
    },
    {
        "name": "EU Environment News",
        "url":  "https://environment.ec.europa.eu/node/686/rss_en",
        "lang": "en",
    },
    {
        "name": "Tehran Times — Society",
        "url":  "https://www.tehrantimes.com/rss/tp/696",
        "lang": "en",
    },
]


def get_all_feeds() -> list[dict]:
    """همه منابع فعال را برمی‌گرداند."""
    return FEEDS_FA + FEEDS_EN


# ══════════════════════════════════════════════════════
#  ۹. تلگرام
# ══════════════════════════════════════════════════════

TELEGRAM_API_BASE     = "https://api.telegram.org/bot"
TELEGRAM_TIMEOUT      = 30
TELEGRAM_MAX_RETRIES  = 3
TELEGRAM_RETRY_DELAY  = 5
TELEGRAM_MAX_TEXT_LEN = 4096

# ══════════════════════════════════════════════════════
#  ۱۰. گزارش مدیریتی
# ══════════════════════════════════════════════════════

REPORT_MORNING_HOUR_TEHRAN = 6
REPORT_EVENING_HOUR_TEHRAN = 18
REPORT_NEWS_WINDOW_HOURS   = 12
REPORT_TOP_NEWS_COUNT      = 5
REPORT_MAX_TOPICS          = 10

ORGANIZATION_NAME    = "سازمان حفاظت محیط زیست ایران"
ORGANIZATION_NAME_EN = "Iran Department of Environment"
REPORT_AUTHOR        = "سامانه پایش هوشمند رسانه‌ای ECO Intelligence"
REPORT_VERSION       = "5.1.0"

# ══════════════════════════════════════════════════════
#  ۱۱. سلامت منابع
# ══════════════════════════════════════════════════════

SOURCE_HEALTH_WINDOW  = 24
SOURCE_FAIL_THRESHOLD = 0.5

# ══════════════════════════════════════════════════════
#  ۱۲. هشدارها
# ══════════════════════════════════════════════════════

ALERT_COOLDOWN_MINUTES       = 60
ALERT_CRITICAL_KEYWORDS: list[str] = [
    "بحران", "فاجعه", "آلودگی شدید", "اضطرار زیست‌محیطی",
    "مرگ", "کشته", "انفجار", "نشت نفت", "آتش‌سوزی بزرگ",
    "سیل بزرگ", "زلزله", "خشکسالی شدید",
    "crisis", "disaster", "emergency", "catastrophe",
    "oil spill", "massive fire", "severe drought",
]

# ══════════════════════════════════════════════════════
#  ۱۳. موضوعات از پیش‌تعریف‌شده
# ══════════════════════════════════════════════════════

PREDEFINED_TOPICS: list[dict] = [
    {
        "id":       "air_pollution",
        "label_fa": "آلودگی هوا",
        "label_en": "Air Pollution",
        "keywords": [
            "آلودگی هوا", "ذرات معلق", "PM2.5", "PM10", "مه‌دود",
            "air pollution", "smog", "particulate matter",
        ],
    },
    {
        "id":       "water",
        "label_fa": "آب و منابع آبی",
        "label_en": "Water Resources",
        "keywords": [
            "آب", "دریاچه", "رودخانه", "تالاب", "خشکسالی", "سیل",
            "water", "lake", "river", "wetland", "drought", "flood",
        ],
    },
    {
        "id":       "climate_change",
        "label_fa": "تغییر اقلیم",
        "label_en": "Climate Change",
        "keywords": [
            "تغییر اقلیم", "گرمایش زمین", "گازهای گلخانه‌ای",
            "climate change", "global warming", "greenhouse gas", "COP",
        ],
    },
    {
        "id":       "renewable_energy",
        "label_fa": "انرژی تجدیدپذیر",
        "label_en": "Renewable Energy",
        "keywords": [
            "انرژی تجدیدپذیر", "خورشیدی", "بادی", "انرژی پاک",
            "renewable energy", "solar", "wind", "clean energy",
        ],
    },
    {
        "id":       "waste",
        "label_fa": "پسماند و بازیافت",
        "label_en": "Waste & Recycling",
        "keywords": [
            "پسماند", "زباله", "بازیافت", "پلاستیک",
            "waste", "recycling", "plastic", "landfill",
        ],
    },
    {
        "id":       "biodiversity",
        "label_fa": "تنوع زیستی",
        "label_en": "Biodiversity",
        "keywords": [
            "تنوع زیستی", "حیات وحش", "گونه در معرض خطر", "جنگل",
            "biodiversity", "wildlife", "endangered", "forest", "deforestation",
        ],
    },
    {
        "id":       "dust_storm",
        "label_fa": "گرد و غبار",
        "label_en": "Dust Storm",
        "keywords": [
            "گرد و غبار", "ریزگرد", "طوفان گرد", "بیابان‌زایی",
            "dust storm", "sand storm", "desertification",
        ],
    },
    {
        "id":       "urmia_lake",
        "label_fa": "دریاچه ارومیه",
        "label_en": "Lake Urmia",
        "keywords": ["دریاچه ارومیه", "ارومیه", "Lake Urmia", "Urmia"],
    },
    {
        "id":       "pollution_industrial",
        "label_fa": "آلودگی صنعتی",
        "label_en": "Industrial Pollution",
        "keywords": [
            "آلودگی صنعتی", "پالایشگاه", "معدن", "نفت", "فاضلاب",
            "industrial pollution", "refinery", "mining", "oil", "wastewater",
        ],
    },
    {
        "id":       "sustainability",
        "label_fa": "توسعه پایدار",
        "label_en": "Sustainability",
        "keywords": [
            "توسعه پایدار", "سبز", "اقتصاد سبز", "کشاورزی پایدار",
            "sustainability", "sustainable development", "green economy",
        ],
    },
]

# ══════════════════════════════════════════════════════
#  ۱۴. آرشیو
# ══════════════════════════════════════════════════════

ARCHIVE_MAX_REPORTS = 90

# ══════════════════════════════════════════════════════
#  ۱۵. Timezone
# ══════════════════════════════════════════════════════

TIMEZONE_TEHRAN = "Asia/Tehran"

# ══════════════════════════════════════════════════════
#  ۱۶. Alias های سازگاری با سایر ماژول‌ها
#  هر ماژول هر نامی که بخواهد اینجا پیدا می‌کند
# ══════════════════════════════════════════════════════

# ── logging_setup.py ──────────────────────────────────
AGENT_LOG_FILE              = PIPELINE_LOG_FILE

# ── usage.py ─────────────────────────────────────────
AI_DAILY_TOKEN_BUDGET       = DAILY_TOKEN_BUDGET
AI_HOURLY_TOKEN_BUDGET      = HOURLY_TOKEN_BUDGET
AI_MIN_TOKENS_PER_RUN       = MIN_TOKENS_PER_RUN

# ── collector.py ─────────────────────────────────────
FEED_MAX_ITEMS_PER_RUN      = MAX_ITEMS_PER_FEED
FEED_REQUEST_TIMEOUT        = FEED_TIMEOUT_SECONDS
# USER_AGENT بالاتر در بخش ۶ تعریف شده — اینجا alias نیست، اصلی است

# ── filter.py ────────────────────────────────────────
KEYWORD_MIN_SCORE           = MIN_KEYWORD_SCORE

# ── analyzer.py ──────────────────────────────────────
MAX_ITEMS_TO_ANALYZE        = MAX_ANALYZE_PER_RUN

# ── sender.py ────────────────────────────────────────
MAX_ITEMS_TO_SEND           = MAX_SEND_PER_RUN
MIN_SEND_PRIORITY           = MIN_PRIORITY_TO_SEND

# ── archive.py ───────────────────────────────────────
MORNING_DIR                 = MORNING_REPORTS_DIR
EVENING_DIR                 = EVENING_REPORTS_DIR
MAX_ARCHIVE_REPORTS         = ARCHIVE_MAX_REPORTS

# ── alerts.py ────────────────────────────────────────
ALERT_STATE_PATH            = ALERT_STATE_FILE
ALERT_COOLDOWN              = ALERT_COOLDOWN_MINUTES
CRITICAL_KEYWORDS           = ALERT_CRITICAL_KEYWORDS

# ── source_health.py ─────────────────────────────────
SOURCE_HEALTH_PATH          = SOURCE_HEALTH_FILE
HEALTH_WINDOW               = SOURCE_HEALTH_WINDOW
HEALTH_FAIL_THRESHOLD       = SOURCE_FAIL_THRESHOLD

# ── topic_tracker.py ─────────────────────────────────
TOPIC_CLUSTERS_PATH         = TOPIC_CLUSTERS_FILE
TOPICS                      = PREDEFINED_TOPICS

# ── report_builder.py ────────────────────────────────
REPORT_ORG_NAME             = ORGANIZATION_NAME
REPORT_ORG_NAME_EN          = ORGANIZATION_NAME_EN
ORG_NAME                    = ORGANIZATION_NAME
ORG_NAME_EN                 = ORGANIZATION_NAME_EN
TOP_NEWS_COUNT              = REPORT_TOP_NEWS_COUNT
NEWS_WINDOW_HOURS           = REPORT_NEWS_WINDOW_HOURS
MAX_TOPICS                  = REPORT_MAX_TOPICS
MORNING_HOUR                = REPORT_MORNING_HOUR_TEHRAN
EVENING_HOUR                = REPORT_EVENING_HOUR_TEHRAN

# ── pdf_generator.py / word_generator.py ─────────────
FONT_PATH_REGULAR           = FONT_REGULAR
FONT_PATH_BOLD              = FONT_BOLD

# ── admin_bot.py ─────────────────────────────────────
BOT_TOKEN                   = TELEGRAM_BOT_TOKEN
CHANNEL_ID                  = TELEGRAM_CHANNEL_ID
TOPIC_ID                    = TELEGRAM_TOPIC_ID
ADMIN_IDS                   = TELEGRAM_ADMIN_IDS

# ── sender.py / admin_bot.py (Telegram API) ──────────
TG_API_BASE                 = TELEGRAM_API_BASE
TG_TIMEOUT                  = TELEGRAM_TIMEOUT
TG_MAX_RETRIES              = TELEGRAM_MAX_RETRIES
TG_RETRY_DELAY              = TELEGRAM_RETRY_DELAY
TG_MAX_TEXT_LEN             = TELEGRAM_MAX_TEXT_LEN

# ── عمومی ────────────────────────────────────────────
ARCHIVE_INDEX_PATH          = ARCHIVE_INDEX_FILE
HTTP_HEADERS_DEFAULT        = HTTP_HEADERS
