# src/analyzer.py
# ECO Intelligence v5.1 — تحلیل هوشمند اخبار (Gemini + Rule-based Fallback)

from __future__ import annotations

import json
import re
import time
from typing import List, Optional

from src.config import AI_MODEL, GEMINI_API_KEY
from src.models import NewsItem

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)

_CRITICAL_KW = ["بحران", "فاجعه", "اضطرار", "مرگ", "کشته", "انفجار", "نشت نفت", "آتش‌سوزی بزرگ", "سیل بزرگ", "crisis", "disaster"]
_HIGH_KW     = ["آلودگی شدید", "هشدار", "خطر", "تخریب", "بحرانی", "warning", "alert", "severe"]
_NEGATIVE_KW = ["آلودگی", "تخریب", "خشکسالی", "سیل", "آتش", "خطر", "بحران", "pollution", "damage"]
_POSITIVE_KW = ["بهبود", "احیا", "پاکسازی", "توسعه", "حفاظت", "موفق", "improvement", "recovery"]

def _rule_based(item: NewsItem) -> NewsItem:
    text = f"{item.title} {item.summary}".lower()

    if any(kw.lower() in text for kw in _CRITICAL_KW):
        item.priority = "critical"
    elif any(kw.lower() in text for kw in _HIGH_KW) or getattr(item, "keyword_score", 0) >= 5:
        item.priority = "high"
    else:
        item.priority = "medium"

    neg = sum(1 for kw in _NEGATIVE_KW if kw.lower() in text)
    pos = sum(1 for kw in _POSITIVE_KW if kw.lower() in text)
    item.sentiment = "negative" if neg > pos else ("positive" if pos > neg else "neutral")
    item.geo_scope = "national"
    item.ai_analyzed = False
    return item

def _build_prompt(item: NewsItem) -> str:
    return f"""تو یک سیستم تحلیل خبر محیط‌زیستی هستی. خبر زیر را تحلیل کن و فقط یک JSON معتبر برگردان.
عنوان: {item.title}
خلاصه: {item.summary or "(بدون خلاصه)"}
فرمت خروجی (JSON):
{{
  "priority": "critical|high|medium|low",
  "sentiment": "positive|negative|neutral",
  "geo_scope": "local|national|international",
  "summary_fa": "خلاصه کوتاه فارسی",
  "keywords": ["کلیدواژه۱", "کلیدواژه۲"]
}}"""

def analyze_items(items: List[NewsItem], usage_tracker=None) -> List[NewsItem]:
    if not items:
        return []

    ai_client = None
    if GEMINI_API_KEY:
        try:
            from google import genai
            ai_client = genai.Client(api_key=GEMINI_API_KEY)
        except Exception:
            pass

    analyzed: List[NewsItem] = []
    for item in items:
        if ai_client and (usage_tracker is None or usage_tracker.has_budget_for_run()):
            try:
                resp = ai_client.models.generate_content(model=AI_MODEL, contents=_build_prompt(item))
                match = re.search(r'\{[\s\S]*?\}', getattr(resp, "text", "") or "")
                if match:
                    data = json.loads(match.group(0))
                    item.priority  = data.get("priority", "medium")
                    item.sentiment = data.get("sentiment", "neutral")
                    item.geo_scope = data.get("geo_scope", "national")
                    item.summary   = data.get("summary_fa", item.summary)
                    item.ai_analyzed = True
                    if usage_tracker:
                        usage_tracker.record_usage(350)
                else:
                    item = _rule_based(item)
            except Exception:
                item = _rule_based(item)
        else:
            item = _rule_based(item)
        analyzed.append(item)
        time.sleep(0.2)
    return analyzed

ContentAnalyzer = analyze_items
