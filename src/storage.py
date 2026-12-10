"""
src/storage.py
═══════════════════════════════════════════════════════════════════════════════
 سامانه پایش هوشمند رسانه‌ای — سازمان حفاظت محیط زیست ایران
 نسخه ۵.۱.۰ — آذر ۱۴۰۵

 مشکلات نسخه‌های قبلی:
   ❌ StorageManager در ۳ فایل جداگانه تعریف شده بود
      (storage.py, agent.py, main.py) با رفتارهای متفاوت
   ❌ RunStats گاهی list می‌نوشت گاهی dict
   ❌ seen_uids بدون retention — رشد نامحدود
   ❌ atomic_write فقط برای news.json بود
   ❌ هیچ تفکیکی بین خطای corruption و خطای IO نبود
   ❌ prune فقط بر اساس ظرفیت بود — سن در نظر گرفته نمی‌شد
   ❌ SQLiteStorage.save() کل جدول را DELETE + re-insert می‌کرد

 راه‌حل نسخه ۵.۱:
   ✅ یک StorageManager واحد — همه از همین import می‌کنند
   ✅ RunStats همیشه LIST (جدیدترین اول) در run_stats.json
   ✅ seen_uids با retention روزانه + hard cap
   ✅ atomic_write با fsync + os.replace برای همه فایل‌ها
   ✅ StorageCorruptError جداگانه از IOError
   ✅ prune دو مرحله: سن (age-based) سپس ظرفیت (cap-based)
   ✅ load_news با validation هر NewsItem
   ✅ پشتیبانی از EXPORT_JSON برای داشبورد وب

═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from collections import OrderedDict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Optional

from src.models import NewsItem, RunStats, RunStatus, _utcnow, _parse_dt

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  استثناهای اختصاصی
# ══════════════════════════════════════════════════════════════════════════════

class StorageError(Exception):
    """خطای پایه ذخیره‌سازی."""


class StorageCorruptError(StorageError):
    """
    فایل JSON خراب یا ساختار نامعتبر است.
    با IOError فرق دارد — فایل وجود دارد اما خوانده نمی‌شود.
    """


class StorageVersionError(StorageError):
    """نسخه schema ناسازگار است."""


# ══════════════════════════════════════════════════════════════════════════════
#  ثابت‌های schema
# ══════════════════════════════════════════════════════════════════════════════

_NEWS_SCHEMA_VERSION:       str = "5.1"
_RUN_STATS_SCHEMA_VERSION:  str = "5.1"
_SEEN_UIDS_SCHEMA_VERSION:  str = "5.1"

# حداقل فیلدهای اجباری برای اعتبارسنجی یک NewsItem بارگذاری‌شده
_NEWS_REQUIRED_FIELDS: frozenset[str] = frozenset({
    "uid", "link", "title",
})


# ══════════════════════════════════════════════════════════════════════════════
#  atomic_write — ابزار پایه‌ای
# ══════════════════════════════════════════════════════════════════════════════

def atomic_write_json(
    path: Path,
    data: Any,
    indent: int = 2,
    ensure_ascii: bool = False,
) -> None:
    """
    نوشتن JSON به صورت atomic.

    الگوریتم:
      ۱. نوشتن در فایل موقت (همان پوشه — ضروری برای rename atomic)
      ۲. fsync — اطمینان از نوشتن روی دیسک
      ۳. os.replace — جایگزینی atomic (در Linux/macOS: یک syscall)

    مزیت: اگر برنامه در حین نوشتن crash کند، فایل اصلی سالم می‌ماند.

    Args:
        path:         مسیر فایل هدف
        data:         داده قابل serialize به JSON
        indent:       فاصله‌گذاری JSON (پیش‌فرض ۲)
        ensure_ascii: اگر False باشد، کاراکترهای فارسی مستقیم ذخیره می‌شوند

    Raises:
        StorageError: در صورت خطای IO
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    tmp_fd, tmp_path_str = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.stem}_tmp_",
        suffix=".json",
    )
    tmp_path = Path(tmp_path_str)

    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=ensure_ascii, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)

    except (OSError, TypeError, ValueError) as exc:
        # پاک‌سازی فایل موقت در صورت خطا
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise StorageError(f"atomic_write_json شکست خورد برای {path}: {exc}") from exc


