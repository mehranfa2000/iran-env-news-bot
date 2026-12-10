# src/alerts.py
# ECO Intelligence v5.1 — سیستم هشدار خودکار

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from src.config import (
    ALERT_COOLDOWN_MINUTES,
    ALERT_CRITICAL_KEYWORDS,
    ALERT_STATE_FILE,
    SOURCE_FAIL_THRESHOLD,
    SOURCE_HEALTH_WINDOW,
)
from src.models import NewsItem
from src.utils import _utcnow

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


# ─── state helpers ────────────────────────────────────────────────────────────

def _load_state() -> dict:
    p = Path(ALERT_STATE_FILE)
    if not p.exists():
        return {"schema_version": "5.1", "alerts": {}}
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"schema_version": "5.1", "alerts": {}}
        return data
    except Exception:
        return {"schema_version": "5.1", "alerts": {}}


def _save_state(state: dict) -> None:
    p   = Path(ALERT_STATE_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    state["updated_at"] = _utcnow().isoformat()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, str(p))


# ─── AlertManager ─────────────────────────────────────────────────────────────

class AlertManager:
    """
    مدیریت هشدارهای خودکار.

    دو نوع هشدار:
      ۱. خبر بحرانی (کلیدواژه‌های حساس)
      ۲. منبع ناسالم (نرخ شکست بالا)
    """

    def __init__(self) -> None:
        self._state = _load_state()

    # ── cooldown ──────────────────────────────────────────────────────────────

    def _is_in_cooldown(self, alert_key: str) -> bool:
        """آیا این نوع هشدار هنوز در دوره خاموشی است؟"""
        alerts = self._state.get("alerts", {})
        last_raw = alerts.get(alert_key, {}).get("last_sent")
        if not last_raw:
            return False
        try:
            last = datetime.fromisoformat(last_raw)
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            return (_utcnow() - last).total_seconds() < ALERT_COOLDOWN_MINUTES * 60
        except Exception:
            return False

    def _mark_sent(self, alert_key: str, detail: str = "") -> None:
        """ثبت زمان ارسال هشدار."""
        alerts = self._state.setdefault("alerts", {})
        alerts[alert_key] = {
            "last_sent": _utcnow().isoformat(),
            "detail":    detail,
        }
        _save_state(self._state)

    # ── detectors ─────────────────────────────────────────────────────────────

    def _is_critical_news(self, item: NewsItem) -> bool:
        """آیا این خبر کلیدواژه بحرانی دارد؟"""
        text = f"{item.title} {item.summary}".lower()
        return any(kw.lower() in text for kw in ALERT_CRITICAL_KEYWORDS)

    def _check_critical_news(self, items: List[NewsItem]) -> None:
        """بررسی و ارسال هشدار خبرهای بحرانی."""
        for item in items:
            if item.priority == "critical" or self._is_critical_news(item):
                key = f"critical_news_{item.uid[:16]}"
                if not self._is_in_cooldown(key):
                    self._send_critical_alert(item)
                    self._mark_sent(key, item.title[:100])

    def _check_source_health(self, by_feed: Dict[str, dict]) -> None:
        """بررسی و ارسال هشدار منابع ناسالم."""
        if not by_feed:
            return

        total   = len(by_feed)
        failed  = sum(1 for v in by_feed.values() if not v.get("success", False))
        rate    = failed / total if total > 0 else 0

        if rate >= SOURCE_FAIL_THRESHOLD:
            key = "source_health_degraded"
            if not self._is_in_cooldown(key):
                failed_names = [
                    name for name, v in by_feed.items()
                    if not v.get("success", False)
                ]
                self._send_source_alert(failed_names, rate)
                self._mark_sent(key, f"{failed}/{total} منبع ناموفق")

    # ── senders ───────────────────────────────────────────────────────────────

    def _send_critical_alert(self, item: NewsItem) -> None:
        """ارسال هشدار خبر بحرانی به ادمین."""
        try:
            from src.admin_bot import send_admin_message
            msg = (
                f"🚨 <b>هشدار: خبر بحرانی</b>\n\n"
                f"<b>{item.title}</b>\n"
                f"منبع: {item.source_name}\n"
                f"اولویت: {item.priority}\n\n"
                f"🔗 {item.url}"
            )
            send_admin_message(msg)
            log.warning("🚨 هشدار بحرانی ارسال شد: %s", item.title[:60])
        except Exception as e:
            log.error("خطا در ارسال هشدار بحرانی: %s", e)

    def _send_source_alert(self, failed_names: List[str], rate: float) -> None:
        """ارسال هشدار منابع ناسالم به ادمین."""
        try:
            from src.admin_bot import send_admin_message
            names_str = "\n".join(f"  • {n}" for n in failed_names[:10])
            msg = (
                f"⚠️ <b>هشدار: منابع ناسالم</b>\n\n"
                f"نرخ شکست: {rate:.0%}\n"
                f"منابع ناموفق:\n{names_str}"
            )
            send_admin_message(msg)
            log.warning("⚠️ هشدار سلامت منابع ارسال شد — نرخ شکست: %.0f%%", rate * 100)
        except Exception as e:
            log.error("خطا در ارسال هشدار منابع: %s", e)

    # ── main ──────────────────────────────────────────────────────────────────

    def check_and_send(
        self,
        items:   List[NewsItem],
        by_feed: Dict[str, dict],
    ) -> None:
        """
        بررسی همه شرایط هشدار و ارسال در صورت نیاز.

        Parameters
        ----------
        items   : لیست خبرهای جدید این اجرا
        by_feed : نتایج جمع‌آوری به تفکیک فید
        """
        try:
            self._check_critical_news(items)
        except Exception as e:
            log.error("خطا در بررسی خبرهای بحرانی: %s", e)

        try:
            self._check_source_health(by_feed)
        except Exception as e:
            log.error("خطا در بررسی سلامت منابع: %s", e)

    def get_recent_alerts(self, hours: int = 24) -> List[dict]:
        """لیست هشدارهای N ساعت اخیر."""
        cutoff  = _utcnow() - timedelta(hours=hours)
        alerts  = self._state.get("alerts", {})
        recent  = []
        for key, val in alerts.items():
            try:
                sent = datetime.fromisoformat(val.get("last_sent", ""))
                if sent.tzinfo is None:
                    sent = sent.replace(tzinfo=timezone.utc)
                if sent >= cutoff:
                    recent.append({
                        "key":       key,
                        "last_sent": val.get("last_sent"),
                        "detail":    val.get("detail", ""),
                    })
            except Exception:
                pass
        return sorted(recent, key=lambda x: x["last_sent"], reverse=True)
