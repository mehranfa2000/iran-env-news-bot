# src/topic_tracker.py
# ECO INTELLIGENCE v5.1 — خوشه‌بندی موضوعی اخبار

from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set

from src.config import (
    TOPIC_MAX_CLUSTERS,
    TOPIC_MIN_CLUSTER_SIZE,
    TOPIC_SIMILARITY_THRESHOLD,
    KEYWORDS_ENVIRONMENT_FA,
)
from src.models import NewsItem
from src.storage import Storage
from src.utils import normalize_persian, _utcnow

log = logging.getLogger("eco.pipeline.topic_tracker")


# ══════════════════════════════════════════════════════════════════════
#  موضوعات از پیش تعریف‌شده
# ══════════════════════════════════════════════════════════════════════

PREDEFINED_TOPICS: Dict[str, List[str]] = {
    "آلودگی_هوا": [
        "آلودگی هوا", "ذرات معلق", "PM2.5", "PM10",
        "اوزون", "گوگرد", "نیتروژن", "مه‌دود", "دود",
    ],
    "آلودگی_آب": [
        "آلودگی آب", "فاضلاب", "رودخانه", "دریاچه",
        "دریای خزر", "خلیج فارس", "ارومیه", "تالاب",
    ],
    "حیات_وحش": [
        "حیات وحش", "یوزپلنگ", "پلنگ", "عقاب", "پرنده",
        "گونه در معرض خطر", "انقراض", "شکار", "صید",
    ],
    "جنگل_و_مراتع": [
        "جنگل", "جنگل‌زدایی", "مرتع", "درخت",
        "آتش‌سوزی جنگل", "قطع درخت", "بیابان‌زایی",
    ],
    "تغییر_اقلیم": [
        "تغییر اقلیم", "گرمایش زمین", "کربن",
        "گازهای گلخانه‌ای", "خشکسالی", "سیل",
    ],
    "پسماند_و_بازیافت": [
        "پسماند", "زباله", "بازیافت", "پلاستیک",
        "دفن زباله", "کمپوست",
    ],
    "انرژی_تجدیدپذیر": [
        "انرژی تجدیدپذیر", "انرژی خورشیدی", "انرژی بادی",
        "پنل خورشیدی", "توربین بادی",
    ],
    "منابع_آب": [
        "منابع آب", "آب زیرزمینی", "سفره آب", "آبخوان",
        "خشکسالی", "بارندگی", "سد", "آبیاری",
    ],
    "پارک_ملی": [
        "پارک ملی", "منطقه حفاظت‌شده", "ذخیره‌گاه",
        "بیوسفر", "گردشگری طبیعت",
    ],
    "آلودگی_خاک": [
        "آلودگی خاک", "فرسایش خاک", "کشاورزی",
        "آفت‌کش", "سم", "کود شیمیایی",
    ],
}


# ══════════════════════════════════════════════════════════════════════
#  تابع اصلی (interface برای main.py)
# ══════════════════════════════════════════════════════════════════════

def assign_topics(items: List[NewsItem]) -> Dict[str, List[str]]:
    """
    به هر خبر موضوعات مرتبط اختصاص می‌دهد
    و خوشه‌های به‌روز‌شده را ذخیره می‌کند.

    Args:
        items: لیست NewsItem تحلیل‌شده

    Returns:
        dict از {topic_name: [uid, ...]} — خوشه‌های به‌روز‌شده
    """
    tracker = TopicTracker()
    updated = tracker.process(items)
    tracker.save()
    return updated


# ══════════════════════════════════════════════════════════════════════
#  کلاس TopicTracker
# ══════════════════════════════════════════════════════════════════════

