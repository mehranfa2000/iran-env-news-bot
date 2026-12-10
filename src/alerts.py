# src/alerts.py
# -*- coding: utf-8 -*-
"""
Alerts (v5.1)
-------------
وظیفه: تشخیص و ارسال هشدارهای فوری به تلگرام.

انواع هشدار:
1. خبر بحرانی (priority=critical یا is_critical_news=True)
2. منابع ناسالم (source_health: down / degraded با cooldown)
3. سهمیه AI رو به اتمام (quota < threshold)
4. خطای کلی pipeline (run_status=failed)
5. افزایش ناگهانی اخبار منفی (spike detection)

ویژگی‌ها:
- هر نوع هشدار cooldown مجزا دارد (ارسال مکرر نمی‌شود)
- وضعیت cooldown در ALERT_STATE_PATH ذخیره می‌شود (atomic write)
- thread-safe با threading.Lock
- پیام‌ها HTML فارسی برای تلگرام
- وابستگی فقط به sender.send_text (بدون وابستگی چرخه‌ای)
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from dataclasses import dataclass, asdict, field
from typing import Dict, Iterable, List, Optional

from .config import (
    ALERT_STATE_PATH,
    ORG_NAME,
)
from .models import NewsItem, Priority, RunStats, RunStatus
from .utils import (
    escape_html,
    truncate,
    utcnow,
    gregorian_to_shamsi_full,
)

log = logging.getLogger(__name__)

# -------------------------
# ثابت‌های heuristic
# -------------------------

# cooldown پیش‌فرض هر نوع هشدار (ساعت)
_COOLDOWN_CRITICAL_NEWS   = 0      # خبر بحرانی: هر بار ارسال می‌شود (uid یکتاست)
_COOLDOWN_SOURCE_DOWN     = 6      # منبع down
_COOLDOWN_SOURCE_DEGRADED = 12     # منبع degraded
_COOLDOWN_QUOTA_LOW       = 4      # سهمیه AI کم
_COOLDOWN_PIPELINE_FAIL   = 2      # خطای pipeline
_COOLDOWN_NEG_SPIKE       = 8      # جهش منفی

# آستانه سهمیه AI
_QUOTA_WARN_THRESHOLD     = 5      # اگر کمتر از این تعداد call باقی مانده

# spike detection
_NEG_SPIKE_MIN_COUNT      = 5      # حداقل تعداد خبر منفی برای trigger
_NEG_SPIKE_RATIO          = 0.65   # اگر ≥۶۵٪ اخبار در اجرا منفی باشند

_SCHEMA_VERSION = "5.1"


# -------------------------
# Alert Keys (نوع هشدار)
# -------------------------

class AlertKey:
    PIPELINE_FAIL   = "pipeline_fail"
    QUOTA_LOW       = "quota_low"
    NEG_SPIKE       = "neg_spike"
    SOURCE_DOWN     = "source_down:{name}"
    SOURCE_DEGRADED = "source_degraded:{name}"
    CRITICAL_NEWS   = "critical_news:{uid}"

    @staticmethod
    def source_down(name: str) -> str:
        return f"source_down:{name}"

    @staticmethod
    def source_degraded(name: str) -> str:
        return f"source_degraded:{name}"

    @staticmethod
    def critical_news(uid: str) -> str:
        return f"critical_news:{uid}"


# -------------------------
# State
# -------------------------

@dataclass
class AlertState:
    """
    وضعیت هشدارها برای cooldown.
    """
    schema_version: str = _SCHEMA_VERSION
    # کلید → آخرین زمان ارسال (ISO UTC)
    last_sent: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "last_sent": self.last_sent,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "AlertState":
        return cls(
            schema_version=d.get("schema_version", _SCHEMA_VERSION),
            last_sent=d.get("last_sent") or {},
        )


# -------------------------
# کمکی‌های زمانی
# -------------------------

def _iso_now() -> str:
    return utcnow().isoformat()


def _hours_since(iso_str: str) -> float:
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
# Alert Manager
# -------------------------

class AlertManager:
    """
    مدیریت هشدارها — singleton ماژول.
    """

    def __init__(self, state_path: str = ALERT_STATE_PATH):
        self._path = state_path
        self._lock = threading.Lock()
        self._state: Optional[AlertState] = None

    # ---------- I/O ----------

    def _ensure_loaded(self) -> None:
        if self._state is not None:
            return
        self._load()

    def _load(self) -> None:
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._state = AlertState.from_dict(data)
            log.debug("Alerts: state بارگذاری شد (%s کلید)", len(self._state.last_sent))
        except FileNotFoundError:
            self._state = AlertState()
        except Exception as e:
            log.warning("Alerts: خطا در خواندن state — %s", e)
            self._state = AlertState()

    def _save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
            payload = self._state.to_dict()  # type: ignore[union-attr]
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
            log.error("Alerts: ذخیره state ناموفق — %s", e, exc_info=True)

    # ---------- Cooldown ----------

    def _can_send(self, key: str, cooldown_h: float) -> bool:
        """
        آیا مجاز به ارسال هشدار با این کلید هستیم؟
        """
        self._ensure_loaded()
        if cooldown_h <= 0:
            return True
        last = self._state.last_sent.get(key, "")  # type: ignore[union-attr]
        return _hours_since(last) >= cooldown_h

    def _mark_sent(self, key: str) -> None:
        self._ensure_loaded()
        self._state.last_sent[key] = _iso_now()  # type: ignore[union-attr]

    # ---------- ارسال ----------

    def _send(self, text: str) -> bool:
        """
        ارسال پیام از طریق sender.send_text.
        import داخل تابع → جلوگیری از import چرخه‌ای.
        """
        try:
            from .sender import send_text
            return send_text(text, disable_preview=True)
        except Exception as e:
            log.error("Alerts: ارسال هشدار ناموفق — %s", e, exc_info=True)
            return False

    def _try_send(self, key: str, cooldown_h: float, text: str) -> bool:
        """
        بررسی cooldown → ارسال → ثبت زمان.
        خروجی: True اگر ارسال انجام شد.
        """
        with self._lock:
            self._ensure_loaded()
            if not self._can_send(key, cooldown_h):
                log.debug("Alerts: cooldown فعال است برای key=%s", key)
                return False

        # ارسال خارج از lock تا sender بلاک نشود
        ok = self._send(text)

        with self._lock:
            if ok:
                self._mark_sent(key)
                self._save()

        return ok

    # -------------------------
    # هشدار خبر بحرانی
    # -------------------------

    def alert_critical_news(self, item: NewsItem) -> bool:
        """
        برای هر خبر بحرانی یک هشدار جداگانه ارسال می‌شود (uid یکتاست).
        """
        key = AlertKey.critical_news(item.uid)

        # خبر بحرانی cooldown ندارد → ولی اگر قبلاً ارسال شده، رد می‌کنیم
        if not self._can_send(key, cooldown_h=0):
            return False

        cat_label = escape_html(getattr(item, "category_label", item.category or ""))
        title_txt = escape_html(truncate(item.title or "(بدون عنوان)", 220))
        source    = escape_html(item.source_name or "")
        pub_fa    = gregorian_to_shamsi_full(item.published_dt) if item.published_dt else ""
        link      = item.link or ""

        geo_part = ""
        if item.geo_scope == "provincial" and item.geo_province:
            geo_part = f"\n📍 {escape_html(item.geo_province)}"
        elif item.geo_scope == "international":
            geo_part = "\n🌍 بین‌المللی"

        link_part = f'\n🔗 <a href="{link}">ادامه خبر</a>' if link else ""

        text = (
            f"🚨 <b>هشدار خبر بحرانی</b>\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"🏷 {cat_label}\n"
            f"📌 <b>{title_txt}</b>"
            f"{geo_part}\n"
            f"🗞 {source}"
            + (f"  |  🕐 {escape_html(pub_fa)}" if pub_fa else "")
            + link_part
            + f"\n\n<i>این خبر نیاز به توجه فوری دارد.</i>"
            + f"\n<code>#{item.uid}</code>"
        )

        return self._try_send(key, cooldown_h=_COOLDOWN_CRITICAL_NEWS, text=text)

    def alert_critical_news_batch(self, items: Iterable[NewsItem]) -> int:
        """
        ارسال هشدار برای همه خبرهای بحرانی.
        خروجی: تعداد هشدارهای ارسال‌شده.
        """
        sent = 0
        for item in items:
            if item.is_critical_news or item.priority == Priority.CRITICAL.value:
                if self.alert_critical_news(item):
                    sent += 1
        return sent

    # -------------------------
    # هشدار منبع ناسالم
    # -------------------------

    def alert_source_down(self, source_name: str, last_error: str = "") -> bool:
        key = AlertKey.source_down(source_name)
        err_part = f"\n⛔ خطا: {escape_html(truncate(last_error, 160))}" if last_error else ""
        text = (
            f"🔴 <b>منبع خبری از دسترس خارج شد</b>\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"📡 <b>{escape_html(source_name)}</b>{err_part}\n\n"
            f"<i>اخبار این منبع دریافت نمی‌شود. لطفاً بررسی شود.</i>"
        )
        return self._try_send(key, cooldown_h=_COOLDOWN_SOURCE_DOWN, text=text)

    def alert_source_degraded(self, source_name: str, fail_ratio: float = 0.0) -> bool:
        key = AlertKey.source_degraded(source_name)
        ratio_txt = f"{round(fail_ratio * 100)}٪" if fail_ratio > 0 else ""
        ratio_part = f"\n📊 نرخ خطا: {ratio_txt}" if ratio_txt else ""
        text = (
            f"🟠 <b>کاهش کیفیت منبع خبری</b>\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"📡 <b>{escape_html(source_name)}</b>{ratio_part}\n\n"
            f"<i>این منبع با اختلال دریافت می‌شود.</i>"
        )
        return self._try_send(key, cooldown_h=_COOLDOWN_SOURCE_DEGRADED, text=text)

    def alert_unhealthy_sources(
        self,
        down: Iterable[str],
        degraded: Iterable[str],
        errors: Optional[Dict[str, str]] = None,
    ) -> int:
        """
        ارسال هشدار برای همه منابع ناسالم.
        خروجی: تعداد هشدارهای ارسال‌شده.
        """
        errors = errors or {}
        sent = 0

        for name in down:
            err = errors.get(name, "")
            if self.alert_source_down(name, last_error=err):
                sent += 1

        for name in degraded:
            if self.alert_source_degraded(name):
                sent += 1

        return sent

    # -------------------------
    # هشدار سهمیه AI
    # -------------------------

    def alert_quota_low(self, remaining: int, daily_limit: int = 30) -> bool:
        if remaining > _QUOTA_WARN_THRESHOLD:
            return False
        key = AlertKey.QUOTA_LOW
        text = (
            f"⚠️ <b>سهمیه هوش مصنوعی رو به اتمام</b>\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"🤖 سهمیه باقی‌مانده: <b>{remaining}</b> از {daily_limit}\n\n"
            f"<i>تحلیل هوشمند خبرها محدود خواهد شد. تا ریست روزانه صبر کنید.</i>"
        )
        return self._try_send(key, cooldown_h=_COOLDOWN_QUOTA_LOW, text=text)

    # -------------------------
    # هشدار خطای pipeline
    # -------------------------

    def alert_pipeline_failed(self, run_id: str, error_msg: str = "") -> bool:
        key = AlertKey.PIPELINE_FAIL
        err_part = f"\n⛔ خطا: {escape_html(truncate(error_msg, 300))}" if error_msg else ""
        text = (
            f"❌ <b>خطا در اجرای pipeline پایش</b>\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"🔑 run_id: <code>{escape_html(run_id)}</code>"
            f"{err_part}\n\n"
            f"<i>لطفاً لاگ‌ها بررسی شوند.</i>"
        )
        return self._try_send(key, cooldown_h=_COOLDOWN_PIPELINE_FAIL, text=text)

    def check_and_alert_run(self, stats: RunStats) -> bool:
        """
        بررسی نتیجه یک RunStats و ارسال هشدار در صورت خطا.
        """
        if stats.status == RunStatus.FAILED.value:
            return self.alert_pipeline_failed(
                run_id=stats.run_id or "",
                error_msg=stats.error_message or "",
            )
        return False

    # -------------------------
    # هشدار جهش منفی
    # -------------------------

    def alert_negative_spike(self, neg_count: int, total_count: int) -> bool:
        """
        اگر نسبت اخبار منفی از آستانه عبور کرد، هشدار می‌دهد.
        """
        if total_count <= 0 or neg_count < _NEG_SPIKE_MIN_COUNT:
            return False
        ratio = neg_count / total_count
        if ratio < _NEG_SPIKE_RATIO:
            return False

        key = AlertKey.NEG_SPIKE
        pct = round(ratio * 100)
        text = (
            f"📉 <b>افزایش اخبار منفی محیط‌زیستی</b>\n"
            f"━━━━━━━━━━━━━━━━\n"
            f"🔴 اخبار منفی: <b>{neg_count}</b> از {total_count} خبر ({pct}٪)\n\n"
            f"<i>رصد وضعیت توصیه می‌شود. جزئیات در گزارش مدیریتی موجود است.</i>"
        )
        return self._try_send(key, cooldown_h=_COOLDOWN_NEG_SPIKE, text=text)

    def check_and_alert_spike(self, items: Iterable[NewsItem]) -> bool:
        """
        بررسی خودکار جهش منفی از روی لیست NewsItem.
        """
        all_items = list(items)
        total = len(all_items)
        neg = sum(1 for i in all_items if i.sentiment == "negative")
        return self.alert_negative_spike(neg_count=neg, total_count=total)

    # -------------------------
    # خلاصه / healthcheck
    # -------------------------

    def state_summary(self) -> dict:
        """
        خلاصه وضعیت state برای healthcheck.
        """
        with self._lock:
            self._ensure_loaded()
            last_sent = dict(self._state.last_sent)  # type: ignore[union-attr]

        # محاسبه ساعت گذشته برای هر کلید
        ages = {k: round(_hours_since(v), 1) for k, v in last_sent.items()}
        return {
            "total_keys": len(last_sent),
            "keys": ages,
        }

    def prune_old_state(self, max_age_hours: float = 168) -> int:
        """
        حذف کلیدهای قدیمی از state (پیش‌فرض ۷ روز).
        خروجی: تعداد کلیدهای حذف‌شده.
        """
        with self._lock:
            self._ensure_loaded()
            before = len(self._state.last_sent)  # type: ignore[union-attr]
            fresh = {
                k: v for k, v in self._state.last_sent.items()  # type: ignore[union-attr]
                if _hours_since(v) < max_age_hours
            }
            self._state.last_sent = fresh  # type: ignore[union-attr]
            removed = before - len(fresh)
            if removed > 0:
                self._save()
            return removed


# -------------------------
# Singleton
# -------------------------

_manager: Optional[AlertManager] = None
_manager_lock = threading.Lock()


def get_alert_manager(path: str = ALERT_STATE_PATH) -> AlertManager:
    global _manager
    with _manager_lock:
        if _manager is None:
            _manager = AlertManager(state_path=path)
        return _manager


def reset_alert_manager_for_tests(path: str = ALERT_STATE_PATH) -> AlertManager:
    global _manager
    with _manager_lock:
        _manager = AlertManager(state_path=path)
        return _manager


# -------------------------
# Shortcut helpers
# -------------------------

def send_critical_alerts(items: Iterable[NewsItem]) -> int:
    """
    میان‌بر: هشدار خبرهای بحرانی.
    """
    return get_alert_manager().alert_critical_news_batch(items)


def send_source_alerts(
    down: Iterable[str],
    degraded: Iterable[str],
    errors: Optional[Dict[str, str]] = None,
) -> int:
    """
    میان‌بر: هشدار منابع ناسالم.
    """
    return get_alert_manager().alert_unhealthy_sources(
        down=down,
        degraded=degraded,
        errors=errors,
    )


def check_quota_alert(remaining: int, daily_limit: int = 30) -> bool:
    return get_alert_manager().alert_quota_low(remaining, daily_limit)


def check_pipeline_alert(stats: RunStats) -> bool:
    return get_alert_manager().check_and_alert_run(stats)


def check_spike_alert(items: Iterable[NewsItem]) -> bool:
    return get_alert_manager().check_and_alert_spike(items)


def run_all_alerts(
    new_items: List[NewsItem],
    stats: RunStats,
    down_sources: Iterable[str],
    degraded_sources: Iterable[str],
    source_errors: Optional[Dict[str, str]] = None,
    quota_remaining: int = 99,
    daily_limit: int = 30,
) -> dict:
    """
    اجرای همه بررسی‌های هشدار در یک فراخوانی.
    برای استفاده در main.py پس از هر اجرای pipeline.

    خروجی: dict آمار هشدارهای ارسال‌شده.
    """
    mgr = get_alert_manager()
    result = {
        "critical_news": 0,
        "source_down":   0,
        "source_degraded": 0,
        "quota_low":     False,
        "pipeline_fail": False,
        "neg_spike":     False,
    }

    # ۱. خبرهای بحرانی
    result["critical_news"] = mgr.alert_critical_news_batch(new_items)

    # ۲. منابع ناسالم
    down_list = list(down_sources)
    deg_list  = list(degraded_sources)
    total_src = mgr.alert_unhealthy_sources(
        down=down_list,
        degraded=deg_list,
        errors=source_errors,
    )
    result["source_down"]     = sum(1 for _ in down_list)
    result["source_degraded"] = sum(1 for _ in deg_list)

    # ۳. سهمیه AI
    result["quota_low"] = mgr.alert_quota_low(quota_remaining, daily_limit)

    # ۴. pipeline fail
    result["pipeline_fail"] = mgr.check_and_alert_run(stats)

    # ۵. جهش منفی
    result["neg_spike"] = mgr.check_and_alert_spike(new_items)

    # پاک‌سازی دوره‌ای state (یک هفته)
    mgr.prune_old_state(max_age_hours=168)

    log.info(
        "Alerts: critical=%s src_down=%s src_deg=%s quota=%s fail=%s spike=%s",
        result["critical_news"],
        result["source_down"],
        result["source_degraded"],
        result["quota_low"],
        result["pipeline_fail"],
        result["neg_spike"],
    )

    return result


__all__ = [
    "AlertKey",
    "AlertState",
    "AlertManager",
    "get_alert_manager",
    "reset_alert_manager_for_tests",
    "send_critical_alerts",
    "send_source_alerts",
    "check_quota_alert",
    "check_pipeline_alert",
    "check_spike_alert",
    "run_all_alerts",
]
