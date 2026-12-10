# src/config.py
# ECO Intelligence v5.1 — تنها منبع ثابت‌های سیستم

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ══════════════════════════════════════════════════════
#  ۱. مسیرهای پایه
# ══════════════════════════════════════════════════════
BASE_DIR   = Path(__file__).resolve().parent.parent
DATA_DIR   = BASE_DIR / "data"
ASSETS_DIR = BASE_DIR / "assets"
LOGS_DIR   = BASE_DIR / "logs"

# ══════════════════════════════════════════════════════
#  ۲. فایل‌های داده
# ══════════════════════════════════════════════════════
NEWS_FILE           = DATA_DIR / "news.json"
RUN_STATS_FILE      = DATA_DIR / "run_stats.json"
SEEN_UIDS_FILE      = DATA_DIR / "seen_uids.json"
USAGE_FILE          = DATA_DIR / "usage.json"
SOURCE_HEALTH_FILE  = DATA_DIR / "source_health.json"
TOPIC_CLUSTERS_FILE = DATA_DIR / "topic_clusters.json"
ALERT_STATE_FILE    = DATA_DIR / "alert_state.json"
ARCHIVE_INDEX_FILE  = DATA_DIR / "archive_index.json"

# ══════════════════════════════════════════════════════
#  ۳. پوشه‌های گزارش
# ══════════════════════════════════════════════════════
REPORTS_DIR         = DATA_DIR / "reports"
MORNING_REPORTS_DIR = REPORTS_DIR / "morning"
EVENING_REPORTS_DIR = REPORTS_DIR / "evening"

# ══════════════════════════════════════════════════════
#  ۴. فونت و لوگو
# ══════════════════════════════════════════════════════
FONT_REGULAR = ASSETS_DIR / "Vazirmatn-Regular.ttf"
FONT_BOLD    = ASSETS_DIR / "Vazirmatn-Bold.ttf"
LOGO_PATH    = ASSETS_DIR / "logo.png"

# ══════════════════════════════════════════════════════
#  ۵. فایل‌های لاگ
# ══════════════════════════════════════════════════════
PIPELINE_LOG_FILE = LOGS_DIR / "agent.log"
REPORTS_LOG_FILE  = LOGS_DIR / "reports.log"

# ══════════════════════════════════════════════════════
#  ۶. اعتبارنامه‌ها
# ══════════════════════════════════════════════════════
GEMINI_API_KEY      = os.environ.get("GEMINI_API_KEY", "")
TELEGRAM_BOT_TOKEN  = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHANNEL_ID = os.environ.get("TELEGRAM_CHANNEL_ID", "")
TELEGRAM_TOPIC_ID   = os.environ.get("TELEGRAM_TOPIC_ID", "")

_raw_admins = os.environ.get("TELEGRAM_ADMIN_IDS", "")
TELEGRAM_ADMIN_IDS: list[int] = [
    int(x.strip()) for x in _raw_admins.split(",") if x.strip().isdigit()
]

# ══════════════════════════════════════════════════════
#  ۷. تنظیمات تلگرام
# ══════════════════════════════════════════════════════
TELEGRAM_API_BASE     = "https://api.telegram.org/bot"
TELEGRAM_TIMEOUT      = 30
TELEGRAM_MAX_RETRIES  = 3
TELEGRAM_RETRY_DELAY  = 5
TELEGRAM_MAX_TEXT_LEN = 4096

# ══════════════════════════════════════════════════════
#  ۸. تنظیمات هوش مصنوعی
# ══════════════════════════════════════════════════════
AI_MODEL             = "gemini-1.5-flash"
AI_TEMPERATURE       = 0.3
AI_MAX_OUTPUT_TOKENS = 1024

DAILY_TOKEN_BUDGET  = 500_000
HOURLY_TOKEN_BUDGET = 50_000
MIN_TOKENS_PER_RUN  = 2_000

# ══════════════════════════════════════════════════════
#  ۹. تنظیمات HTTP و شبکه‌های RSS
# ══════════════════════════════════════════════════════
FEED_TIMEOUT_SECONDS = 15
MAX_ITEMS_PER_FEED   = 50
MAX_NEWS_ITEMS       = 5_000

