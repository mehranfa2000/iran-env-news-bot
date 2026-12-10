# src/usage.py
# ECO Intelligence v5.1 — ردیابی مصرف توکن Gemini

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Tuple

from src.config import (
    DAILY_TOKEN_BUDGET,
    HOURLY_TOKEN_BUDGET,
    MIN_TOKENS_PER_RUN,
    USAGE_FILE,
)
from src.utils import _utcnow

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


# ─── helpers ──────────────────────────────────────────────────────────────────

def _load_raw() -> dict:
    p = Path(USAGE_FILE)
    if not p.exists():
        return {"schema_version": "5.1", "buckets": {}}
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "buckets" not in data:
            return {"schema_version": "5.1", "buckets": {}}
        return data
    except Exception:
        return {"schema_version": "5.1", "buckets": {}}


def _save_raw(data: dict) -> None:
    p = Path(USAGE_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, str(p))


def _day_key(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def _hour_key(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H")


# ─── UsageTracker ─────────────────────────────────────────────────────────────

class UsageTracker:
    """
    ردیابی مصرف توکن Gemini بر اساس bucket روزانه و ساعتی.

    ساختار usage.json:
    {
      "schema_version": "5.1",
      "buckets": {
        "2026-12-10":    {"tokens": 12345},
        "2026-12-10T14": {"tokens": 1234},
        ...
      }
    }
    """

    def __init__(self) -> None:
        self._data = _load_raw()

    # ── خواندن ────────────────────────────────────────────────────────────────

    def _get(self, key: str) -> int:
        return self._data["buckets"].get(key, {}).get("tokens", 0)

    def daily_used(self) -> int:
        return self._get(_day_key(_utcnow()))

    def hourly_used(self) -> int:
        return self._get(_hour_key(_utcnow()))

    def daily_remaining(self) -> int:
        return max(0, DAILY_TOKEN_BUDGET - self.daily_used())

    def hourly_remaining(self) -> int:
        return max(0, HOURLY_TOKEN_BUDGET - self.hourly_used())

    def daily_status(self) -> Tuple[int, int]:
        """(used, remaining)"""
        used = self.daily_used()
        return used, max(0, DAILY_TOKEN_BUDGET - used)

    def has_budget_for_run(self) -> bool:
        """آیا بودجه کافی برای یک اجرای تحلیل وجود دارد؟"""
        return (
            self.daily_remaining()  >= MIN_TOKENS_PER_RUN and
            self.hourly_remaining() >= MIN_TOKENS_PER_RUN
        )

    # ── نوشتن ─────────────────────────────────────────────────────────────────

    def record_usage(self, tokens: int) -> None:
        """ثبت مصرف tokens توکن در bucket فعلی."""
        if tokens <= 0:
            return

        now      = _utcnow()
        day_key  = _day_key(now)
        hour_key = _hour_key(now)

        buckets = self._data.setdefault("buckets", {})

        # bucket روزانه
        if day_key not in buckets:
            buckets[day_key] = {"tokens": 0}
        buckets[day_key]["tokens"] += tokens

        # bucket ساعتی
        if hour_key not in buckets:
            buckets[hour_key] = {"tokens": 0}
        buckets[hour_key]["tokens"] += tokens

        # پاک‌سازی bucket های قدیمی‌تر از ۳۰ روز
        self._cleanup(buckets, now)

        self._data["buckets"] = buckets
        _save_raw(self._data)

        log.debug(
            "مصرف توکن: +%d | روزانه: %d/%d | ساعتی: %d/%d",
            tokens,
            buckets[day_key]["tokens"],  DAILY_TOKEN_BUDGET,
            buckets[hour_key]["tokens"], HOURLY_TOKEN_BUDGET,
        )

    def _cleanup(self, buckets: dict, now: datetime) -> None:
        """حذف bucket های قدیمی‌تر از ۳۰ روز."""
        from datetime import timedelta
        cutoff_day  = (now - timedelta(days=30)).strftime("%Y-%m-%d")
        cutoff_hour = (now - timedelta(days=30)).strftime("%Y-%m-%dT%H")
        to_delete = [
            k for k in list(buckets.keys())
            if (len(k) == 10 and k < cutoff_day) or
               (len(k) == 13 and k < cutoff_hour)
        ]
        for k in to_delete:
            del buckets[k]

    def reset_daily(self) -> None:
        """ریست bucket روزانه (برای تست)."""
        day_key = _day_key(_utcnow())
        self._data["buckets"].pop(day_key, None)
        _save_raw(self._data)

    def summary(self) -> dict:
        return {
            "daily_used":      self.daily_used(),
            "daily_remaining": self.daily_remaining(),
            "daily_budget":    DAILY_TOKEN_BUDGET,
            "hourly_used":     self.hourly_used(),
            "hourly_remaining": self.hourly_remaining(),
            "hourly_budget":   HOURLY_TOKEN_BUDGET,
            "has_budget":      self.has_budget_for_run(),
        }
