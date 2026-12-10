# src/analyzer.py
# ECO INTELLIGENCE v5.1 — تحلیل AI با google-genai

from __future__ import annotations

import json
import logging
import time
from typing import List, Optional

from src.config import (
    AI_MAX_OUTPUT_TOKENS,
    AI_MODEL,
    AI_TEMPERATURE,
    GEMINI_API_KEY,
    PIPELINE_PRIORITY_HIGH_SCORE,
    PIPELINE_PRIORITY_MED_SCORE,
)
from src.models import NewsItem
from src.utils import normalize_persian, truncate

log = logging.getLogger("eco.pipeline.analyzer")

# تأخیر بین درخواست‌های AI (ثانیه)
_AI_REQUEST_DELAY = 1.0

# حداکثر retry برای خطای ۴۲۹
_MAX_RETRY = 3


# ══════════════════════════════════════════════════════════════════════
#  تابع اصلی
# ══════════════════════════════════════════════════════════════════════

def analyze_items(
    items: List[NewsItem],
    usage_tracker=None,
    use_ai: bool = True,
) -> List[NewsItem]:
    """
    خبرها را تحلیل می‌کند.

    اگر use_ai=True و GEMINI_API_KEY موجود باشد:
      → تحلیل AI (sentiment + خلاصه + اقدام)
    در غیر این صورت:
      → تحلیل rule-based

    Args:
        items:         لیست NewsItem برای تحلیل
        usage_tracker: نمونه UsageTracker (اختیاری)
        use_ai:        آیا از AI استفاده شود؟

    Returns:
        همان لیست با فیلدهای تحلیل پر شده
    """
    if not items:
        return []

    if use_ai and GEMINI_API_KEY:
        client = _get_ai_client()
        if client:
            return _analyze_with_ai(items, client, usage_tracker)

    log.info("تحلیل rule-based برای %d خبر", len(items))
    return _analyze_rule_based(items)


# ══════════════════════════════════════════════════════════════════════
#  تحلیل AI
# ══════════════════════════════════════════════════════════════════════

def _get_ai_client():
    """client گوگل AI می‌سازد."""
    try:
        from google import genai
        client = genai.Client(api_key=GEMINI_API_KEY)
        return client
    except Exception as exc:
        log.warning("ساخت AI client خطا: %s", exc)
        return None


def _analyze_with_ai(
    items: List[NewsItem],
    client,
    usage_tracker=None,
) -> List[NewsItem]:
    """هر خبر را جداگانه با AI تحلیل می‌کند."""
    log.info("تحلیل AI برای %d خبر با مدل %s", len(items), AI_MODEL)
    success = 0
    failed  = 0

    for idx, item in enumerate(items, start=1):
        try:
            _analyze_single(item, client, usage_tracker)
            success += 1
            log.debug("[%d/%d] ✅ %s", idx, len(items), item.title[:50])
        except Exception as exc:
            failed += 1
            log.warning("[%d/%d] ❌ AI خطا: %s", idx, len(items), exc)
            # fallback rule-based برای این آیتم
            _apply_rule_based(item)

        if idx < len(items):
            time.sleep(_AI_REQUEST_DELAY)

    log.info("تحلیل AI: %d موفق | %d ناموفق", success, failed)
    return items


def _analyze_single(
    item: NewsItem,
    client,
    usage_tracker=None,
) -> None:
    """یک خبر را با AI تحلیل و فیلدها را پر می‌کند."""
    prompt = _build_prompt(item)

    for attempt in range(1, _MAX_RETRY + 1):
        try:
            from google import genai
            from google.genai import types

            response = client.models.generate_content(
                model=AI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=AI_TEMPERATURE,
                    max_output_tokens=AI_MAX_OUTPUT_TOKENS,
                ),
            )

            # ثبت مصرف token
            if usage_tracker and hasattr(response, "usage_metadata"):
                meta = response.usage_metadata
                input_tokens  = getattr(meta, "prompt_token_count",     0) or 0
                output_tokens = getattr(meta, "candidates_token_count", 0) or 0
                usage_tracker.record(
                    model=AI_MODEL,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )

            # پردازش پاسخ
            text = response.text or ""
            _parse_ai_response(item, text)
            return

        except Exception as exc:
            err = str(exc)
            if "429" in err or "quota" in err.lower():
                wait = 10 * attempt
                log.warning(
                    "AI rate limit (تلاش %d/%d) — صبر %ds",
                    attempt, _MAX_RETRY, wait,
                )
                time.sleep(wait)
            else:
                raise

    raise RuntimeError(f"AI بعد از {_MAX_RETRY} تلاش پاسخ نداد")