class TopicTracker:
    """
    خوشه‌بندی موضوعی اخبار با rule-based keyword matching.

    ساختار topic_clusters.json:
    {
      "آلودگی_هوا": {
        "label":    "آلودگی هوا",
        "uids":     ["abc123", ...],
        "count":    5,
        "last_seen": "2026-12-10T06:00:00+00:00"
      },
      ...
    }
    """

    def __init__(self) -> None:
        self._storage = Storage()
        self._clusters: Dict[str, Any] = self._storage.load_topic_clusters()

    # ──────────────────────────────────────────
    #  پردازش اصلی
    # ──────────────────────────────────────────

    def process(
        self, items: List[NewsItem]
    ) -> Dict[str, List[str]]:
        """
        خبرها را موضوع‌بندی می‌کند.

        Returns:
            dict از {topic_key: [uid, ...]} فقط موضوعاتی که آپدیت شدند
        """
        if not items:
            return {}

        updated: Dict[str, List[str]] = defaultdict(list)

        for item in items:
            matched = self._match_topics(item)
            if not matched:
                continue

            # اختصاص موضوع به item
            item.topics = matched

            # به‌روزرسانی خوشه‌ها
            now_iso = _utcnow().isoformat()
            for topic_key in matched:
                cluster = self._clusters.setdefault(
                    topic_key, _empty_cluster(topic_key)
                )
                uid = item.uid
                if uid and uid not in cluster["uids"]:
                    cluster["uids"].append(uid)
                cluster["count"]     = len(cluster["uids"])
                cluster["last_seen"] = now_iso
                updated[topic_key].append(uid or "")

        # پاکسازی خوشه‌های کوچک و قدیمی
        self._prune_clusters()

        log.info(
            "topic_tracker: %d خبر | %d موضوع آپدیت شد",
            len(items), len(updated),
        )
        return dict(updated)

    def _match_topics(self, item: NewsItem) -> List[str]:
        """موضوعات مرتبط با یک خبر را پیدا می‌کند."""
        text = normalize_persian(
            f"{item.title or ''} {item.summary or ''}"
        ).lower()

        matched: List[str] = []
        for topic_key, keywords in PREDEFINED_TOPICS.items():
            for kw in keywords:
                if normalize_persian(kw).lower() in text:
                    matched.append(topic_key)
                    break   # هر موضوع فقط یک بار

        return matched

    # ──────────────────────────────────────────
    #  مدیریت خوشه‌ها
    # ──────────────────────────────────────────

    def _prune_clusters(self) -> None:
        """
        خوشه‌های کوچک‌تر از حد مجاز را حذف می‌کند.
        تعداد خوشه‌ها را به TOPIC_MAX_CLUSTERS محدود می‌کند.
        """
        # حذف خوشه‌های خیلی کوچک
        to_del = [
            k for k, v in self._clusters.items()
            if v.get("count", 0) < TOPIC_MIN_CLUSTER_SIZE
            and k not in PREDEFINED_TOPICS   # موضوعات از پیش تعریف نشوند حذف
        ]
        for k in to_del:
            del self._clusters[k]

        # محدودیت تعداد کل خوشه‌ها
        if len(self._clusters) > TOPIC_MAX_CLUSTERS:
            # مرتب بر اساس count نزولی — کوچک‌ترها حذف
            sorted_keys = sorted(
                self._clusters.keys(),
                key=lambda k: self._clusters[k].get("count", 0),
                reverse=True,
            )
            for k in sorted_keys[TOPIC_MAX_CLUSTERS:]:
                del self._clusters[k]

    def save(self) -> None:
        """خوشه‌ها را ذخیره می‌کند."""
        self._storage.save_topic_clusters(self._clusters)

    # ──────────────────────────────────────────
    #  خواندن
    # ──────────────────────────────────────────

    def get_top_topics(self, top_n: int = 10) -> List[Dict[str, Any]]:
        """پر‌تکرارترین موضوعات را برمی‌گرداند."""
        result = []
        for key, cluster in self._clusters.items():
            result.append({
                "key":       key,
                "label":     cluster.get("label", key),
                "count":     cluster.get("count", 0),
                "last_seen": cluster.get("last_seen"),
            })
        result.sort(key=lambda x: x["count"], reverse=True)
        return result[:top_n]

    def get_cluster(
        self, topic_key: str
    ) -> Optional[Dict[str, Any]]:
        """اطلاعات یک خوشه را برمی‌گرداند."""
        return self._clusters.get(topic_key)

    def get_summary(self) -> Dict[str, Any]:
        """خلاصه وضعیت خوشه‌بندی را برمی‌گرداند."""
        total_uids = sum(
            len(c.get("uids", [])) for c in self._clusters.values()
        )
        return {
            "total_clusters": len(self._clusters),
            "total_assigned": total_uids,
            "top_topics":     self.get_top_topics(5),
        }


# ══════════════════════════════════════════════════════════════════════
#  کمکی
# ══════════════════════════════════════════════════════════════════════

def _empty_cluster(key: str) -> Dict[str, Any]:
    """خوشه خالی برای یک موضوع جدید."""
    # برچسب فارسی از کلید
    label = key.replace("_", " ")
    return {
        "label":     label,
        "uids":      [],
        "count":     0,
        "last_seen": None,
    }
