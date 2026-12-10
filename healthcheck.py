#!/usr/bin/env python3
# healthcheck.py
# ECO INTELLIGENCE v5.1 — بررسی سلامت سیستم

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def run_healthcheck(quiet: bool = False, as_json: bool = False) -> dict:
    """
    بررسی سلامت همه اجزای سیستم.

    Returns:
        dict با کلید 'healthy' و جزئیات هر بخش
    """
    checks: dict = {}

    # ── ۱. فایل‌های داده ─────────────────────────────────────────────
    from src.config import (
        NEWS_FILE, RUN_STATS_FILE, SEEN_UIDS_FILE,
        USAGE_FILE, SOURCE_HEALTH_FILE,
        TOPIC_CLUSTERS_FILE, ALERT_STATE_FILE,
        ARCHIVE_INDEX_FILE,
    )

    data_files = {
        "news.json":           NEWS_FILE,
        "run_stats.json":      RUN_STATS_FILE,
        "seen_uids.json":      SEEN_UIDS_FILE,
        "usage.json":          USAGE_FILE,
        "source_health.json":  SOURCE_HEALTH_FILE,
        "topic_clusters.json": TOPIC_CLUSTERS_FILE,
        "alert_state.json":    ALERT_STATE_FILE,
        "archive_index.json":  ARCHIVE_INDEX_FILE,
    }
    files_ok  = {k: os.path.exists(v) for k, v in data_files.items()}
    checks["data_files"] = {
        "ok":     all(files_ok.values()),
        "detail": files_ok,
    }

    # ── ۲. تنظیمات محیطی ─────────────────────────────────────────────
    from src.config import validate_config
    missing = validate_config()
    checks["config"] = {
        "ok":     len(missing) == 0,
        "missing": missing,
    }

    # ── ۳. storage ────────────────────────────────────────────────────
    try:
        from src.storage import Storage
        storage = Storage()
        summary = storage.get_stats_summary()
        checks["storage"] = {
            "ok":          True,
            "total_news":  summary.get("total_news", 0),
            "total_runs":  summary.get("total_runs", 0),
            "last_run_at": summary.get("last_run_at"),
            "last_status": summary.get("last_run_status"),
            "success_rate_24h": summary.get("success_rate_24h", 0),
        }
    except Exception as exc:
        checks["storage"] = {"ok": False, "error": str(exc)}

    # ── ۴. AI usage ───────────────────────────────────────────────────
    try:
        from src.usage import UsageTracker
        usage   = UsageTracker()
        u_summary = usage.get_summary()
        checks["ai_usage"] = {
            "ok":               True,
            "has_budget":       u_summary.get("has_budget", True),
            "daily_tokens":     u_summary.get("daily_tokens", 0),
            "daily_remaining":  u_summary.get("daily_remaining", 0),
            "hourly_tokens":    u_summary.get("hourly_tokens", 0),
        }
    except Exception as exc:
        checks["ai_usage"] = {"ok": False, "error": str(exc)}

    # ── ۵. منابع RSS ─────────────────────────────────────────────────
    try:
        from src.source_health import SourceHealthTracker
        health     = SourceHealthTracker()
        h_summary  = health.get_summary()
        checks["source_health"] = {
            "ok":            h_summary.get("failure_rate", 0) < 0.8,
            "total":         h_summary.get("total_sources", 0),
            "healthy":       h_summary.get("healthy", 0),
            "failed":        h_summary.get("failed", 0),
            "failure_rate":  h_summary.get("failure_rate", 0),
        }
    except Exception as exc:
        checks["source_health"] = {"ok": False, "error": str(exc)}

    # ── ۶. آرشیو ─────────────────────────────────────────────────────
    try:
        from src.archive import get_archive_summary
        arc = get_archive_summary()
        checks["archive"] = {
            "ok":             True,
            "total_reports":  arc.get("total_reports", 0),
            "total_size_mb":  arc.get("total_size_mb", 0),
        }
    except Exception as exc:
        checks["archive"] = {"ok": False, "error": str(exc)}

    # ── ۷. فونت‌ها ────────────────────────────────────────────────────
    from src.config import FONT_REGULAR_PATH, FONT_BOLD_PATH, LOGO_PATH
    checks["assets"] = {
        "ok": os.path.exists(FONT_REGULAR_PATH),
        "font_regular": os.path.exists(FONT_REGULAR_PATH),
        "font_bold":    os.path.exists(FONT_BOLD_PATH),
        "logo":         os.path.exists(LOGO_PATH),
    }

    # ── نتیجه کلی ────────────────────────────────────────────────────
    # config و storage اجباری هستند؛ بقیه اختیاری
    critical_ok = (
        checks["config"]["ok"]
        and checks.get("storage", {}).get("ok", False)
    )

    result = {
        "healthy":  critical_ok,
        "checks":   checks,
        "summary": {
            "total_checks":  len(checks),
            "passed":        sum(1 for c in checks.values() if c.get("ok")),
            "failed":        sum(1 for c in checks.values() if not c.get("ok")),
        },
    }

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif not quiet:
        _print_human(result, checks)

    return result


def _print_human(result: dict, checks: dict) -> None:
    """نتیجه را به شکل خوانا چاپ می‌کند."""
    overall = "✅ سالم" if result["healthy"] else "❌ مشکل دارد"
    print(f"\n{'═'*50}")
    print(f"  ECO Intelligence v5.1 — Health Check")
    print(f"  وضعیت کلی: {overall}")
    print(f"{'═'*50}")

    labels = {
        "data_files":     "فایل‌های داده",
        "config":         "تنظیمات",
        "storage":        "ذخیره‌سازی",
        "ai_usage":       "سهمیه AI",
        "source_health":  "منابع RSS",
        "archive":        "آرشیو",
        "assets":         "فونت و لوگو",
    }

    for key, label in labels.items():
        check = checks.get(key, {})
        icon  = "✅" if check.get("ok") else "❌"
        print(f"  {icon} {label}")

        # جزئیات مفید
        if key == "storage" and check.get("ok"):
            print(f"     اخبار: {check.get('total_news', 0)} | "
                  f"اجراها: {check.get('total_runs', 0)} | "
                  f"موفقیت: {check.get('success_rate_24h', 0)*100:.0f}%")
        elif key == "ai_usage" and check.get("ok"):
            budget = "✅" if check.get("has_budget") else "❌"
            print(f"     سهمیه: {budget} | "
                  f"روزانه: {check.get('daily_tokens', 0):,} token")
        elif key == "source_health" and check.get("ok"):
            print(f"     سالم: {check.get('healthy', 0)}"
                  f"/{check.get('total', 0)}")
        elif key == "config" and not check.get("ok"):
            print(f"     ⚠ موجود نیست: {', '.join(check.get('missing', []))}")

    summary = result.get("summary", {})
    print(f"{'─'*50}")
    print(
        f"  نتیجه: {summary.get('passed', 0)} از "
        f"{summary.get('total_checks', 0)} بررسی موفق"
    )
    print(f"{'═'*50}\n")


if __name__ == "__main__":
    quiet   = "--quiet"   in sys.argv or "-q" in sys.argv
    as_json = "--json"    in sys.argv

    result = run_healthcheck(quiet=quiet, as_json=as_json)
    sys.exit(0 if result["healthy"] else 1)
