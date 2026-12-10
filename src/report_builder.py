# src/report_builder.py
# ECO INTELLIGENCE v5.1 — ساخت داده گزارش مدیریتی

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.config import (
    REPORT_LOOKBACK_HOURS,
    REPORT_ORGANIZATION_NAME,
    REPORT_ORGANIZATION_SHORT,
    REPORT_TOP_NEWS_COUNT,
)
from src.models import NewsItem
from src.storage import Storage
from src.topic_tracker import TopicTracker
from src.source_health import SourceHealthTracker
from src.usage import UsageTracker
from src.utils import now_shamsi, now_shamsi_full, now_tehran, _utcnow

log = logging.getLogger("eco.pipeline.report_builder")


# ══════════════════════════════════════════════════════════════════════
#  مدل داده گزارش
# ══════════════════════════════════════════════════════════════════════

@dataclass
class ReportData:
    """ساختار داده کامل یک گزارش مدیریتی."""

    # اطلاعات پایه
    session: str                      # "morning" | "evening"
    shamsi_date: str                  # «۱۴۰۵/۰۹/۱۹»
    shamsi_datetime: str              # «۱۴۰۵/۰۹/۱۹ — ۰۶:۳۰»
    organization: str = REPORT_ORGANIZATION_NAME
    organization_short: str = REPORT_ORGANIZATION_SHORT

    # آمار کمی
    total_news: int = 0
    national_news: int = 0
    international_news: int = 0
    high_priority_count: int = 0
    medium_priority_count: int = 0
    low_priority_count: int = 0
    positive_sentiment: int = 0
    negative_sentiment: int = 0
    neutral_sentiment: int = 0
    ai_analyzed_count: int = 0
    sources_active: int = 0
    sources_total: int = 0

    # محتوا
    top_news: List[NewsItem] = field(default_factory=list)
    all_news: List[NewsItem] = field(default_factory=list)
    topics: List[Dict[str, Any]] = field(default_factory=list)
    action_items: List[str] = field(default_factory=list)

    # تحلیل کیفی
    executive_summary: str = ""
    key_findings: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)

    # وضعیت سیستم
    source_health: Dict[str, Any] = field(default_factory=dict)
    ai_usage: Dict[str, Any] = field(default_factory=dict)
    run_stats: List[Dict[str, Any]] = field(default_factory=list)


# ══════════════════════════════════════════════════════════════════════
#  تابع اصلی
# ══════════════════════════════════════════════════════════════════════

def build_report(session: str) -> ReportData:
    """
    داده کامل یک گزارش مدیریتی را می‌سازد.

    Args:
        session: "morning" | "evening"

    Returns:
        ReportData آماده برای PDF/Word
    """
    log.info("ساخت گزارش: session=%s", session)

    storage = Storage()
    health  = SourceHealthTracker()
    usage   = UsageTracker()
    topics  = TopicTracker()

    report = ReportData(
        session=session,
        shamsi_date=now_shamsi(),
        shamsi_datetime=now_shamsi_full(),
    )

    # ── اخبار ─────────────────────────────────────────────────────────
    news_items = storage.get_recent_news(
        hours=REPORT_LOOKBACK_HOURS,
        max_items=500,
    )
    report.all_news = news_items

    # ── آمار کمی ──────────────────────────────────────────────────────
    _fill_stats(report, news_items)

    # ── برترین خبرها ──────────────────────────────────────────────────
    report.top_news = _select_top_news(news_items, REPORT_TOP_NEWS_COUNT)

    # ── موضوعات ───────────────────────────────────────────────────────
    report.topics = topics.get_top_topics(top_n=8)

    # ── اقدامات مورد نیاز ─────────────────────────────────────────────
    report.action_items = _extract_actions(news_items)

    # ── تحلیل کیفی ───────────────────────────────────────────────────
    _fill_qualitative(report)

    # ── وضعیت سیستم ──────────────────────────────────────────────────
    report.source_health = health.get_summary()
    report.ai_usage      = usage.get_summary()
    report.run_stats     = storage.get_run_stats(last_n=12)

    log.info(
        "گزارش آماده: %d خبر | %d اولویت‌بالا | %d اقدام",
        report.total_news,
        report.high_priority_count,
        len(report.action_items),
    )
    return report


# ══════════════════════════════════════════════════════════════════════
#  توابع کمکی
# ══════════════════════════════════════════════════════════════════════

