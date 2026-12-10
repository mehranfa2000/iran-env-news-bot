# src/filter.py
# ECO Intelligence v5.1 — فیلتر کلیدواژه‌ای اخبار

from __future__ import annotations

import re
from typing import List, Tuple

from src.config import (
    KEYWORDS_EN,
    KEYWORDS_FA,
    MIN_KEYWORD_SCORE,
)
from src.models import NewsItem

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


# ─── compile patterns once ────────────────────────────────────────────────────

def _build_pattern(keywords: List[str]) -> re.Pattern:
    """ساخت regex از لیست کلیدواژه — طولانی‌ترها اول (greedy match)."""
    escaped = [re.escape(kw) for kw in sorted(keywords, key=len, reverse=True)]
    return re.compile("|".join(escaped), re.IGNORECASE)


_PATTERN_FA: re.Pattern = _build_pattern(KEYWORDS_FA)
_PATTERN_EN: re.Pattern = _build_pattern(KEYWORDS_EN)


# ─── scoring ──────────────────────────────────────────────────────────────────

def _score_item(item: NewsItem) -> Tuple[int, List[str]]:
    """
    محاسبه امتیاز کلیدواژه.

    Returns
    -------
    (score, matched_keywords)
    """
    text = " ".join(filter(None, [
        item.title,
        item.summary,
        item.full_text,
    ]))

    if not text.strip():
        return 0, []

    matched: set[str] = set()

    for m in _PATTERN_FA.finditer(text):
        matched.add(m.group(0).strip())

    for m in _PATTERN_EN.finditer(text):
        matched.add(m.group(0).strip())

    return len(matched), sorted(matched)


# ─── public API ───────────────────────────────────────────────────────────────

def filter_items(items: List[NewsItem]) -> List[NewsItem]:
    """
    فیلتر اخبار بر اساس امتیاز کلیدواژه.

    فقط خبرهایی که score >= MIN_KEYWORD_SCORE دارند پذیرفته می‌شوند.
    امتیاز و کلیدواژه‌ها روی item ثبت می‌شوند.
    """
    accepted: List[NewsItem] = []
    rejected = 0

    for item in items:
        score, matched_kws = _score_item(item)
        item.keyword_score = score

        if score >= MIN_KEYWORD_SCORE:
            if matched_kws:
                existing = set(item.keywords or [])
                existing.update(matched_kws)
                item.keywords = sorted(existing)
            accepted.append(item)
        else:
            rejected += 1

    log.info(
        "فیلتر: %d پذیرفته | %d رد شد | از مجموع %d",
        len(accepted), rejected, len(items),
    )
    return accepted


def score_item(item: NewsItem) -> int:
    """امتیاز کلیدواژه یک خبر (برای استفاده خارجی)."""
    score, _ = _score_item(item)
    return score
