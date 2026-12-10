# src/analyzer.py
# ECO Intelligence v5.1 — تحلیل هوشمند اخبار با Gemini + fallback rule-based

from __future__ import annotations

import json
import re
import time
from typing import List, Optional

from src.config import (
    AI_MAX_OUTPUT_TOKENS,
    AI_MODEL,
    AI_TEMPERATURE,
    GEMINI_API_KEY,
    KEYWORDS_FA,
)
from src.models import NewsItem
from src.utils import _utcnow

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


# ─── rule-based fallback ──────────────────────────────────────────────────────

_CRITICAL_FA = [
    "بحران", "فاجعه", "اضطرار", "مرگ", "کشته", "انفجار",
    "نشت نفت", "آتش‌سوزی بزرگ", "سیل بزرگ", "خشکسالی شدید",
]
_HIGH_FA = [
    "آلودگی شدید", "هشدار", "خطر", "تخریب", "آلوده",
    "بحرانی", "فوری", "اورژانس",
]
_NEGATIVE_FA = [
    "آلودگی", "تخریب", "خشکسالی", "سیل", "آتش", "خطر",
    "بحران", "کاهش", "نابودی", "مرگ",
]
_POSITIVE_FA = [
    "بهبود", "احیا", "پاکسازی", "توسعه", "حفاظت", "موفق",
    "دستاورد", "رشد", "ترمیم", "احیاء",
]


def _rule_based_analysis(item: NewsItem) -> NewsItem:
    """تحلیل ساده مبتنی بر قانون — fallback وقتی AI در دسترس نیست."""
    text = f"{item.title} {item.summary}".lower()

    # priority
    if any(kw in text for kw in _CRITICAL_FA):
        item.priority = "critical"
    elif any(kw in text for kw in _HIGH_FA):
        item.priority = "high"
    else:
        # امتیاز کلیدواژه را در نظر بگیر
        score = getattr(item, "keyword_score", 0)
        if score >= 5:
            item.priority = "high"
        elif score >= 2:
            item.priority = "medium"
        else:
            item.priority = "low"

    # sentiment
    neg_count = sum(1 for kw in _NEGATIVE_FA if kw in text)
    pos_count = sum(1 for kw in _POSITIVE_FA if kw in text)
    if neg_count > pos_count:
        item.sentiment = "negative"
    elif pos_count > neg_count:
        item.sentiment = "positive"
    else:
        item.sentiment = "neutral"

    # geo_scope
    national_kws = ["ایران", "تهران", "کشور", "ملی", "سراسر"]
    local_kws    = ["استان", "شهر", "منطقه", "شهرستان"]
    if any(kw in text for kw in local_kws):
        item.geo_scope = "local"
    elif any(kw in text for kw in national_kws):
        item.geo_scope = "national"
    else:
        item.geo_scope = "international"

    item.ai_analyzed = False
    return item


# ─── Gemini AI analysis ───────────────────────────────────────────────────────

def _build_prompt(item: NewsItem) -> str:
    return f"""تو یک سیستم تحلیل خبر محیط زیستی هستی. خبر زیر را تحلیل کن و خروجی را فقط به صورت JSON برگردان.

عنوان: {item.title}
خلاصه: {item.summary or '(بدون خلاصه)'}
منبع: {item.source_name}

خروجی JSON با این فیلدها:
{{
  "priority": "critical|high|medium|low",
  "sentiment": "positive|negative|neutral",
  "geo_scope": "local|national|international",
  "summary_fa": "خلاصه فارسی یک جمله‌ای",
  "keywords": ["کلیدواژه۱", "کلیدواژه۲"]
}}

قوانین:
- priority=critical: بحران، فاجعه، مرگ، نشت نفت
- priority=high: آلودگی شدید، هشدار جدی، خطر بزرگ
- priority=medium: اخبار عادی محیط زیست
- priority=low: گزارش‌های اداری، آمار روتین
- فقط JSON برگردان، هیچ توضیح اضافه‌ای نده"""