USER_AGENT = "Mozilla/5.0 (compatible; ECOIntelligence/5.1)"
HTTP_HEADERS: dict = {
    "User-Agent": USER_AGENT,
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
    "Accept-Language": "fa,en;q=0.9",
}

MAX_ANALYZE_PER_RUN  = 30
MAX_SEND_PER_RUN     = 10
MIN_PRIORITY_TO_SEND = "medium"
SEND_RATE_LIMIT_MAX  = 5

# ══════════════════════════════════════════════════════
#  ۱۰. کلیدواژه‌های فیلترینگ اخبار
# ══════════════════════════════════════════════════════
MIN_KEYWORD_SCORE = 1

KEYWORDS_FA: list[str] = [
    "محیط زیست", "محیط‌زیست", "آلودگی", "آلودگی هوا", "آلودگی آب",
    "جنگل", "جنگل‌زدایی", "بیابان‌زایی", "فرسایش خاک", "دریاچه ارومیه",
    "تالاب", "خشکسالی", "ریزگرد", "تغییر اقلیم", "انرژی تجدیدپذیر",
    "پسماند", "بازیافت", "حیات وحش", "سازمان محیط زیست", "تنوع زیستی",
    "فاضلاب", "آتش‌سوزی جنگل", "ایران", "تهران", "اصفهان", "خوزستان",
]

KEYWORDS_EN: list[str] = [
    "environment", "environmental", "pollution", "air quality",
    "climate change", "global warming", "carbon emission",
    "renewable energy", "solar", "wind energy", "biodiversity",
    "wildlife", "drought", "flood", "waste", "recycling", "plastic",
]

FEEDS_FA: list[dict] = [
    {"name": "خبرگزاری مهر — محیط زیست", "url": "https://www.mehrnews.com/rss/tp/64", "lang": "fa"},
    {"name": "ایرنا — محیط زیست", "url": "https://www.irna.ir/rss/tp/40", "lang": "fa"},
    {"name": "صداوسیما — محیط زیست", "url": "https://www.iribnews.ir/fa/rss/7/39", "lang": "fa"},
    {"name": "خبرآنلاین — محیط زیست", "url": "https://www.khabaronline.ir/rss/tp/44", "lang": "fa"},
    {"name": "ایمنا — محیط زیست", "url": "https://www.imna.ir/rss/tp/153", "lang": "fa"},
]

FEEDS_EN: list[dict] = [
    {"name": "BBC Science & Environment", "url": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "lang": "en"},
    {"name": "UNEP News", "url": "https://www.unep.org/news-and-stories/rss.xml", "lang": "en"},
]

def get_all_feeds() -> list[dict]:
    return FEEDS_FA + FEEDS_EN

# ══════════════════════════════════════════════════════
#  ۱۱. گزارش مدیریتی
# ══════════════════════════════════════════════════════
REPORT_MORNING_HOUR = 6
REPORT_EVENING_HOUR = 18
REPORT_NEWS_WINDOW_HOURS = 12
REPORT_TOP_NEWS_COUNT    = 5
REPORT_MAX_TOPICS        = 10

ORGANIZATION_NAME    = "سازمان حفاظت محیط زیست ایران"
REPORT_AUTHOR        = "سامانه پایش هوشمند رسانه‌ای ECO Intelligence"
REPORT_VERSION       = "5.1.0"
TIMEZONE_TEHRAN     = "Asia/Tehran"

# ══════════════════════════════════════════════════════
#  ۱۲. سلامت منابع و سیستم هشدارها
# ══════════════════════════════════════════════════════
SOURCE_HEALTH_WINDOW  = 24
SOURCE_FAIL_THRESHOLD = 0.5

ALERT_COOLDOWN_MINUTES = 60
ALERT_CRITICAL_KEYWORDS: list[str] = [
    "بحران", "فاجعه", "آلودگی شدید", "اضطرار زیست‌محیطی",
    "مرگ", "کشته", "انفجار", "نشت نفت", "آتش‌سوزی بزرگ",
    "سیل بزرگ", "زلزله", "خشکسالی شدید",
    "crisis", "disaster", "emergency", "catastrophe",
    "oil spill", "massive fire", "severe drought",
]
