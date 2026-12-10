import json
import logging
import hashlib
from pathlib import Path
from datetime import datetime
from typing import List, Tuple, Dict, Any

from src.config import DATA_DIR
from src.models import NewsItem, RunStats

logger = logging.getLogger("ECO-Intelligence")


class NewsStorage:
    """
    مدیریت ذخیره و بازیابی اخبار، آمار اجرا و UID های دیده‌شده.
    تمام داده‌ها به صورت JSON در پوشه data/ نگهداری می‌شوند.
    """

    def __init__(self):
        self.data_dir = Path(DATA_DIR)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.news_path         = self.data_dir / "news.json"
        self.seen_uids_path    = self.data_dir / "seen_uids.json"
        self.run_stats_path    = self.data_dir / "run_stats.json"

        # بارگذاری UID های قبلاً دیده‌شده در حافظه
        self._seen_uids: set = self._load_seen_uids()

    # ================================================================
    # UID MANAGEMENT
    # ================================================================

    def _load_seen_uids(self) -> set:
        """بارگذاری مجموعه UID های دیده‌شده از فایل."""
        if self.seen_uids_path.exists():
            try:
                with open(self.seen_uids_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return set(data)
            except Exception as e:
                logger.error(f"Error loading seen UIDs: {e}")
        return set()

    def _save_seen_uids(self):
        """ذخیره UID های دیده‌شده در فایل."""
        try:
            with open(self.seen_uids_path, "w", encoding="utf-8") as f:
                json.dump(list(self._seen_uids), f, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Error saving seen UIDs: {e}")

    @staticmethod
    def _make_uid(item: NewsItem) -> str:
        """
        ساخت UID یکتا برای هر خبر.
        اگر item.uid پر باشد از همان استفاده می‌شود،
        وگرنه هش URL خبر به عنوان UID محاسبه می‌شود.
        """
        if item.uid:
            return item.uid
        return hashlib.md5(item.url.encode("utf-8")).hexdigest()

    # ================================================================
    # NEWS ITEMS
    # ================================================================

    def load_all_news(self) -> List[NewsItem]:
        """بارگذاری تمام اخبار ذخیره‌شده از فایل JSON."""
        if not self.news_path.exists():
            return []
        try:
            with open(self.news_path, "r", encoding="utf-8") as f:
                raw_list = json.load(f)
            return [NewsItem(**item) for item in raw_list]
        except Exception as e:
            logger.error(f"Error loading news: {e}")
            return []

    def _save_all_news(self, items: List[NewsItem]):
        """ذخیره لیست کامل اخبار در فایل JSON."""
        try:
            with open(self.news_path, "w", encoding="utf-8") as f:
                json.dump(
                    [vars(item) for item in items],
                    f,
                    ensure_ascii=False,
                    indent=2,
                    default=str
                )
        except Exception as e:
            logger.error(f"Error saving news: {e}")

    def add_news_items(
        self, candidates: List[NewsItem]
    ) -> Tuple[List[NewsItem], int]:
        """
        افزودن اخبار جدید به دیتابیس (حذف تکراری‌ها).

        Returns:
            (new_items, dupes_count)
            new_items    : لیست NewsItem هایی که واقعاً جدید بودند
            dupes_count  : تعداد مواردی که قبلاً دیده شده بودند
        """
        existing = self.load_all_news()
        new_items: List[NewsItem] = []
        dupes = 0

        for item in candidates:
            uid = self._make_uid(item)
            item.uid = uid

            if uid in self._seen_uids:
                dupes += 1
                continue

            self._seen_uids.add(uid)
            new_items.append(item)

        if new_items:
            all_items = existing + new_items
            # نگه‌داشتن آخرین ۳۰۰۰ خبر برای جلوگیری از باد کردن فایل
            if len(all_items) > 3000:
                all_items = all_items[-3000:]
            self._save_all_news(all_items)
            self._save_seen_uids()
            logger.info(f"Added {len(new_items)} new items. Dupes: {dupes}")
        else:
            logger.info(f"No new items. All {dupes} were duplicates.")

        return new_items, dupes

    def update_analyzed_items(self, analyzed_items: List[NewsItem]):
        """
        بروزرسانی اخبار تحلیل‌شده در دیتابیس.
        فیلدهای AI (sentiment, priority, geo_scope, topics, ai_analyzed) بروز می‌شوند.
        """
        if not analyzed_items:
            return

        all_news = self.load_all_news()
        uid_map = {item.uid: item for item in analyzed_items}

        updated = 0
        for i, stored in enumerate(all_news):
            if stored.uid in uid_map:
                refreshed = uid_map[stored.uid]
                all_news[i].sentiment    = refreshed.sentiment
                all_news[i].priority     = refreshed.priority
                all_news[i].geo_scope    = refreshed.geo_scope
                all_news[i].topics       = refreshed.topics
                all_news[i].summary      = refreshed.summary
                all_news[i].ai_analyzed  = True
                updated += 1

        self._save_all_news(all_news)
        logger.info(f"Updated {updated} analyzed items in storage.")

    def mark_as_sent(self, uid: str):
        """ثبت زمان ارسال یک خبر به تلگرام."""
        all_news = self.load_all_news()
        for item in all_news:
            if item.uid == uid:
                item.sent_at = datetime.utcnow().isoformat()
                break
        self._save_all_news(all_news)

    # ================================================================
    # RUN STATS
    # ================================================================

    def save_run_stats(self, stats: RunStats):
        """
        افزودن آمار یک اجرا به تاریخچه.
        فرمت ذخیره: {"runs": [...]}
        """
        history = self._load_run_stats_raw()
        history.append(vars(stats))

        # نگه‌داشتن آخرین ۵۰۰ اجرا
        if len(history) > 500:
            history = history[-500:]

        try:
            with open(self.run_stats_path, "w", encoding="utf-8") as f:
                json.dump({"runs": history}, f, ensure_ascii=False, indent=2, default=str)
        except Exception as e:
            logger.error(f"Error saving run stats: {e}")

    def _load_run_stats_raw(self) -> List[Dict[str, Any]]:
        """
        بارگذاری خام تاریخچه اجراها — هر دو فرمت قدیمی و جدید پشتیبانی می‌شوند.
        فرمت قدیمی : [...]
        فرمت جدید  : {"runs": [...]}
        """
        if not self.run_stats_path.exists():
            return []
        try:
            with open(self.run_stats_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and "runs" in data:
                return data["runs"]
        except Exception as e:
            logger.error(f"Error loading run stats: {e}")
        return []

    def load_run_stats(self) -> List[Dict[str, Any]]:
        """API عمومی برای دریافت تاریخچه اجراها."""
        return self._load_run_stats_raw()
