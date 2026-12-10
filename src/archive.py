# src/archive.py
# -*- coding: utf-8 -*-
"""
Archive (v5.1)
--------------
وظیفه: مدیریت آرشیو گزارش‌های مدیریتی (PDF / DOCX / JSON).

ویژگی‌ها:
- ثبت هر گزارش تولیدشده در archive_index.json
- کوئری بر اساس تاریخ / session / بازه شمسی
- پاک‌سازی گزارش‌های قدیمی (بر اساس سیاست نگهداری)
- بازیابی مسیر فایل برای ارسال مجدد
- خلاصه‌سازی برای healthcheck و admin_bot
- thread-safe با threading.Lock
- atomic write برای index

نکته:
- این ماژول فایل PDF/DOCX را تولید نمی‌کند؛ فقط ثبت و مدیریت می‌کند.
- تولید فایل‌ها در pdf_generator.py و word_generator.py انجام می‌شود.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from .config import (
    ARCHIVE_INDEX_PATH,
    EVENING_REPORTS_DIR,
    MORNING_REPORTS_DIR,
    REPORTS_DIR,
)
from .models import ReportData, ReportSession
from .utils import (
    gregorian_to_shamsi_full,
    truncate,
    utcnow,
)

log = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# ثابت‌ها
# ─────────────────────────────────────────────

_SCHEMA_VERSION      = "5.1"
_DEFAULT_RETAIN_DAYS = 90    # نگهداری پیش‌فرض گزارش‌ها (روز)
_MAX_INDEX_ENTRIES   = 500   # حداکثر ورودی در index (قدیمی‌ترها حذف می‌شوند)


# ─────────────────────────────────────────────
# داده‌ساختار ورودی آرشیو
# ─────────────────────────────────────────────

@dataclass
class ArchiveEntry:
    """
    یک رکورد در آرشیو.
    """
    report_id:      str
    session:        str          # morning / evening
    shamsi_date:    str          # مثل "۱۴۰۳/۰۹/۱۵"
    shamsi_time:    str          # مثل "۰۶:۰۲"
    generated_utc:  str          # ISO UTC
    window_start:   str          # شمسی
    window_end:     str          # شمسی
    total_news:     int
    critical_news:  int
    negative_news:  int
    ai_used:        bool
    fallback_used:  bool
    json_path:      str
    pdf_path:       str
    docx_path:      str
    pdf_exists:     bool = False
    docx_exists:    bool = False
    json_exists:    bool = False
    error_message:  str  = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "ArchiveEntry":
        d.setdefault("error_message", "")
        d.setdefault("pdf_exists",    False)
        d.setdefault("docx_exists",   False)
        d.setdefault("json_exists",   False)
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    @classmethod
    def from_report_data(cls, data: ReportData) -> "ArchiveEntry":
        return cls(
            report_id     = data.report_id,
            session       = data.session,
            shamsi_date   = data.shamsi_date,
            shamsi_time   = data.shamsi_time,
            generated_utc = data.generated_utc,
            window_start  = data.window_start_shamsi,
            window_end    = data.window_end_shamsi,
            total_news    = data.stats.total_news    if data.stats else 0,
            critical_news = data.stats.critical_news if data.stats else 0,
            negative_news = data.stats.negative_news if data.stats else 0,
            ai_used       = bool(data.ai_used),
            fallback_used = bool(data.fallback_used),
            json_path     = data.json_path  or "",
            pdf_path      = data.pdf_path   or "",
            docx_path     = data.docx_path  or "",
            pdf_exists    = bool(data.pdf_path  and os.path.isfile(data.pdf_path)),
            docx_exists   = bool(data.docx_path and os.path.isfile(data.docx_path)),
            json_exists   = bool(data.json_path and os.path.isfile(data.json_path)),
            error_message = data.error_message or "",
        )

    @property
    def age_days(self) -> float:
        return _days_since(self.generated_utc)

    @property
    def session_fa(self) -> str:
        return "صبح" if self.session == ReportSession.MORNING.value else "عصر"

    @property
    def has_files(self) -> bool:
        return self.pdf_exists or self.docx_exists or self.json_exists


# ─────────────────────────────────────────────
# کمکی‌های زمانی
# ─────────────────────────────────────────────

def _iso_now() -> str:
    return utcnow().isoformat()


def _days_since(iso_str: str) -> float:
    if not iso_str:
        return float("inf")
    try:
        from datetime import datetime, timezone
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (utcnow() - dt).total_seconds() / 86400)
    except Exception:
        return float("inf")


def _safe_remove(path: str) -> bool:
    """
    حذف ایمن یک فایل (بدون raise اگر نبود).
    """
    try:
        if path and os.path.isfile(path):
            os.remove(path)
            return True
    except Exception as e:
        log.debug("Archive: خطا در حذف فایل %s — %s", path, e)
    return False


# ─────────────────────────────────────────────
# Archive Manager
# ─────────────────────────────────────────────

class ArchiveManager:
    """
    مدیریت آرشیو گزارش‌های مدیریتی.
    """

    def __init__(self, index_path: str = ARCHIVE_INDEX_PATH):
        self._path   = index_path
        self._lock   = threading.Lock()
        self._index: Dict[str, ArchiveEntry] = {}   # report_id → ArchiveEntry
        self._loaded = False

    # ── I/O ──────────────────────────────────

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._load()

    def _load(self) -> None:
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            entries = data.get("entries") or {}
            for rid, ed in entries.items():
                try:
                    self._index[rid] = ArchiveEntry.from_dict(ed)
                except Exception as e:
                    log.debug("Archive: خطا در بارگذاری ورودی %s — %s", rid, e)
            self._loaded = True
            log.debug("Archive: %s ورودی بارگذاری شد", len(self._index))
        except FileNotFoundError:
            self._loaded = True
        except Exception as e:
            log.warning("Archive: خطا در خواندن index — %s", e)
            self._loaded = True

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
            payload = {
                "schema_version": _SCHEMA_VERSION,
                "count":          len(self._index),
                "saved_utc":      _iso_now(),
                "entries": {
                    rid: entry.to_dict()
                    for rid, entry in self._index.items()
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
            log.error("Archive: ذخیره index ناموفق — %s", e, exc_info=True)

    # ── ثبت گزارش ────────────────────────────

    def register(self, data: ReportData) -> ArchiveEntry:
        """
        ثبت یک گزارش جدید در آرشیو.
        اگر report_id قبلاً ثبت شده بود، به‌روزرسانی می‌شود.

        خروجی: ArchiveEntry ثبت‌شده
        """
        entry = ArchiveEntry.from_report_data(data)

        with self._lock:
            self._ensure_loaded()
            self._index[entry.report_id] = entry

            # اگر از cap گذشتیم، قدیمی‌ترین ورودی‌ها را حذف می‌کنیم
            self._enforce_cap()
            self._save()

        log.info(
            "Archive: گزارش ثبت شد | id=%s | session=%s | pdf=%s | docx=%s",
            entry.report_id,
            entry.session_fa,
            "✅" if entry.pdf_exists  else "❌",
            "✅" if entry.docx_exists else "❌",
        )
        return entry

    def update_file_status(self, report_id: str) -> None:
        """
        بررسی مجدد وجود فایل‌ها و به‌روزرسانی پرچم‌ها.
        بعد از تولید PDF/DOCX فراخوانی می‌شود.
        """
        with self._lock:
            self._ensure_loaded()
            entry = self._index.get(report_id)
            if not entry:
                return
            entry.pdf_exists  = bool(entry.pdf_path  and os.path.isfile(entry.pdf_path))
            entry.docx_exists = bool(entry.docx_path and os.path.isfile(entry.docx_path))
            entry.json_exists = bool(entry.json_path and os.path.isfile(entry.json_path))
            self._save()

    # ── کوئری ────────────────────────────────

    def get(self, report_id: str) -> Optional[ArchiveEntry]:
        with self._lock:
            self._ensure_loaded()
            return self._index.get(report_id)

    def all_entries(self) -> List[ArchiveEntry]:
        """
        همه ورودی‌ها مرتب از جدیدترین به قدیمی‌ترین.
        """
        with self._lock:
            self._ensure_loaded()
            return sorted(
                self._index.values(),
                key=lambda e: e.generated_utc,
                reverse=True,
            )

    def by_session(self, session: str) -> List[ArchiveEntry]:
        with self._lock:
            self._ensure_loaded()
            return sorted(
                [e for e in self._index.values() if e.session == session],
                key=lambda e: e.generated_utc,
                reverse=True,
            )

    def by_shamsi_date(self, shamsi_date: str) -> List[ArchiveEntry]:
        """
        دریافت گزارش‌های یک روز شمسی خاص.
        """
        with self._lock:
            self._ensure_loaded()
            return [
                e for e in self._index.values()
                if e.shamsi_date == shamsi_date
            ]

    def latest(self, session: Optional[str] = None) -> Optional[ArchiveEntry]:
        """
        آخرین گزارش (اختیاری: بر اساس session).
        """
        with self._lock:
            self._ensure_loaded()
            pool = [
                e for e in self._index.values()
                if (session is None or e.session == session)
            ]
            if not pool:
                return None
            return max(pool, key=lambda e: e.generated_utc)

    def latest_morning(self) -> Optional[ArchiveEntry]:
        return self.latest(session=ReportSession.MORNING.value)

    def latest_evening(self) -> Optional[ArchiveEntry]:
        return self.latest(session=ReportSession.EVENING.value)

    def last_n(self, n: int = 10, session: Optional[str] = None) -> List[ArchiveEntry]:
        """
        آخرین n گزارش.
        """
        entries = self.by_session(session) if session else self.all_entries()
        return entries[:n]

    def find_by_date_range(
        self,
        start_shamsi: str,
        end_shamsi: str,
    ) -> List[ArchiveEntry]:
        """
        دریافت گزارش‌های یک بازه شمسی (مقایسه رشته‌ای کافی است چون YYYY/MM/DD مرتب است).
        """
        with self._lock:
            self._ensure_loaded()
            return sorted(
                [
                    e for e in self._index.values()
                    if start_shamsi <= e.shamsi_date <= end_shamsi
                ],
                key=lambda e: e.generated_utc,
            )

    # ── پاک‌سازی ─────────────────────────────

    def prune(
        self,
        retain_days: int = _DEFAULT_RETAIN_DAYS,
        delete_files: bool = True,
    ) -> dict:
        """
        حذف گزارش‌های قدیمی‌تر از retain_days روز.

        پارامترها:
          retain_days:  تعداد روزهای نگهداری
          delete_files: اگر True باشد، فایل‌های PDF/DOCX/JSON هم حذف می‌شوند

        خروجی: آمار پاک‌سازی
        """
        with self._lock:
            self._ensure_loaded()
            before     = len(self._index)
            removed    = 0
            files_del  = 0
            to_del: List[str] = []

            for rid, entry in self._index.items():
                if entry.age_days >= retain_days:
                    to_del.append(rid)

            for rid in to_del:
                entry = self._index.pop(rid, None)
                if entry and delete_files:
                    for fpath in [entry.pdf_path, entry.docx_path, entry.json_path]:
                        if _safe_remove(fpath):
                            files_del += 1
                removed += 1

            if removed:
                self._save()

            stats = {
                "entries_before": before,
                "entries_after":  len(self._index),
                "removed":        removed,
                "files_deleted":  files_del,
            }
            log.info("Archive: prune | %s", stats)
            return stats

    def _enforce_cap(self) -> None:
        """
        اگر تعداد ورودی‌ها از _MAX_INDEX_ENTRIES گذشت،
        قدیمی‌ترین ورودی‌ها را بدون حذف فایل حذف می‌کند.
        (فایل‌ها با prune() مدیریت می‌شوند)
        """
        if len(self._index) <= _MAX_INDEX_ENTRIES:
            return
        sorted_ids = sorted(
            self._index.keys(),
            key=lambda r: self._index[r].generated_utc,
        )
        excess = len(self._index) - _MAX_INDEX_ENTRIES
        for rid in sorted_ids[:excess]:
            del self._index[rid]

    # ── ارسال مجدد ───────────────────────────

    def get_pdf_path(self, report_id: str) -> Optional[str]:
        entry = self.get(report_id)
        if entry and entry.pdf_exists and entry.pdf_path:
            return entry.pdf_path
        return None

    def get_docx_path(self, report_id: str) -> Optional[str]:
        entry = self.get(report_id)
        if entry and entry.docx_exists and entry.docx_path:
            return entry.docx_path
        return None

    def get_files(self, report_id: str) -> dict:
        """
        دریافت مسیر همه فایل‌های یک گزارش.
        خروجی: {json, pdf, docx} → مسیر یا None
        """
        entry = self.get(report_id)
        if not entry:
            return {"json": None, "pdf": None, "docx": None}
        return {
            "json": entry.json_path  if entry.json_exists  else None,
            "pdf":  entry.pdf_path   if entry.pdf_exists   else None,
            "docx": entry.docx_path  if entry.docx_exists  else None,
        }

    # ── خلاصه / healthcheck ──────────────────

    def summary(self) -> dict:
        """
        خلاصه کلی برای healthcheck و admin_bot.
        """
        with self._lock:
            self._ensure_loaded()
            entries = list(self._index.values())

        total         = len(entries)
        morning_count = sum(1 for e in entries if e.session == ReportSession.MORNING.value)
        evening_count = sum(1 for e in entries if e.session == ReportSession.EVENING.value)
        with_pdf      = sum(1 for e in entries if e.pdf_exists)
        with_docx     = sum(1 for e in entries if e.docx_exists)
        with_ai       = sum(1 for e in entries if e.ai_used)

        last_m = self.latest_morning()
        last_e = self.latest_evening()

        return {
            "total_reports":   total,
            "morning_reports": morning_count,
            "evening_reports": evening_count,
            "with_pdf":        with_pdf,
            "with_docx":       with_docx,
            "ai_used_count":   with_ai,
            "latest_morning":  {
                "report_id":   last_m.report_id    if last_m else None,
                "shamsi_date": last_m.shamsi_date  if last_m else None,
                "pdf":         last_m.pdf_exists   if last_m else False,
                "docx":        last_m.docx_exists  if last_m else False,
            },
            "latest_evening": {
                "report_id":   last_e.report_id    if last_e else None,
                "shamsi_date": last_e.shamsi_date  if last_e else None,
                "pdf":         last_e.pdf_exists   if last_e else False,
                "docx":        last_e.docx_exists  if last_e else False,
            },
        }

    def recent_reports_text_fa(self, n: int = 6) -> str:
        """
        متن فارسی گزارش‌های اخیر برای admin_bot / تلگرام.
        """
        entries = self.last_n(n)
        if not entries:
            return "هیچ گزارشی در آرشیو ثبت نشده است."

        lines = ["📂 <b>آخرین گزارش‌های مدیریتی:</b>\n"]
        for e in entries:
            pdf_icon  = "📄" if e.pdf_exists  else "✗"
            docx_icon = "📝" if e.docx_exists else "✗"
            ai_icon   = "🤖" if e.ai_used     else "⚙️"
            line = (
                f"• {e.shamsi_date} {e.session_fa} "
                f"| {e.total_news} خبر "
                f"| {pdf_icon}PDF {docx_icon}DOCX {ai_icon}"
            )
            if e.critical_news:
                line += f" | 🚨{e.critical_news}"
            lines.append(line)

        return "\n".join(lines)

    def disk_usage_mb(self) -> float:
        """
        تخمین حجم کل فایل‌های آرشیو (مگابایت).
        """
        total_bytes = 0
        with self._lock:
            self._ensure_loaded()
            for entry in self._index.values():
                for fpath in [entry.pdf_path, entry.docx_path, entry.json_path]:
                    try:
                        if fpath and os.path.isfile(fpath):
                            total_bytes += os.path.getsize(fpath)
                    except Exception:
                        pass
        return round(total_bytes / (1024 * 1024), 2)


# ─────────────────────────────────────────────
# Singleton
# ─────────────────────────────────────────────

_manager: Optional[ArchiveManager] = None
_manager_lock = threading.Lock()


def get_archive(path: str = ARCHIVE_INDEX_PATH) -> ArchiveManager:
    global _manager
    with _manager_lock:
        if _manager is None:
            _manager = ArchiveManager(index_path=path)
        return _manager


def reset_archive_for_tests(path: str = ARCHIVE_INDEX_PATH) -> ArchiveManager:
    global _manager
    with _manager_lock:
        _manager = ArchiveManager(index_path=path)
        return _manager


# ─────────────────────────────────────────────
# Shortcut helpers
# ─────────────────────────────────────────────

def register_report(data: ReportData) -> ArchiveEntry:
    """
    میان‌بر: ثبت گزارش در آرشیو.
    برای استفاده در report_runner.py بعد از تولید PDF/DOCX.
    """
    return get_archive().register(data)


def refresh_report_files(report_id: str) -> None:
    """
    میان‌بر: به‌روزرسانی وضعیت فایل‌ها بعد از تولید PDF/DOCX.
    """
    get_archive().update_file_status(report_id)


def archive_summary() -> dict:
    return get_archive().summary()


def latest_report(session: Optional[str] = None) -> Optional[ArchiveEntry]:
    return get_archive().latest(session=session)


def prune_archive(retain_days: int = _DEFAULT_RETAIN_DAYS, delete_files: bool = True) -> dict:
    return get_archive().prune(retain_days=retain_days, delete_files=delete_files)


__all__ = [
    "ArchiveEntry",
    "ArchiveManager",
    "get_archive",
    "reset_archive_for_tests",
    "register_report",
    "refresh_report_files",
    "archive_summary",
    "latest_report",
    "prune_archive",
]