def _fill_stats(report: ReportData, items: List[NewsItem]) -> None:
    """آمار کمی گزارش را پر می‌کند."""
    from src.config import PIPELINE_PRIORITY_HIGH_SCORE, PIPELINE_PRIORITY_MED_SCORE

    report.total_news = len(items)

    for item in items:
        # محدوده جغرافیایی
        if item.geo_scope in ("national", "provincial"):
            report.national_news += 1
        else:
            report.international_news += 1

        # اولویت
        score = item.priority_score or 0
        if score >= PIPELINE_PRIORITY_HIGH_SCORE:
            report.high_priority_count += 1
        elif score >= PIPELINE_PRIORITY_MED_SCORE:
            report.medium_priority_count += 1
        else:
            report.low_priority_count += 1

        # sentiment
        if item.sentiment == "منفی":
            report.negative_sentiment += 1
        elif item.sentiment == "مثبت":
            report.positive_sentiment += 1
        else:
            report.neutral_sentiment += 1

        # AI
        if item.ai_analyzed:
            report.ai_analyzed_count += 1


def _select_top_news(
    items: List[NewsItem], top_n: int
) -> List[NewsItem]:
    """برترین خبرها را بر اساس priority_score انتخاب می‌کند."""
    sorted_items = sorted(
        items,
        key=lambda x: (x.priority_score or 0),
        reverse=True,
    )
    return sorted_items[:top_n]


def _extract_actions(items: List[NewsItem]) -> List[str]:
    """پیشنهادات اقدام را از خبرهای تحلیل‌شده استخراج می‌کند."""
    actions: List[str] = []
    seen: set = set()

    for item in items:
        if item.action_needed:
            action = item.action_needed.strip()
            # حذف تکراری
            key = action[:50].lower()
            if key not in seen and len(action) > 10:
                seen.add(key)
                actions.append(action)

        if len(actions) >= 10:
            break

    return actions


def _fill_qualitative(report: ReportData) -> None:
    """تحلیل کیفی و خلاصه مدیریتی را پر می‌کند."""

    session_label = "صبح" if report.session == "morning" else "عصر"

    # خلاصه مدیریتی
    neg_pct = (
        (report.negative_sentiment / report.total_news * 100)
        if report.total_news > 0 else 0
    )
    pos_pct = (
        (report.positive_sentiment / report.total_news * 100)
        if report.total_news > 0 else 0
    )

    report.executive_summary = (
        f"در گزارش {session_label} مورخ {report.shamsi_date}، "
        f"مجموع {report.total_news} خبر محیط‌زیستی پایش شد. "
        f"{report.high_priority_count} خبر با اولویت بالا شناسایی گردید. "
        f"فضای رسانه‌ای {neg_pct:.0f}٪ منفی و {pos_pct:.0f}٪ مثبت بود."
    )

    # یافته‌های کلیدی
    findings: List[str] = []

    if report.high_priority_count > 0:
        findings.append(
            f"{report.high_priority_count} خبر با اولویت فوری "
            f"نیازمند توجه مدیریت است"
        )

    if report.negative_sentiment > report.positive_sentiment:
        findings.append(
            f"فضای رسانه‌ای غالباً منفی است "
            f"({report.negative_sentiment} خبر منفی)"
        )
    elif report.positive_sentiment > 0:
        findings.append(
            f"{report.positive_sentiment} خبر مثبت و "
            f"موفقیت‌آمیز در حوزه محیط زیست گزارش شد"
        )

    if report.national_news > 0:
        findings.append(
            f"{report.national_news} خبر داخلی و "
            f"{report.international_news} خبر بین‌المللی پایش شد"
        )

    report.key_findings = findings

    # توصیه‌ها
    recs: List[str] = []

    if report.high_priority_count >= 3:
        recs.append(
            "تشکیل جلسه فوری با معاونت‌های مرتبط برای بررسی اخبار بحرانی"
        )

    if report.action_items:
        recs.append(
            f"پیگیری {len(report.action_items)} اقدام شناسایی‌شده "
            f"در این دوره پایش"
        )

    source_health = report.source_health
    if source_health.get("failure_rate", 0) > 0.5:
        recs.append(
            "بررسی و رفع مشکل منابع خبری غیرفعال برای بهبود پوشش رسانه‌ای"
        )

    recs.append("ارسال گزارش به کارشناسان استانی برای اقدام محلی")

    report.recommendations = recs
