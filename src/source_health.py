# src/source_health.py
# ECO Intelligence v5.1 — پایش سلامت منابع خبری

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from src.config import (
    SOURCE_FAIL_THRESHOLD,
    SOURCE_HEALTH_FILE,
    SOURCE_HEALTH_WINDOW,
)
from src.utils import _utcnow

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


# ─── SourceRecord ─────────────────────────────────────────────────────────────

class SourceRecord:
    """تاریخچه سلامت یک منبع خبری."""

    def __init__(self, name: str) -> None:
        self.name:       str            = name
        self.history:    List[bool]     = []
        self.last_error: str            = ""
        self.last_seen:  Optional[datetime] = None

    def record(self, success: bool, error: str = "") -> None:
        """ثبت نتیجه یک اجرا."""
        self.history.append(success)
        # فقط N اجرا اخیر
        if len(self.history) > SOURCE_HEALTH_WINDOW:
            self.history = self.history[-SOURCE_HEALTH_WINDOW:]
        if not success and error:
            self.last_error = error
        if success:
            self.last_seen = _utcnow()

    # ── properties ────────────────────────────────────────────────────────────

    @property
    def success_rate(self) -> float:
        if not self.history:
            return 1.0
        return sum(self.history) / len(self.history)

    @property
    def status(self) -> str:
        """healthy / degraded / failed"""
        rate = self.success_rate
        if rate >= (1.0 - SOURCE_FAIL_THRESHOLD):
            return "healthy"
        if rate >= 0.3:
            return "degraded"
        return "failed"

    @property
    def total_runs(self) -> int:
        return len(self.history)

    @property
    def successful_runs(self) -> int:
        return sum(1 for h in self.history if h)

    # ── serialization ─────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "name":            self.name,
            "status":          self.status,
            "success_rate":    round(self.success_rate, 3),
            "total_runs":      self.total_runs,
            "successful_runs": self.successful_runs,
            "history":         self.history[-SOURCE_HEALTH_WINDOW:],
            "last_error":      self.last_error,
            "last_seen":       self.last_seen.isoformat() if self.last_seen else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SourceRecord":
        obj            = cls(data.get("name", "unknown"))
        raw_history    = data.get("history", [])
        obj.history    = [bool(h) for h in raw_history]
        obj.last_error = data.get("last_error", "")
        raw_seen       = data.get("last_seen")
        if raw_seen:
            try:
                dt = datetime.fromisoformat(raw_seen)
                obj.last_seen = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                pass
        return obj


# ─── SourceHealthTracker ─────────────────────────────────────────────────────

class SourceHealthTracker:
    """
    ردیابی سلامت همه منابع.

    استفاده:
        tracker = SourceHealthTracker()
        tracker.record_success("مهر خبر")
        tracker.record_failure("UNEP", "HTTP 404")
        tracker.save()
    """

    def __init__(self) -> None:
        self._sources: Dict[str, SourceRecord] = {}
        self._load()

    # ── persistence ───────────────────────────────────────────────────────────

    def _load(self) -> None:
        p = Path(SOURCE_HEALTH_FILE)
        if not p.exists():
            return
        try:
            with open(p, encoding="utf-8") as f:
                raw = json.load(f)

            # پشتیبانی از ساختار {"sources": {...}} یا مستقیم {...}
            if isinstance(raw, dict):
                sources_raw = raw.get("sources", raw)
            else:
                return

            for name, val in sources_raw.items():
                if name in ("schema_version", "updated_at"):
                    continue
                if isinstance(val, dict) and "history" in val:
                    val["name"] = val.get("name", name)
                    self._sources[name] = SourceRecord.from_dict(val)

        except Exception as e:
            log.warning("خطا در بارگذاری source_health: %s", e)

    def save(self) -> None:
        """ذخیره وضعیت همه منابع."""
        p   = Path(SOURCE_HEALTH_FILE)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(p) + ".tmp"
        data = {
            "schema_version": "5.1",
            "updated_at":     _utcnow().isoformat(),
            "sources": {
                name: rec.to_dict()
                for name, rec in self._sources.items()
            },
        }
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, str(p))
        except Exception as e:
            log.warning("خطا در ذخیره source_health: %s", e)

    # ── recording ─────────────────────────────────────────────────────────────

    def _get_or_create(self, name: str) -> SourceRecord:
        if name not in self._sources:
            self._sources[name] = SourceRecord(name)
        return self._sources[name]

    def record_success(self, source_name: str) -> None:
        self._get_or_create(source_name).record(True)

    def record_failure(self, source_name: str, error: str = "") -> None:
        self._get_or_create(source_name).record(False, error)

    # ── queries ───────────────────────────────────────────────────────────────

    def get_status(self, source_name: str) -> str:
        rec = self._sources.get(source_name)
        return rec.status if rec else "unknown"

    def get_failed_sources(self) -> List[str]:
        return [n for n, r in self._sources.items() if r.status == "failed"]

    def get_degraded_sources(self) -> List[str]:
        return [n for n, r in self._sources.items() if r.status == "degraded"]

    def get_all_statuses(self) -> Dict[str, dict]:
        return {
            name: {
                "status":       rec.status,
                "success_rate": rec.success_rate,
                "total_runs":   rec.total_runs,
                "last_error":   rec.last_error,
            }
            for name, rec in self._sources.items()
        }

    def summary(self) -> dict:
        total    = len(self._sources)
        healthy  = sum(1 for r in self._sources.values() if r.status == "healthy")
        degraded = sum(1 for r in self._sources.values() if r.status == "degraded")
        failed   = sum(1 for r in self._sources.values() if r.status == "failed")
        return {
            "total":    total,
            "healthy":  healthy,
            "degraded": degraded,
            "failed":   failed,
        }