def _safe_read_json(path: Path) -> Any:
    """
    خواندن ایمن JSON با تفکیک خطاها.

    Args:
        path: مسیر فایل

    Returns:
        داده parse شده

    Raises:
        FileNotFoundError:  فایل وجود ندارد
        StorageCorruptError: فایل خراب است (JSON نامعتبر یا encoding خراب)
        StorageError:        خطای IO دیگر
    """
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise
    except json.JSONDecodeError as exc:
        raise StorageCorruptError(
            f"فایل {path} JSON نامعتبر دارد: {exc}"
        ) from exc
    except UnicodeDecodeError as exc:
        raise StorageCorruptError(
            f"فایل {path} encoding خراب دارد: {exc}"
        ) from exc
    except OSError as exc:
        raise StorageError(f"خطای IO در خواندن {path}: {exc}") from exc


# ══════════════════════════════════════════════════════════════════════════════
#  SeenUIDsStore — مدیریت uid های دیده‌شده
# ══════════════════════════════════════════════════════════════════════════════

class SeenUIDsStore:
    """
    ذخیره uid های دیده‌شده برای جلوگیری از تکرار خبر.

    ساختار seen_uids.json:
    {
      "schema_version": "5.1",
      "uids": {
        "abc12345": "2024-12-05T06:00:00Z",   ← زمان اولین دیدن (UTC)
        ...
      }
    }

    ویژگی‌ها:
      - hard cap: حداکثر SEEN_UIDS_HARD_CAP uid نگه می‌دارد
      - retention: uid های قدیمی‌تر از SEEN_UIDS_RETENTION_DAYS پاک می‌شوند
      - lazy load: فقط در اولین استفاده از دیسک می‌خواند
      - thread-safe
    """

    def __init__(self, path: Path) -> None:
        self._path  = path
        self._uids:  dict[str, str] = {}   # uid → ISO timestamp
        self._lock   = threading.Lock()
        self._loaded = False

    # ── بارگذاری ──────────────────────────────────────────────────────────────

    def _load(self) -> None:
        """بارگذاری lazy از دیسک (فقط یک بار)."""
        if self._loaded:
            return
        self._loaded = True

        if not self._path.exists():
            logger.debug("seen_uids.json وجود ندارد — از صفر شروع می‌شود.")
            return

        try:
            raw = _safe_read_json(self._path)
            if isinstance(raw, dict):
                uids_raw = raw.get("uids", {})
                if isinstance(uids_raw, dict):
                    self._uids = uids_raw
                elif isinstance(uids_raw, list):
                    # سازگاری با نسخه قدیمی (لیست رشته)
                    now_iso = _utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
                    self._uids = {uid: now_iso for uid in uids_raw}
            logger.debug(
                "seen_uids: %d uid بارگذاری شد.", len(self._uids)
            )
        except StorageCorruptError as exc:
            logger.error("seen_uids خراب است، از صفر شروع می‌شود: %s", exc)
            self._uids = {}
        except StorageError as exc:
            logger.error("seen_uids خطای IO: %s", exc)
            self._uids = {}

    # ── عملیات اصلی ───────────────────────────────────────────────────────────

    def contains(self, uid: str) -> bool:
        """آیا این uid قبلاً دیده شده؟"""
        with self._lock:
            self._load()
            return uid in self._uids

    def add(self, uid: str) -> None:
        """
        اضافه کردن uid جدید.
        ذخیره فوری روی دیسک نمی‌کند — از save() استفاده کنید.
        """
        with self._lock:
            self._load()
            if uid not in self._uids:
                self._uids[uid] = _utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    def add_many(self, uids: list[str]) -> int:
        """
        اضافه کردن چندین uid.

        Returns:
            تعداد uid های جدید اضافه‌شده
        """
        with self._lock:
            self._load()
            count = 0
            now_iso = _utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
            for uid in uids:
                if uid not in self._uids:
                    self._uids[uid] = now_iso
                    count += 1
        return count

    def __len__(self) -> int:
        with self._lock:
            self._load()
            return len(self._uids)

    # ── پاکسازی ───────────────────────────────────────────────────────────────

    def prune(
        self,
        retention_days: Optional[int] = None,
        hard_cap: Optional[int] = None,
    ) -> int:
        """
        پاکسازی uid های قدیمی و اعمال hard cap.

        مرحله ۱ — age-based: uid های قدیمی‌تر از retention_days پاک می‌شوند
        مرحله ۲ — cap-based: اگر هنوز بیش از hard_cap داریم،
                              قدیمی‌ترین‌ها پاک می‌شوند

        Args:
            retention_days: روز نگهداری (پیش‌فرض از config)
            hard_cap:       حداکثر تعداد (پیش‌فرض از config)

        Returns:
            تعداد uid های پاک‌شده
        """
        # مقادیر پیش‌فرض از config
        if retention_days is None:
            try:
                from src.config import SEEN_UIDS_RETENTION_DAYS
                retention_days = SEEN_UIDS_RETENTION_DAYS
            except ImportError:
                retention_days = 60

        if hard_cap is None:
            try:
                from src.config import SEEN_UIDS_HARD_CAP
                hard_cap = SEEN_UIDS_HARD_CAP
            except ImportError:
                hard_cap = 20_000

        with self._lock:
            self._load()
            original_count = len(self._uids)

            # ── مرحله ۱: age-based ───────────────────────────────────────────
            cutoff_dt = _utcnow() - timedelta(days=retention_days)
            cutoff_iso = cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

            self._uids = {
                uid: ts
                for uid, ts in self._uids.items()
                if ts >= cutoff_iso   # مقایسه رشته‌ای کافی است (ISO format)
            }

            # ── مرحله ۲: cap-based ───────────────────────────────────────────
            if len(self._uids) > hard_cap:
                # مرتب‌سازی بر اساس timestamp — قدیمی‌ترین اول
                sorted_items = sorted(
                    self._uids.items(),
                    key=lambda x: x[1],
                )
                # حذف اضافه‌ها
                keep = sorted_items[-hard_cap:]
                self._uids = dict(keep)

            removed = original_count - len(self._uids)

        if removed > 0:
            logger.debug("seen_uids: %d uid قدیمی پاک شد.", removed)

        return removed

    # ── ذخیره ─────────────────────────────────────────────────────────────────

    def save(self) -> None:
        """ذخیره atomic روی دیسک."""
        with self._lock:
            self._load()
            payload = {
                "schema_version": _SEEN_UIDS_SCHEMA_VERSION,
                "count": len(self._uids),
                "saved_utc": _utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
                "uids": self._uids,
            }
        try:
            atomic_write_json(self._path, payload)
            logger.debug(
                "seen_uids ذخیره شد: %d uid در %s",
                len(self._uids), self._path,
            )
        except StorageError as exc:
            logger.error("seen_uids ذخیره نشد: %s", exc)


