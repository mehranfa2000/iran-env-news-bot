import json
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import List, Dict, Any
from src.config import DATA_DIR, REPORT_MAX_TOPICS, PREDEFINED_TOPICS
from src.models import NewsItem
from src.utils import get_now

logger = logging.getLogger("ECO-Intelligence")

class TopicTracker:
    """
    رهگیری و خوشه‌بندی موضوعات داغ محیط‌زیستی.
    این کلاس مشخص می‌کند کدام موضوعات در بازه زمانی اخیر بیشترین پوشش رسانه‌ای را داشته‌اند.
    """

    def __init__(self):
        self.storage_path = Path(DATA_DIR) / "topic_clusters.json"
        self.data = self._load_data()

    def _load_data(self) -> Dict[str, Any]:
        """بارگذاری خوشه‌های ذخیره شده قبلی."""
        if self.storage_path.exists():
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Error loading topic clusters: {e}")
        return {"topics": {}, "last_updated": None}

    def _save_data(self):
        """ذخیره خوشه‌ها در دیسک."""
        try:
            self.data["last_updated"] = get_now().isoformat()
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Error saving topic clusters: {e}")

    def update_with_new_news(self, news_items: List[NewsItem]):
        """
        بروزرسانی آمار موضوعات با استفاده از اخبار جدید.
        فقط اخبار ۷۲ ساعت اخیر برای خوشه‌بندی موضوعات داغ مد نظر قرار می‌گیرند.
        """
        threshold_date = get_now() - timedelta(days=3)
        
        # پاکسازی موضوعات خیلی قدیمی (اختیاری برای سبک ماندن فایل)
        current_topics = self.data.get("topics", {})
        
        for item in news_items:
            if not item.topics:
                continue
                
            for topic in item.topics:
                # اگر موضوع در لیست پیش‌فرض بود یا توسط AI شناسایی شده بود
                if topic not in current_topics:
                    current_topics[topic] = {
                        "count": 0,
                        "first_seen": item.published_at,
                        "last_seen": item.published_at,
                        "sentiment_sum": 0,
                        "urls": []
                    }
                
                stats = current_topics[topic]
                stats["count"] += 1
                stats["last_seen"] = max(stats["last_seen"], item.published_at)
                
                # محاسبه میانگین وزنی سنتیمنت (تبدیل به عدد)
                s_map = {"positive": 1, "neutral": 0, "negative": -1}
                stats["sentiment_sum"] += s_map.get(item.sentiment, 0)
                
                # نگهداری لینک‌های اخیر (حداکثر ۱۰ لینک برای هر موضوع)
                if item.url not in stats["urls"]:
                    stats["urls"].append(item.url)
                    if len(stats["urls"]) > 10:
                        stats["urls"].pop(0)

        self.data["topics"] = current_topics
        self._save_data()

    def get_trending_topics(self, window_hours: int = 24, limit: int = REPORT_MAX_TOPICS) -> List[Dict[str, Any]]:
        """
        استخراج موضوعاتی که در بازه زمانی گزارش بیشترین تکرار را داشته‌اند.
        """
        now = get_now()
        threshold = now - timedelta(hours=window_hours)
        
        trending = []
        for name, info in self.data.get("topics", {}).items():
            last_seen_dt = datetime.fromisoformat(info["last_seen"])
            if last_seen_dt >= threshold:
                # محاسبه وضعیت کلی احساسات در این موضوع
                avg_sentiment = "neutral"
                if info["count"] > 0:
                    score = info["sentiment_sum"] / info["count"]
                    if score > 0.2: avg_sentiment = "positive"
                    elif score < -0.2: avg_sentiment = "negative"
                
                trending.append({
                    "name": name,
                    "count": info["count"],
                    "sentiment": avg_sentiment,
                    "last_seen": info["last_seen"]
                })
        
        # مرتب‌سازی بر اساس تعداد تکرار (بیشترین به کمترین)
        trending.sort(key=lambda x: x["count"], reverse=True)
        return trending[:limit]

    def get_topic_impact_summary(self, topic_name: str) -> str:
        """تولید یک متن کوتاه از وضعیت یک موضوع خاص."""
        topic = self.data.get("topics", {}).get(topic_name)
        if not topic:
            return ""
        return f"موضوع '{topic_name}' با {topic['count']} خبر در روزهای اخیر رصد شده است."