def _parse_ai_response(text: str, item: NewsItem) -> NewsItem:
    """پارس خروجی JSON از Gemini و اعمال روی item."""
    try:
        # استخراج JSON از متن (گاهی Gemini markdown اضافه می‌کند)
        match = re.search(r'\{[^{}]+\}', text, re.DOTALL)
        if not match:
            return item
        data = json.loads(match.group(0))

        priority  = data.get("priority",  "medium")
        sentiment = data.get("sentiment", "neutral")
        geo_scope = data.get("geo_scope", "national")
        summary   = data.get("summary_fa", "")
        keywords  = data.get("keywords", [])

        # اعتبارسنجی
        if priority  not in ("critical", "high", "medium", "low"):
            priority = "medium"
        if sentiment not in ("positive", "negative", "neutral"):
            sentiment = "neutral"
        if geo_scope not in ("local", "national", "international"):
            geo_scope = "national"

        item.priority  = priority
        item.sentiment = sentiment
        item.geo_scope = geo_scope
        if summary:
            item.summary = summary
        if keywords and isinstance(keywords, list):
            existing = set(item.keywords or [])
            existing.update(str(k) for k in keywords[:10])
            item.keywords = sorted(existing)
        item.ai_analyzed = True

    except Exception as e:
        log.debug("خطا در پارس پاسخ AI: %s", e)

    return item


def _analyze_with_ai(item: NewsItem, client) -> NewsItem:
    """ارسال یک خبر به Gemini و دریافت تحلیل."""
    try:
        prompt   = _build_prompt(item)
        response = client.models.generate_content(
            model=AI_MODEL,
            contents=prompt,
        )
        text = response.text or ""
        item = _parse_ai_response(text, item)
    except Exception as e:
        log.warning("خطای AI برای '%s': %s — fallback", item.title[:40], e)
        item = _rule_based_analysis(item)
    return item


# ─── usage tracking integration ───────────────────────────────────────────────

def _get_token_count(response) -> int:
    """استخراج تعداد توکن از response metadata."""
    try:
        meta = response.usage_metadata
        return (
            getattr(meta, "prompt_token_count",      0) +
            getattr(meta, "candidates_token_count",  0)
        )
    except Exception:
        return 0


# ─── main analyzer ────────────────────────────────────────────────────────────

def analyze_items(
    items: List[NewsItem],
    usage_tracker=None,
) -> List[NewsItem]:
    """
    تحلیل هوشمند لیستی از اخبار.

    اگر GEMINI_API_KEY موجود باشد و usage_tracker بودجه داشته باشد،
    از AI استفاده می‌شود؛ در غیر این صورت rule-based fallback.

    Returns
    -------
    List[NewsItem] — همه آیتم‌های ورودی با فیلدهای تحلیل پر شده
    """
    if not items:
        return []

    analyzed: List[NewsItem] = []
    ai_client = None

    # تلاش برای اتصال به Gemini
    if GEMINI_API_KEY:
        try:
            from google import genai
            ai_client = genai.Client(api_key=GEMINI_API_KEY)
            log.info("اتصال به Gemini برقرار شد — مدل: %s", AI_MODEL)
        except Exception as e:
            log.warning("اتصال به Gemini ناموفق: %s — fallback به rule-based", e)
            ai_client = None
    else:
        log.warning("GEMINI_API_KEY تنظیم نشده — fallback به rule-based")

    total       = len(items)
    ai_count    = 0
    rule_count  = 0

    for idx, item in enumerate(items):
        try:
            if ai_client and (usage_tracker is None or usage_tracker.has_budget_for_run()):
                item = _analyze_with_ai(item, ai_client)
                if item.ai_analyzed:
                    ai_count += 1
                    # ثبت مصرف توکن (تخمین: هر خبر ~300 توکن)
                    if usage_tracker:
                        try:
                            usage_tracker.record_usage(300)
                        except Exception:
                            pass
                else:
                    rule_count += 1
            else:
                item = _rule_based_analysis(item)
                rule_count += 1

        except Exception as e:
            log.error("خطا در تحلیل خبر %d/%d: %s", idx + 1, total, e)
            item = _rule_based_analysis(item)
            rule_count += 1

        analyzed.append(item)

        # تأخیر کوچک بین درخواست‌های AI
        if ai_client and idx < total - 1:
            time.sleep(0.3)

    log.info(
        "تحلیل: %d خبر | AI: %d | Rule-based: %d",
        len(analyzed), ai_count, rule_count,
    )
    return analyzed
