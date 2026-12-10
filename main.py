import sys
import logging
from datetime import datetime
from src.config import (
    MAX_ANALYZE_PER_RUN, MAX_SEND_PER_RUN, 
    MIN_PRIORITY_TO_SEND, ORGANIZATION_NAME_EN
)
from src.models import RunStats, RunStatus
from src.storage import NewsStorage
from src.collector import NewsCollector
from src.filter import ContentFilter
from src.analyzer import ContentAnalyzer
from src.sender import NewsSender
from src.source_health import SourceHealthTracker
from src.admin_bot import AdminBot
from src.logging_setup import setup_logging
from src.utils import get_now

# راه‌اندازی لاگر اصلی
logger = setup_logging("pipeline")

def run_pipeline():
    """اجرای چرخه کامل پایش، تحلیل و اطلاع‌رسانی ساعتی."""
    start_time = get_now()
    logger.info(f"--- Starting ECO Intelligence Pipeline v5.1.0 at {start_time} ---")
    
    # مقداردهی اولیه کامپوننت‌ها
    storage = NewsStorage()
    collector = NewsCollector()
    content_filter = ContentFilter()
    analyzer = ContentAnalyzer()
    sender = NewsSender()
    health_tracker = SourceHealthTracker()
    admin_bot = AdminBot()
    
    stats = RunStats(
        started_at=start_time.isoformat(),
        finished_at="",
        duration_seconds=0,
        status=RunStatus.RUNNING,
        note="",
        feeds_attempted=0,
        feeds_successful=0,
        articles_fetched=0,
        articles_filtered=0,
        articles_new=0,
        articles_dupes=0,
        articles_analyzed=0,
        articles_sent=0
    )

    try:
        # ۱. جمع‌آوری اخبار از تمام فیدها
        raw_items, fetch_stats = collector.collect_all()
        stats.feeds_attempted = fetch_stats["attempted"]
        stats.feeds_successful = fetch_stats["successful"]
        stats.articles_fetched = len(raw_items)
        
        # بروزرسانی سلامت منابع در دیسک
        health_tracker.update_from_run(fetch_stats["details"])

        # ۲. فیلتر کردن اخبار غیر مرتبط با محیط‌زیست
        filtered_items = content_filter.filter_batch(raw_items)
        stats.articles_filtered = len(filtered_items)
        
        # ۳. شناسایی اخبار جدید (حذف تکراری‌ها)
        new_items, dupes_count = storage.add_news_items(filtered_items)
        stats.articles_new = len(new_items)
        stats.articles_dupes = dupes_count
        
        if not new_items:
            stats.note = "No new environmental news found in this run."
            logger.info(stats.note)
        else:
            # ۴. تحلیل هوشمند (AI) برای اخبار جدید (با رعایت سقف مصرف)
            to_analyze = new_items[:MAX_ANALYZE_PER_RUN]
            analyzed_items = analyzer.analyze_batch(to_analyze)
            stats.articles_analyzed = len(analyzed_items)
            
            # ذخیره نتایج تحلیل شده
            storage.update_analyzed_items(analyzed_items)
            
            # ۵. ارسال اخبار فوری و مهم به تلگرام
            # فقط اخباری که اولویت بالا دارند یا از فیلتر اولویت عبور می‌کنند
            to_send = [
                item for item in analyzed_items 
                if item.priority in ["high", "medium"] 
                or item.keyword_score > 70
            ][:MAX_SEND_PER_RUN]
            
            sent_count = sender.send_urgent_news(to_send)
            stats.articles_sent = sent_count
            
            stats.note = f"Processed {len(new_items)} new items. Sent {sent_count} alerts."

        stats.status = RunStatus.SUCCESS
        
    except Exception as e:
        logger.error(f"Pipeline crashed: {e}", exc_info=True)
        stats.status = RunStatus.FAILED
        stats.note = f"Error: {str(e)}"
        admin_bot.send_critical_alert("Pipeline Failure", str(e))

    finally:
        # اتمام عملیات و ثبت آمار
        end_time = get_now()
        stats.finished_at = end_time.isoformat()
        stats.duration_seconds = int((end_time - start_time).total_seconds())
        
        storage.save_run_stats(stats)
        admin_bot.send_run_report(stats)
        logger.info(f"--- Pipeline Finished. Status: {stats.status} ---")

if __name__ == "__main__":
    run_pipeline()
