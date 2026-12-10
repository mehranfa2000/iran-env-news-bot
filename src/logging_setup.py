# src/logging_setup.py
# ECO INTELLIGENCE v5.1 — تنظیمات logging متمرکز

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
from typing import Optional


# ─────────────────────────────────────────────
#  ثابت‌های داخلی
# ─────────────────────────────────────────────
_FMT_FULL = (
    "%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s"
)
_FMT_SHORT = "%(asctime)s | %(levelname)-8s | %(message)s"
_DATE_FMT  = "%Y-%m-%d %H:%M:%S"

_MAX_BYTES    = 10 * 1024 * 1024   # 10 MB
_BACKUP_COUNT = 5


# ─────────────────────────────────────────────
#  تابع کمکی: ساخت handler فایل
# ─────────────────────────────────────────────
def _make_file_handler(
    log_path: str,
    level: int = logging.DEBUG,
    fmt: str = _FMT_FULL,
) -> logging.Handler:
    """یک RotatingFileHandler می‌سازد و برمی‌گرداند."""
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        filename=log_path,
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(fmt, datefmt=_DATE_FMT))
    return handler


def _make_console_handler(
    level: int = logging.INFO,
    fmt: str = _FMT_SHORT,
) -> logging.Handler:
    """یک StreamHandler برای stdout می‌سازد."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(fmt, datefmt=_DATE_FMT))
    return handler


# ─────────────────────────────────────────────
#  Logger پایپ‌لاین ساعتی
# ─────────────────────────────────────────────
def setup_pipeline_logger(
    name: str = "eco.pipeline",
    log_path: Optional[str] = None,
    console_level: int = logging.INFO,
    file_level: int = logging.DEBUG,
) -> logging.Logger:
    """
    Logger مخصوص pipeline ساعتی را می‌سازد و برمی‌گرداند.

    - stdout: سطح INFO
    - فایل logs/agent.log: سطح DEBUG
    """
    logger = logging.getLogger(name)

    # جلوگیری از تکرار handler در اجراهای مکرر
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    # Console
    logger.addHandler(_make_console_handler(level=console_level))

    # File
    if log_path is None:
        from src.config import AGENT_LOG_FILE
        log_path = AGENT_LOG_FILE

    try:
        logger.addHandler(_make_file_handler(log_path, level=file_level))
    except Exception as exc:
        logger.warning("نمی‌توان فایل لاگ ساخت: %s", exc)

    return logger


# ─────────────────────────────────────────────
#  Logger گزارش‌های مدیریتی
# ─────────────────────────────────────────────
def setup_reports_logger(
    name: str = "eco.reports",
    log_path: Optional[str] = None,
    console_level: int = logging.INFO,
    file_level: int = logging.DEBUG,
) -> logging.Logger:
    """
    Logger مخصوص report_runner.py را می‌سازد و برمی‌گرداند.

    - stdout: سطح INFO
    - فایل logs/reports.log: سطح DEBUG
    """
    logger = logging.getLogger(name)

    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    logger.addHandler(_make_console_handler(level=console_level))

    if log_path is None:
        from src.config import REPORTS_LOG_FILE
        log_path = REPORTS_LOG_FILE

    try:
        logger.addHandler(_make_file_handler(log_path, level=file_level))
    except Exception as exc:
        logger.warning("نمی‌توان فایل لاگ گزارش ساخت: %s", exc)

    return logger


# ─────────────────────────────────────────────
#  Logger عمومی (برای سایر ماژول‌ها)
# ─────────────────────────────────────────────
def get_module_logger(module_name: str) -> logging.Logger:
    """
    Logger فرزند pipeline برای هر ماژول.
    مثال: get_module_logger("collector") → eco.pipeline.collector
    """
    return logging.getLogger(f"eco.pipeline.{module_name}")


# ─────────────────────────────────────────────
#  تنظیم سطح logging کتابخانه‌های خارجی
# ─────────────────────────────────────────────
def silence_noisy_loggers() -> None:
    """لاگ‌های پرحجم کتابخانه‌های خارجی را ساکت می‌کند."""
    noisy = [
        "urllib3",
        "urllib3.connectionpool",
        "requests",
        "httpx",
        "httpcore",
        "google",
        "google.auth",
        "google.api_core",
        "feedparser",
        "PIL",
        "reportlab",
    ]
    for lib in noisy:
        logging.getLogger(lib).setLevel(logging.WARNING)
