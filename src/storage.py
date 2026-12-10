"""
Smart Media Monitoring System v5.1.0
File: src/storage.py
Description: Thread-safe persistent storage for news items and run statistics.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.config import (
    EXPORT_JSON,
    MAX_NEWS_AGE_DAYS,
    MAX_STORED_NEWS,
    NEWS_FILE,
    SEEN_UIDS_HARD_CAP,
    SEEN_UIDS_PATH,
    STATS_PATH,
)
from src.models import NewsItem, RunStats, RunStatus
from src.utils import ensure_utc, utcnow

log = logging.getLogger(__name__)

# ══════════════════════════════════════════════════════════════
# ثابت‌های Schema
# ══════════════════════════════════════════════════════════════
_NEWS_SCHEMA_VERSION     = "5.1"
_RUN_STATS_SCHEMA_VERSION = "5.1"
_SEEN_UIDS_SCHEMA_VERSION = "5.1"


# ══════════════════════════════════════════════════════════════
# استثناها
# ══════════════════════════════════════════════════════════════
class StorageError(Exception):
    pass

class StorageCorruptError(StorageError):
    pass

class StorageVersionError(StorageError):
    pass


# ══════════════════════════════════════════════════════════════
# atomic write
# ══════════════════════════════════════════════════════════════
def atomic_write_json(
    path: Path,
    data: object,
    indent: int = 2,
    ensure_ascii: bool = False,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=ensure_ascii, indent=indent)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ══════════════════════════════════════════════════════════════
# SeenUIDsStore
# ══════════════════════════════════════════════════════════════
class SeenUIDsStore:
    """
    مجموعه UID های خبرهای دیده‌شده — با lazy load و atomic save.
    """

    def __init__(self, path: Path) -> None:
        self._path  = path
        self._lock  = threading.Lock()
        self._uids: Optional[set[str]] = None

    def _load(self) -> None:
        if self._uids is not None:
            return
        if not self._path.exists():
            self._uids = set()
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                items = raw.get("uids", [])
            elif isinstance(raw, list):
                items = raw
            else:
                items = []
            self._uids = set(items)
            log.debug("SeenUIDs: %d بارگذاری شد", len(self._uids))
        except Exception as e:
            log.warning("SeenUIDs بارگذاری ناموفق: %s — از نو شروع می‌شود", e)
            self._uids = set()

    def contains(self, uid: str) -> bool:
        with self._lock:
            self._load()
            return uid in self._uids  # type: ignore[operator]

    def add(self, uid: str) -> None:
        with self._lock:
            self._load()
            self._uids.add(uid)  # type: ignore[union-attr]

    def add_many(self, uids: List[str]) -> None:
        with self._lock:
            self._load()
            self._uids.update(uids)  # type: ignore[union-attr]

    def prune(
        self,
        retention_days: int = MAX_NEWS_AGE_DAYS,
        hard_cap: int = SEEN_UIDS_HARD_CAP,
    ) -> int:
        with self._lock:
            self._load()
            before = len(self._uids)  # type: ignore[arg-type]
            if len(self._uids) > hard_cap:  # type: ignore[arg-type]
                keep = list(self._uids)[-hard_cap:]  # type: ignore[index]
                self._uids = set(keep)
            return before - len(self._uids)  # type: ignore[arg-type]

    def save(self) -> None:
        with self._lock:
            self._load()
            atomic_write_json(
                self._path,
                {
                    "schema_version": _SEEN_UIDS_SCHEMA_VERSION,
                    "count":          len(self._uids),  # type: ignore[arg-type]
                    "uids":           list(self._uids),  # type: ignore[arg-type]
                },
            )


# ══════════════════════════════════════════════════════════════
# StorageManager
# ══════════════════════════════════════════════════════════════
class StorageManager:
    """
    مدیریت thread-safe اخبار و آمار اجرا.
    """

    def __init__(
        self,
        news_path:      Path = NEWS_FILE,
        stats_path:     Path = STATS_PATH,
        seen_uids_path: Path = SEEN_UIDS_PATH,
    ) -> None:
        self._news_path  = news_path
        self._stats_path = stats_path
        self._lock       = threading.RLock()

        self._news: OrderedDict[str, NewsItem] = OrderedDict()
        self._runs: List[RunStats]             = []
        self._seen = SeenUIDsStore(seen_uids_path)

        self._news_loaded  = False
        self._stats_loaded = False

        self._load_news()
        self._load_stats()

    # ── private loaders ───────────────────────────────────────

    def _load_news(self) -> None:
        if not self._news_path.exists():
            self._news_loaded = True
            return
        try:
            raw = json.loads(self._news_path.read_text(encoding="utf-8"))

            # migrate از فرمت قدیمی (list)
            if isinstance(raw, list):
                log.info("news.json با فرمت قدیمی (list) شناسایی شد — migrate می‌شود.")
                items_raw = raw
            elif isinstance(raw, dict):
                items_raw = raw.get("items", [])
            else:
                items_raw = []

            rejected = 0
            for d in items_raw:
                try:
                    item = NewsItem.from_dict(d)
                    self._news[item.uid] = item
                except Exception:
                    rejected += 1

            # sync با SeenUIDs
            self._seen.add_many(list(self._news.keys()))
            log.info("news.json بارگذاری شد: %d خبر | %d رد شد.", len(self._news), rejected)
            self._news_loaded = True
        except Exception as e:
            log.error("بارگذاری news.json ناموفق: %s", e)
            self._news_loaded = True

    def _load_stats(self) -> None:
        if not self._stats_path.exists():
            self._stats_loaded = True
            return
        try:
            raw = json.loads(self._stats_path.read_text(encoding="utf-8"))

            if isinstance(raw, list):
                log.info("run_stats.json با فرمت قدیمی (list) شناسایی شد — migrate می‌شود.")
                runs_raw = raw
            elif isinstance(raw, dict):
                runs_raw = raw.get("runs", [])
            else:
                runs_raw = []

            for d in runs_raw:
                try:
                    self._runs.append(RunStats.from_dict(d))
                except Exception:
                    pass

            log.debug("run_stats.json: %d اجرا بارگذاری شد.", len(self._runs))
            self._stats_loaded = True
        except Exception as e:
            log.error("بارگذاری run_stats.json ناموفق: %s", e)
            self._stats_loaded = True

    # ── خواندن اخبار ──────────────────────────────────────────

    def get_all_news(self) -> List[NewsItem]:
        with self._lock:
            return list(self._news.values())

    def get_news_dict(self) -> Dict[str, NewsItem]:
        with self._lock:
            return dict(self._news)

    def get_by_uid(self, uid: str) -> Optional[NewsItem]:
        with self._lock:
            return self._news.get(uid)

    def is_known_uid(self, uid: str) -> bool:
        return self._seen.contains(uid)

    def count_news(self) -> int:
        with self._lock:
            return len(self._news)

    def get_recent_news(self, hours: float = 24, limit: int = 100) -> List[NewsItem]:
        with self._lock:
            cutoff = utcnow().timestamp() - hours * 3600
            result = [
                item for item in self._news.values()
                if item.published_dt and item.published_dt.timestamp() >= cutoff
            ]
            result.sort(
                key=lambda x: x.published_dt.timestamp() if x.published_dt else 0,
                reverse=True,
            )
            return result[:limit]

    def get_news_in_window(
        self,
        start: datetime,
        end: datetime,
    ) -> List[NewsItem]:
        with self._lock:
            start = ensure_utc(start)
            end   = ensure_utc(end)
            return [
                item for item in self._news.values()
                if item.published_dt
                and ensure_utc(item.published_dt) >= start
                and ensure_utc(item.published_dt) <= end
            ]

    # ── نوشتن اخبار ───────────────────────────────────────────

    def add_news_item(self, item: NewsItem) -> bool:
        """
        اضافه‌کردن یک خبر جدید.
        برمی‌گرداند True اگر جدید بود، False اگر تکراری بود.
        """
        with self._lock:
            if self._seen.contains(item.uid):
                return False
            self._news[item.uid] = item
            self._seen.add(item.uid)
            return True

    def add_news_items(
        self, items: List[NewsItem]
    ) -> Tuple[int, int]:
        """
        اضافه‌کردن چند خبر.
        برمی‌گرداند (تعداد_اضافه‌شده, تعداد_تکراری).
        """
        added = 0
        dupes = 0
        for item in items:
            if self.add_news_item(item):
                added += 1
            else:
                dupes += 1
        return added, dupes

    def update_news_item(self, item: NewsItem) -> None:
        with self._lock:
            self._news[item.uid] = item

    # ── ذخیره ─────────────────────────────────────────────────

    def save_news(self, export_json: bool = EXPORT_JSON) -> None:
        with self._lock:
            data = {
                "schema_version": _NEWS_SCHEMA_VERSION,
                "count":          len(self._news),
                "items":          [item.to_dict() for item in self._news.values()],
            }
            atomic_write_json(self._news_path, data)
            self._seen.save()
            log.debug("news.json ذخیره شد: %d خبر", len(self._news))

    def save_run_stats(self, run_stats: Optional[RunStats] = None) -> None:
        with self._lock:
            if run_stats is not None:
                # جایگزین آخرین run با همان run_id یا اضافه کردن
                for i, r in enumerate(self._runs):
                    if r.run_id == run_stats.run_id:
                        self._runs[i] = run_stats
                        break
                else:
                    self._runs.append(run_stats)

            # حداکثر ۱۰۰ run نگه می‌داریم
            if len(self._runs) > 100:
                self._runs = self._runs[-100:]

            data = {
                "schema_version": _RUN_STATS_SCHEMA_VERSION,
                "count":          len(self._runs),
                "runs":           [r.to_dict() for r in self._runs],
            }
            atomic_write_json(self._stats_path, data)

    def save_all(self, run_stats: Optional[RunStats] = None) -> None:
        self.save_news()
        self.save_run_stats(run_stats)

    # ── پاک‌سازی ──────────────────────────────────────────────

    def prune_news(
        self,
        max_age_days: int = MAX_NEWS_AGE_DAYS,
        max_count:    int = MAX_STORED_NEWS,
    ) -> int:
        with self._lock:
            before  = len(self._news)
            cutoff  = utcnow().timestamp() - max_age_days * 86400
            to_del  = [
                uid for uid, item in self._news.items()
                if item.published_dt and item.published_dt.timestamp() < cutoff
            ]
            for uid in to_del:
                del self._news[uid]

            # سقف تعداد
            if len(self._news) > max_count:
                keep = list(self._news.items())[-max_count:]
                self._news = OrderedDict(keep)

            pruned = before - len(self._news)
            if pruned:
                log.info("prune_news: %d خبر قدیمی حذف شد.", pruned)
            return pruned

    def prune_all(self) -> dict:
        news_pruned     = self.prune_news()
        seen_uids_pruned = self._seen.prune()
        log.info("prune_all: news=%d | seen_uids=%d پاک شد.", news_pruned, seen_uids_pruned)
        return {
            "news_pruned":      news_pruned,
            "seen_uids_pruned": seen_uids_pruned,
        }

    # ── آمار و خلاصه ──────────────────────────────────────────

    def storage_summary(self) -> dict:
        with self._lock:
            return {
                "news_count":      len(self._news),
                "seen_uids_count": len(self._seen._uids) if self._seen._uids else 0,
                "runs_count":      len(self._runs),
            }

    def get_last_run(self) -> Optional[RunStats]:
        with self._lock:
            if not self._runs:
                return None
            return self._runs[-1]


# ══════════════════════════════════════════════════════════════
# Singleton
# ══════════════════════════════════════════════════════════════
_storage_instance: Optional[StorageManager] = None
_storage_lock = threading.Lock()


def get_storage(
    news_path:      Path = NEWS_FILE,
    stats_path:     Path = STATS_PATH,
    seen_uids_path: Path = SEEN_UIDS_PATH,
) -> StorageManager:
    global _storage_instance
    with _storage_lock:
        if _storage_instance is None:
            _storage_instance = StorageManager(
                news_path      = news_path,
                stats_path     = stats_path,
                seen_uids_path = seen_uids_path,
            )
    return _storage_instance


def reset_storage_for_tests(
    news_path:      Path = NEWS_FILE,
    stats_path:     Path = STATS_PATH,
    seen_uids_path: Path = SEEN_UIDS_PATH,
) -> StorageManager:
    global _storage_instance
    with _storage_lock:
        _storage_instance = StorageManager(
            news_path      = news_path,
            stats_path     = stats_path,
            seen_uids_path = seen_uids_path,
        )
    return _storage_instance
