# src/source_health.py
# -*- coding: utf-8 -*-
"""
Source Health (v5.1)
--------------------
وظیفه: ردیابی وضعیت سلامت منابع خبری (فیدها) در طول زمان.

ویژگی‌ها:
- دریافت HealthEvent از Collector و ثبت در source_health.json
- محاسبه وضعیت (healthy / degraded / down) برای هر منبع
- cooldown: از ارسال مکرر هشدار برای یک منبع جلوگیری می‌کند
- پاک‌سازی رویدادهای قدیمی برای جلوگیری از رشد نامحدود فایل
- خلاصه‌سازی برای healthcheck و گزارش مدیریتی
- thread-safe (با threading.Lock)
- atomic write (tempfile + os.replace)
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from .config import SOURCE_HEALTH_PATH
from .models import HealthEvent, HealthEventType
from .utils import utcnow

log = logging.getLogger(__name__)

# -------------------------
# ثابت‌ها
# -------------------------

_SCHEMA_VERSION = "5.1"
_MAX_EVENTS_PER_SOURCE = 50     # حداکثر رویداد نگه‌داشته‌شده برای هر منبع
_MAX_AGE_HOURS = 72             # رویدادهای قدیمی‌تر از این حذف می‌شوند
_MIN_EVENTS_FOR_DOWN = 3        # حداقل رویداد FAILED برای تشخیص down
_DEGRADED_FAIL_RATIO = 0.4     # اگر ۴۰٪+ رویدادهای اخیر failed باشند → degraded

# وضعیت‌های ممکن هر منبع
STATUS_HEALTHY  = "healthy"
STATUS_DEGRADED = "degraded"
STATUS_DOWN     = "down"
STATUS_UNKNOWN  = "unknown"


# -------------------------
# داده‌ساختارها
# -------------------------

@dataclass
class SourceRecord:
    """
    وضعیت یک منبع خبری.
    """
    name: str
    url: str = ""
    status: str = STATUS_UNKNOWN
    consecutive_fails: int = 0
    total_ok: int = 0
    total_fail: int = 0
    last_ok_utc: str = ""
    last_fail_utc: str = ""
    last_error: str = ""
    last_updated_utc: str = ""
    # آخرین باری که هشدار این منبع ارسال شد (برای cooldown)
    last_alert_utc: str = ""
    events: List[dict] = field(default_factory=list)   # [{type, message, occurred_utc, cooldown_h}]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "SourceRecord":
        # backward-compat: فیلدهای جدید
        d.setdefault("url", "")
        d.setdefault("consecutive_fails", 0)
        d.setdefault("total_ok", 0)
        d.setdefault("total_fail", 0)
        d.setdefault("last_ok_utc", "")
        d.setdefault("last_fail_utc", "")
        d.setdefault("last_error", "")
        d.setdefault("last_updated_utc", "")
        d.setdefault("last_alert_utc", "")
        d.setdefault("events", [])
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


# -------------------------
# ابزارهای کمکی زمان
# -------------------------

def _iso_now() -> str:
    return utcnow().isoformat()


def _hours_since(iso_str: str) -> float:
    """
    چند ساعت از یک timestamp ISO 8601 گذشته است؟
    اگر iso_str خالی باشد → بی‌نهایت.
    """
    if not iso_str:
        return float("inf")
    try:
        from datetime import datetime, timezone
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        diff = utcnow() - dt
        return max(0.0, diff.total_seconds() / 3600)
    except Exception:
        return float("inf")


# -------------------------
# Health Manager
# -------------------------

class SourceHealthManager:
    """
    ردیاب سلامت منابع — singleton ماژول.

    - فایل: SOURCE_HEALTH_PATH (data/source_health.json)
    - Thread-safe با threading.Lock
    - بارگذاری lazy از دیسک
    """

    def __init__(self, path: str = SOURCE_HEALTH_PATH):
        self._path = path
        self._lock = threading.Lock()
        self._records: Dict[str, SourceRecord] = {}
        self._loaded = False

    # ---------- I/O ----------

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        self._load()

    def _load(self) -> None:
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            sources = data.get("sources") or {}
            for name, rec_d in sources.items():
                try:
                    self._records[name] = SourceRecord.from_dict(rec_d)
                except Exception as e:
                    log.warning("SourceHealth: خطا در بارگذاری رکورد '%s': %s", name, e)
            self._loaded = True
            log.debug("SourceHealth: %s رکورد بارگذاری شد.", len(self._records))
        except FileNotFoundError:
            self._loaded = True
        except Exception as e:
            log.warning("SourceHealth: خطا در خواندن فایل — %s", e)
            self._loaded = True

    def save(self) -> None:
        """
        atomic write به SOURCE_HEALTH_PATH.
        """
        try:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
            payload = {
                "schema_version": _SCHEMA_VERSION,
                "count": len(self._records),
                "saved_utc": _iso_now(),
                "sources": {
                    name: rec.to_dict()
                    for name, rec in self._records.items()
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
            log.error("SourceHealth: ذخیره‌سازی ناموفق — %s", e, exc_info=True)

    # ---------- Record Access ----------

    def _get_or_create(self, name: str, url: str = "") -> SourceRecord:
        if name not in self._records:
            self._records[name] = SourceRecord(name=name, url=url)
        elif url and not self._records[name].url:
            self._records[name].url = url
        return self._records[name]

    # ---------- ثبت رویداد ----------

    def record_event(self, event: HealthEvent) -> None:
        """
        یک HealthEvent را برای منبع مربوطه ثبت می‌کند
        و وضعیت منبع را به‌روز می‌کند.
        """
        with self._lock:
            self._ensure_loaded()
            rec = self._get_or_create(event.source_name)
            now = _iso_now()

            # افزودن رویداد به لیست
            ev_dict = {
                "type": event.event_type.value if hasattr(event.event_type, "value") else str(event.event_type),
                "message": event.message or "",
                "occurred_utc": event.occurred_utc.isoformat() if event.occurred_utc else now,
                "cooldown_h": int(event.cooldown_h or 0),
            }
            rec.events.append(ev_dict)

            # به‌روزرسانی شمارنده‌ها
            ev_type = event.event_type
            if ev_type == HealthEventType.OK:
                rec.total_ok += 1
                rec.consecutive_fails = 0
                rec.last_ok_utc = now
            elif ev_type in (HealthEventType.FAILED, HealthEventType.TIMEOUT):
                rec.total_fail += 1
                rec.consecutive_fails += 1
                rec.last_fail_utc = now
                rec.last_error = event.message or ""
            elif ev_type == HealthEventType.WARN:
                # WARN بدون تغییر consecutive_fails
                pass

            rec.last_updated_utc = now
            rec.status = self._compute_status(rec)

    def record_events(self, events: Iterable[HealthEvent]) -> None:
        """
        ثبت یکجای چند رویداد.
        """
        for ev in events:
            self.record_event(ev)

    # ---------- وضعیت ----------

    def _compute_status(self, rec: SourceRecord) -> str:
        """
        محاسبه وضعیت فعلی یک منبع.
        """
        events = rec.events

        # اگر هیچ رویدادی نداریم
        if not events:
            return STATUS_UNKNOWN

        # آخرین N رویداد معنی‌دار (نه OK صرف)
        recent = [e for e in events[-20:]]
        if not recent:
            return STATUS_UNKNOWN

        # down: چند FAILED پشت‌سرهم بدون OK
        if rec.consecutive_fails >= _MIN_EVENTS_FOR_DOWN:
            return STATUS_DOWN

        # degraded: نسبت بالای FAILED
        fails = sum(1 for e in recent if e.get("type") in (
            HealthEventType.FAILED.value, HealthEventType.TIMEOUT.value, "FAILED", "TIMEOUT"
        ))
        total = len(recent)
        if total > 0 and (fails / total) >= _DEGRADED_FAIL_RATIO:
            return STATUS_DEGRADED

        return STATUS_HEALTHY

    def get_status(self, source_name: str) -> str:
        with self._lock:
            self._ensure_loaded()
            rec = self._records.get(source_name)
            if not rec:
                return STATUS_UNKNOWN
            return rec.status

    def get_record(self, source_name: str) -> Optional[SourceRecord]:
        with self._lock:
            self._ensure_loaded()
            return self._records.get(source_name)

    def all_records(self) -> Dict[str, SourceRecord]:
        with self._lock:
            self._ensure_loaded()
            return dict(self._records)

    # ---------- Cooldown ----------

    def should_alert(self, source_name: str, cooldown_h: int = 6) -> bool:
        """
        آیا باید برای این منبع هشدار ارسال شود؟
        بله اگر:
        - وضعیت down یا degraded باشد
        - از آخرین هشدار حداقل cooldown_h ساعت گذشته باشد
        """
        with self._lock:
            self._ensure_loaded()
            rec = self._records.get(source_name)
            if not rec:
                return False
            if rec.status not in (STATUS_DOWN, STATUS_DEGRADED):
                return False
            hours = _hours_since(rec.last_alert_utc)
            return hours >= float(cooldown_h)

    def mark_alerted(self, source_name: str) -> None:
        """
        ثبت زمان آخرین هشدار (برای cooldown).
        """
        with self._lock:
            self._ensure_loaded()
            rec = self._records.get(source_name)
            if rec:
                rec.last_alert_utc = _iso_now()

    # ---------- پاک‌سازی ----------

    def prune(
        self,
        max_age_hours: float = _MAX_AGE_HOURS,
        max_events_per_source: int = _MAX_EVENTS_PER_SOURCE,
    ) -> dict:
        """
        پاک‌سازی رویدادهای قدیمی.
        خروجی: آمار پاک‌سازی
        """
        with self._lock:
            self._ensure_loaded()
            removed_events = 0
            cutoff = max_age_hours

            for rec in self._records.values():
                before = len(rec.events)

                # حذف رویدادهای قدیمی
                fresh: List[dict] = []
                for ev in rec.events:
                    age = _hours_since(ev.get("occurred_utc") or "")
                    if age <= cutoff:
                        fresh.append(ev)
                rec.events = fresh

                # اعمال cap
                if len(rec.events) > max_events_per_source:
                    rec.events = rec.events[-max_events_per_source:]

                removed_events += max(0, before - len(rec.events))
                # بازمحاسبه وضعیت بعد از پاک‌سازی
                rec.status = self._compute_status(rec)

            stats = {
                "sources": len(self._records),
                "removed_events": removed_events,
            }
            log.debug("SourceHealth prune: %s", stats)
            return stats

    # ---------- خلاصه / healthcheck ----------

    def summary(self) -> dict:
        """
        خلاصه کلی برای healthcheck و گزارش مدیریتی.
        """
        with self._lock:
            self._ensure_loaded()

            total = len(self._records)
            by_status: Dict[str, int] = {
                STATUS_HEALTHY:  0,
                STATUS_DEGRADED: 0,
                STATUS_DOWN:     0,
                STATUS_UNKNOWN:  0,
            }
            down_sources: List[str] = []
            degraded_sources: List[str] = []

            for name, rec in self._records.items():
                st = rec.status
                by_status[st] = by_status.get(st, 0) + 1
                if st == STATUS_DOWN:
                    down_sources.append(name)
                elif st == STATUS_DEGRADED:
                    degraded_sources.append(name)

            return {
                "total_sources": total,
                "by_status": by_status,
                "down_sources": down_sources,
                "degraded_sources": degraded_sources,
                "healthy_ratio": round(by_status[STATUS_HEALTHY] / total, 2) if total else 0.0,
            }

    def sources_for_report(self) -> List[dict]:
        """
        فهرست منابع برای بخش «وضعیت منابع» در گزارش مدیریتی.
        """
        with self._lock:
            self._ensure_loaded()
            out: List[dict] = []
            for name, rec in sorted(self._records.items()):
                out.append({
                    "name": name,
                    "url": rec.url,
                    "status": rec.status,
                    "consecutive_fails": rec.consecutive_fails,
                    "total_ok": rec.total_ok,
                    "total_fail": rec.total_fail,
                    "last_ok_utc": rec.last_ok_utc,
                    "last_fail_utc": rec.last_fail_utc,
                    "last_error": rec.last_error[:200] if rec.last_error else "",
                })
            return out

    def unhealthy_text_fa(self) -> str:
        """
        متن فارسی فشرده از منابع ناسالم — برای هشدار تلگرام.
        """
        with self._lock:
            self._ensure_loaded()
            lines: List[str] = []
            for name, rec in self._records.items():
                if rec.status in (STATUS_DOWN, STATUS_DEGRADED):
                    icon = "🔴" if rec.status == STATUS_DOWN else "🟠"
                    err = f" — {rec.last_error[:80]}" if rec.last_error else ""
                    lines.append(f"{icon} {name}{err}")
            if not lines:
                return "✅ همه منابع سالم هستند."
            return "⚠️ منابع ناسالم:\n" + "\n".join(lines)

    def save_and_prune(self) -> None:
        """
        پاک‌سازی + ذخیره — برای استفاده در پایان هر اجرای pipeline.
        """
        self.prune()
        self.save()


# -------------------------
# Singleton
# -------------------------

_manager: Optional[SourceHealthManager] = None
_manager_lock = threading.Lock()


def get_health_manager(path: str = SOURCE_HEALTH_PATH) -> SourceHealthManager:
    global _manager
    with _manager_lock:
        if _manager is None:
            _manager = SourceHealthManager(path=path)
        return _manager


def reset_health_manager_for_tests(path: str = SOURCE_HEALTH_PATH) -> SourceHealthManager:
    global _manager
    with _manager_lock:
        _manager = SourceHealthManager(path=path)
        return _manager


# -------------------------
# Shortcut helpers
# -------------------------

def record_health_events(events: Iterable[HealthEvent]) -> None:
    """
    میان‌بر: ثبت رویدادها و ذخیره فوری.
    معمولاً از main.py بعد از collect_all فراخوانی می‌شود.
    """
    mgr = get_health_manager()
    mgr.record_events(events)
    mgr.save()


def get_source_status(source_name: str) -> str:
    return get_health_manager().get_status(source_name)


def health_summary() -> dict:
    return get_health_manager().summary()


def unhealthy_sources_text() -> str:
    return get_health_manager().unhealthy_text_fa()


__all__ = [
    "STATUS_HEALTHY",
    "STATUS_DEGRADED",
    "STATUS_DOWN",
    "STATUS_UNKNOWN",
    "SourceRecord",
    "SourceHealthManager",
    "get_health_manager",
    "reset_health_manager_for_tests",
    "record_health_events",
    "get_source_status",
    "health_summary",
    "unhealthy_sources_text",
]
