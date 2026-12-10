# src/analyzer.py
# ECO Intelligence v5.1 — تحلیل هوشمند اخبار (Gemini + rule-based fallback)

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
)
from src.models import NewsItem
from src.utils import _utcnow

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


# ─── rule-based تعاریف ────────────────────────────────────────────────────────

_CRITICAL_KW = [
    "بحران", "فاجعه", "اضطرار", "مرگ", "کشته", "انفجار",
    "نشت نفت", "آتش‌سوزی بزرگ", "سیل بزرگ", "خشکسالی شدید",
    "crisis", "disaster", "emergency", "catastrophe",
]
_HIGH_KW = [
    "آلودگی شدید", "هشدار", "خطر", "تخریب", "بحرانی", "اورژانس",
    "warning", "alert", "severe", "critical",
]
_NEGATIVE_KW = [
    "آلودگی", "تخریب", "خشکسالی", "سیل", "آتش", "خطر",
    "بحران", "کاهش", "نابودی", "مرگ", "آسیب",
    "pollution", "destruction", "damage", "risk", "death",
]
_POSITIVE_KW = [
    "بهبود", "احیا", "پاکسازی", "توسعه", "حفاظت", "موفق",
    "دستاورد", "رشد", "ترمیم", "احیاء", "پیشرفت",
    "improvement", "recovery", "restoration", "success", "achievement",
]
_LOCAL_KW     = ["استان", "شهر", "منطقه", "شهرستان", "بخش", "روستا"]
_NATIONAL_KW  = ["ایران", "تهران", "کشور", "ملی", "سراسر", "کشوری"]
_INTL_KW      = ["جهان", "بین‌المللی", "global", "international", "world", "UN", "UNEP"]


# ─── rule-based fallback ──────────────────────────────────────────────────────

def _rule_based(item: NewsItem) -> NewsItem:
    """تحلیل ساده مبتنی بر قانون."""
    text = f"{item.title} {item.summary}".lower()

    # priority
    if any(kw.lower() in text for kw in _CRITICAL_KW):
        item.priority = "critical"
    elif any(kw.lower() in text for kw in _HIGH_KW):
        item.priority = "high"
    elif getattr(item, "keyword_score", 0) >= 5:
        item.priority = "high"
    elif getattr(item, "keyword_score", 0) >= 2:
        item.priority = "medium"
    else:
        item.priority = "low"

    # sentiment
    neg = sum(1 for kw in _NEGATIVE_KW if kw.lower() in text)
    pos = sum(1 for kw in _POSITIVE_KW if kw.lower() in text)
    if neg > pos:
        item.sentiment = "negative"
    elif pos > neg:
        item.sentiment = "positive"
    else:
        item.sentiment = "neutral"

    # geo_scope
    if any(kw in text for kw in _INTL_KW):
        item.geo_scope = "international"
    elif any(kw in text for kw in _LOCAL_KW):
        item.geo_scope = "local"
    else:
        item.geo_scope = "national"

    item.ai_analyzed = False
    return item


# ─── Gemini AI ────────────────────────────────────────────────────────────────

def _build_prompt(item: NewsItem) -> str:
    return f"""تو یک سیستم تحلیل خبر محیط‌زیستی هستی. خبر زیر را تحلیل کن.
فقط یک JSON معتبر برگردان — بدون هیچ توضیح یا متن اضافه.

عنوان: {item.title}
خلاصه: {item.summary or "(بدون خلاصه)"}
منبع: {item.source_name}

فرمت خروجی (فقط JSON):
{{
  "priority": "critical|high|medium|low",
  "sentiment": "positive|negative|neutral",
  "geo_scope": "local|national|international",
  "summary_fa": "یک جمله خلاصه فارسی",
  "keywords": ["کلیدواژه۱", "کلیدواژه۲", "کلیدواژه۳"]
}}

تعریف priority:
- critical: بحران، فاجعه، مرگ، نشت، انفجار
- high: آلودگی شدید، هشدار جدی، خطر بزرگ
- medium: اخبار عادی محیط‌زیست
- low: گزارش اداری، آمار روتین"""


def _parse_response(text: str, item: NewsItem) -> NewsItem:
    """پارس JSON از پاسخ Gemini."""
    try:
        # استخراج JSON (ممکن است Gemini markdown code block اضافه کند)
        match = re.search(r'\{[\s\S]*?\}', text)
        if not match:
            return item

        data = json.loads(match.group(0))

        priority  = data.get("priority", "medium")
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

        if isinstance(keywords, list) and keywords:
            existing = set(item.keywords or [])
            existing.update(str(k).strip() for k in keywords[:10] if k)
            item.keywords = sorted(existing)

        item.ai_analyzed = True

    except Exception as e:
        log.debug("خطا در پارس پاسخ AI: %s", e)

    return item


def _analyze_one_with_ai(item: NewsItem, client) -> NewsItem:
    """ارسال یک خبر به Gemini."""
    try:
        response = client.models.generate_content(
            model=AI_MODEL,
            contents=_build_prompt(item),
        )
        text = getattr(response, "text", "") or ""
        return _parse_response(text, item)
    except Exception as e:
        log.warning("خطای AI برای '%s': %s", item.title[:40], e)
        return _rule_based(item)


# ─── main ─────────────────────────────────────────────────────────────────────

def analyze_items(
    items:         List[NewsItem],
    usage_tracker=None,
) -> List[NewsItem]:
    """
    تحلیل لیستی از اخبار.

    اگر GEMINI_API_KEY موجود باشد و بودجه کافی وجود داشته باشد
    از AI استفاده می‌شود، در غیر این صورت rule-based fallback.

    Returns
    -------
    List[NewsItem] — همه آیتم‌ها با فیلدهای تحلیل پر شده
    """
    if not items:
        return []

    # تلاش برای اتصال به Gemini
    ai_client = None
    if GEMINI_API_KEY:
        try:
            from google import genai
            ai_client = genai.Client(api_key=GEMINI_API_KEY)
            log.info("اتصال به Gemini — مدل: %s", AI_MODEL)
        except Exception as e:
            log.warning("اتصال به Gemini ناموفق: %s — rule-based", e)

    analyzed: List[NewsItem] = []
    ai_count   = 0
    rule_count = 0
    total      = len(items)

    for idx, item in enumerate(items):
        try:
            use_ai = (
                ai_client is not None and
                (usage_tracker is None or usage_tracker.has_budget_for_run())
            )

            if use_ai:
                item = _analyze_one_with_ai(item, ai_client)
                if item.ai_analyzed:
                    ai_count += 1
                    # ثبت تخمین مصرف توکن
                    if usage_tracker:
                        try:
                            usage_tracker.record_usage(350)
                        except Exception:
                            pass
                else:
                    rule_count += 1
            else:
                item = _rule_based(item)
                rule_count += 1

        except Exception as e:
            log.error("خطا در تحلیل خبر %d/%d: %s", idx + 1, total, e)
            try:
                item = _rule_based(item)
            except Exception:
                pass
            rule_count += 1

        analyzed.append(item)

        # تأخیر کوچک بین درخواست‌های AI برای جلوگیری از rate limit
        if ai_client and idx < total - 1:
            time.sleep(0.3)

    log.info(
        "تحلیل: %d خبر | AI: %d | Rule-based: %d",
        len(analyzed), ai_count, rule_count,
    )
    return analyzed
