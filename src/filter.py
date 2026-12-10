# src/filter.py
# -*- coding: utf-8 -*-
"""
Filter (v5.1)
-------------
وظیفه: تبدیل RawArticle → FilterResult و تصمیم‌گیری برای ورود به چرخه تحلیل/ارسال.

این فایل:
- امتیازدهی بر اساس کلمات کلیدی (config.KEYWORDS)
- تشخیص category از CATEGORY_MAP (config.CATEGORY_MAP)
- تشخیص critical (بر اساس Keyword.critical یا دسته‌های critical)
- تشخیص related_to_org (بر اساس Keyword.related_to_org و ORG_RELATED_KEYWORDS)
- اعمال blacklist (config.BLACKLIST)
- اعمال تقویت امتیاز برای منابع dedicated و weight_boost فید + boost سازمان
- خروجی: FilterResult برای هر مقاله خام

نکات طراحی:
- فیلتر باید deterministic و سریع باشد (اجرا ساعتی).
- تحلیل sentiment/priority/خلاصه مدیریتی در analyzer/report_builder انجام می‌شود.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Iterable, List, Tuple, Dict

from .config import (
    BLACKLIST,
    CATEGORY_MAP,
    DEFAULT_CATEGORY,
    FILTER_ORG_BOOST,
    KEYWORDS,
)
from .models import FilterResult, RawArticle
from .utils import normalize_whitespace, sanitize_html, truncate

log = logging.getLogger(__name__)


# -------------------------
# Normalization / Tokenizing
# -------------------------

_PERSIAN_ARABIC_NORMALIZE = [
    ("ي", "ی"),
    ("ك", "ک"),
    ("ۀ", "ه"),
    ("ة", "ه"),
    ("ؤ", "و"),
    ("إ", "ا"),
    ("أ", "ا"),
    ("ٱ", "ا"),
]


def normalize_fa(text: str) -> str:
    """
    یک نرمال‌سازی سبک برای فارسی/عربی که:
    - نویسه‌های عربی/فارسی را یکدست می‌کند
    - نیم‌فاصله/فاصله‌ها را مرتب می‌کند
    - حروف را lower می‌کند (برای انگلیسی)
    """
    if not text:
        return ""
    t = sanitize_html(text)
    t = normalize_whitespace(t)
    for a, b in _PERSIAN_ARABIC_NORMALIZE:
        t = t.replace(a, b)
    # lower برای انگلیسی/لاتین
    t = t.lower()
    return t


def build_search_text(article: RawArticle) -> str:
    """
    متن مبنا برای جست‌وجو/امتیازدهی.
    """
    parts = [
        article.title or "",
        article.summary or "",
        article.source_name or "",
    ]
    return normalize_fa(" \n ".join(parts))


# -------------------------
# Keyword compilation
# -------------------------

@dataclass(frozen=True)
class _CompiledKeyword:
    word: str
    weight: float
    critical: bool
    related_to_org: bool
    pattern: re.Pattern


def _compile_keywords() -> List[_CompiledKeyword]:
    compiled: List[_CompiledKeyword] = []
    for kw in KEYWORDS:
        w = (kw.word or "").strip()
        if not w:
            continue

        # کلمات فارسی معمولاً فاصله دارند؛ به شکل substring هم جواب می‌دهد،
        # اما با regex مرزی، false-positive کمتر می‌شود.
        # اگر کلمه شامل فاصله/کاراکترهای غیر word باشد، مرز را سخت نمی‌گیریم.
        safe = re.escape(normalize_fa(w))
        if re.search(r"\s", w):
            pat = re.compile(safe)
        else:
            # مرز تقریبی: برای فارسی \b همیشه دقیق نیست، ولی کمک می‌کند
            pat = re.compile(rf"(?<!\w){safe}(?!\w)")

        compiled.append(
            _CompiledKeyword(
                word=w,
                weight=float(getattr(kw, "weight", 1.0) or 1.0),
                critical=bool(getattr(kw, "critical", False)),
                related_to_org=bool(getattr(kw, "related_to_org", False)),
                pattern=pat,
            )
        )
    return compiled


_COMPILED_KEYWORDS: List[_CompiledKeyword] = _compile_keywords()


def _compile_blacklist() -> List[re.Pattern]:
    pats: List[re.Pattern] = []
    for b in BLACKLIST:
        b = (b or "").strip()
        if not b:
            continue
        pats.append(re.compile(re.escape(normalize_fa(b))))
    return pats


_BLACKLIST_PATTERNS = _compile_blacklist()


# -------------------------
# Category scoring
# -------------------------

@dataclass(frozen=True)
class _CompiledCategory:
    key: str
    critical: bool
    keywords: List[re.Pattern]


def _compile_categories() -> Dict[str, _CompiledCategory]:
    out: Dict[str, _CompiledCategory] = {}
    for key, cfg in CATEGORY_MAP.items():
        kws = []
        for w in (cfg.keywords or []):
            w = (w or "").strip()
            if not w:
                continue
            kws.append(re.compile(re.escape(normalize_fa(w))))
        out[key] = _CompiledCategory(key=key, critical=bool(cfg.critical), keywords=kws)
    return out


_COMPILED_CATEGORIES: Dict[str, _CompiledCategory] = _compile_categories()


def _match_category(text: str) -> Tuple[str, float]:
    """
    تشخیص دسته با امتیاز ساده: تعداد keyword های category که match می‌شوند.
    خروجی: (category_key, score_boost)
    """
    best_key = DEFAULT_CATEGORY
    best_score = 0.0

    for key, cat in _COMPILED_CATEGORIES.items():
        if not cat.keywords:
            continue
        hits = 0
        for p in cat.keywords:
            if p.search(text):
                hits += 1
        if hits <= 0:
            continue

        score = float(hits)
        # دسته critical یک boost کوچک می‌گیرد تا جلوتر بیاید
        if cat.critical:
            score += 0.5

        if score > best_score:
            best_score = score
            best_key = key

    return best_key, best_score


# -------------------------
# Scoring
# -------------------------

def _keyword_hits(text: str) -> Tuple[float, List[str], bool, bool]:
    """
    خروجی:
      (score, matched_words, is_critical, related_to_org)
    """
    score = 0.0
    matched: List[str] = []
    is_critical = False
    related_to_org = False

    for kw in _COMPILED_KEYWORDS:
        if kw.pattern.search(text):
            score += kw.weight
            matched.append(kw.word)
            if kw.critical:
                is_critical = True
            if kw.related_to_org:
                related_to_org = True

    return score, matched, is_critical, related_to_org


def _is_blacklisted(text: str) -> bool:
    for p in _BLACKLIST_PATTERNS:
        if p.search(text):
            return True
    return False


def _source_boost(article: RawArticle) -> float:
    """
    boost امتیاز براساس ویژگی‌های فید.
    - dedicated: تمرکز روی محیط‌زیست/سازمان → ضریب بیشتر
    - weight_boost: وزن دستی تعریف‌شده در config
    """
    boost = 1.0
    if getattr(article, "feed_dedicated", False):
        boost *= 1.15
    try:
        wb = float(getattr(article, "feed_weight_boost", 1.0) or 1.0)
        if wb <= 0:
            wb = 1.0
        boost *= wb
    except Exception:
        pass
    return boost


def _org_boost(related_to_org: bool) -> float:
    """
    اگر خبر به سازمان مرتبط باشد، امتیازش تقویت می‌شود.
    """
    if related_to_org:
        return float(FILTER_ORG_BOOST)
    return 1.0


# -------------------------
# Main API
# -------------------------

def filter_one(article: RawArticle, min_score: float = 1.0) -> FilterResult:
    """
    یک RawArticle را بررسی می‌کند و FilterResult برمی‌گرداند.
    """
    # متن جست‌وجو
    text = build_search_text(article)

    # بلاک‌لیست
    if _is_blacklisted(text):
        return FilterResult(
            article=article,
            passed=False,
            score=0.0,
            category=DEFAULT_CATEGORY,
            matched_keywords=[],
            is_critical=False,
            related_to_org=False,
            reject_reason="blacklist",
        )

    # امتیاز keyword ها
    kw_score, matched, kw_critical, related_to_org = _keyword_hits(text)

    # دسته‌بندی
    category, cat_score = _match_category(text)

    # critical بودن از:
    # 1) critical keyword
    # 2) critical category
    is_critical = bool(kw_critical or _COMPILED_CATEGORIES.get(category, _CompiledCategory(category, False, [])).critical)

    # امتیاز نهایی با boost ها
    base_score = kw_score + cat_score
    score = base_score * _source_boost(article) * _org_boost(related_to_org)

    passed = bool(score >= float(min_score) or is_critical)

    reject_reason = ""
    if not passed:
        # علت دقیق‌تر:
        if base_score <= 0.0001:
            reject_reason = "no_keyword_match"
        else:
            reject_reason = f"score_below_threshold({score:.2f}<{min_score:.2f})"

    # title/summary اگر خیلی خالی بود، به لحاظ کیفیت کمی پایین‌تر حساب کنیم
    # (اما رد قطعی نمی‌کنیم چون بعضی فیدها خلاصه ندارند)
    if passed and (not (article.title or "").strip()):
        # امتیاز را کمی کم می‌کنیم اما passed را نگه می‌داریم
        score *= 0.9

    return FilterResult(
        article=article,
        passed=passed,
        score=float(score),
        category=category,
        matched_keywords=matched[:50],  # جلوگیری از طول غیرضروری
        is_critical=is_critical,
        related_to_org=related_to_org,
        reject_reason=reject_reason,
    )


def filter_many(raw_articles: Iterable[RawArticle], min_score: float = 1.0) -> Tuple[List[FilterResult], Dict[str, object]]:
    """
    فیلتر کردن مجموعه‌ای از RawArticle ها.
    خروجی:
      - results: لیست FilterResult
      - metrics: آمار خلاصه برای RunStats/health
    """
    results: List[FilterResult] = []
    passed = 0
    rejected = 0
    critical = 0
    org_related = 0

    by_category: Dict[str, int] = {}

    for a in raw_articles:
        r = filter_one(a, min_score=min_score)
        results.append(r)

        if r.passed:
            passed += 1
        else:
            rejected += 1

        if r.is_critical:
            critical += 1
        if r.related_to_org:
            org_related += 1

        by_category[r.category] = by_category.get(r.category, 0) + 1

    metrics = {
        "raw_total": len(list(raw_articles)) if not isinstance(raw_articles, list) else len(raw_articles),
        "results_total": len(results),
        "passed": passed,
        "rejected": rejected,
        "critical": critical,
        "org_related": org_related,
        "by_category": by_category,
    }

    # اگر raw_articles iterator بوده، بالا len را مصرف کرده؛ ولی ما raw_articles را
    # قبلاً پیمایش کرده‌ایم. برای جلوگیری از bug، بهتر است raw_articles را list کنیم.
    # اینجا اصلاح می‌کنیم: metrics["raw_total"] را از results می‌گیریم.
    metrics["raw_total"] = len(results)

    log.info(
        "Filter done | raw=%s passed=%s rejected=%s critical=%s org_related=%s",
        metrics["raw_total"],
        passed,
        rejected,
        critical,
        org_related,
    )

    return results, metrics


def debug_filter_snapshot(results: Iterable[FilterResult], limit: int = 10) -> List[dict]:
    """
    خروجی خلاصه برای healthcheck/debug (بدون متن کامل).
    """
    out: List[dict] = []
    for i, r in enumerate(results):
        if i >= limit:
            break
        a = r.article
        out.append(
            {
                "uid": a.uid,
                "passed": r.passed,
                "score": round(float(r.score), 2),
                "category": r.category,
                "is_critical": r.is_critical,
                "related_to_org": r.related_to_org,
                "matched_keywords": r.matched_keywords[:10],
                "title": truncate(a.title or "", 120),
                "source": a.source_name,
            }
        )
    return out


__all__ = [
    "normalize_fa",
    "build_search_text",
    "filter_one",
    "filter_many",
    "debug_filter_snapshot",
]
