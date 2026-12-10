# src/config.py
# ECO Intelligence v6.0 — تنها منبع ثابت‌ها و پیکربندی سامانه
# قانون: هیچ فایل دیگری ثابت تعریف نمی‌کند و هیچ کلید محرمانه‌ای در کد قرار نمی‌گیرد

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List

from dotenv import load_dotenv

load_dotenv()

# ══════════════════════════════════════════════════════
#  ۱. مسیرهای پایه
# ══════════════════════════════════════════════════════

BASE_DIR   = Path(__file__).resolve().parent.parent
DATA_DIR   = BASE_DIR / "data"
ASSETS_DIR = BASE_DIR / "assets"
LOGS_DIR   = BASE_DIR / "logs"
TEMP_DIR   = DATA_DIR / "temp"

# ══════════════════════════════════════════════════════
#  ۲. پایگاه داده و فایل‌های داده (معماری هیبریدی SQLite + JSON)
# ══════════════════════════════════════════════════════

DATABASE_FILE       = DATA_DIR / "eco_intelligence.db"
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
#  ۶. اعتبارنامه‌ها (فقط از متغیرهای محیطی / GitHub Secrets)
# ══════════════════════════════════════════════════════

GEMINI_API_KEY      = os.environ.get("GEMINI_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN  = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHANNEL_ID = os.environ.get("TELEGRAM_CHANNEL_ID", "").strip()
TELEGRAM_TOPIC_ID   = os.environ.get("TELEGRAM_TOPIC_ID", "").strip()

_raw_admins = os.environ.get("TELEGRAM_ADMIN_IDS", "")
TELEGRAM_ADMIN_IDS: List[int] = [
    int(x.strip()) for x in _raw_admins.split(",") if x.strip().lstrip("-").isdigit()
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
#  ۸. مدل هوش مصنوعی (سازگار با آخرین نسل Gemini و دارای زنجیره جایگزین)
# ══════════════════════════════════════════════════════

AI_MODEL = os.environ.get("AI_MODEL", "gemini-2.5-flash").strip()
AI_FALLBACK_MODELS: List[str] = [
    AI_MODEL,
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-1.5-flash",
]
AI_TEMPERATURE       = 0.2
AI_MAX_OUTPUT_TOKENS = 1024

# ══════════════════════════════════════════════════════
#  ۹. بودجه توکن هوش مصنوعی
# ══════════════════════════════════════════════════════

DAILY_TOKEN_BUDGET  = int(os.environ.get("DAILY_TOKEN_BUDGET", "500000"))
HOURLY_TOKEN_BUDGET = int(os.environ.get("HOURLY_TOKEN_BUDGET", "50000"))
MIN_TOKENS_PER_RUN  = 2_000

# ══════════════════════════════════════════════════════
#  ۱۰. HTTP، امنیت شبکه و جمع‌آوری
# ══════════════════════════════════════════════════════

FEED_TIMEOUT_SECONDS = 15
MAX_FEED_BYTES       = 5 * 1024 * 1024  # حداکثر ۵ مگابایت برای جلوگیری از DoS
MAX_ITEMS_PER_FEED   = 50
MAX_NEWS_ITEMS       = 5_000

USER_AGENT = (
    "Mozilla/5.0 (compatible; ECOIntelligence/6.0; "
    "+https://github.com/eco-intelligence-iran)"
)
HTTP_HEADERS: Dict[str, str] = {
    "User-Agent":      USER_AGENT,
    "Accept":          "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    "Accept-Language": "fa,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Connection":      "keep-alive",
}

# ══════════════════════════════════════════════════════
#  ۱۱. تنظیمات خط لوله (Pipeline)، تشابه و ارسال
# ══════════════════════════════════════════════════════

MAX_ANALYZE_PER_RUN  = 30
MAX_SEND_PER_RUN     = 10
MIN_PRIORITY_TO_SEND = "medium"
SEND_RATE_LIMIT_MAX  = 5
SIMILARITY_THRESHOLD = 0.72  # آستانه تشابه عنوان برای حذف اخبار تکراری بازنشری

PRIORITY_WEIGHTS: Dict[str, int] = {
    "critical": 4,
    "high":     3,
    "medium":   2,
    "low":      1,
}

# ══════════════════════════════════════════════════════
#  ۱۲. فیلتر کلیدواژه و تشخیص تبلیغات
# ══════════════════════════════════════════════════════

MIN_KEYWORD_SCORE = 1

KEYWORDS_FA: List[str] = [
    "محیط زیست", "محیط‌زیست", "آلودگی", "آلودگی هوا", "آلودگی آب", "آلودگی خاک",
    "جنگل", "جنگل‌زدایی", "بیابان‌زایی", "بیابان‌زدایی", "فرسایش خاک", "منابع طبیعی",
    "دریاچه", "دریاچه ارومیه", "تالاب", "رودخانه", "سیل", "خشکسالی", "حقابه",
    "گرد و غبار", "ریزگرد", "گرمایش زمین", "تغییر اقلیم", "تغییرات اقلیمی", "اقلیم",
    "انرژی تجدیدپذیر", "انرژی خورشیدی", "انرژی بادی", "پنل خورشیدی", "انرژی پاک",
    "پسماند", "زباله", "بازیافت", "پلاستیک", "آب", "منابع آبی", "کم‌آبی", "فرونشست",
    "حفاظت", "حیات وحش", "حیات‌وحش", "گونه در معرض خطر", "پارک ملی", "منطقه حفاظت‌شده",
    "شکار غیرمجاز", "محیط‌بان", "محیط‌بانی", "یوزپلنگ", "پلنگ ایرانی",
    "سازمان محیط زیست", "سازمان حفاظت محیط زیست",
    "آب‌وهوا", "اکوسیستم", "تنوع زیستی", "زیست‌محیطی", "بوم‌سازگان",
    "کربن", "انتشار کربن", "گازهای گلخانه‌ای", "مازوت", "سوخت مازوت", "وارونگی دما",
    "توسعه پایدار", "اقتصاد سبز", "فناوری سبز", "کشاورزی پایدار", "آبیاری",
    "مه‌دود", "دود", "صنعت", "معدن", "نفت", "پالایشگاه", "آلایندگی", "صنایع آلاینده",
    "فاضلاب", "تصفیه‌خانه", "آب زیرزمینی", "سفره آب", "آبخوان",
    "زلزله", "بهمن", "آتش‌سوزی جنگل", "حریق جنگل", "مرتع",
    "ایران", "تهران", "اصفهان", "مشهد", "خوزستان", "سیستان", "اهواز", "اراک",
    "دریای خزر", "خلیج فارس", "دریای عمان", "مرجان", "مهاجرت پرندگان",
]

KEYWORDS_EN: List[str] = [
    "environment", "environmental", "pollution", "air quality", "soil pollution",
    "climate change", "climate crisis", "global warming", "greenhouse gas",
    "carbon", "carbon emission", "carbon neutral", "net zero", "methane",
    "renewable energy", "solar", "wind energy", "clean energy", "green technology",
    "deforestation", "biodiversity", "ecosystem", "wildlife", "conservation",
    "water", "drought", "flood", "desertification", "subsidence", "groundwater",
    "waste", "recycling", "plastic", "sustainability", "sustainable", "green economy",
    "Iran", "Persian Gulf", "Caspian Sea", "UNEP", "COP", "Paris Agreement",
    "endangered species", "national park", "protected area", "marine environment",
    "dust storm", "wetland", "lake Urmia", "Urmia", "poaching", "forest fire",
]

SPAM_KEYWORDS: List[str] = [
    "آگهی تبلیغاتی", "رپورتاژ آگهی", "کد تخفیف", "خرید اقساطی", "فروش ویژه",
    "ثبت نام لاتاری", "قیمت تور", "پیش فروش آپارتمان", "sponsored", "advertisement",
]

# ══════════════════════════════════════════════════════
#  ۱۳. منابع خبری (۲۰ فید معتبر داخلی و بین‌المللی)
# ══════════════════════════════════════════════════════

FEEDS_FA: List[dict] = [
    {"name": "خبرگزاری مهر — محیط زیست",
     "url": "https://www.mehrnews.com/rss/tp/64", "lang": "fa"},
    {"name": "ایرنا — محیط زیست",
     "url": "https://www.irna.ir/rss/tp/40", "lang": "fa"},
    {"name": "صداوسیما — محیط زیست",
     "url": "https://www.iribnews.ir/fa/rss/7/39", "lang": "fa"},
    {"name": "صداوسیما — آب و انرژی",
     "url": "https://www.iribnews.ir/fa/rss/6/46", "lang": "fa"},
    {"name": "صداوسیما — جامعه و شهری",
     "url": "https://www.iribnews.ir/fa/rss/7/37", "lang": "fa"},
    {"name": "باشگاه خبرنگاران جوان — محیط زیست",
     "url": "https://www.yjc.ir/fa/rss/5/74", "lang": "fa"},
    {"name": "ایسنا — همه اخبار",
     "url": "https://www.isna.ir/rss", "lang": "fa"},
    {"name": "خبرآنلاین — محیط زیست",
     "url": "https://www.khabaronline.ir/rss/tp/44", "lang": "fa"},
    {"name": "ایمنا — محیط زیست",
     "url": "https://www.imna.ir/rss/tp/153", "lang": "fa"},
    {"name": "روزنامه اطلاعات — محیط زیست",
     "url": "https://www.ettelaat.com/rss/tp/65", "lang": "fa"},
    {"name": "ایرنا — همه اخبار",
     "url": "https://www.irna.ir/rss", "lang": "fa"},
    {"name": "همشهری آنلاین",
     "url": "https://www.hamshahrionline.ir/rss", "lang": "fa"},
    {"name": "ایمنا — اصفهان",
     "url": "https://www.imna.ir/rss/tp/1", "lang": "fa"},
]

FEEDS_EN: List[dict] = [
    {"name": "BBC Persian Science",
     "url": "https://feeds.bbci.co.uk/persian/science/rss.xml", "lang": "fa"},
    {"name": "BBC Science & Environment",
     "url": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "lang": "en"},
    {"name": "DW Persian",
     "url": "https://rss.dw.com/rdf/rss-per-all", "lang": "fa"},
    {"name": "UNEP News",
     "url": "https://www.unep.org/news-and-stories/rss.xml", "lang": "en"},
    {"name": "UNEP Finance Initiative",
     "url": "https://www.unepfi.org/feed/", "lang": "en"},
    {"name": "EU Environment News",
     "url": "https://environment.ec.europa.eu/node/686/rss_en", "lang": "en"},
    {"name": "Tehran Times — Society",
     "url": "https://www.tehrantimes.com/rss/tp/696", "lang": "en"},
]


def get_all_feeds() -> List[dict]:
    """دریافت لیست کامل منابع خبری فعال."""
    return FEEDS_FA + FEEDS_EN


# ══════════════════════════════════════════════════════
#  ۱۴. گزارش مدیریتی
# ══════════════════════════════════════════════════════

REPORT_MORNING_HOUR      = 6
REPORT_EVENING_HOUR      = 18
REPORT_NEWS_WINDOW_HOURS = 12
REPORT_TOP_NEWS_COUNT    = 5
REPORT_MAX_TOPICS        = 10

ORGANIZATION_NAME    = "سازمان حفاظت محیط زیست ایران"
ORGANIZATION_NAME_EN = "Iran Department of Environment"
REPORT_AUTHOR        = "سامانه پایش هوشمند رسانه‌ای ECO Intelligence"
REPORT_VERSION       = "6.0.0"

# ══════════════════════════════════════════════════════
#  ۱۵. سلامت منابع
# ══════════════════════════════════════════════════════

SOURCE_HEALTH_WINDOW  = 24
SOURCE_FAIL_THRESHOLD = 0.5

# ══════════════════════════════════════════════════════
#  ۱۶. هشدارها
# ══════════════════════════════════════════════════════

ALERT_COOLDOWN_MINUTES = 60
ALERT_CRITICAL_KEYWORDS: List[str] = [
    "بحران", "فاجعه", "آلودگی شدید", "اضطرار زیست‌محیطی",
    "مرگ", "کشته", "انفجار", "نشت نفت", "آتش‌سوزی بزرگ", "حریق گسترده",
    "سیل بزرگ", "زلزله", "خشکسالی شدید", "فرونشست بحرانی", "تلف شدن",
    "crisis", "disaster", "emergency", "catastrophe",
    "oil spill", "massive fire", "severe drought",
]

# ══════════════════════════════════════════════════════
#  ۱۷. دسته‌بندی‌های تخصصی محیط‌زیست (پوشش کامل ۱۸ محور تخصصی + حفظ شناسه‌های قبلی)
# ══════════════════════════════════════════════════════

PREDEFINED_TOPICS: List[dict] = [
    {
        "id": "air_pollution", "label_fa": "آلودگی هوا", "label_en": "Air Pollution",
        "keywords": ["آلودگی هوا", "ذرات معلق", "PM2.5", "PM10", "مه‌دود", "وارونگی دما",
                     "مازوت", "شاخص کیفیت هوا", "آلاینده", "air pollution", "smog", "particulate matter", "air quality"],
    },
    {
        "id": "water", "label_fa": "آلودگی آب و خاک و منابع آبی", "label_en": "Water & Soil Resources",
        "keywords": ["آب", "آلودگی آب", "آلودگی خاک", "فرسایش خاک", "منابع آبی", "سفره آب",
                     "آب زیرزمینی", "کم‌آبی", "فرونشست", "water", "soil pollution", "groundwater", "subsidence", "drought"],
    },
    {
        "id": "waste", "label_fa": "مدیریت پسماند و بازیافت", "label_en": "Waste & Recycling",
        "keywords": ["پسماند", "زباله", "بازیافت", "پلاستیک", "زباله‌سوز", "شیرابه", "دفن زباله",
                     "waste", "recycling", "plastic", "landfill"],
    },
    {
        "id": "climate_change", "label_fa": "تغییرات اقلیمی", "label_en": "Climate Change",
        "keywords": ["تغییر اقلیم", "تغییرات اقلیمی", "گرمایش زمین", "گازهای گلخانه‌ای", "انتشار کربن",
                     "climate change", "global warming", "greenhouse gas", "carbon", "net zero"],
    },
    {
        "id": "biodiversity", "label_fa": "تنوع زیستی", "label_en": "Biodiversity",
        "keywords": ["تنوع زیستی", "اکوسیستم", "بوم‌سازگان", "گونه گیاهی", "ذخیره‌گاه زیست‌کره",
                     "biodiversity", "ecosystem", "biosphere", "flora"],
    },
    {
        "id": "wildlife", "label_fa": "حیات‌وحش", "label_en": "Wildlife",
        "keywords": ["حیات وحش", "حیات‌وحش", "گونه در معرض خطر", "یوزپلنگ", "پلنگ", "پرندگان مهاجر",
                     "شکار غیرمجاز", "محیط‌بان", "پارک ملی", "منطقه حفاظت‌شده", "wildlife", "endangered species", "poaching"],
    },
    {
        "id": "wetlands_ecosystems", "label_fa": "تالاب‌ها و اکوسیستم‌های آبی", "label_en": "Wetlands & Aquatic Ecosystems",
        "keywords": ["تالاب", "حقابه", "رودخانه", "هورالعظیم", "هامون", "گاوخونی", "انزلی", "پریشان",
                     "wetland", "river", "marsh", "ramsar"],
    },
    {
        "id": "urmia_lake", "label_fa": "دریاچه ارومیه", "label_en": "Lake Urmia",
        "keywords": ["دریاچه ارومیه", "ارومیه", "نگین فیروزه‌ای", "Lake Urmia", "Urmia"],
    },
    {
        "id": "marine_environment", "label_fa": "دریاها و محیط‌زیست دریایی", "label_en": "Marine Environment",
        "keywords": ["دریای خزر", "خلیج فارس", "دریای عمان", "محیط زیست دریایی", "مرجان", "آلودگی نفتی دریا",
                     "کشند قرمز", "Caspian Sea", "Persian Gulf", "marine", "ocean", "coral"],
    },
    {
        "id": "forests_natural_resources", "label_fa": "جنگل‌ها و منابع طبیعی", "label_en": "Forests & Natural Resources",
        "keywords": ["جنگل", "جنگل‌زدایی", "منابع طبیعی", "مرتع", "آبخیزداری", "هیرکانی", "زاگرس", "حرا",
                     "قاچاق چوب", "forest", "deforestation", "rangeland", "watershed"],
    },
    {
        "id": "dust_storm", "label_fa": "گرد و غبار و بیابان‌زایی", "label_en": "Dust Storm & Desertification",
        "keywords": ["گرد و غبار", "ریزگرد", "بیابان‌زایی", "بیابان‌زدایی", "کانون ریزگرد", "طوفان شن",
                     "dust storm", "sand storm", "desertification"],
    },
    {
        "id": "pollution_industrial", "label_fa": "صنایع و آلایندگی صنعتی", "label_en": "Industrial Pollution",
        "keywords": ["آلودگی صنعتی", "صنایع آلاینده", "پالایشگاه", "پتروشیمی", "معدن", "نفت", "فاضلاب صنعتی",
                     "تصفیه‌خانه", "industrial pollution", "refinery", "mining", "wastewater"],
    },
    {
        "id": "renewable_energy", "label_fa": "انرژی‌های تجدیدپذیر", "label_en": "Renewable Energy",
        "keywords": ["انرژی تجدیدپذیر", "انرژیهای تجدیدپذیر", "خورشیدی", "بادی", "انرژی پاک", "پنل خورشیدی",
                     "نیروگاه خورشیدی", "renewable energy", "solar", "wind energy", "clean energy"],
    },
    {
        "id": "environmental_laws", "label_fa": "قوانین و مقررات محیط‌زیستی", "label_en": "Environmental Laws & Policy",
        "keywords": ["قانون هوای پاک", "مقررات محیط زیست", "جرایم زیست‌محیطی", "قوه قضاییه", "ارزیابی زیست‌محیطی",
                     "مجوز زیست‌محیطی", "environmental law", "regulation", "policy", "legislation"],
    },
    {
        "id": "environmental_organizations", "label_fa": "سازمان‌های محیط‌زیستی", "label_en": "Environmental Organizations",
        "keywords": ["سازمان حفاظت محیط زیست", "سازمان محیط زیست", "اداره کل محیط زیست", "سمن", "تشکل محیط زیستی",
                     "یگان حفاظت", "UNEP", "DOE", "NGO"],
    },
    {
        "id": "environmental_crises", "label_fa": "بحران‌ها و حوادث محیط‌زیستی", "label_en": "Environmental Crises & Disasters",
        "keywords": ["بحران زیست‌محیطی", "آتش‌سوزی جنگل", "حریق", "سیل", "خشکسالی", "زلزله", "نشت نفت", "فاجعه",
                     "crisis", "disaster", "wildfire", "flood", "oil spill"],
    },
    {
        "id": "sustainability", "label_fa": "فناوری سبز، اقتصاد و توسعه پایدار", "label_en": "Green Tech, Economy & Sustainability",
        "keywords": ["توسعه پایدار", "اقتصاد سبز", "اقتصاد محیط زیست", "فناوری سبز", "کشاورزی پایدار",
                     "بازار کربن", "sustainability", "sustainable development", "green economy", "green tech"],
    },
    {
        "id": "environmental_diplomacy", "label_fa": "دیپلماسی و توافق‌نامه‌های محیط‌زیستی", "label_en": "Environmental Diplomacy",
        "keywords": ["دیپلماسی محیط زیست", "کنوانسیون", "معاهده پاریس", "اجلاس اقلیمی", "COP", "همکاری منطقه‌ای",
                     "Paris Agreement", "climate summit", "diplomacy", "treaty"],
    },
]

# ══════════════════════════════════════════════════════
#  ۱۸. استان‌های ایران (برای تشخیص خودکار اخبار استانی و شهرستان‌ها)
# ══════════════════════════════════════════════════════

IRAN_PROVINCES: Dict[str, List[str]] = {
    "آذربایجان شرقی": ["آذربایجان شرقی", "تبریز", "مراغه", "مرند", "اهر", "میانه", "جلفا", "ارس"],
    "آذربایجان غربی": ["آذربایجان غربی", "ارومیه", "خوی", "مهاباد", "میاندوآب", "بوکان", "سلماس", "پیرانشهر"],
    "اردبیل": ["اردبیل", "پارس‌آباد", "مشگین‌شهر", "خلخال", "سبلان", "مغان"],
    "اصفهان": ["اصفهان", "کاشان", "نجف‌آباد", "خمینی‌شهر", "شهرضا", "زاینده‌رود", "گاوخونی", "گلپایگان", "نطنز"],
    "البرز": ["البرز", "کرج", "ساوجبلاغ", "طالقان", "نظرآباد", "فردیس"],
    "ایلام": ["ایلام", "دهلران", "مهران", "آبدانان", "دره‌شهر"],
    "بوشهر": ["بوشهر", "عسلویه", "کنگان", "گناوه", "دشتستان", "خارگ", "نایبند"],
    "تهران": ["تهران", "ری", "شمیرانات", "ورامین", "دماوند", "فیروزکوه", "شهریار", "اسلامشهر", "لواسان"],
    "چهارمحال و بختیاری": ["چهارمحال و بختیاری", "شهرکرد", "بروجن", "فارسان", "کوهرنگ", "لردگان"],
    "خراسان جنوبی": ["خراسان جنوبی", "بیرجند", "طبس", "قاین", "فردوس", "نهبندان"],
    "خراسان رضوی": ["خراسان رضوی", "مشهد", "نیشابور", "سبزوار", "تربت حیدریه", "قوچان", "کشف‌رود", "سرخس"],
    "خراسان شمالی": ["خراسان شمالی", "بجنورد", "شیروان", "اسفراین", "گلول و سرانی"],
    "خوزستان": ["خوزستان", "اهواز", "آبادان", "خرمشهر", "دزفول", "ماهشهر", "شوشتر", "بهبهان", "کارون", "هورالعظیم", "شادگان", "کرخه"],
    "زنجان": ["زنجان", "ابهر", "خرمدره", "قیدار", "سهرورد"],
    "سمنان": ["سمنان", "شاهرود", "دامغان", "گرمسار", "توران", "خارنگوران"],
    "سیستان و بلوچستان": ["سیستان و بلوچستان", "زاهدان", "چابهار", "زابل", "ایرانشهر", "هامون", "جازموریان", "سراوان"],
    "فارس": ["فارس", "شیراز", "مرودشت", "جهرم", "فسا", "کازرون", "لار", "بختگان", "پریشان", "مهارلو", "بموی"],
    "قزوین": ["قزوین", "تاکستان", "آبیک", "بوئین‌زهرا", "الموت"],
    "قم": ["قم", "حوض سلطان", "دریاچه نمک قم"],
    "کردستان": ["کردستان", "سنندج", "مریوان", "سقز", "بانه", "زریوار", "قروه", "بیجار"],
    "کرمان": ["کرمان", "رفسنجان", "سیرجان", "جیرفت", "بم", "کهنوج", "خبر", "شهداد"],
    "کرمانشاه": ["کرمانشاه", "اسلام‌آباد غرب", "پاوه", "جوانرود", "قصر شیرین", "بیستون"],
    "کهگیلویه و بویراحمد": ["کهگیلویه و بویراحمد", "یاسوج", "گچساران", "دهدشت", "دنا"],
    "گلستان": ["گلستان", "گرگان", "گنبد کاووس", "بندر ترکمن", "میانکاله", "گلستان", "آشوراده", "کردکوی"],
    "گیلان": ["گیلان", "رشت", "بندر انزلی", "لاهیجان", "آستارا", "طالش", "تالاب انزلی", "بوجاق"],
    "لرستان": ["لرستان", "خرم‌آباد", "بروجرد", "دورود", "کوهدشت", "الیگودرز", "اشترانکوه"],
    "مازندران": ["مازندران", "ساری", "بابل", "آمل", "قائم‌شهر", "نوشهر", "چالوس", "رامسر", "بابلسر"],
    "مرکزی": ["مرکزی", "اراک", "ساوه", "خمین", "محلات", "شازند", "تالاب میقان", "هفتاد قله"],
    "هرمزگان": ["هرمزگان", "بندرعباس", "قشم", "کیش", "میناب", "بندر لنگه", "جاسک", "هرمز", "گنو", "حرا"],
    "همدان": ["همدان", "ملایر", "نهاوند", "تویسرکان", "کبودرآهنگ", "الوند"],
    "یزد": ["یزد", "اردکان", "میبد", "بافق", "مهریز", "کالمند"],
}

# ══════════════════════════════════════════════════════
#  ۱۹. آرشیو و منطقه زمانی
# ══════════════════════════════════════════════════════

ARCHIVE_MAX_REPORTS = 90
TIMEZONE_TEHRAN     = "Asia/Tehran"
