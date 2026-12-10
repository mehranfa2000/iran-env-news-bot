import logging
from datetime import timedelta
from typing import List, Dict, Optional
from google import genai

from src.config import (
    GEMINI_API_KEY, AI_MODEL, REPORT_NEWS_WINDOW_HOURS,
    REPORT_TOP_NEWS_COUNT, REPORT_MAX_TOPICS,
    ORGANIZATION_NAME, REPORT_VERSION, REPORT_AUTHOR
)
from src.models import NewsItem, ReportData, RunStats
from src.storage import NewsStorage
from src.source_health import SourceHealthTracker
from src.topic_tracker import TopicTracker
from src.utils import get_now, get_shamsi_date

logger = logging.getLogger("ECO-Intelligence")

class ReportBuilder:
    """
    سازنده داده‌های گزارش مدیریتی.
    این کلاس اطلاعات را از دیتابیس و تحلیل‌گرها جمع‌آوری کرده و خلاصه هوش مصنوعی را تولید می‌کند.
    """

    def __init__(self, storage: NewsStorage):
        self.storage = storage
        self.health_tracker = SourceHealthTracker()
        self.topic_tracker = TopicTracker()
        self.client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

    def build_report_data(self, session: str) -> Optional[ReportData]:
        """ساخت پکیج کامل داده‌های گزارش برای یک بازه زمانی."""
        now = get_now()
        window_start = now - timedelta(hours=REPORT_NEWS_WINDOW_HOURS)
        
        # ۱. استخراج اخبار بازه زمانی
        all_news = self.storage.load_all_news()
        session_news = [
            n for n in all_news 
            if datetime.fromisoformat(n.published_at) >= window_start
        ]
        
        if not session_news:
            logger.warning(f"No news found for {session} report window.")
            # حتی اگر خبری نباشد، گزارش خالی با آمار صفر ساخته می‌شود
        
        # ۲. تحلیل آماری
        stats_data = self._calculate_stats(session_news)
        
        # ۳. استخراج ۵ خبر برتر (بر اساس اولویت و امتیاز کلمات کلیدی)
        top_news = sorted(
            session_news, 
            key=lambda x: ({"high": 3, "medium": 2, "low": 1}.get(x.priority, 0), x.keyword_score),
            reverse=True
        )[:REPORT_TOP_NEWS_COUNT]
        
        # ۴. موضوعات داغ
        trending_topics = self.topic_tracker.get_trending_topics(
            window_hours=REPORT_NEWS_WINDOW_HOURS, 
            limit=REPORT_MAX_TOPICS
        )
        
        # ۵. وضعیت منابع
        health_status = self.health_tracker.get_health_summary()
        
        # ۶. تولید خلاصه مدیریتی و پیشنهادات توسط AI
        ai_summary, recommendations = self._generate_ai_synthesis(session_news, trending_topics)
        
        # ۷. دریافت آمار آخرین اجراها
        run_history = self.storage.load_run_stats()
        latest_runs = run_history[-5:] if isinstance(run_history, list) else []

        return ReportData(
            session=session,
            shamsi_date=get_shamsi_date(now),
            generated_at=now.isoformat(),
            window_hours=REPORT_NEWS_WINDOW_HOURS,
            total_articles=len(all_news),
            new_articles=len(session_news),
            sources_active=health_status["active_sources"],
            sources_total=health_status["total_sources"],
            top_news=top_news,
            topics_summary=trending_topics,
            sentiment_counts=stats_data["sentiment"],
            priority_counts=stats_data["priority"],
            geo_counts=stats_data["geo"],
            source_stats=health_status["status_map"],
            ai_summary=ai_summary,
            recommendations=recommendations,
            run_stats=latest_runs
        )

    def _calculate_stats(self, news_list: List[NewsItem]) -> Dict[str, Dict[str, int]]:
        """محاسبه توزیع آماری پارامترهای مختلف."""
        stats = {
            "sentiment": {"positive": 0, "neutral": 0, "negative": 0},
            "priority": {"high": 0, "medium": 0, "low": 0},
            "geo": {"national": 0, "provincial": 0, "international": 0}
        }
        
        for item in news_list:
            if item.sentiment in stats["sentiment"]:
                stats["sentiment"][item.sentiment] += 1
            if item.priority in stats["priority"]:
                stats["priority"][item.priority] += 1
            if item.geo_scope in stats["geo"]:
                stats["geo"][item.geo_scope] += 1
                
        return stats

    def _generate_ai_synthesis(self, news: List[NewsItem], topics: List[Dict]) -> (str, List[str]):
        """استفاده از هوش مصنوعی برای سنتز اخبار و ارائه پیشنهاد اقدام."""
        if not self.client or not news:
            return "خلاصه به دلیل محدودیت فنی یا نبود خبر در این بازه تولید نشد.", ["بررسی دستی اخبار مهم."]

        # ساخت متنی از عناوین برای ورودی AI
        titles_blob = "\n".join([f"- {n.title} (منبع: {n.source_name} | اولویت: {n.priority})" for n in news[:40]])
        topics_str = ", ".join([t['name'] for t in topics])

        prompt = f"""
        شما تحلیلگر ارشد سازمان حفاظت محیط زیست هستید. 
        با توجه به لیست عناوین اخبار زیر که در ۲۴ ساعت اخیر منتشر شده و موضوعات داغ ({topics_str}):
        
        {titles_blob}
        
        وظایف:
        ۱. یک 'خلاصه مدیریتی' (Executive Summary) در ۳ تا ۴ جمله بنویسید که فضای رسانه‌ای محیط زیست کشور را در این بازه تحلیل کند. لحن رسمی و تحلیلی باشد.
        ۲. بر اساس اخبار، ۳ مورد 'پیشنهاد اقدام' (Actionable Recommendations) کوتاه و عملیاتی برای مدیران سازمان بنویسید.
        
        پاسخ را دقیقاً در قالب زیر بدهید:
        SUMMARY: [متن خلاصه]
        ACTIONS:
        - [پیشنهاد ۱]
        - [پیشنهاد ۲]
        - [پیشنهاد ۳]
        """

        try:
            response = self.client.models.generate_content(
                model=AI_MODEL,
                contents=prompt
            )
            text = response.text
            
            # پارس کردن پاسخ
            summary_part = "خلاصه در دسترس نیست."
            actions = []
            
            if "SUMMARY:" in text and "ACTIONS:" in text:
                parts = text.split("ACTIONS:")
                summary_part = parts[0].replace("SUMMARY:", "").strip()
                actions_text = parts[1].strip()
                actions = [line.strip("- ").strip() for line in actions_text.split("\n") if line.strip()]
            
            return summary_part, actions[:3]

        except Exception as e:
            logger.error(f"AI Synthesis failed: {e}")
            return "خطا در تحلیل هوشمند محتوا.", ["پیگیری خبرهای دارای اولویت بالا."]
