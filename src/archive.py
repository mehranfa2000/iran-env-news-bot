# src/archive.py
# ECO INTELLIGENCE v5.1 — آرشیو گزارش‌های مدیریتی

from __future__ import annotations

import json
import logging
import os
import shutil
from typing import Any, Dict, List, Optional

from src.config import (
    ARCHIVE_INDEX_FILE,
    MORNING_DIR,
    EVENING_DIR,
    REPORTS_DIR,
)
from src.utils import _utcnow, now_shamsi

log = logging.getLogger("eco.pipeline.archive")


# ══════════════════════════════════════════════════════════════════════
#  توابع اصلی
# ══════════════════════════════════════════════════════════════════════

def archive_report(
    pdf_path: Optional[str],
    word_path: Optional[str],
    session: str,
    report_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    گزارش‌های تولیدشده را در آرشیو ثبت می‌کند.

    Args:
        pdf_path:    مسیر فایل PDF (یا None)
        word_path:   مسیر فایل Word (یا None)
        session:     "morning" | "evening"
        report_meta: متادیتای اضافه (اختیاری)

    Returns:
        رکورد آرشیو ثبت‌شده
    """
    now     = _utcnow()
    shamsi  = now_shamsi()
    record: Dict[str, Any] = {
        "id":          _make_id(session, now),
        "session":     session,
        "shamsi_date": shamsi,
        "created_at":  now.isoformat(),
        "pdf_path":    pdf_path,
        "word_path":   word_path,
        "pdf_exists":  pdf_path  is not None and os.path.exists(pdf_path),
        "word_exists": word_path is not None and os.path.exists(word_path),
        "pdf_size":    _file_size(pdf_path),
        "word_size":   _file_size(word_path),
    }

    if report_meta:
        record["meta"] = report_meta

    # ثبت در ایندکس
    _append_to_index(record)

    log.info(
        "آرشیو: session=%s | PDF=%s | Word=%s",
        session,
        "✅" if record["pdf_exists"]  else "❌",
        "✅" if record["word_exists"] else "❌",
    )
    return record


def get_archive_index(last_n: int = 30) -> List[Dict[str, Any]]:
    """
    آخرین N رکورد آرشیو را برمی‌گرداند.

    Returns:
        لیست رکوردها — نزولی (جدیدترین اول)
    """
    index = _load_index()
    return list(reversed(index[-last_n:]))


def get_latest_report(
    session: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    آخرین گزارش آرشیوشده را برمی‌گرداند.

    Args:
        session: "morning" | "evening" | None (هر دو)
    """
    index = _load_index()
    if not index:
        return None

    if session:
        filtered = [r for r in index if r.get("session") == session]
        return filtered[-1] if filtered else None

    return index[-1]


def cleanup_old_reports(keep_days: int = 30) -> int:
    """
    گزارش‌های قدیمی‌تر از keep_days روز را حذف می‌کند.

    Returns:
        تعداد فایل‌های حذف‌شده
    """
    from src.utils import _parse_dt, hours_ago

    index   = _load_index()
    cutoff  = keep_days * 24.0
    removed = 0
    kept    = []

    for record in index:
        created = _parse_dt(record.get("created_at"))
        if created and hours_ago(created) > cutoff:
            # حذف فایل‌های قدیمی
            for path_key in ("pdf_path", "word_path"):
                path = record.get(path_key)
                if path and os.path.exists(path):
                    try:
                        os.remove(path)
                        removed += 1
                        log.debug("حذف شد: %s", path)
                    except OSError as exc:
                        log.warning("خطا در حذف %s: %s", path, exc)
        else:
            kept.append(record)

    if removed:
        _save_index(kept)
        log.info("آرشیو cleanup: %d فایل حذف شد", removed)

    return removed


def get_archive_summary() -> Dict[str, Any]:
    """خلاصه وضعیت آرشیو را برمی‌گرداند."""
    index = _load_index()

    morning_count = sum(1 for r in index if r.get("session") == "morning")
    evening_count = sum(1 for r in index if r.get("session") == "evening")

    total_pdf_size  = sum(r.get("pdf_size",  0) or 0 for r in index)
    total_word_size = sum(r.get("word_size", 0) or 0 for r in index)

    return {
        "total_reports":   len(index),
        "morning_reports": morning_count,
        "evening_reports": evening_count,
        "total_size_mb":   round((total_pdf_size + total_word_size) / 1024 / 1024, 2),
        "latest":          index[-1] if index else None,
    }


# ══════════════════════════════════════════════════════════════════════
#  توابع کمکی
# ══════════════════════════════════════════════════════════════════════

def _make_id(session: str, dt) -> str:
    return f"{session}_{dt.strftime('%Y%m%d_%H%M%S')}"


def _file_size(path: Optional[str]) -> int:
    """سایز فایل به بایت — صفر اگر وجود نداشته باشد."""
    if not path or not os.path.exists(path):
        return 0
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _load_index() -> List[Dict[str, Any]]:
    """ایندکس آرشیو را از فایل می‌خواند."""
    if not os.path.exists(ARCHIVE_INDEX_FILE):
        return []
    try:
        with open(ARCHIVE_INDEX_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("خطا در خواندن آرشیو ایندکس: %s", exc)
        return []


def _save_index(index: List[Dict[str, Any]]) -> None:
    """ایندکس آرشیو را به فایل می‌نویسد."""
    os.makedirs(os.path.dirname(ARCHIVE_INDEX_FILE), exist_ok=True)
    tmp = ARCHIVE_INDEX_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(index, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, ARCHIVE_INDEX_FILE)
    except OSError as exc:
        log.error("خطا در ذخیره آرشیو ایندکس: %s", exc)


def _append_to_index(record: Dict[str, Any]) -> None:
    """یک رکورد جدید به ایندکس اضافه می‌کند."""
    index = _load_index()
    index.append(record)
    # نگه‌داشتن آخرین ۳۶۵ رکورد
    if len(index) > 365:
        index = index[-365:]
    _save_index(index)