def _build_prompt(item: NewsItem) -> str:
    """prompt تحلیل را می‌سازد."""
    title   = truncate(item.title   or "", 200)
    summary = truncate(item.summary or "", 400)
    source  = item.source_name or ""
    lang    = "فارسی" if item.language == "fa" else "انگلیسی"

    return f"""تو تحلیلگر رسانه‌ای سازمان حفاظت محیط زیست ایران هستی.
این خبر را تحلیل کن و پاسخ را دقیقاً به صورت JSON خالص (بدون markdown) برگردان:

منبع: {source} ({lang})
عنوان: {title}
خلاصه: {summary}

فرمت پاسخ (JSON خالص):
{{
  "sentiment": "مثبت" یا "منفی" یا "خنثی",
  "ai_summary": "خلاصه ۱ تا ۲ جمله به فارسی",
  "action_needed": "پیشنهاد اقدام کوتاه برای سازمان یا null",
  "priority_boost": عدد بین -2 تا 2 (تأثیر روی اولویت)
}}

قوانین:
- sentiment: منفی=بحران/آلودگی/تخریب، مثبت=موفقیت/حفاظت، خنثی=گزارش عادی
- action_needed: فقط اگر نیاز فوری دارد، در غیر این صورت null
- priority_boost: +2=بحران فوری، +1=مهم، 0=عادی، -1=کم‌اهمیت"""


def _parse_ai_response(item: NewsItem, text: str) -> None:
    """پاسخ JSON از AI را parse و فیلدهای item را پر می‌کند."""
    text = text.strip()

    # حذف کدبلاک markdown اگر وجود داشت
    if text.startswith("```"):
        lines = text.split("\n")
        text  = "\n".join(
            ln for ln in lines
            if not ln.strip().startswith("```")
        )

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # تلاش برای استخراج JSON از متن
        import re
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group())
            except json.JSONDecodeError:
                log.debug("parse JSON ناموفق: %s", text[:100])
                _apply_rule_based(item)
                return
        else:
            _apply_rule_based(item)
            return

    item.sentiment    = _clean_sentiment(data.get("sentiment"))
    item.ai_summary   = truncate(str(data.get("ai_summary")   or ""), 300) or None
    item.action_needed = truncate(str(data.get("action_needed") or ""), 200) or None
    item.ai_analyzed  = True

    # اعمال priority_boost از AI
    boost = float(data.get("priority_boost") or 0)
    item.priority_score = round(
        min(max((item.priority_score or 0) + boost, 0), 10), 2
    )

    # null/None برای action_needed
    if item.action_needed in ("null", "None", ""):
        item.action_needed = None


def _clean_sentiment(raw: Optional[str]) -> str:
    """sentiment را نرمال می‌کند."""
    if not raw:
        return "خنثی"
    raw = str(raw).strip().lower()
    if any(x in raw for x in ["منفی", "negat", "bad", "بد"]):
        return "منفی"
    if any(x in raw for x in ["مثبت", "posit", "good", "خوب"]):
        return "مثبت"
    return "خنثی"


# ══════════════════════════════════════════════════════════════════════
#  تحلیل rule-based (بدون AI)
# ══════════════════════════════════════════════════════════════════════

_NEG_KEYWORDS = [
    "بحران", "آلودگی", "تخریب", "خشکسالی", "سیل", "آتش‌سوزی",
    "انقراض", "مرگ", "کاهش", "تهدید", "خطر", "بیابان‌زایی",
    "زباله", "پسماند", "فاضلاب", "مازوت",
]

_POS_KEYWORDS = [
    "حفاظت", "احیا", "بازگشت", "موفقیت", "توسعه پایدار",
    "احیاء", "پاکسازی", "بهبود", "افزایش", "رشد",
    "نجات", "حفظ", "پایش", "مدیریت",
]


def _analyze_rule_based(items: List[NewsItem]) -> List[NewsItem]:
    """همه آیتم‌ها را با rule-based تحلیل می‌کند."""
    for item in items:
        _apply_rule_based(item)
    return items


def _apply_rule_based(item: NewsItem) -> None:
    """تحلیل rule-based را روی یک آیتم اعمال می‌کند."""
    text = normalize_persian(
        f"{item.title or ''} {item.summary or ''}"
    ).lower()

    neg_count = sum(1 for kw in _NEG_KEYWORDS if kw in text)
    pos_count = sum(1 for kw in _POS_KEYWORDS if kw in text)

    if neg_count > pos_count:
        item.sentiment = "منفی"
        item.priority_score = round(
            min((item.priority_score or 0) + 1.0, 10), 2
        )
    elif pos_count > neg_count:
        item.sentiment = "مثبت"
    else:
        item.sentiment = "خنثی"

    item.ai_analyzed   = False
    item.ai_summary    = None
    item.action_needed = None
