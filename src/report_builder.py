# src/report_builder.py
# ECO Intelligence v5.1 — موتور ساخت گزارش‌های مدیریتی

from __future__ import annotations

from datetime import timedelta
from typing import List
from src.config import REPORT_NEWS_WINDOW_HOURS, REPORT_TOP_NEWS_COUNT
from src.models import NewsItem, ReportData
from src.storage import Storage as NewsStorage
from src.utils import get_now, now_shamsi

class ReportBuilder:
    def __init__(self):
        self.storage = NewsStorage()

    def build_report_data(self, session: str = "morning") -> ReportData:
        now = get_now()
        recent_news = self.storage.get_recent_items(hours=REPORT_NEWS_WINDOW_HOURS)
        top_news = sorted(recent_news, key=lambda x: x.keyword_score, reverse=True)[:REPORT_TOP_NEWS_COUNT]

        return ReportData(
            session=session,
            shamsi_date=now_shamsi(),
            generated_at=now,
            window_hours=REPORT_NEWS_WINDOW_HOURS,
            total_articles=len(recent_news),
            new_articles=len(recent_news),
            sources_active=len(set(i.source_name for i in recent_news)),
            sources_total=20,
            top_news=top_news,
            ai_summary="گزارش خلاصه وضعیت پایش رسانه‌ای محیط‌زیست در بازه اخیر.",
            recommendations=["پیگیری موضوعات آلودگی هوا", "پایش اخبار تخصصی آب"],
        )
