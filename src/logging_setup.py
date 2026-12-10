# src/logging_setup.py
# ECO Intelligence v5.1 — راه‌اندازی سیستم لاگ

from __future__ import annotations

import logging
import sys
from pathlib import Path

from src.config import PIPELINE_LOG_FILE, REPORTS_LOG_FILE

# فرمت ثابت برای همه لاگرها
_FMT  = "%(asctime)s | %(levelname)s | %(message)s"
_DATEFMT = "%Y-%m-%d %H:%M:%S"

# جلوگیری از راه‌اندازی تکراری
_pipeline_logger_ready = False
_reports_logger_ready  = False


def _ensure_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def setup_pipeline_logger(
    name:  str = "eco_pipeline",
    level: int = logging.INFO,
) -> logging.Logger:
    """
    لاگر اصلی pipeline ساعتی.
    خروجی: هم فایل agent.log هم stdout.
    """
    global _pipeline_logger_ready

    logger = logging.getLogger(name)

    if _pipeline_logger_ready or logger.handlers:
        return logger

    logger.setLevel(level)
    formatter = logging.Formatter(_FMT, datefmt=_DATEFMT)

    # handler فایل
    try:
        _ensure_dir(Path(PIPELINE_LOG_FILE))
        fh = logging.FileHandler(PIPELINE_LOG_FILE, encoding="utf-8")
        fh.setFormatter(formatter)
        fh.setLevel(level)
        logger.addHandler(fh)
    except Exception as e:
        print(f"[logging_setup] خطا در ساخت file handler: {e}", file=sys.stderr)

    # handler stdout
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(formatter)
    sh.setLevel(level)
    logger.addHandler(sh)

    logger.propagate = False
    _pipeline_logger_ready = True
    return logger


def setup_reports_logger(
    name:  str = "eco_reports",
    level: int = logging.INFO,
) -> logging.Logger:
    """
    لاگر مخصوص report_runner.
    خروجی: هم فایل reports.log هم stdout.
    """
    global _reports_logger_ready

    logger = logging.getLogger(name)

    if _reports_logger_ready or logger.handlers:
        return logger

    logger.setLevel(level)
    formatter = logging.Formatter(_FMT, datefmt=_DATEFMT)

    # handler فایل
    try:
        _ensure_dir(Path(REPORTS_LOG_FILE))
        fh = logging.FileHandler(REPORTS_LOG_FILE, encoding="utf-8")
        fh.setFormatter(formatter)
        fh.setLevel(level)
        logger.addHandler(fh)
    except Exception as e:
        print(f"[logging_setup] خطا در ساخت reports file handler: {e}", file=sys.stderr)

    # handler stdout
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(formatter)
    sh.setLevel(level)
    logger.addHandler(sh)

    logger.propagate = False
    _reports_logger_ready = True
    return logger


def get_logger(name: str = "eco_pipeline") -> logging.Logger:
    """دریافت لاگر موجود یا ساخت یک لاگر ساده."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        return setup_pipeline_logger(name)
    return logger
