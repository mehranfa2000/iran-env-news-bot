# src/alerts.py
# ECO INTELLIGENCE v5.1 — مدیریت هشدارها

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from src.config import (
    ALERT_COOLDOWN_HOURS,
    ALERT_HIGH_PRIORITY_THRESHOLD,
    ALERT_SOURCE_FAILURE_THRESHOLD,
)
from src.models import NewsItem
from src.storage import Storage
from src.utils import _utcnow, hours_ago

log = logging.getLogger("eco.pipeline.alerts")


# ══════════════════════════════════════════════════════════════════════
#  کلاس AlertManager
# ══════════════════════════════════════════════════════════════════════

class AlertManager:
    """
    تشخیص و ارسال هشدارهای سیستم.

    انواع هشدار:
      - high_priority_news: تعداد زیاد خبر با اولویت بالا
      - source_failure:     تعداد زیاد منابع ناموفق
      - no_news:            عدم دریافت خبر در چند اجرا

    ساختار alert_state.json:
    {
      "high_priority_news": {
        "last_fired":  "2026-12-10T06:00:00+00:00",
        "fire_count":  3
      },
      ...
    }
    """

    def __init__(self) -> None:
        self._storage = Storage()
        self._state: Dict[str, Any] = self._storage.load_alert_state()

    # ──────────────────────────────────────────
    #  بررسی و فعال‌سازی هشدارها
    # ──────────────────────────────────────────

    def check_and_fire(
        self,
        items: List[NewsItem],
        health_summary: Optional[Dict[str, Any]] = None,
    ) -> List[str]:
        """
        وضعیت را بررسی و هشدارهای لازم را فعال می‌کند.

        Args:
            items:          خبرهای با اولویت بالا
            health_summary: خلاصه سلامت منابع از SourceHealthTracker

        Returns:
            لیست نام هشدارهای فعال‌شده
        """
        fired: List[str] = []

        # هشدار ۱: خبر با اولویت بالا
        if len(items) >= ALERT_HIGH_PRIORITY_THRESHOLD:
            if self._should_fire("high_priority_news"):
                self._fire_high_priority(items)
                fired.append("high_priority_news")

        # هشدار ۲: شکست منابع
        if health_summary:
            failure_rate = health_summary.get("failure_rate", 0.0)
            if failure_rate >= ALERT_SOURCE_FAILURE_THRESHOLD:
                if self._should_fire("source_failure"):
                    self._fire_source_failure(health_summary)
                    fired.append("source_failure")

        if fired:
            self._storage.save_alert_state(self._state)
            log.info("هشدارهای فعال‌شده: %s", ", ".join(fired))

        return fired

    # ──────────────────────────────────────────
    #  بررسی cooldown
    # ──────────────────────────────────────────

    def _should_fire(self, alert_type: str) -> bool:
        """
        آیا این هشدار باید فعال شود؟
        اگر در ALERT_COOLDOWN_HOURS ساعت گذشته فعال شده — نه.
        """
        entry     = self._state.get(alert_type, {})
        last_fired = entry.get("last_fired")

        if not last_fired:
            return True

        try:
            from src.utils import _parse_dt
            dt = _parse_dt(last_fired)
            if dt and hours_ago(dt) < ALERT_COOLDOWN_HOURS:
                log.debug(
                    "هشدار %s در cooldown (%.1fh از آخرین ارسال)",
                    alert_type,
                    hours_ago(dt),
                )
                return False
        except Exception:
            pass

        return True

    def _mark_fired(self, alert_type: str) -> None:
        """زمان آخرین فعال‌سازی هشدار را ثبت می‌کند."""
        entry = self._state.setdefault(alert_type, {})
        entry["last_fired"] = _utcnow().isoformat()
        entry["fire_count"] = entry.get("fire_count", 0) + 1

    # ──────────────────────────────────────────
    #  انواع هشدار
    # ──────────────────────────────────────────

    def _fire_high_priority(self, items: List[NewsItem]) -> None:
        """هشدار خبرهای با اولویت بالا را ارسال می‌کند."""
        self._mark_fired("high_priority_news")

        count = len(items)
        top   = items[:3]

        lines = [
            f"🚨 <b>هشدار: {count} خبر با اولویت بالا</b>",
            "",
        ]
        for i, item in enumerate(top, start=1):
            title = (item.title or "")[:100]
            score = item.priority_score or 0
            lines.append(f"{i}. [{score:.1f}] {title}")

        msg = "\n".join(lines)
        self._send_alert(msg)
        log.warning("هشدار high_priority_news: %d خبر", count)

    def _fire_source_failure(
        self, health_summary: Dict[str, Any]
    ) -> None:
        """هشدار شکست منابع را ارسال می‌کند."""
        self._mark_fired("source_failure")

        total        = health_summary.get("total_sources", 0)
        failed       = health_summary.get("failed", 0)
        failure_rate = health_summary.get("failure_rate", 0.0)
        failed_list  = health_summary.get("failed_sources", [])[:5]

        lines = [
            f"⚠️ <b>هشدار: {failed} از {total} منبع ناموفق "
            f"({failure_rate*100:.0f}%)</b>",
            "",
        ]
        for src in failed_list:
            name  = src.get("name", "")[:40]
            error = src.get("last_error", "")[:60]
            rate  = src.get("success_rate", 0) * 100
            lines.append(f"• {name} — {rate:.0f}% — {error}")

        msg = "\n".join(lines)
        self._send_alert(msg)
        log.warning(
            "هشدار source_failure: %d/%d منبع ناموفق", failed, total
        )

    # ──────────────────────────────────────────
    #  ارسال هشدار
    # ──────────────────────────────────────────

    def _send_alert(self, text: str) -> None:
        """هشدار را به تلگرام ارسال می‌کند."""
        try:
            from src.sender import send_text_message
            send_text_message(text)
        except Exception as exc:
            log.error("ارسال هشدار به تلگرام خطا: %s", exc)

    # ──────────────────────────────────────────
    #  خلاصه وضعیت
    # ──────────────────────────────────────────

    def get_summary(self) -> Dict[str, Any]:
        """خلاصه وضعیت هشدارها را برمی‌گرداند."""
        summary: Dict[str, Any] = {}
        for alert_type, entry in self._state.items():
            summary[alert_type] = {
                "last_fired": entry.get("last_fired"),
                "fire_count": entry.get("fire_count", 0),
                "in_cooldown": not self._should_fire(alert_type),
            }
        return summary
