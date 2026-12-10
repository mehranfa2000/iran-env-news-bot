# src/source_health.py
# ECO INTELLIGENCE v5.1 — ردیابی سلامت منابع RSS

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from src.config import (
    SOURCE_HEALTH_FILE,
    SOURCE_HEALTH_WINDOW_RUNS,
)
from src.storage import Storage
from src.utils import _utcnow

log = logging.getLogger("eco.pipeline.source_health")


# ══════════════════════════════════════════════════════════════════════
#  کلاس SourceHealthTracker
# ══════════════════════════════════════════════════════════════════════

class SourceHealthTracker:
    """
    وضعیت سلامت هر منبع RSS را ردیابی می‌کند.

    ساختار source_health.json:
    {
      "منبع الف": {
        "total_runs":    10,
        "success_runs":   8,
        "total_items":   95,
        "last_success":  "2026-12-10T06:00:00+00:00",
        "last_failure":  "2026-12-09T18:00:00+00:00",
        "last_error":    "Timeout",
        "recent_window": [true, true, false, true, true]
      },
      ...
    }
    """

    def __init__(self) -> None:
        self._storage = Storage()
        self._data: Dict[str, Any] = self._storage.load_source_health()

    # ──────────────────────────────────────────
    #  ثبت نتیجه
    # ──────────────────────────────────────────

    def record(
        self,
        source_name: str,
        success: bool,
        item_count: int = 0,
        error: Optional[str] = None,
    ) -> None:
        """
        نتیجه یک اجرا برای یک منبع را ثبت می‌کند.

        Args:
            source_name: نام منبع
            success:     آیا موفق بود؟
            item_count:  تعداد خبر دریافت‌شده
            error:       پیام خطا (در صورت ناموفق بودن)
        """
        entry = self._data.setdefault(source_name, _empty_entry())
        now_iso = _utcnow().isoformat()

        entry["total_runs"]  += 1
        entry["total_items"] += max(0, item_count)

        # پنجره آخرین N اجرا
        window: List[bool] = entry.setdefault("recent_window", [])
        window.append(success)
        if len(window) > SOURCE_HEALTH_WINDOW_RUNS:
            window.pop(0)
        entry["recent_window"] = window

        if success:
            entry["success_runs"] += 1
            entry["last_success"]  = now_iso
            entry["last_error"]    = None
        else:
            entry["last_failure"] = now_iso
            entry["last_error"]   = str(error or "unknown")[:200]

        log.debug(
            "source_health.record: %s | ok=%s | items=%d | rate=%.0f%%",
            source_name[:40], success, item_count,
            self.success_rate(source_name) * 100,
        )

    def save(self) -> None:
        """وضعیت را ذخیره می‌کند."""
        self._storage.save_source_health(self._data)

    # ──────────────────────────────────────────
    #  خواندن وضعیت
    # ──────────────────────────────────────────

    def success_rate(self, source_name: str) -> float:
        """نرخ موفقیت یک منبع (۰.۰ تا ۱.۰) بر اساس پنجره اخیر."""
        entry  = self._data.get(source_name, {})
        window = entry.get("recent_window", [])
        if not window:
            return 1.0
        return sum(1 for x in window if x) / len(window)

    def is_healthy(
        self, source_name: str, min_rate: float = 0.3
    ) -> bool:
        """آیا منبع سالم است (نرخ موفقیت بالای min_rate)؟"""
        return self.success_rate(source_name) >= min_rate

    def get_entry(self, source_name: str) -> Dict[str, Any]:
        """اطلاعات کامل یک منبع را برمی‌گرداند."""
        return dict(self._data.get(source_name, _empty_entry()))

    def get_all(self) -> Dict[str, Any]:
        """اطلاعات همه منابع را برمی‌گرداند."""
        return dict(self._data)

    def get_failed_sources(
        self, min_rate: float = 0.3
    ) -> List[Dict[str, Any]]:
        """لیست منابع ناسالم را برمی‌گرداند."""
        result = []
        for name, entry in self._data.items():
            rate = self.success_rate(name)
            if rate < min_rate:
                result.append({
                    "name":         name,
                    "success_rate": round(rate, 2),
                    "last_error":   entry.get("last_error"),
                    "last_success": entry.get("last_success"),
                    "total_runs":   entry.get("total_runs", 0),
                })
        result.sort(key=lambda x: x["success_rate"])
        return result

    def get_summary(self) -> Dict[str, Any]:
        """
        خلاصه وضعیت همه منابع را برمی‌گرداند.
        برای هشدارها و healthcheck استفاده می‌شود.
        """
        total   = len(self._data)
        healthy = sum(1 for n in self._data if self.is_healthy(n))
        failed  = total - healthy

        # نرخ کلی شکست
        failure_rate = (failed / total) if total > 0 else 0.0

        return {
            "total_sources":  total,
            "healthy":        healthy,
            "failed":         failed,
            "failure_rate":   round(failure_rate, 2),
            "failed_sources": self.get_failed_sources(),
        }


# ──────────────────────────────────────────
#  کمکی
# ──────────────────────────────────────────

def _empty_entry() -> Dict[str, Any]:
    """entry خالی برای یک منبع جدید."""
    return {
        "total_runs":    0,
        "success_runs":  0,
        "total_items":   0,
        "last_success":  None,
        "last_failure":  None,
        "last_error":    None,
        "recent_window": [],
    }
