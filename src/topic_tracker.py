# src/topic_tracker.py
# ECO Intelligence v5.1 — خوشه‌بندی موضوعات داغ

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

from src.config import DATA_DIR, REPORT_MAX_TOPICS
from src.models import NewsItem
from src.utils import get_now

logger = logging.getLogger(__name__)

class TopicTracker:
    def __init__(self):
        self.storage_path = Path(DATA_DIR) / "topic_clusters.json"
        self.data = self._load_data()

    def _load_data(self) -> Dict[str, Any]:
        if self.storage_path.exists():
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"topics": {}, "last_updated": None}

    def _save_data(self):
        try:
            self.data["last_updated"] = get_now().isoformat()
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def update_with_new_news(self, news_items: List[NewsItem]):
        current_topics = self.data.get("topics", {})
        for item in news_items:
            for topic in item.topics:
                if topic not in current_topics:
                    current_topics[topic] = {"count": 0, "sentiment_sum": 0, "last_seen": get_now().isoformat()}
                stats = current_topics[topic]
                stats["count"] += 1
                s_map = {"positive": 1, "neutral": 0, "negative": -1}
                stats["sentiment_sum"] += s_map.get(item.sentiment, 0)
        self.data["topics"] = current_topics
        self._save_data()

    def get_trending_topics(self, window_hours: int = 24, limit: int = REPORT_MAX_TOPICS) -> List[Dict[str, Any]]:
        trending = []
        for name, info in self.data.get("topics", {}).items():
            trending.append({"name": name, "count": info["count"]})
        trending.sort(key=lambda x: x["count"], reverse=True)
        return trending[:limit]
