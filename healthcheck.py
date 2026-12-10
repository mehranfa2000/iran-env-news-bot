# healthcheck.py
# ECO Intelligence v5.1 — بررسی سلامت سیستم
# استفاده: python healthcheck.py [--json] [--quiet]

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.config import (
    ALERT_STATE_FILE,
    ARCHIVE_INDEX_FILE,
    ASSETS_DIR,
    DATA_DIR,
    NEWS_FILE,
    RUN_STATS_FILE,
    SEEN_UIDS_FILE,
    SOURCE_HEALTH_FILE,
    TOPIC_CLUSTERS_FILE,
    USAGE_FILE,
)


# ─── checks ───────────────────────────────────────────────────────────────────

def check_data_files() -> dict:
    required = {
        "news.json":          NEWS_FILE,
        "run_stats.json":     RUN_STATS_FILE,
        "seen_uids.json":     SEEN_UIDS_FILE,
        "usage.json":         USAGE_FILE,
        "source_health.json": SOURCE_HEALTH_FILE,
        "topic_clusters.json": TOPIC_CLUSTERS_FILE,
        "alert_state.json":   ALERT_STATE_FILE,
        "archive_index.json": ARCHIVE_INDEX_FILE,
    }
    detail = {name: Path(path).exists() for name, path in required.items()}
    all_ok = all(detail.values())
    return {"ok": all_ok, "detail": detail}


def check_config() -> dict:
    missing = []
    try:
        import os
        for key in ["GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL_ID"]:
            if not os.environ.get(key):
                missing.append(key)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": len(missing) == 0, "missing": missing}


def check_storage() -> dict:
    try:
        from src.storage import Storage
        storage = Storage()
        items = storage.load_news_items()
        last_run = storage.get_last_run()
        rate = storage.get_success_rate_24h()
        return {
            "ok":               True,
            "total_news":       len(items),
            "total_runs":       len(storage.load_run_stats()),
            "last_run_at":      last_run.get("started_at") if last_run else None,
            "last_status":      last_run.get("status")     if last_run else None,
            "success_rate_24h": round(rate, 3),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def check_ai_usage() -> dict:
    try:
        from src.usage import UsageTracker
        ut = UsageTracker()
        has_budget = ut.has_budget_for_run()
        daily_used, daily_rem = ut.daily_status()
        hourly_used           = ut.hourly_used()
        return {
            "ok":              True,
            "has_budget":      has_budget,
            "daily_tokens":    daily_used,
            "daily_remaining": daily_rem,
            "hourly_tokens":   hourly_used,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def check_source_health() -> dict:
    """بررسی سلامت منابع — با مقاومت در برابر ساختارهای مختلف فایل JSON."""
    try:
        p = Path(SOURCE_HEALTH_FILE)
        if not p.exists():
            return {"ok": True, "note": "no data yet", "total_sources": 0}

        with open(p, encoding="utf-8") as f:
            raw = json.load(f)

        # ── پشتیبانی از دو ساختار ممکن ──────────────────────────────────────
        # ساختار ۱: {"sources": {"name": {...}, ...}}
        # ساختار ۲: {"sources": {"name": "ok"/"error", ...}}  ← قدیمی/ناصحیح
        # ساختار ۳: {"name": {...}, ...}  ← بدون کلید sources
        sources_raw = raw.get("sources", raw) if isinstance(raw, dict) else {}

        total    = len(sources_raw)
        healthy  = 0
        degraded = 0
        failed   = 0

        for source_name, value in sources_raw.items():
            # اگر value یک dict است (ساختار درست)
            if isinstance(value, dict):
                status = value.get("status", "unknown")
                if status in ("ok", "healthy", "success"):
                    healthy += 1
                elif status in ("degraded", "warning"):
                    degraded += 1
                else:
                    failed += 1
            # اگر value یک string است (ساختار ساده)
            elif isinstance(value, str):
                if value in ("ok", "healthy", "success"):
                    healthy += 1
                elif value in ("degraded", "warning"):
                    degraded += 1
                else:
                    failed += 1
            # اگر value یک عدد است (success_count یا چیزی مشابه)
            elif isinstance(value, (int, float)):
                healthy += 1
            else:
                failed += 1

        ok = failed == 0
        return {
            "ok":       ok,
            "total":    total,
            "healthy":  healthy,
            "degraded": degraded,
            "failed":   failed,
        }

    except Exception as e:
        return {"ok": False, "error": str(e)}


def check_archive() -> dict:
    try:
        from src.archive import get_archive_index
        index = get_archive_index()
        reports = index.get("reports", [])
        total_size = sum(r.get("size_bytes", 0) for r in reports)
        return {
            "ok":             True,
            "total_reports":  len(reports),
            "total_size_mb":  round(total_size / 1_048_576, 2),
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def check_assets() -> dict:
    assets = Path(ASSETS_DIR)
    font_r = (assets / "Vazirmatn-Regular.ttf").exists()
    font_b = (assets / "Vazirmatn-Bold.ttf").exists()
    logo   = (assets / "logo.png").exists()
    return {
        "ok":           font_r and font_b,
        "font_regular": font_r,
        "font_bold":    font_b,
        "logo":         logo,
    }


# ─── runner ───────────────────────────────────────────────────────────────────

def run_all_checks() -> dict:
    checks = {
        "data_files":    check_data_files(),
        "config":        check_config(),
        "storage":       check_storage(),
        "ai_usage":      check_ai_usage(),
        "source_health": check_source_health(),
        "archive":       check_archive(),
        "assets":        check_assets(),
    }

    total  = len(checks)
    passed = sum(1 for c in checks.values() if c.get("ok", False))
    failed = total - passed

    return {
        "healthy": failed == 0,
        "checks":  checks,
        "summary": {
            "total_checks": total,
            "passed":       passed,
            "failed":       failed,
        },
    }


# ─── entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ECO Intelligence v5.1 — Healthcheck")
    parser.add_argument("--json",  action="store_true", help="خروجی JSON")
    parser.add_argument("--quiet", action="store_true", help="فقط خطاها")
    args = parser.parse_args()

    result = run_all_checks()

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    elif not args.quiet:
        status = "✅ سالم" if result["healthy"] else "❌ مشکل دارد"
        print(f"\nECO Intelligence v5.1 — وضعیت سیستم: {status}")
        print(f"بررسی‌ها: {result['summary']['passed']}/{result['summary']['total_checks']} موفق\n")
        for name, check in result["checks"].items():
            icon = "✅" if check.get("ok") else "❌"
            print(f"  {icon} {name}")
            if not check.get("ok"):
                err = check.get("error") or check.get("missing") or check.get("detail", "")
                print(f"       → {err}")

    sys.exit(0 if result["healthy"] else 1)
