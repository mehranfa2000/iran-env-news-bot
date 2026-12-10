# src/topic_tracker.py
# -*- coding: utf-8 -*-
"""
Topic Tracker (v5.1)
--------------------
وظیفه: شناسایی، گروه‌بندی و پیگیری موضوعات ادامه‌دار در اخبار.

ویژگی‌ها:
- خوشه‌بندی اخبار بر اساس شباهت کلیدواژه (rule-based، بدون ML)
- ردیابی موضوعات در طول زمان (پیگیری بین چرخه‌های ساعتی)
- شناسایی موضوعات داغ (trending) و رو به افول (fading)
- ذخیره clusters در TOPIC_CLUSTERS_PATH (atomic write)
- تخصیص topic_cluster به NewsItem ها
- خلاصه‌سازی برای گزارش مدیریتی
- thread-safe با threading.Lock
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .config import (
    KEYWORDS,
    TOPIC_CLUSTERS_PATH,
)
from .models import NewsItem
from .utils import (
    normalize_whitespace,
    sanitize_html,
    truncate,
    utcnow,
)

log = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# ثابت‌ها
# ─────────────────────────────────────────────

_SCHEMA_VERSION       = "5.1"
_MAX_CLUSTERS         = 60      # حداکثر خوشه فعال
_MAX_ITEMS_PER_CLUSTER= 50      # حداکثر uid در هر خوشه
_MIN_MATCH_SCORE      = 2       # حداقل امتیاز تطابق برای عضویت در خوشه
_TRENDING_MIN_COUNT   = 3       # حداقل خبر برای trending
_FADING_MAX_HOURS     = 48      # خوشه‌ای که ۴۸ ساعت خبر جدید نداشته → fading
_DEAD_MAX_HOURS       = 120     # خوشه‌ای که ۵ روز خبر نداشته → حذف
_MAX_KEYWORDS_PER_CLUSTER = 12  # حداکثر کلیدواژه در هر خوشه


# ─────────────────────────────────────────────
# داده‌ساختارها
# ─────────────────────────────────────────────

@dataclass
class TopicCluster:
    """
    یک خوشه موضوعی.
    """
    cluster_id:   str             # مثل "cluster_001"
    label:        str             # برچسب فارسی (از کلیدواژه غالب)
    keywords:     List[str]       # کلیدواژه‌های عضو خوشه
    item_uids:    List[str]       # uid اخبار عضو (جدیدترین اول)
    created_utc:  str             # زمان ایجاد
    last_seen_utc:str             # آخرین خبر دریافتی
    total_count:  int = 0         # کل اخبار دیده‌شده
    status:       str = "active"  # active / trending / fading / dead

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "TopicCluster":
        d.setdefault("status", "active")
        d.setdefault("total_count", len(d.get("item_uids", [])))
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @property
    def age_hours(self) -> float:
        return _hours_since(self.last_seen_utc)

    @property
    def is_trending(self) -> bool:
        return self.status == "trending"

    @property
    def is_fading(self) -> bool:
        return self.status == "fading"


# ─────────────────────────────────────────────
# کمکی‌های زمانی
# ─────────────────────────────────────────────

def _iso_now() -> str:
    return utcnow().isoformat()


def _hours_since(iso_str: str) -> float:
    if not iso_str:
        return float("inf")
    try:
        from datetime import datetime, timezone
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (utcnow() - dt).total_seconds() / 3600)
    except Exception:
        return float("inf")


# ─────────────────────────────────────────────
# نرمال‌سازی متن
# ─────────────────────────────────────────────

_PERSIAN_ARABIC_MAP = [
    ("ي", "ی"), ("ك", "ک"), ("ۀ", "ه"), ("ة", "ه"),
    ("ؤ", "و"), ("إ", "ا"), ("أ", "ا"), ("ٱ", "ا"),
]


def _norm(text: str) -> str:
    t = sanitize_html(text or "")
    t = normalize_whitespace(t)
    for a, b in _PERSIAN_ARABIC_MAP:
        t = t.replace(a, b)
    return t.lower()


def _item_text(item: NewsItem) -> str:
    parts = [item.title or "", item.summary or ""]
    return _norm(" ".join(parts))


# ─────────────────────────────────────────────
# کلیدواژه‌های از پیش کامپایل‌شده
# ─────────────────────────────────────────────

@dataclass(frozen=True)
class _KW:
    word: str
    weight: float
    pattern: re.Pattern


def _compile_kws() -> List[_KW]:
    out: List[_KW] = []
    for kw in KEYWORDS:
        w = _norm(kw.word or "")
        if not w:
            continue
        safe = re.escape(w)
        if re.search(r"\s", w):
            pat = re.compile(safe)
        else:
            pat = re.compile(rf"(?<!\w){safe}(?!\w)")
        out.append(_KW(word=w, weight=float(kw.weight or 1.0), pattern=pat))
    return out


_KWS: List[_KW] = _compile_kws()


def _extract_keywords(text: str, top_n: int = _MAX_KEYWORDS_PER_CLUSTER) -> List[str]:
    """
    استخراج کلیدواژه‌های تطبیق‌یافته از متن.
    """
    hits: List[Tuple[str, float]] = []
    for kw in _KWS:
        if kw.pattern.search(text):
            hits.append((kw.word, kw.weight))
    # مرتب بر اساس وزن
    hits.sort(key=lambda x: x[1], reverse=True)
    return [h[0] for h in hits[:top_n]]


def _keyword_score(kws_a: List[str], kws_b: List[str]) -> int:
    """
    امتیاز تشابه: تعداد کلیدواژه‌های مشترک.
    """
    set_a = set(kws_a)
    set_b = set(kws_b)
    return len(set_a & set_b)


# ─────────────────────────────────────────────
# ID generator
# ─────────────────────────────────────────────

def _next_cluster_id(existing: Dict[str, TopicCluster]) -> str:
    if not existing:
        return "cluster_001"
    nums: List[int] = []
    for cid in existing:
        m = re.search(r"(\d+)$", cid)
        if m:
            nums.append(int(m.group(1)))
    nxt = (max(nums) + 1) if nums else 1
    return f"cluster_{nxt:03d}"


def _cluster_label(keywords: List[str]) -> str:
    """
    برچسب فارسی خوشه از مهم‌ترین کلیدواژه.
    """
    if not keywords:
        return "موضوع نامشخص"
    # اولین کلیدواژه را به عنوان برچسب می‌گیریم
    return truncate(keywords[0], 60)


# ─────────────────────────────────────────────
# Topic Tracker
# ─────────────────────────────────────────────

class TopicTracker:
    """
    ردیاب موضوعات — singleton ماژول.
    """

    def __init__(self, path: str = TOPIC_CLUSTERS_PATH):
        self._path     = path
        self._lock     = threading.Lock()
        self._clusters: Dict[str, TopicCluster] = {}
        self._loaded   = False

    # ── I/O ──────────────────────────────────

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._load()

    def _load(self) -> None:
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw = data.get("clusters") or {}
            for cid, cd in raw.items():
                try:
                    self._clusters[cid] = TopicCluster.from_dict(cd)
                except Exception as e:
                    log.debug("TopicTracker: خطا در بارگذاری خوشه %s — %s", cid, e)
            self._loaded = True
            log.debug("TopicTracker: %s خوشه بارگذاری شد", len(self._clusters))
        except FileNotFoundError:
            self._loaded = True
        except Exception as e:
            log.warning("TopicTracker: خطا در خواندن فایل — %s", e)
            self._loaded = True

    def save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
            payload = {
                "schema_version": _SCHEMA_VERSION,
                "count":          len(self._clusters),
                "saved_utc":      _iso_now(),
                "clusters": {
                    cid: cl.to_dict()
                    for cid, cl in self._clusters.items()
                },
            }
            dir_ = os.path.dirname(self._path) or "."
            fd, tmp = tempfile.mkstemp(dir=dir_, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self._path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except Exception as e:
            log.error("TopicTracker: ذخیره‌سازی ناموفق — %s", e, exc_info=True)

    # ── خوشه‌بندی ────────────────────────────

    def _find_best_cluster(
        self,
        item_kws: List[str],
    ) -> Optional[Tuple[str, int]]:
        """
        بهترین خوشه موجود برای یک خبر را پیدا می‌کند.
        خروجی: (cluster_id, score) یا None
        """
        best_cid   = None
        best_score = 0

        for cid, cl in self._clusters.items():
            if cl.status == "dead":
                continue
            score = _keyword_score(item_kws, cl.keywords)
            if score > best_score:
                best_score = score
                best_cid   = cid

        if best_cid and best_score >= _MIN_MATCH_SCORE:
            return best_cid, best_score
        return None

    def _create_cluster(self, item: NewsItem, item_kws: List[str]) -> str:
        """
        ساخت خوشه جدید برای یک خبر.
        """
        cid = _next_cluster_id(self._clusters)
        now = _iso_now()
        cl  = TopicCluster(
            cluster_id    = cid,
            label         = _cluster_label(item_kws),
            keywords      = item_kws[:_MAX_KEYWORDS_PER_CLUSTER],
            item_uids     = [item.uid],
            created_utc   = now,
            last_seen_utc = now,
            total_count   = 1,
            status        = "active",
        )
        self._clusters[cid] = cl
        return cid

    def _update_cluster(self, cid: str, item: NewsItem, item_kws: List[str]) -> None:
        """
        افزودن خبر به خوشه موجود و به‌روزرسانی متادیتا.
        """
        cl = self._clusters[cid]

        # افزودن uid
        if item.uid not in cl.item_uids:
            cl.item_uids.insert(0, item.uid)
            if len(cl.item_uids) > _MAX_ITEMS_PER_CLUSTER:
                cl.item_uids = cl.item_uids[:_MAX_ITEMS_PER_CLUSTER]

        # گسترش کلیدواژه‌ها
        existing_kws: Set[str] = set(cl.keywords)
        for kw in item_kws:
            if kw not in existing_kws and len(cl.keywords) < _MAX_KEYWORDS_PER_CLUSTER:
                cl.keywords.append(kw)
                existing_kws.add(kw)

        cl.last_seen_utc = _iso_now()
        cl.total_count  += 1

    # ── API عمومی ────────────────────────────

    def assign_cluster(self, item: NewsItem) -> str:
        """
        تخصیص خوشه موضوعی به یک NewsItem.
        - item.topic_cluster را به‌روز می‌کند.
        - خروجی: cluster_id (یا "" اگر کلیدواژه‌ای نبود)
        """
        with self._lock:
            self._ensure_loaded()

            text     = _item_text(item)
            item_kws = _extract_keywords(text)

            if not item_kws:
                item.topic_cluster = ""
                return ""

            result = self._find_best_cluster(item_kws)

            if result:
                cid, _score = result
                self._update_cluster(cid, item, item_kws)
            else:
                # اگر از ظرفیت نگذشتیم، خوشه جدید می‌سازیم
                if len(self._clusters) < _MAX_CLUSTERS:
                    cid = self._create_cluster(item, item_kws)
                else:
                    # جایگزینی با مرده‌ترین خوشه
                    dead = [
                        (c_id, c)
                        for c_id, c in self._clusters.items()
                        if c.status == "dead"
                    ]
                    if dead:
                        oldest_cid = max(dead, key=lambda x: x[1].age_hours)[0]
                        del self._clusters[oldest_cid]
                        cid = self._create_cluster(item, item_kws)
                    else:
                        # هیچ جایی نیست؛ اولین fading را جایگزین می‌کنیم
                        fading = [
                            (c_id, c)
                            for c_id, c in self._clusters.items()
                            if c.status == "fading"
                        ]
                        if fading:
                            oldest_cid = max(fading, key=lambda x: x[1].age_hours)[0]
                            del self._clusters[oldest_cid]
                            cid = self._create_cluster(item, item_kws)
                        else:
                            item.topic_cluster = ""
                            return ""

            item.topic_cluster = cid
            return cid

    def assign_clusters_many(self, items: Iterable[NewsItem]) -> Dict[str, int]:
        """
        تخصیص خوشه به مجموعه‌ای از NewsItem ها.
        خروجی: {cluster_id: تعداد اخبار تخصیص‌یافته}
        """
        counts: Dict[str, int] = {}
        for item in items:
            cid = self.assign_cluster(item)
            if cid:
                counts[cid] = counts.get(cid, 0) + 1
        return counts

    # ── به‌روزرسانی وضعیت ────────────────────

    def update_statuses(self) -> Dict[str, int]:
        """
        به‌روزرسانی وضعیت همه خوشه‌ها بر اساس آخرین فعالیت.
        خروجی: {status: تعداد}
        """
        with self._lock:
            self._ensure_loaded()
            counts: Dict[str, int] = {
                "active": 0, "trending": 0, "fading": 0, "dead": 0
            }

            for cl in self._clusters.values():
                age = cl.age_hours

                if age >= _DEAD_MAX_HOURS:
                    cl.status = "dead"
                elif age >= _FADING_MAX_HOURS:
                    cl.status = "fading"
                elif cl.total_count >= _TRENDING_MIN_COUNT and age < 12:
                    cl.status = "trending"
                else:
                    cl.status = "active"

                counts[cl.status] = counts.get(cl.status, 0) + 1

            return counts

    # ── پاک‌سازی ─────────────────────────────

    def prune(self, max_age_hours: float = _DEAD_MAX_HOURS) -> int:
        """
        حذف خوشه‌های مرده.
        خروجی: تعداد حذف‌شده
        """
        with self._lock:
            self._ensure_loaded()
            before = len(self._clusters)
            to_del = [
                cid for cid, cl in self._clusters.items()
                if cl.status == "dead" or cl.age_hours >= max_age_hours
            ]
            for cid in to_del:
                del self._clusters[cid]
            removed = before - len(self._clusters)
            if removed:
                log.info("TopicTracker: %s خوشه قدیمی حذف شد", removed)
            return removed

    def save_and_prune(self) -> None:
        """
        به‌روزرسانی وضعیت + پاک‌سازی + ذخیره.
        برای استفاده در پایان هر اجرای pipeline.
        """
        self.update_statuses()
        self.prune()
        self.save()

    # ── کوئری ────────────────────────────────

    def get_cluster(self, cluster_id: str) -> Optional[TopicCluster]:
        with self._lock:
            self._ensure_loaded()
            return self._clusters.get(cluster_id)

    def get_all_clusters(self) -> List[TopicCluster]:
        with self._lock:
            self._ensure_loaded()
            return list(self._clusters.values())

    def get_active_clusters(self) -> List[TopicCluster]:
        with self._lock:
            self._ensure_loaded()
            return [
                cl for cl in self._clusters.values()
                if cl.status in ("active", "trending")
            ]

    def get_trending_clusters(self) -> List[TopicCluster]:
        with self._lock:
            self._ensure_loaded()
            return [
                cl for cl in self._clusters.values()
                if cl.status == "trending"
            ]

    def get_fading_clusters(self) -> List[TopicCluster]:
        with self._lock:
            self._ensure_loaded()
            return [
                cl for cl in self._clusters.values()
                if cl.status == "fading"
            ]

    def clusters_for_report(self, limit: int = 10) -> List[dict]:
        """
        خلاصه خوشه‌های فعال برای گزارش مدیریتی.
        مرتب‌شده: trending اول، سپس بر اساس تعداد خبر.
        """
        with self._lock:
            self._ensure_loaded()
            active = [
                cl for cl in self._clusters.values()
                if cl.status in ("active", "trending")
            ]
            active.sort(
                key=lambda c: (0 if c.status == "trending" else 1, -c.total_count)
            )
            out = []
            for cl in active[:limit]:
                out.append({
                    "cluster_id":    cl.cluster_id,
                    "label":         cl.label,
                    "status":        cl.status,
                    "total_count":   cl.total_count,
                    "keywords":      cl.keywords[:5],
                    "last_seen_utc": cl.last_seen_utc,
                    "age_hours":     round(cl.age_hours, 1),
                })
            return out

    def followup_topics_fa(self, limit: int = 10) -> List[str]:
        """
        لیست فارسی موضوعات نیازمند پیگیری.
        برای استفاده در گزارش مدیریتی و report_builder.
        """
        with self._lock:
            self._ensure_loaded()
            # trending + active با تعداد بالا
            candidates = [
                cl for cl in self._clusters.values()
                if cl.status in ("active", "trending")
                and cl.total_count >= 2
            ]
            candidates.sort(
                key=lambda c: (0 if c.status == "trending" else 1, -c.total_count)
            )
            return [
                truncate(cl.label, 100)
                for cl in candidates[:limit]
                if cl.label
            ]

    def summary(self) -> dict:
        """
        خلاصه کلی برای healthcheck.
        """
        with self._lock:
            self._ensure_loaded()
            total    = len(self._clusters)
            by_status: Dict[str, int] = {}
            for cl in self._clusters.values():
                by_status[cl.status] = by_status.get(cl.status, 0) + 1
            return {
                "total_clusters":    total,
                "by_status":         by_status,
                "trending_clusters": [
                    {"id": cl.cluster_id, "label": cl.label, "count": cl.total_count}
                    for cl in self._clusters.values()
                    if cl.status == "trending"
                ],
            }


# ─────────────────────────────────────────────
# Singleton
# ─────────────────────────────────────────────

_tracker: Optional[TopicTracker] = None
_tracker_lock = threading.Lock()


def get_topic_tracker(path: str = TOPIC_CLUSTERS_PATH) -> TopicTracker:
    global _tracker
    with _tracker_lock:
        if _tracker is None:
            _tracker = TopicTracker(path=path)
        return _tracker


def reset_topic_tracker_for_tests(path: str = TOPIC_CLUSTERS_PATH) -> TopicTracker:
    global _tracker
    with _tracker_lock:
        _tracker = TopicTracker(path=path)
        return _tracker


# ─────────────────────────────────────────────
# Shortcut helpers
# ─────────────────────────────────────────────

def assign_topics(items: Iterable[NewsItem]) -> Dict[str, int]:
    """
    میان‌بر: تخصیص خوشه به همه آیتم‌ها + ذخیره.
    برای استفاده در main.py پس از analyzer.
    """
    tracker = get_topic_tracker()
    counts  = tracker.assign_clusters_many(items)
    tracker.save_and_prune()
    log.info(
        "TopicTracker: %s خوشه فعال | %s خوشه به‌روز شد",
        len(tracker.get_active_clusters()),
        len(counts),
    )
    return counts


def get_followup_topics(limit: int = 10) -> List[str]:
    """
    میان‌بر: دریافت موضوعات پیگیری برای گزارش.
    """
    return get_topic_tracker().followup_topics_fa(limit=limit)


def topic_summary() -> dict:
    """
    میان‌بر: خلاصه برای healthcheck.
    """
    return get_topic_tracker().summary()


__all__ = [
    "TopicCluster",
    "TopicTracker",
    "get_topic_tracker",
    "reset_topic_tracker_for_tests",
    "assign_topics",
    "get_followup_topics",
    "topic_summary",
]
