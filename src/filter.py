# src/filter.py
# ECO INTELLIGENCE v5.1 — فیلتر کلیدواژه و امتیازدهی

from __future__ import annotations

import logging
from typing import List

from src.config import (
    FILTER_MIN_SCORE,
    FILTER_KEYWORDS_BOOST,
    KEYWORDS_ENVIRONMENT_FA,
    KEYWORDS_ENVIRONMENT_EN,
    KEYWORDS_NEGATIVE_FA,
    PIPELINE_PRIORITY_HIGH_SCORE,
    PIPELINE_PRIORITY_MED_SCORE,
)
from src.models import NewsItem
from src.utils import normalize_persian

log = logging.getLogger("eco.pipeline.filter")


# ══════════════════════════════════════════════════════════════════════
#  تابع اصلی
# ══════════════════════════════════════════════════════════════════════

def filter_items(items: List[NewsItem]) -> List[NewsItem]:
    """
    خبرها را بر اساس کلیدواژه امتیازدهی و فیلتر می‌کند.

    مراحل:
      1. امتیازدهی کلیدواژه مثبت (فارسی + انگلیسی)
      2. کسر امتیاز کلیدواژه منفی
      3. اعمال weight_boost منبع
      4. حذف خبرهایی که زیر FILTER_MIN_SCORE هستند
      5. تعیین سطح اولویت

    Returns:
        لیست NewsItem فیلترشده — مرتب بر اساس امتیاز نزولی
    """
    if not items:
        return []

    scored:   List[NewsItem] = []
    rejected: int = 0

    for item in items:
        score = _score_item(item)

        if score < FILTER_MIN_SCORE:
            rejected += 1
            log.debug("رد شد (%.1f): %s", score, item.title[:60])
            continue

        item.keyword_score  = round(score, 2)
        item.priority_score = round(
            _calc_priority(score, item.priority_score or 1.0), 2
        )
        scored.append(item)

    # مرتب‌سازی نزولی بر اساس priority_score
    scored.sort(key=lambda x: x.priority_score or 0, reverse=True)

    log.info(
        "فیلتر: %d پذیرفته | %d رد شد | از مجموع %d",
        len(scored), rejected, len(items),
    )
    return scored


# ══════════════════════════════════════════════════════════════════════
#  امتیازدهی
# ══════════════════════════════════════════════════════════════════════

def _score_item(item: NewsItem) -> float:
    """امتیاز کلیدواژه یک NewsItem را حساب می‌کند."""

    # متن ترکیبی برای جستجو
    text = _build_search_text(item)

    score = 0.0

    # ── کلیدواژه‌های مثبت فارسی ───────────────────────────────────────
    for kw in KEYWORDS_ENVIRONMENT_FA:
        if normalize_persian(kw).lower() in text:
            score += FILTER_KEYWORDS_BOOST

    # ── کلیدواژه‌های مثبت انگلیسی ────────────────────────────────────
    for kw in KEYWORDS_ENVIRONMENT_EN:
        if kw.lower() in text:
            score += FILTER_KEYWORDS_BOOST * 0.8   # وزن کمتر برای انگلیسی

    # ── کلیدواژه‌های منفی ────────────────────────────────────────────
    for kw in KEYWORDS_NEGATIVE_FA:
        if normalize_persian(kw).lower() in text:
            score -= 2.0

    # ── بونوس منابع تخصصی (geo_scope) ───────────────────────────────
    if item.geo_scope == "national":
        score += 0.5
    elif item.geo_scope == "provincial":
        score += 0.3

    # ── بونوس زبان ────────────────────────────────────────────────────
    if item.language == "fa":
        score += 0.5

    return score


def _build_search_text(item: NewsItem) -> str:
    """متن ترکیبی عنوان + خلاصه + دسته‌بندی برای جستجوی کلیدواژه."""
    parts = [
        normalize_persian(item.title   or "").lower(),
        normalize_persian(item.summary or "").lower(),
        " ".join(item.category or []).lower(),
    ]
    return " ".join(p for p in parts if p)


def _calc_priority(keyword_score: float, weight_boost: float) -> float:
    """
    امتیاز اولویت نهایی را از keyword_score و weight_boost حساب می‌کند.

    فرمول: keyword_score × weight_boost
    سقف: ۱۰.۰
    """
    return min(keyword_score * weight_boost, 10.0)


# ══════════════════════════════════════════════════════════════════════
#  توابع کمکی
# ══════════════════════════════════════════════════════════════════════

def get_high_priority(items: List[NewsItem]) -> List[NewsItem]:
    """خبرهای با اولویت بالا را برمی‌گرداند."""
    return [
        x for x in items
        if (x.priority_score or 0) >= PIPELINE_PRIORITY_HIGH_SCORE
    ]


def get_medium_priority(items: List[NewsItem]) -> List[NewsItem]:
    """خبرهای با اولویت متوسط را برمی‌گرداند."""
    return [
        x for x in items
        if PIPELINE_PRIORITY_MED_SCORE
        <= (x.priority_score or 0)
        < PIPELINE_PRIORITY_HIGH_SCORE
    ]


def priority_label(score: float) -> str:
    """برچسب متنی اولویت را برمی‌گرداند."""
    if score >= PIPELINE_PRIORITY_HIGH_SCORE:
        return "🔴 بالا"
    if score >= PIPELINE_PRIORITY_MED_SCORE:
        return "🟡 متوسط"
    return "🟢 پایین"
