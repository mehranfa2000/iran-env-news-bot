# src/usage.py
# ECO INTELLIGENCE v5.1 — ردیابی مصرف سهمیه AI

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Dict, Any, Optional

from src.config import (
    AI_DAILY_TOKEN_BUDGET,
    AI_HOURLY_TOKEN_BUDGET,
    AI_MODEL,
    USAGE_FILE,
)
from src.utils import _utcnow

log = logging.getLogger("eco.pipeline.usage")


# ══════════════════════════════════════════════════════════════════════
#  کلاس UsageTracker
# ══════════════════════════════════════════════════════════════════════

class UsageTracker:
    """
    ردیابی مصرف token های AI.

    ساختار usage.json:
    {
      "schema_version": "5.1",
      "buckets": {
        "2026-12-10": {
          "gemini-1.5-flash": {
            "input_tokens": 1234,
            "output_tokens": 567,
            "requests": 10
          }
        }
      }
    }
    """

    SCHEMA_VERSION = "5.1"

    def __init__(self) -> None:
        self._data: Dict[str, Any] = self._load()

    # ──────────────────────────────────────────
    #  بارگذاری و ذخیره
    # ──────────────────────────────────────────

    def _load(self) -> Dict[str, Any]:
        """فایل usage.json را می‌خواند."""
        if not os.path.exists(USAGE_FILE):
            return self._empty()
        try:
            with open(USAGE_FILE, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            # اگر schema قدیمی بود ریست کن
            if data.get("schema_version") != self.SCHEMA_VERSION:
                log.warning("usage.json schema قدیمی — ریست می‌شود")
                return self._empty()
            return data
        except (json.JSONDecodeError, OSError) as exc:
            log.warning("خطا در خواندن usage.json: %s", exc)
            return self._empty()

    def save(self) -> None:
        """وضعیت فعلی را به فایل می‌نویسد."""
        os.makedirs(os.path.dirname(USAGE_FILE), exist_ok=True)
        tmp = USAGE_FILE + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, USAGE_FILE)
        except OSError as exc:
            log.error("خطا در ذخیره usage.json: %s", exc)

    @staticmethod
    def _empty() -> Dict[str, Any]:
        return {
            "schema_version": UsageTracker.SCHEMA_VERSION,
            "buckets": {},
        }

    # ──────────────────────────────────────────
    #  کلیدهای bucket
    # ──────────────────────────────────────────

    @staticmethod
    def _day_key(dt: Optional[datetime] = None) -> str:
        """کلید روز: «2026-12-10»"""
        if dt is None:
            dt = _utcnow()
        return dt.strftime("%Y-%m-%d")

    @staticmethod
    def _hour_key(dt: Optional[datetime] = None) -> str:
        """کلید ساعت: «2026-12-10T06»"""
        if dt is None:
            dt = _utcnow()
        return dt.strftime("%Y-%m-%dT%H")

    def _get_bucket(
        self, bucket_key: str, model: str
    ) -> Dict[str, int]:
        """bucket مدل را می‌خواند یا می‌سازد."""
        buckets = self._data.setdefault("buckets", {})
        day     = buckets.setdefault(bucket_key, {})
        return day.setdefault(model, {
            "input_tokens":  0,
            "output_tokens": 0,
            "requests":      0,
        })

    # ──────────────────────────────────────────
    #  ثبت مصرف
    # ──────────────────────────────────────────

    def record(
        self,
        input_tokens: int,
        output_tokens: int,
        model: str = AI_MODEL,
    ) -> None:
        """
        مصرف یک درخواست AI را ثبت می‌کند.

        Args:
            input_tokens:  تعداد token ورودی
            output_tokens: تعداد token خروجی
            model:         نام مدل
        """
        now = _utcnow()

        for key in [self._day_key(now), self._hour_key(now)]:
            bucket = self._get_bucket(key, model)
            bucket["input_tokens"]  += max(0, input_tokens)
            bucket["output_tokens"] += max(0, output_tokens)
            bucket["requests"]      += 1

        total = input_tokens + output_tokens
        log.debug(
            "usage.record: model=%s in=%d out=%d total=%d",
            model, input_tokens, output_tokens, total,
        )

    # ──────────────────────────────────────────
    #  خواندن مصرف
    # ──────────────────────────────────────────

    def get_daily_tokens(
        self, model: str = AI_MODEL, dt: Optional[datetime] = None
    ) -> int:
        """مجموع token مصرفی امروز."""
        key    = self._day_key(dt)
        bucket = self._data.get("buckets", {}).get(key, {}).get(model, {})
        return bucket.get("input_tokens", 0) + bucket.get("output_tokens", 0)

    def get_hourly_tokens(
        self, model: str = AI_MODEL, dt: Optional[datetime] = None
    ) -> int:
        """مجموع token مصرفی ساعت جاری."""
        key    = self._hour_key(dt)
        bucket = self._data.get("buckets", {}).get(key, {}).get(model, {})
        return bucket.get("input_tokens", 0) + bucket.get("output_tokens", 0)

    def get_daily_requests(
        self, model: str = AI_MODEL, dt: Optional[datetime] = None
    ) -> int:
        """تعداد درخواست‌های AI امروز."""
        key    = self._day_key(dt)
        bucket = self._data.get("buckets", {}).get(key, {}).get(model, {})
        return bucket.get("requests", 0)

    # ──────────────────────────────────────────
    #  بررسی سهمیه
    # ──────────────────────────────────────────

    def has_budget_for_run(
        self, model: str = AI_MODEL
    ) -> bool:
        """
        آیا سهمیه کافی برای یک اجرا وجود دارد؟

        بررسی می‌کند:
          - مصرف روزانه < AI_DAILY_TOKEN_BUDGET
          - مصرف ساعتی  < AI_HOURLY_TOKEN_BUDGET
        """
        daily  = self.get_daily_tokens(model)
        hourly = self.get_hourly_tokens(model)

        if daily >= AI_DAILY_TOKEN_BUDGET:
            log.warning(
                "⚠ سهمیه روزانه تمام: %d/%d token",
                daily, AI_DAILY_TOKEN_BUDGET,
            )
            return False

        if hourly >= AI_HOURLY_TOKEN_BUDGET:
            log.warning(
                "⚠ سهمیه ساعتی تمام: %d/%d token",
                hourly, AI_HOURLY_TOKEN_BUDGET,
            )
            return False

        remaining_daily  = AI_DAILY_TOKEN_BUDGET  - daily
        remaining_hourly = AI_HOURLY_TOKEN_BUDGET - hourly
        log.debug(
            "سهمیه باقی: روزانه=%d ساعتی=%d",
            remaining_daily, remaining_hourly,
        )
        return True

    def remaining_daily(self, model: str = AI_MODEL) -> int:
        """سهمیه روزانه باقی‌مانده."""
        return max(0, AI_DAILY_TOKEN_BUDGET - self.get_daily_tokens(model))

    def remaining_hourly(self, model: str = AI_MODEL) -> int:
        """سهمیه ساعتی باقی‌مانده."""
        return max(0, AI_HOURLY_TOKEN_BUDGET - self.get_hourly_tokens(model))

    # ──────────────────────────────────────────
    #  خلاصه وضعیت
    # ──────────────────────────────────────────

    def get_summary(self, model: str = AI_MODEL) -> Dict[str, Any]:
        """خلاصه وضعیت مصرف را برمی‌گرداند."""
        return {
            "model":             model,
            "daily_tokens":      self.get_daily_tokens(model),
            "daily_budget":      AI_DAILY_TOKEN_BUDGET,
            "daily_remaining":   self.remaining_daily(model),
            "hourly_tokens":     self.get_hourly_tokens(model),
            "hourly_budget":     AI_HOURLY_TOKEN_BUDGET,
            "hourly_remaining":  self.remaining_hourly(model),
            "daily_requests":    self.get_daily_requests(model),
            "has_budget":        self.has_budget_for_run(model),
        }

    def prune_old_buckets(self, keep_days: int = 7) -> int:
        """
        bucket های قدیمی‌تر از keep_days روز را حذف می‌کند.

        Returns:
            تعداد bucket های حذف‌شده
        """
        now     = _utcnow()
        buckets = self._data.get("buckets", {})
        to_del  = []

        for key in list(buckets.keys()):
            # کلیدهای روزانه: «2026-12-10»
            # کلیدهای ساعتی:  «2026-12-10T06»
            date_part = key.split("T")[0]
            try:
                dt = datetime.strptime(date_part, "%Y-%m-%d").replace(
                    tzinfo=timezone.utc
                )
                age_days = (now - dt).days
                if age_days > keep_days:
                    to_del.append(key)
            except ValueError:
                to_del.append(key)   # کلید ناشناخته — حذف

        for key in to_del:
            del buckets[key]

        if to_del:
            log.info("usage.prune: %d bucket قدیمی حذف شد", len(to_del))

        return len(to_del)
