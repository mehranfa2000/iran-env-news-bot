# healthcheck.py
# -*- coding: utf-8 -*-
"""
Healthcheck (v5.1)
------------------
وظیفه: بررسی سلامت کلی سامانه و تولید گزارش وضعیت.

بررسی‌ها:
  ۱. فایل‌های ضروری (storage / config / assets)
  ۲. متغیرهای محیطی (GEMINI_API_KEY / TELEGRAM_*)
  ۳. آخرین اجرای pipeline (run_stats)
  ۴. وضعیت منابع خبری (source_health)
  ۵. سهمیه AI (usage)
  ۶. آرشیو گزارش‌های مدیریتی (archive)
  ۷. موضوعات فعال (topic_tracker)
  ۸. فضای دیسک (data/)

خروجی:
  - stdout: JSON وضعیت
  - exit code: 0 = سالم، 1 = هشدار، 2 = بحرانی
  - تلگرام: ارسال گزارش اختیاری با --notify

استفاده:
  python healthcheck.py               # بررسی و JSON به stdout
  python healthcheck.py --notify      # + ارسال به تلگرام
  python healthcheck.py --json        # خروجی JSON خام
  python healthcheck.py --fail-fast   # exit فوری در صورت بحران
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import traceback
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Tuple

# ── اطمینان از وجود src در path ──────────────────────────────
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.config import (
    ALERT_STATE_PATH,
    ANALYSIS_FILE,
    ARCHIVE_INDEX_PATH,
    ASSETS_DIR,
    DATA_DIR,
    DB_PATH,
    GEMINI_API_KEY,
    LOG_DIR,
    LOG_FILE,
    MORNING_REPORTS_DIR,
    EVENING_REPORTS_DIR,
    NEWS_FILE,
    ORG_LOGO_PATH,
    ORG_NAME,
    PDF_FONT_BOLD,
    PDF_FONT_REGULAR,
    REPORTS_DIR,
    RUN_STATS_PATH,
    SEEN_UIDS_PATH,
    SOURCE_HEALTH_PATH,
    STATS_PATH,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHANNEL_ID,
    TOPIC_CLUSTERS_PATH,
    USAGE_PATH,
)
from src.utils import utcnow, now_shamsi, now_shamsi_full

log = logging.getLogger("healthcheck")

# ─────────────────────────────────────────────
# سطوح وضعیت
# ─────────────────────────────────────────────

STATUS_OK       = "ok"
STATUS_WARN     = "warn"
STATUS_CRITICAL = "critical"
STATUS_SKIP     = "skip"      # بررسی انجام نشد (اختیاری)

# وزن هر بررسی برای تعیین وضعیت کلی
_CRITICAL_WEIGHT = 2
_WARN_WEIGHT     = 1


# ─────────────────────────────────────────────
# داده‌ساختارها
# ─────────────────────────────────────────────

@dataclass
class CheckResult:
    name:    str
    status:  str          # ok / warn / critical / skip
    message: str
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "name":    self.name,
            "status":  self.status,
            "message": self.message,
            "details": self.details,
        }

    @property
    def is_ok(self) -> bool:
        return self.status == STATUS_OK

    @property
    def is_warn(self) -> bool:
        return self.status == STATUS_WARN

    @property
    def is_critical(self) -> bool:
        return self.status == STATUS_CRITICAL


@dataclass
class HealthReport:
    generated_utc:  str
    shamsi_time:    str
    overall_status: str
    checks:         List[CheckResult] = field(default_factory=list)
    summary:        dict              = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "generated_utc":  self.generated_utc,
            "shamsi_time":    self.shamsi_time,
            "overall_status": self.overall_status,
            "summary":        self.summary,
            "checks":         [c.to_dict() for c in self.checks],
        }

    @property
    def exit_code(self) -> int:
        if self.overall_status == STATUS_CRITICAL:
            return 2
        if self.overall_status == STATUS_WARN:
            return 1
        return 0


# ─────────────────────────────────────────────
# کمکی‌ها
# ─────────────────────────────────────────────

def _ok(name: str, msg: str, details: dict = None) -> CheckResult:
    return CheckResult(name=name, status=STATUS_OK, message=msg, details=details or {})


def _warn(name: str, msg: str, details: dict = None) -> CheckResult:
    return CheckResult(name=name, status=STATUS_WARN, message=msg, details=details or {})


def _crit(name: str, msg: str, details: dict = None) -> CheckResult:
    return CheckResult(name=name, status=STATUS_CRITICAL, message=msg, details=details or {})


def _skip(name: str, msg: str = "بررسی نشد") -> CheckResult:
    return CheckResult(name=name, status=STATUS_SKIP, message=msg)


def _file_size_mb(path: str) -> float:
    try:
        return round(os.path.getsize(path) / (1024 * 1024), 2)
    except Exception:
        return 0.0


def _hours_since(iso_str: str) -> float:
    if not iso_str:
        return float("inf")
    try:
        from datetime import datetime, timezone
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (utcnow() - dt).total_seconds() / 3600)
    except Exception:
        return float("inf")


def _dir_size_mb(path: str) -> float:
    total = 0
    try:
        for root, _, files in os.walk(path):
            for f in files:
                try:
                    total += os.path.getsize(os.path.join(root, f))
                except Exception:
                    pass
    except Exception:
        pass
    return round(total / (1024 * 1024), 2)


# ─────────────────────────────────────────────
# بررسی‌ها
# ─────────────────────────────────────────────

def check_env_vars() -> CheckResult:
    """
    متغیرهای محیطی ضروری.
    """
    name    = "env_vars"
    missing = []
    warn    = []

    if not GEMINI_API_KEY:
        missing.append("GEMINI_API_KEY")
    if not TELEGRAM_BOT_TOKEN:
        missing.append("TELEGRAM_BOT_TOKEN")
    if not TELEGRAM_CHANNEL_ID:
        missing.append("TELEGRAM_CHANNEL_ID")

    if missing:
        return _crit(name, f"متغیرهای ضروری تنظیم نشده: {', '.join(missing)}")

    return _ok(name, "همه متغیرهای محیطی تنظیم شده‌اند")


def check_required_files() -> CheckResult:
    """
    فایل‌ها و پوشه‌های ضروری.
    """
    name = "required_files"

    required_dirs = [DATA_DIR, LOG_DIR, REPORTS_DIR, ASSETS_DIR]
    missing_dirs  = [d for d in required_dirs if not os.path.isdir(d)]

    if missing_dirs:
        return _warn(
            name,
            f"{len(missing_dirs)} پوشه ضروری یافت نشد",
            {"missing_dirs": missing_dirs},
        )

    # فونت‌ها (warn نه critical — با Helvetica ادامه می‌دهد)
    font_issues = []
    if not os.path.isfile(PDF_FONT_REGULAR):
        font_issues.append(PDF_FONT_REGULAR)
    if not os.path.isfile(PDF_FONT_BOLD):
        font_issues.append(PDF_FONT_BOLD)

    details: dict = {}
    if font_issues:
        details["font_missing"] = font_issues

    # لوگو
    if not os.path.isfile(ORG_LOGO_PATH):
        details["logo_missing"] = ORG_LOGO_PATH

    if details:
        return _warn(name, "برخی فایل‌های اختیاری یافت نشدند", details)

    return _ok(name, "همه فایل‌ها و پوشه‌های ضروری موجودند")


def check_storage() -> CheckResult:
    """
    وضعیت storage (news.json / seen_uids.json / run_stats.json).
    """
    name = "storage"
    try:
        from src.storage import get_storage
        storage = get_storage()
        summary = storage.storage_summary()

        news_count  = summary.get("news_count",  0)
        last_run    = summary.get("last_run_utc", "")
        hours_since = _hours_since(last_run)

        details = {
            "news_count":        news_count,
            "seen_uids":         summary.get("seen_uids_count", 0),
            "run_stats_count":   summary.get("run_stats_count", 0),
            "last_run_utc":      last_run,
            "hours_since_run":   round(hours_since, 1),
            "news_file_mb":      _file_size_mb(NEWS_FILE),
        }

        # آخرین اجرا نباید بیش از ۲ ساعت پیش باشد
        # (ساعتی اجرا می‌شود + مقداری تأخیر GitHub Actions)
        if hours_since > 3:
            return _warn(
                name,
                f"آخرین اجرا {round(hours_since, 1)} ساعت پیش بود",
                details,
            )

        if news_count == 0:
            return _warn(name, "هیچ خبری در storage ذخیره نشده", details)

        return _ok(name, f"{news_count} خبر در storage | آخرین اجرا {round(hours_since, 1)}h پیش", details)

    except Exception as e:
        return _crit(name, f"خطا در بارگذاری storage: {e}")


def check_last_run() -> CheckResult:
    """
    وضعیت آخرین اجرای pipeline.
    """
    name = "last_run"
    try:
        from src.storage import get_storage
        storage  = get_storage()
        last_run = storage.get_last_run()

        if not last_run:
            return _warn(name, "هیچ اجرایی در run_stats ثبت نشده")

        status       = last_run.status or ""
        error_msg    = last_run.error_message or ""
        hours_since  = _hours_since(last_run.finished_utc or last_run.started_utc or "")

        details = {
            "run_id":         last_run.run_id,
            "status":         status,
            "feeds_ok":       last_run.feeds_ok,
            "feeds_failed":   last_run.feeds_failed,
            "articles_new":   last_run.articles_new,
            "sent_ok":        last_run.sent_ok,
            "hours_since":    round(hours_since, 1),
            "error":          error_msg[:200],
        }

        if status == "failed":
            return _crit(name, f"آخرین اجرا ناموفق بود: {error_msg[:100]}", details)

        if hours_since > 3:
            return _warn(name, f"آخرین اجرا {round(hours_since, 1)}h پیش", details)

        if status == "partial":
            return _warn(name, "آخرین اجرا partial بود", details)

        return _ok(name, f"اجرای موفق | {last_run.articles_new} خبر جدید | {last_run.sent_ok} ارسال", details)

    except Exception as e:
        return _warn(name, f"خطا در خواندن run_stats: {e}")


def check_source_health() -> CheckResult:
    """
    وضعیت سلامت منابع خبری.
    """
    name = "source_health"
    try:
        if not os.path.isfile(SOURCE_HEALTH_PATH):
            return _skip(name, "فایل source_health.json هنوز ایجاد نشده")

        from src.source_health import get_health_manager
        hm      = get_health_manager()
        summary = hm.summary()

        total    = summary.get("total_sources",    0)
        down     = summary.get("down_sources",     [])
        degraded = summary.get("degraded_sources", [])
        healthy  = summary.get("by_status", {}).get("healthy", 0)
        ratio    = summary.get("healthy_ratio",    1.0)

        details = {
            "total_sources":     total,
            "healthy":           healthy,
            "down":              len(down),
            "degraded":          len(degraded),
            "healthy_ratio":     ratio,
            "down_sources":      down[:5],
            "degraded_sources":  degraded[:5],
        }

        if len(down) >= 3 or ratio < 0.5:
            return _crit(
                name,
                f"{len(down)} منبع down | نسبت سالم: {round(ratio * 100)}٪",
                details,
            )

        if down or degraded:
            return _warn(
                name,
                f"{len(down)} down | {len(degraded)} degraded از {total} منبع",
                details,
            )

        return _ok(name, f"همه {total} منبع سالم", details)

    except Exception as e:
        return _warn(name, f"خطا در بارگذاری source_health: {e}")


def check_ai_quota() -> CheckResult:
    """
    وضعیت سهمیه AI.
    """
    name = "ai_quota"
    try:
        if not os.path.isfile(USAGE_PATH):
            return _skip(name, "فایل usage.json هنوز ایجاد نشده")

        from src.usage import tracker as _ut, ai_quota_remaining
        from src.config import USAGE_PATH as _up, AI_MAX_PER_DAY

        ut        = _ut(_up)
        remaining = ai_quota_remaining()
        today     = ut.today_stats()

        details = {
            "calls_today":   today.get("calls_total",    0),
            "calls_failed":  today.get("calls_failed",   0),
            "tokens_in":     today.get("tokens_in",      0),
            "tokens_out":    today.get("tokens_out",     0),
            "cost_usd":      today.get("cost_usd",       0.0),
            "remaining":     remaining,
            "daily_limit":   AI_MAX_PER_DAY,
        }

        if remaining <= 0:
            return _warn(name, "سهمیه AI امروز تمام شده", details)

        if remaining <= 3:
            return _warn(name, f"سهمیه AI رو به اتمام: {remaining} call باقی‌مانده", details)

        return _ok(name, f"{remaining} از {AI_MAX_PER_DAY} call باقی‌مانده", details)

    except Exception as e:
        return _warn(name, f"خطا در بارگذاری usage: {e}")


def check_archive() -> CheckResult:
    """
    وضعیت آرشیو گزارش‌های مدیریتی.
    """
    name = "archive"
    try:
        if not os.path.isfile(ARCHIVE_INDEX_PATH):
            return _skip(name, "فایل archive_index.json هنوز ایجاد نشده")

        from src.archive import get_archive
        arc     = get_archive()
        summary = arc.summary()
        disk_mb = arc.disk_usage_mb()

        last_m = summary.get("latest_morning", {})
        last_e = summary.get("latest_evening", {})

        details = {
            "total_reports":   summary.get("total_reports",   0),
            "morning_reports": summary.get("morning_reports", 0),
            "evening_reports": summary.get("evening_reports", 0),
            "with_pdf":        summary.get("with_pdf",        0),
            "with_docx":       summary.get("with_docx",       0),
            "ai_used_count":   summary.get("ai_used_count",   0),
            "disk_mb":         disk_mb,
            "latest_morning":  last_m,
            "latest_evening":  last_e,
        }

        # بررسی گزارش امروز
        today_shamsi = now_shamsi()
        morning_today = any(
            e.shamsi_date == today_shamsi
            for e in arc.by_session("morning")
        )
        evening_today = any(
            e.shamsi_date == today_shamsi
            for e in arc.by_session("evening")
        )

        from src.utils import to_tehran
        current_hour = to_tehran(utcnow()).hour

        # اگر بعد از ۰۷:۰۰ است و گزارش صبح ندارد
        if current_hour >= 7 and not morning_today:
            return _warn(name, "گزارش صبح امروز در آرشیو ثبت نشده", details)

        # اگر بعد از ۱۹:۰۰ است و گزارش عصر ندارد
        if current_hour >= 19 and not evening_today:
            return _warn(name, "گزارش عصر امروز در آرشیو ثبت نشده", details)

        total = summary.get("total_reports", 0)
        return _ok(name, f"{total} گزارش در آرشیو | {disk_mb} MB", details)

    except Exception as e:
        return _warn(name, f"خطا در بارگذاری archive: {e}")


def check_topic_tracker() -> CheckResult:
    """
    وضعیت موضوعات خبری.
    """
    name = "topic_tracker"
    try:
        if not os.path.isfile(TOPIC_CLUSTERS_PATH):
            return _skip(name, "فایل topic_clusters.json هنوز ایجاد نشده")

        from src.topic_tracker import get_topic_tracker
        tracker = get_topic_tracker()
        summary = tracker.summary()

        total    = summary.get("total_clusters", 0)
        by_status= summary.get("by_status",      {})
        trending = summary.get("trending_clusters", [])

        details = {
            "total_clusters": total,
            "by_status":      by_status,
            "trending":       [t.get("label") for t in trending[:5]],
        }

        return _ok(name, f"{total} خوشه موضوعی | {len(trending)} trending", details)

    except Exception as e:
        return _warn(name, f"خطا در بارگذاری topic_tracker: {e}")


def check_disk_space() -> CheckResult:
    """
    فضای دیسک پوشه data/.
    """
    name = "disk_space"
    try:
        data_mb    = _dir_size_mb(DATA_DIR)
        reports_mb = _dir_size_mb(REPORTS_DIR)
        log_mb     = _dir_size_mb(LOG_DIR)
        total_mb   = round(data_mb + reports_mb + log_mb, 2)

        details = {
            "data_mb":    data_mb,
            "reports_mb": reports_mb,
            "log_mb":     log_mb,
            "total_mb":   total_mb,
        }

        # آستانه هشدار: ۴۰۰ MB
        if total_mb > 400:
            return _warn(name, f"مصرف دیسک بالا: {total_mb} MB", details)

        return _ok(name, f"مصرف دیسک: {total_mb} MB", details)

    except Exception as e:
        return _skip(name, f"خطا در محاسبه فضای دیسک: {e}")


def check_log_file() -> CheckResult:
    """
    وضعیت فایل لاگ.
    """
    name = "log_file"
    try:
        if not os.path.isfile(LOG_FILE):
            return _warn(name, "فایل لاگ هنوز ایجاد نشده")

        size_mb = _file_size_mb(LOG_FILE)
        details = {"log_file": LOG_FILE, "size_mb": size_mb}

        if size_mb > 50:
            return _warn(name, f"فایل لاگ بزرگ است: {size_mb} MB", details)

        # خواندن آخرین ۳۰ خط برای تشخیص ERROR
        try:
            with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            last_lines = lines[-30:]
            critical_count = sum(1 for ln in last_lines if "CRITICAL" in ln)
            error_count    = sum(1 for ln in last_lines if " ERROR " in ln)
            details["recent_errors"]   = error_count
            details["recent_critical"] = critical_count

            if critical_count > 0:
                return _warn(name, f"{critical_count} خطای CRITICAL در ۳۰ خط آخر لاگ", details)
        except Exception:
            pass

        return _ok(name, f"فایل لاگ سالم | {size_mb} MB", details)

    except Exception as e:
        return _skip(name, f"خطا در بررسی لاگ: {e}")


# ─────────────────────────────────────────────
# اجرای همه بررسی‌ها
# ─────────────────────────────────────────────

def run_all_checks() -> HealthReport:
    """
    اجرای همه بررسی‌ها و تولید HealthReport.
    """
    checks: List[CheckResult] = []

    check_fns = [
        check_env_vars,
        check_required_files,
        check_storage,
        check_last_run,
        check_source_health,
        check_ai_quota,
        check_archive,
        check_topic_tracker,
        check_disk_space,
        check_log_file,
    ]

    for fn in check_fns:
        try:
            result = fn()
        except Exception as e:
            result = _crit(fn.__name__, f"خطای پیش‌بینی‌نشده: {e}")
        checks.append(result)

    # تعیین وضعیت کلی
    critical_count = sum(1 for c in checks if c.is_critical)
    warn_count     = sum(1 for c in checks if c.is_warn)
    ok_count       = sum(1 for c in checks if c.is_ok)
    skip_count     = sum(1 for c in checks if c.status == STATUS_SKIP)

    if critical_count > 0:
        overall = STATUS_CRITICAL
    elif warn_count > 0:
        overall = STATUS_WARN
    else:
        overall = STATUS_OK

    summary = {
        "total":    len(checks),
        "ok":       ok_count,
        "warn":     warn_count,
        "critical": critical_count,
        "skip":     skip_count,
    }

    return HealthReport(
        generated_utc  = utcnow().isoformat(),
        shamsi_time    = now_shamsi_full(),
        overall_status = overall,
        checks         = checks,
        summary        = summary,
    )


# ─────────────────────────────────────────────
# پیام تلگرام
# ─────────────────────────────────────────────

def _build_telegram_message(report: HealthReport) -> str:
    """
    پیام HTML فشرده برای ارسال به تلگرام.
    """
    icon_map = {
        STATUS_OK:       "✅",
        STATUS_WARN:     "⚠️",
        STATUS_CRITICAL: "🔴",
        STATUS_SKIP:     "⏭",
    }

    overall_icon = icon_map.get(report.overall_status, "❓")
    s = report.summary

    lines = [
        f"{overall_icon} <b>وضعیت سامانه — {ORG_NAME}</b>",
        f"🕐 {report.shamsi_time}",
        "━━━━━━━━━━━━━━━━",
        f"✅ سالم: {s.get('ok', 0)}  "
        f"⚠️ هشدار: {s.get('warn', 0)}  "
        f"🔴 بحرانی: {s.get('critical', 0)}",
        "",
    ]

    # فقط موارد غیر-ok
    for c in report.checks:
        if c.status == STATUS_OK:
            continue
        icon = icon_map.get(c.status, "❓")
        lines.append(f"{icon} <b>{c.name}</b>: {c.message}")

    if all(c.is_ok or c.status == STATUS_SKIP for c in report.checks):
        lines.append("✅ همه سیستم‌ها سالم هستند")

    return "\n".join(lines)


def notify_telegram(report: HealthReport) -> bool:
    """
    ارسال خلاصه healthcheck به تلگرام.
    """
    try:
        from src.sender import send_text
        msg = _build_telegram_message(report)
        return send_text(msg, disable_preview=True)
    except Exception as e:
        log.warning("ارسال healthcheck به تلگرام ناموفق: %s", e)
        return False


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=f"{ORG_NAME} — بررسی سلامت سامانه",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        default=False,
        help="ارسال گزارش به تلگرام",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="خروجی JSON خام به stdout",
        dest="json_output",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        default=False,
        help="exit فوری اگر یک بررسی critical بود",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        default=False,
        help="بدون خروجی به stdout (فقط exit code)",
    )
    return parser.parse_args()


def _print_human(report: HealthReport) -> None:
    """
    خروجی خوانا برای انسان در terminal.
    """
    icon_map = {
        STATUS_OK:       "✅",
        STATUS_WARN:     "⚠️ ",
        STATUS_CRITICAL: "🔴",
        STATUS_SKIP:     "⏭ ",
    }
    overall_icon = icon_map.get(report.overall_status, "❓")

    print(f"\n{'═' * 55}")
    print(f"  {overall_icon}  وضعیت سامانه: {report.overall_status.upper()}")
    print(f"  🕐 {report.shamsi_time}")
    print(f"{'═' * 55}")

    for c in report.checks:
        icon = icon_map.get(c.status, "❓")
        print(f"  {icon}  {c.name:<22} {c.message}")

    s = report.summary
    print(f"{'─' * 55}")
    print(
        f"  جمع: {s['total']} بررسی | "
        f"✅ {s['ok']} | ⚠️  {s['warn']} | 🔴 {s['critical']} | ⏭  {s['skip']}"
    )
    print(f"{'═' * 55}\n")


# ─────────────────────────────────────────────
# نقطه ورودی
# ─────────────────────────────────────────────

def main() -> int:
    args = _parse_args()

    # logging فقط اگر quiet نباشد
    if not args.quiet:
        logging.basicConfig(
            level   = logging.WARNING,
            format  = "%(levelname)s | %(name)s | %(message)s",
            stream  = sys.stderr,
        )

    try:
        report = run_all_checks()
    except Exception as e:
        print(json.dumps({
            "overall_status": STATUS_CRITICAL,
            "error": str(e),
            "traceback": traceback.format_exc(),
        }, ensure_ascii=False), flush=True)
        return 2

    # خروجی
    if args.json_output:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), flush=True)
    elif not args.quiet:
        _print_human(report)

    # ارسال به تلگرام
    if args.notify:
        notify_telegram(report)

    # fail-fast
    if args.fail_fast and report.overall_status == STATUS_CRITICAL:
        return 2

    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