# ══════════════════════════════════════════════════════════════════════════════
#  StorageManager — کلاس اصلی
# ══════════════════════════════════════════════════════════════════════════════

class StorageManager:
    """
    مدیریت یکپارچه ذخیره‌سازی — تنها StorageManager کل پروژه.

    فایل‌های مدیریت‌شده:
      • news.json       ← اخبار (dict: uid → NewsItem)
      • run_stats.json  ← آمار اجرا (list: جدیدترین اول)
      • seen_uids.json  ← uid های دیده‌شده (dict: uid → timestamp)

    ویژگی‌ها:
      - Lazy load: فایل‌ها فقط در اولین نیاز بارگذاری می‌شوند
      - Thread-safe: هر عملیات در lock انجام می‌شود
      - Atomic write: هیچ‌وقت فایل نیمه‌نوشته نمی‌ماند
      - Validation: هر NewsItem بارگذاری‌شده اعتبارسنجی می‌شود
      - Prune: دو مرحله سن + ظرفیت
    """

    def __init__(
        self,
        news_path:       Optional[Path] = None,
        stats_path:      Optional[Path] = None,
        seen_uids_path:  Optional[Path] = None,
    ) -> None:
        # ── مسیرها ────────────────────────────────────────────────────────────
        self._news_path  = news_path  or self._cfg("NEWS_FILE",      "data/news.json")
        self._stats_path = stats_path or self._cfg("STATS_PATH",     "data/run_stats.json")
        seen_path        = seen_uids_path or self._cfg("SEEN_UIDS_PATH", "data/seen_uids.json")

        # ── داده‌های داخلی ────────────────────────────────────────────────────
        # dict: uid → NewsItem (OrderedDict برای حفظ ترتیب insert)
        self._news: OrderedDict[str, NewsItem] = OrderedDict()
        self._news_loaded = False

        # list: RunStats (جدیدترین اول)
        self._run_stats: list[RunStats] = []
        self._stats_loaded = False

        # seen uids manager
        self._seen = SeenUIDsStore(seen_path)

        # lock مشترک برای news و stats
        self._lock = threading.Lock()

    @staticmethod
    def _cfg(attr: str, fallback: str) -> Path:
        """خواندن مسیر از config با fallback."""
        try:
            from src import config
            return getattr(config, attr)
        except (ImportError, AttributeError):
            return Path(fallback)

    # ══════════════════════════════════════════════════════════════════════════
    #  بارگذاری اخبار
    # ══════════════════════════════════════════════════════════════════════════

    def _load_news(self) -> None:
        """بارگذاری news.json (lazy، فقط یک بار)."""
        if self._news_loaded:
            return
        self._news_loaded = True

        if not self._news_path.exists():
            logger.debug("news.json وجود ندارد — از صفر شروع می‌شود.")
            return

        try:
            raw = _safe_read_json(self._news_path)
        except FileNotFoundError:
            return
        except StorageCorruptError as exc:
            logger.error(
                "news.json خراب است — از صفر شروع می‌شود: %s", exc
            )
            self._backup_corrupt(self._news_path)
            return
        except StorageError as exc:
            logger.error("news.json خطای IO: %s", exc)
            return

        # ساختار news.json: {"schema_version": "5.1", "news": [...]}
        # یا برای سازگاری با نسخه قبلی: [...]
        news_list: list[dict] = []

        if isinstance(raw, dict):
            news_list = raw.get("news", [])
        elif isinstance(raw, list):
            # سازگاری با نسخه قدیمی
            news_list = raw
            logger.info(
                "news.json با فرمت قدیمی (list) شناسایی شد — migrate می‌شود."
            )
        else:
            logger.error("news.json ساختار ناشناخته دارد.")
            return

        loaded = 0
        skipped = 0
        for item_dict in news_list:
            if not isinstance(item_dict, dict):
                skipped += 1
                continue
            # اعتبارسنجی فیلدهای اجباری
            if not all(item_dict.get(f) for f in _NEWS_REQUIRED_FIELDS):
                skipped += 1
                continue
            try:
                item = NewsItem.from_dict(item_dict)
                self._news[item.uid] = item
                loaded += 1
            except Exception as exc:
                logger.debug(
                    "news: skip item uid=%s: %s",
                    item_dict.get("uid", "?"), exc,
                )
                skipped += 1

        logger.info(
            "news.json بارگذاری شد: %d خبر | %d رد شد.",
            loaded, skipped,
        )

    # ══════════════════════════════════════════════════════════════════════════
    #  API اخبار
    # ══════════════════════════════════════════════════════════════════════════

    def get_all_news(self) -> list[NewsItem]:
        """
        دریافت تمام اخبار به صورت لیست.

        Returns:
            لیست NewsItem — مرتب بر اساس published_dt (جدیدترین اول)
        """
        with self._lock:
            self._load_news()
            items = list(self._news.values())

        # مرتب‌سازی خارج از lock
        return sorted(
            items,
            key=lambda x: x.published_dt or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )

    def get_news_dict(self) -> dict[str, NewsItem]:
        """
        دریافت کپی dict اخبار (uid → NewsItem).
        برای lookup سریع استفاده کنید.
        """
        with self._lock:
            self._load_news()
            return dict(self._news)

    def get_by_uid(self, uid: str) -> Optional[NewsItem]:
        """
        دریافت یک خبر با uid.

        Args:
            uid: شناسه خبر

        Returns:
            NewsItem یا None
        """
        with self._lock:
            self._load_news()
            return self._news.get(uid)

    def is_known_uid(self, uid: str) -> bool:
        """
        آیا این uid در اخبار ذخیره‌شده وجود دارد یا قبلاً دیده شده؟

        ترکیب بررسی از news dict و seen_uids.
        """
        # اول seen_uids (سریع‌تر — نیازی به load news ندارد)
        if self._seen.contains(uid):
            return True
        with self._lock:
            self._load_news()
            return uid in self._news

    def add_news_item(self, item: NewsItem) -> bool:
        """
        اضافه کردن یک خبر جدید.
        اگر uid تکراری باشد، False برمی‌گرداند.

        Args:
            item: NewsItem جدید

        Returns:
            True اگر اضافه شد، False اگر تکراری بود
        """
        with self._lock:
            self._load_news()
            if item.uid in self._news:
                return False
            self._news[item.uid] = item
            # به seen_uids هم اضافه می‌کنیم
        self._seen.add(item.uid)
        return True

    def add_news_items(self, items: list[NewsItem]) -> tuple[int, int]:
        """
        اضافه کردن چندین خبر.

        Args:
            items: لیست NewsItem

        Returns:
            (تعداد اضافه‌شده, تعداد تکراری)
        """
        added    = 0
        duplicate = 0
        for item in items:
            if self.add_news_item(item):
                added += 1
            else:
                duplicate += 1
        return added, duplicate

    def update_news_item(self, item: NewsItem) -> bool:
        """
        به‌روزرسانی یک خبر موجود (مثلاً بعد از تحلیل AI).

        Args:
            item: NewsItem به‌روزشده

        Returns:
            True اگر پیدا و به‌روز شد، False اگر وجود نداشت
        """
        with self._lock:
            self._load_news()
            if item.uid not in self._news:
                return False
            self._news[item.uid] = item
        return True

    def count_news(self) -> int:
        """تعداد اخبار ذخیره‌شده."""
        with self._lock:
            self._load_news()
            return len(self._news)

    def get_recent_news(
        self,
        hours: float = 24,
        limit: Optional[int] = None,
    ) -> list[NewsItem]:
        """
        دریافت اخبار n ساعت گذشته.

        Args:
            hours: بازه زمانی (ساعت)
            limit: حداکثر تعداد (None = بدون محدودیت)

        Returns:
            لیست NewsItem مرتب از جدید به قدیم
        """
        cutoff = _utcnow() - timedelta(hours=hours)
        all_items = self.get_all_news()

        result = [
            item for item in all_items
            if item.published_dt and item.published_dt >= cutoff
        ]

        if limit is not None:
            result = result[:limit]

        return result

    def get_news_in_window(
        self,
        start: datetime,
        end: datetime,
    ) -> list[NewsItem]:
        """
        دریافت اخبار در یک بازه زمانی UTC.

        Args:
            start: شروع بازه (timezone-aware UTC)
            end:   پایان بازه (timezone-aware UTC)

        Returns:
            لیست NewsItem در بازه، مرتب از جدید به قدیم
        """
        # اطمینان از UTC
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)

        all_items = self.get_all_news()
        return [
            item for item in all_items
            if item.published_dt
            and start <= item.published_dt <= end
        ]

    # ══════════════════════════════════════════════════════════════════════════
    #  پاکسازی (Prune)
    # ══════════════════════════════════════════════════════════════════════════

    def prune_news(
        self,
        max_age_days: Optional[int] = None,
        max_count: Optional[int] = None,
    ) -> int:
        """
        پاکسازی اخبار قدیمی و اعمال ظرفیت.

        مرحله ۱ — age-based:
            اخبار قدیمی‌تر از max_age_days پاک می‌شوند.

        مرحله ۲ — cap-based:
            اگر هنوز بیش از max_count خبر داریم،
            قدیمی‌ترین‌ها پاک می‌شوند.

        Args:
            max_age_days: حداکثر سن مجاز (پیش‌فرض از config)
            max_count:    حداکثر تعداد (پیش‌فرض از config)

        Returns:
            تعداد اخبار پاک‌شده
        """
        # مقادیر پیش‌فرض از config
        if max_age_days is None:
            try:
                from src.config import MAX_NEWS_AGE_DAYS
                max_age_days = MAX_NEWS_AGE_DAYS
            except ImportError:
                max_age_days = 30

        if max_count is None:
            try:
                from src.config import MAX_STORED_NEWS
                max_count = MAX_STORED_NEWS
            except ImportError:
                max_count = 2000

        with self._lock:
            self._load_news()
            original_count = len(self._news)

            # ── مرحله ۱: age-based ────────────────────────────────────────────
            cutoff_dt = _utcnow() - timedelta(days=max_age_days)

            to_remove_age = [
                uid for uid, item in self._news.items()
                if item.published_dt and item.published_dt < cutoff_dt
            ]
            for uid in to_remove_age:
                del self._news[uid]

            # ── مرحله ۲: cap-based ───────────────────────────────────────────
            if len(self._news) > max_count:
                # مرتب‌سازی از قدیم به جدید
                sorted_items = sorted(
                    self._news.items(),
                    key=lambda kv: (
                        kv[1].published_dt
                        or datetime.min.replace(tzinfo=timezone.utc)
                    ),
                )
                # حذف اضافه‌ها
                excess = len(self._news) - max_count
                for uid, _ in sorted_items[:excess]:
                    del self._news[uid]

            removed = original_count - len(self._news)

        if removed > 0:
            logger.info(
                "prune_news: %d خبر پاک شد "
                "(age=%d days, age_removed=%d, cap=%d).",
                removed, max_age_days,
                len(to_remove_age), max_count,
            )

        return removed

    # ══════════════════════════════════════════════════════════════════════════
    #  ذخیره اخبار
    # ══════════════════════════════════════════════════════════════════════════

    def save_news(self, export_json: Optional[bool] = None) -> None:
        """
        ذخیره atomic اخبار در news.json.

        Args:
            export_json: اگر True باشد، news.json برای داشبورد وب هم
                         به‌روز می‌شود (پیش‌فرض از config.EXPORT_JSON)

        Raises:
            StorageError: در صورت خطای IO
        """
        if export_json is None:
            try:
                from src.config import EXPORT_JSON
                export_json = EXPORT_JSON
            except ImportError:
                export_json = True

        with self._lock:
            self._load_news()
            # مرتب‌سازی از جدید به قدیم
            sorted_items = sorted(
                self._news.values(),
                key=lambda x: (
                    x.published_dt
                    or datetime.min.replace(tzinfo=timezone.utc)
                ),
                reverse=True,
            )
            news_list = [item.to_dict() for item in sorted_items]

        payload = {
            "schema_version":  _NEWS_SCHEMA_VERSION,
            "count":           len(news_list),
            "saved_utc":       _utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "news":            news_list,
        }

        atomic_write_json(self._news_path, payload)
        logger.debug(
            "news.json ذخیره شد: %d خبر در %s",
            len(news_list), self._news_path,
        )

        # ذخیره seen_uids همزمان
        self._seen.save()

    # ══════════════════════════════════════════════════════════════════════════
    #  RunStats
    # ══════════════════════════════════════════════════════════════════════════

    def _load_stats(self) -> None:
        """بارگذاری run_stats.json (lazy، فقط یک بار)."""
        if self._stats_loaded:
            return
        self._stats_loaded = True

        if not self._stats_path.exists():
            logger.debug("run_stats.json وجود ندارد — از صفر شروع می‌شود.")
            return

        try:
            raw = _safe_read_json(self._stats_path)
        except FileNotFoundError:
            return
        except StorageCorruptError as exc:
            logger.error(
                "run_stats.json خراب است — از صفر شروع می‌شود: %s", exc
            )
            self._backup_corrupt(self._stats_path)
            return
        except StorageError as exc:
            logger.error("run_stats.json خطای IO: %s", exc)
            return

        # ساختارهای مختلف نسخه‌های قبلی
        stats_list: list[dict] = []

        if isinstance(raw, dict):
            # نسخه ۵: {"schema_version": "5.1", "stats": [...]}
            data = raw.get("stats", raw.get("run_stats", []))
            if isinstance(data, list):
                stats_list = data
            elif isinstance(data, dict):
                # گاهی dict ذخیره شده بود — به list تبدیل می‌کنیم
                stats_list = [data]
        elif isinstance(raw, list):
            # سازگاری با نسخه قدیمی (مستقیم list)
            stats_list = raw
            logger.info(
                "run_stats.json با فرمت قدیمی (list) شناسایی شد — migrate می‌شود."
            )

        loaded = 0
        for stat_dict in stats_list:
            if not isinstance(stat_dict, dict):
                continue
            try:
                stat = RunStats.from_dict(stat_dict)
                self._run_stats.append(stat)
                loaded += 1
            except Exception as exc:
                logger.debug("run_stats: skip item: %s", exc)

        logger.debug("run_stats.json بارگذاری شد: %d رکورد.", loaded)

    def get_run_stats(self, limit: Optional[int] = None) -> list[RunStats]:
        """
        دریافت آمار اجراها (جدیدترین اول).

        Args:
            limit: حداکثر تعداد (None = همه)

        Returns:
            لیست RunStats
        """
        with self._lock:
            self._load_stats()
            stats = list(self._run_stats)

        if limit is not None:
            stats = stats[:limit]
        return stats

    def get_last_run(self) -> Optional[RunStats]:
        """
        آخرین آمار اجرا.

        Returns:
            RunStats یا None
        """
        stats = self.get_run_stats(limit=1)
        return stats[0] if stats else None

    def append_run_stats(self, stats: RunStats) -> None:
        """
        اضافه کردن آمار یک اجرا.
        جدیدترین اول — قدیمی‌ترین‌ها بر اساس MAX_RUN_STATS حذف می‌شوند.

        Args:
            stats: RunStats این اجرا
        """
        try:
            from src.config import MAX_RUN_STATS
        except ImportError:
            MAX_RUN_STATS = 168

        with self._lock:
            self._load_stats()
            # جدیدترین اول
            self._run_stats.insert(0, stats)
            # اعمال حداکثر تعداد
            if len(self._run_stats) > MAX_RUN_STATS:
                self._run_stats = self._run_stats[:MAX_RUN_STATS]

    def save_run_stats(self) -> None:
        """
        ذخیره atomic run_stats.json.

        فرمت همیشه LIST است (جدیدترین اول).

        Raises:
            StorageError: در صورت خطای IO
        """
        with self._lock:
            self._load_stats()
            stats_list = [s.to_dict() for s in self._run_stats]

        payload = {
            "schema_version": _RUN_STATS_SCHEMA_VERSION,
            "count":          len(stats_list),
            "saved_utc":      _utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stats":          stats_list,
        }

        atomic_write_json(self._stats_path, payload)
        logger.debug(
            "run_stats.json ذخیره شد: %d رکورد در %s",
            len(stats_list), self._stats_path,
        )

    # ══════════════════════════════════════════════════════════════════════════
    #  seen_uids (delegation به SeenUIDsStore)
    # ══════════════════════════════════════════════════════════════════════════

    def is_seen(self, uid: str) -> bool:
        """آیا این uid قبلاً دیده شده؟"""
        return self._seen.contains(uid)

    def mark_seen(self, uid: str) -> None:
        """علامت‌گذاری uid به عنوان دیده‌شده."""
        self._seen.add(uid)

    def mark_seen_many(self, uids: list[str]) -> int:
        """
        علامت‌گذاری چندین uid.

        Returns:
            تعداد uid های جدید
        """
        return self._seen.add_many(uids)

    def seen_count(self) -> int:
        """تعداد uid های دیده‌شده."""
        return len(self._seen)

    def prune_seen_uids(
        self,
        retention_days: Optional[int] = None,
        hard_cap: Optional[int] = None,
    ) -> int:
        """
        پاکسازی seen_uids قدیمی.

        Returns:
            تعداد uid های پاک‌شده
        """
        return self._seen.prune(retention_days, hard_cap)

    def save_seen_uids(self) -> None:
        """ذخیره seen_uids روی دیسک."""
        self._seen.save()

    # ══════════════════════════════════════════════════════════════════════════
    #  عملیات کامل (ذخیره همه‌چیز)
    # ══════════════════════════════════════════════════════════════════════════

    def save_all(
        self,
        run_stats: Optional[RunStats] = None,
    ) -> None:
        """
        ذخیره همه فایل‌ها به ترتیب.

        Args:
            run_stats: اگر داده شود، قبل از ذخیره به لیست اضافه می‌شود
        """
        if run_stats is not None:
            self.append_run_stats(run_stats)

        # ۱. اخبار
        try:
            self.save_news()
        except StorageError as exc:
            logger.error("save_all: news.json ذخیره نشد: %s", exc)

        # ۲. آمار اجرا
        try:
            self.save_run_stats()
        except StorageError as exc:
            logger.error("save_all: run_stats.json ذخیره نشد: %s", exc)

        # ۳. seen_uids (از داخل save_news صدا زده می‌شود اما اگر نشد)
        try:
            self._seen.save()
        except Exception as exc:
            logger.error("save_all: seen_uids.json ذخیره نشد: %s", exc)

        logger.info(
            "save_all: news=%d | stats=%d | seen=%d",
            self.count_news(),
            len(self._run_stats),
            self.seen_count(),
        )

    # ══════════════════════════════════════════════════════════════════════════
    #  پاکسازی کامل (prune همه‌چیز)
    # ══════════════════════════════════════════════════════════════════════════

    def prune_all(self) -> dict[str, int]:
        """
        پاکسازی همه داده‌های قدیمی.

        Returns:
            {"news": n, "seen_uids": m} — تعداد پاک‌شده‌ها
        """
        news_removed     = self.prune_news()
        seen_removed     = self.prune_seen_uids()

        result = {
            "news":      news_removed,
            "seen_uids": seen_removed,
        }

        logger.info(
            "prune_all: news=%d | seen_uids=%d پاک شد.",
            news_removed, seen_removed,
        )

        return result

    # ══════════════════════════════════════════════════════════════════════════
    #  ابزارهای کمکی
    # ══════════════════════════════════════════════════════════════════════════

    def _backup_corrupt(self, path: Path) -> None:
        """
        تهیه نسخه پشتیبان از فایل خراب.
        فایل خراب را با پسوند .corrupt.{timestamp} نگه می‌دارد.
        """
        try:
            ts = _utcnow().strftime("%Y%m%d_%H%M%S")
            backup = path.with_suffix(f".corrupt.{ts}.json")
            path.rename(backup)
            logger.warning(
                "فایل خراب به %s منتقل شد.", backup
            )
        except OSError as exc:
            logger.error("نمی‌توان فایل خراب را backup کرد: %s", exc)

    def storage_summary(self) -> dict[str, Any]:
        """
        خلاصه وضعیت ذخیره‌سازی برای healthcheck.

        Returns:
            dict با آمار کلی
        """
        with self._lock:
            self._load_news()
            news_count = len(self._news)

        self._load_stats_safe()
        stats_count = len(self._run_stats)

        # آخرین اجرا
        last_run = self.get_last_run()
        last_run_status = last_run.status if last_run else "unknown"
        last_run_time   = (
            last_run.finished_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
            if last_run and last_run.finished_utc
            else ""
        )

        # حجم فایل‌ها
        def _file_size_mb(p: Path) -> float:
            try:
                return round(p.stat().st_size / (1024 * 1024), 2)
            except OSError:
                return 0.0

        return {
            "news_count":        news_count,
            "seen_uids_count":   self.seen_count(),
            "run_stats_count":   stats_count,
            "last_run_status":   last_run_status,
            "last_run_utc":      last_run_time,
            "news_file_mb":      _file_size_mb(self._news_path),
            "stats_file_mb":     _file_size_mb(self._stats_path),
            "news_path":         str(self._news_path),
            "stats_path":        str(self._stats_path),
        }

    def _load_stats_safe(self) -> None:
        """بارگذاری stats بدون lock — فقط برای summary."""
        with self._lock:
            self._load_stats()

    def __repr__(self) -> str:
        return (
            f"<StorageManager "
            f"news={self.count_news()} "
            f"seen={self.seen_count()} "
            f"news_path={self._news_path}>"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Singleton — یک نمونه برای کل پروژه
# ══════════════════════════════════════════════════════════════════════════════

_storage_instance: Optional[StorageManager] = None
_storage_lock = threading.Lock()


def get_storage(
    news_path:      Optional[Path] = None,
    stats_path:     Optional[Path] = None,
    seen_uids_path: Optional[Path] = None,
) -> StorageManager:
    """
    دریافت نمونه singleton از StorageManager.

    استفاده:
        from src.storage import get_storage
        storage = get_storage()
        news = storage.get_all_news()

    Args:
        news_path, stats_path, seen_uids_path:
            فقط در اولین فراخوانی اثر دارند.

    Returns:
        StorageManager singleton
    """
    global _storage_instance

    if _storage_instance is None:
        with _storage_lock:
            if _storage_instance is None:
                _storage_instance = StorageManager(
                    news_path=news_path,
                    stats_path=stats_path,
                    seen_uids_path=seen_uids_path,
                )
                logger.debug("StorageManager singleton ایجاد شد.")

    return _storage_instance


def reset_storage_for_tests(
    news_path:      Optional[Path] = None,
    stats_path:     Optional[Path] = None,
    seen_uids_path: Optional[Path] = None,
) -> StorageManager:
    """
    بازنشانی کامل singleton — فقط برای تست.

    Returns:
        نمونه جدید StorageManager
    """
    global _storage_instance
    with _storage_lock:
        _storage_instance = StorageManager(
            news_path=news_path,
            stats_path=stats_path,
            seen_uids_path=seen_uids_path,
        )
    return _storage_instance


# ══════════════════════════════════════════════════════════════════════════════
#  __all__
# ══════════════════════════════════════════════════════════════════════════════

__all__ = [
    # استثناها
    "StorageError",
    "StorageCorruptError",
    "StorageVersionError",
    # ابزارها
    "atomic_write_json",
    # کلاس‌ها
    "SeenUIDsStore",
    "StorageManager",
    # Singleton
    "get_storage",
    "reset_storage_for_tests",
]
