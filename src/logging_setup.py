"""
src/logging_setup.py
═══════════════════════════════════════════════════════════════════════════════
 سامانه پایش هوشمند رسانه‌ای — سازمان حفاظت محیط زیست ایران
 نسخه ۵.۱.۰ — آذر ۱۴۰۵

 مشکلات نسخه‌های قبلی:
   ❌ timestamp لاگ‌ها به وقت UTC بود (در گزارش‌ها گیج‌کننده)
   ❌ setup_logging ایمپورت‌پذیر نبود — اگر دوبار صدا زده می‌شد
      هندلر تکراری اضافه می‌کرد
   ❌ redact فقط چند متغیر محیطی را پوشش می‌داد
   ❌ uncaught exception ها لاگ نمی‌شدند
   ❌ لاگ گزارش‌های مدیریتی از لاگ pipeline اصلی جدا نبود

 راه‌حل نسخه ۵.۱:
   ✅ timestamp دوگانه: UTC در فایل + تهران در کنسول
   ✅ idempotent — اگر چند بار صدا زده شود، هندلر تکراری ایجاد نمی‌کند
   ✅ RedactingFormatter با ۸ الگوی regex
   ✅ _install_excepthook برای خطاهای ناگرفته
   ✅ لاگر اختصاصی برای گزارش‌های مدیریتی
   ✅ خاموش کردن هوشمند لاگرهای پر سر و صدای کتابخانه‌ها
   ✅ پشتیبانی از LOG_FILE_LEVEL و LOG_CONSOLE_LEVEL از config

═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import re
import sys
import traceback
import zoneinfo
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ══════════════════════════════════════════════════════════════════════════════
#  ثابت‌های محلی (بدون import از config — برای جلوگیری از circular import)
#  config.py هنگام import لاگ می‌زند؛ لاگر باید زودتر آماده باشد
# ══════════════════════════════════════════════════════════════════════════════

_TEHRAN_TZ = zoneinfo.ZoneInfo("Asia/Tehran")
_UTC_TZ    = timezone.utc

# حداکثر اندازه فایل لاگ و تعداد نسخه‌های پشتیبان (پیش‌فرض)
_DEFAULT_MAX_BYTES    = 5 * 1024 * 1024  # 5MB
_DEFAULT_BACKUP_COUNT = 3
_DEFAULT_FILE_LEVEL   = "DEBUG"
_DEFAULT_CONSOLE_LEVEL = "INFO"

# کلیدهای محیطی که مقدارشان باید در لاگ حذف شود
_SECRET_ENV_KEYS: frozenset[str] = frozenset({
    "GEMINI_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "BALE_BOT_TOKEN",
    "GITHUB_TOKEN",
    "GITHUB_PAT",
    "REPORT_RECIPIENTS",
    "ADMIN_CHAT_IDS",
    "ADMIN_USER_IDS",
})

# الگوهای regex برای تشخیص و حذف اطلاعات حساس
_REDACT_PATTERNS: list[re.Pattern] = [
    # Telegram Bot Token: 123456789:ABC-DEF...
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35,}\b"),
    # Google/Gemini API Key: AIza...
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    # GitHub Personal Access Token
    re.compile(r"\bghp_[A-Za-z0-9]{36,}\b"),
    re.compile(r"\bghs_[A-Za-z0-9]{36,}\b"),
    # OpenAI-style key
    re.compile(r"\bsk-[A-Za-z0-9]{48,}\b"),
    # کلید=مقدار در متن
    re.compile(
        r"(?i)(api[_-]?key|token|secret|password|passwd|auth)\s*[:=]\s*\S+"
    ),
    # Bearer token در هدر
    re.compile(r"(?i)bearer\s+[A-Za-z0-9\-._~+/]+=*"),
    # مقادیر متغیرهای محیطی حساس
    *[
        re.compile(re.escape(val))
        for key in _SECRET_ENV_KEYS
        if (val := os.environ.get(key, "")) and len(val) > 8
    ],
]


def redact(text: str) -> str:
    """
    حذف اطلاعات حساس از متن قبل از لاگ.

    Args:
        text: متن خام

    Returns:
        متن با مقادیر حساس جایگزین‌شده با [REDACTED]
    """
    if not text:
        return text
    for pattern in _REDACT_PATTERNS:
        try:
            text = pattern.sub("[REDACTED]", text)
        except Exception:
            pass
    return text


# ══════════════════════════════════════════════════════════════════════════════
#  فرمترهای سفارشی
# ══════════════════════════════════════════════════════════════════════════════

class TehranFormatter(logging.Formatter):
    """
    فرمتر لاگ با timestamp به وقت تهران برای کنسول.

    خروجی نمونه:
        2024-12-05 06:12:34 تهران | INFO     | src.collector | شروع جمع‌آوری
    """

    _FMT = (
        "%(asctime)s تهران | %(levelname)-8s | %(name)-20s | %(message)s"
    )
    _DATE_FMT = "%Y-%m-%d %H:%M:%S"

    def __init__(self) -> None:
        super().__init__(fmt=self._FMT, datefmt=self._DATE_FMT)

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: N802
        """تبدیل زمان لاگ به وقت تهران."""
        dt = datetime.fromtimestamp(record.created, tz=_UTC_TZ)
        dt_teh = dt.astimezone(_TEHRAN_TZ)
        return dt_teh.strftime(datefmt or self._DATE_FMT)

    def format(self, record: logging.LogRecord) -> str:
        record.msg = redact(str(record.msg))
        if record.args:
            try:
                record.args = tuple(
                    redact(str(a)) if isinstance(a, str) else a
                    for a in (
                        record.args
                        if isinstance(record.args, tuple)
                        else (record.args,)
                    )
                )
            except Exception:
                pass
        return super().format(record)


class UTCFileFormatter(logging.Formatter):
    """
    فرمتر لاگ با timestamp UTC برای فایل.
    در فایل از UTC استفاده می‌کنیم تا قابل مقایسه با API ها باشد.

    خروجی نمونه:
        2024-12-05T02:42:34Z | DEBUG    | src.analyzer        | تحلیل uid=abc123
    """

    _FMT = (
        "%(asctime)s | %(levelname)-8s | %(name)-24s | "
        "%(filename)s:%(lineno)d | %(message)s"
    )
    _DATE_FMT = "%Y-%m-%dT%H:%M:%SZ"

    def __init__(self) -> None:
        super().__init__(fmt=self._FMT, datefmt=self._DATE_FMT)
        self.converter = lambda *args: datetime.now(_UTC_TZ).timetuple()  # type: ignore[assignment]

    def format(self, record: logging.LogRecord) -> str:
        record.msg = redact(str(record.msg))
        if record.args:
            try:
                record.args = tuple(
                    redact(str(a)) if isinstance(a, str) else a
                    for a in (
                        record.args
                        if isinstance(record.args, tuple)
                        else (record.args,)
                    )
                )
            except Exception:
                pass
        return super().format(record)


class ReportFormatter(logging.Formatter):
    """
    فرمتر اختصاصی برای لاگ‌های تولید گزارش مدیریتی.
    خلاصه‌تر — برای خواندن آسان در workflow GitHub Actions.

    خروجی نمونه:
        [REPORT][صبح][1403/09/15] ✅ گزارش PDF ذخیره شد: data/reports/morning/...
    """

    def format(self, record: logging.LogRecord) -> str:
        dt_teh = datetime.now(_TEHRAN_TZ)
        prefix = f"[REPORT][{dt_teh.strftime('%H:%M')}]"
        msg = redact(str(record.msg))
        if record.args:
            try:
                msg = msg % record.args
            except Exception:
                pass
        level_icon = {
            "DEBUG":    "🔍",
            "INFO":     "ℹ️ ",
            "WARNING":  "⚠️ ",
            "ERROR":    "❌",
            "CRITICAL": "🔴",
        }.get(record.levelname, "  ")
        return f"{prefix} {level_icon} {msg}"


# ══════════════════════════════════════════════════════════════════════════════
#  هندلرهای سفارشی
# ══════════════════════════════════════════════════════════════════════════════

class SafeRotatingFileHandler(logging.handlers.RotatingFileHandler):
    """
    RotatingFileHandler با مدیریت خطای بهتر.
    اگر فایل لاگ قابل نوشتن نباشد، هشدار می‌دهد اما crash نمی‌کند.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            super().emit(record)
        except (OSError, PermissionError) as exc:
            # نوشتن در stderr به عنوان fallback
            sys.stderr.write(
                f"[logging] نمی‌توان در فایل لاگ نوشت: {exc}\n"
            )
            sys.stderr.write(self.format(record) + "\n")

    def doRollover(self) -> None:  # noqa: N802
        try:
            super().doRollover()
        except (OSError, PermissionError) as exc:
            sys.stderr.write(f"[logging] rollover خطا: {exc}\n")


# ══════════════════════════════════════════════════════════════════════════════
#  توابع خاموش‌سازی کتابخانه‌های پر سر و صدا
# ══════════════════════════════════════════════════════════════════════════════

# کتابخانه‌هایی که لاگ‌های غیرضروری زیاد دارند
_NOISY_LOGGERS: dict[str, int] = {
    "urllib3":                  logging.WARNING,
    "urllib3.connectionpool":   logging.WARNING,
    "requests":                 logging.WARNING,
    "requests.packages.urllib3": logging.WARNING,
    "feedparser":               logging.WARNING,
    "google":                   logging.WARNING,
    "google.generativeai":      logging.WARNING,
    "google.genai":             logging.WARNING,
    "grpc":                     logging.ERROR,
    "httpx":                    logging.WARNING,
    "httpcore":                 logging.WARNING,
    "charset_normalizer":       logging.WARNING,
    "PIL":                      logging.WARNING,
    "reportlab":                logging.WARNING,
    "docx":                     logging.WARNING,
}


def _silence_noisy_loggers() -> None:
    """سطح لاگ کتابخانه‌های پرسروصدا را به WARNING یا بالاتر می‌برد."""
    for name, level in _NOISY_LOGGERS.items():
        logging.getLogger(name).setLevel(level)


# ══════════════════════════════════════════════════════════════════════════════
#  نصب excepthook برای خطاهای ناگرفته
# ══════════════════════════════════════════════════════════════════════════════

def _install_excepthook() -> None:
    """
    نصب sys.excepthook برای لاگ خودکار خطاهای ناگرفته.
    بدون این تابع، اگر برنامه crash کند هیچ چیز در لاگ ثبت نمی‌شود.
    """
    _root_logger = logging.getLogger()

    def _handler(
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_tb: object,
    ) -> None:
        # KeyboardInterrupt را لاگ نمی‌کنیم — رفتار طبیعی است
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

        _root_logger.critical(
            "🔴 خطای ناگرفته — برنامه crash کرد:\n%s",
            "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
            exc_info=False,
        )

    sys.excepthook = _handler


# ══════════════════════════════════════════════════════════════════════════════
#  تابع اصلی راه‌اندازی لاگ
# ══════════════════════════════════════════════════════════════════════════════

# نگهداری وضعیت idempotency
_setup_done: bool = False
_report_logger_setup_done: bool = False


def setup_logging(
    log_file: Optional[Path] = None,
    file_level: Optional[str] = None,
    console_level: Optional[str] = None,
    max_bytes: Optional[int] = None,
    backup_count: Optional[int] = None,
    force: bool = False,
) -> logging.Logger:
    """
    راه‌اندازی یکپارچه سیستم لاگ.

    ویژگی‌ها:
      - Idempotent: اگر قبلاً صدا زده شده، هندلر تکراری نمی‌افزاید
      - Console: TehranFormatter با timestamp تهران
      - File: UTCFileFormatter با timestamp UTC + RotatingFileHandler
      - Redacting: اطلاعات حساس در هر دو هندلر حذف می‌شوند
      - Excepthook: خطاهای ناگرفته لاگ می‌شوند

    Args:
        log_file:      مسیر فایل لاگ (پیش‌فرض از config)
        file_level:    سطح لاگ فایل (پیش‌فرض از env یا DEBUG)
        console_level: سطح لاگ کنسول (پیش‌فرض از env یا INFO)
        max_bytes:     حداکثر حجم فایل (پیش‌فرض ۵MB)
        backup_count:  تعداد فایل‌های پشتیبان (پیش‌فرض ۳)
        force:         اگر True باشد، حتی اگر قبلاً setup شده دوباره اجرا می‌شود

    Returns:
        root logger آماده‌شده
    """
    global _setup_done

    if _setup_done and not force:
        return logging.getLogger()

    # ── خواندن تنظیمات ───────────────────────────────────────────────────────
    # اول از پارامتر، سپس از env، سپس پیش‌فرض
    _file_level = (
        file_level
        or os.environ.get("LOG_FILE_LEVEL", _DEFAULT_FILE_LEVEL)
    ).upper()

    _console_level = (
        console_level
        or os.environ.get("LOG_CONSOLE_LEVEL", _DEFAULT_CONSOLE_LEVEL)
    ).upper()

    _max_bytes = (
        max_bytes
        or int(os.environ.get("LOG_MAX_BYTES", _DEFAULT_MAX_BYTES))
    )

    _backup_count = (
        backup_count
        or int(os.environ.get("LOG_BACKUP_COUNT", _DEFAULT_BACKUP_COUNT))
    )

    # مسیر فایل لاگ
    if log_file is None:
        try:
            from src.config import LOG_FILE
            log_file = LOG_FILE
        except ImportError:
            log_file = Path(__file__).resolve().parent.parent / "logs" / "agent.log"

    # ── تبدیل سطح لاگ ────────────────────────────────────────────────────────
    _file_level_int    = getattr(logging, _file_level,    logging.DEBUG)
    _console_level_int = getattr(logging, _console_level, logging.INFO)

    # ── root logger ───────────────────────────────────────────────────────────
    root = logging.getLogger()

    # پاک کردن هندلرهای قبلی (اگر force=True یا اولین بار است)
    if force:
        for h in root.handlers[:]:
            try:
                h.close()
            except Exception:
                pass
            root.removeHandler(h)

    # سطح root را روی پایین‌ترین سطح می‌گذاریم
    # هندلرها خودشان سطح مناسب را دارند
    root.setLevel(logging.DEBUG)

    # ── هندلر کنسول ──────────────────────────────────────────────────────────
    # بررسی آیا قبلاً هندلر کنسول داریم (idempotency)
    has_console = any(
        isinstance(h, logging.StreamHandler)
        and not isinstance(h, logging.FileHandler)
        for h in root.handlers
    )

    if not has_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(_console_level_int)
        console_handler.setFormatter(TehranFormatter())
        console_handler.name = "console_main"
        root.addHandler(console_handler)

    # ── هندلر فایل ───────────────────────────────────────────────────────────
    # بررسی آیا قبلاً هندلر فایل با همین مسیر داریم
    has_file = any(
        isinstance(h, logging.FileHandler)
        and getattr(h, "baseFilename", None) == str(log_file.resolve())
        for h in root.handlers
    )

    if not has_file:
        try:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = SafeRotatingFileHandler(
                filename=log_file,
                maxBytes=_max_bytes,
                backupCount=_backup_count,
                encoding="utf-8",
                delay=True,  # فایل فقط در اولین لاگ ایجاد می‌شود
            )
            file_handler.setLevel(_file_level_int)
            file_handler.setFormatter(UTCFileFormatter())
            file_handler.name = "file_main"
            root.addHandler(file_handler)
        except (OSError, PermissionError) as exc:
            # اگر نتوانستیم فایل لاگ ایجاد کنیم، فقط هشدار می‌دهیم
            root.warning(
                "⚠️ نمی‌توان فایل لاگ ایجاد کرد: %s — فقط کنسول فعال است.", exc
            )

    # ── خاموش کردن کتابخانه‌های پرسروصدا ────────────────────────────────────
    _silence_noisy_loggers()

    # ── نصب excepthook ───────────────────────────────────────────────────────
    _install_excepthook()

    _setup_done = True

    root.debug(
        "✅ logging راه‌اندازی شد — file=%s console=%s file_path=%s",
        _file_level, _console_level, log_file,
    )

    return root


def setup_report_logging(
    report_log_file: Optional[Path] = None,
) -> logging.Logger:
    """
    راه‌اندازی لاگر اختصاصی برای تولید گزارش‌های مدیریتی.

    این لاگر جدا از لاگر اصلی است و فقط رویدادهای
    مربوط به تولید PDF/Word/JSON گزارش‌ها را ثبت می‌کند.

    Args:
        report_log_file: مسیر فایل لاگ گزارش
                         پیش‌فرض: logs/reports.log

    Returns:
        Logger با نام "reports"
    """
    global _report_logger_setup_done

    report_logger = logging.getLogger("reports")

    if _report_logger_setup_done:
        return report_logger

    # اطمینان از اینکه setup_logging اصلی اجرا شده
    if not _setup_done:
        setup_logging()

    if report_log_file is None:
        try:
            from src.config import LOG_DIR
            report_log_file = LOG_DIR / "reports.log"
        except ImportError:
            report_log_file = (
                Path(__file__).resolve().parent.parent / "logs" / "reports.log"
            )

    report_logger.setLevel(logging.DEBUG)

    # ── هندلر کنسول با ReportFormatter ───────────────────────────────────────
    has_report_console = any(
        getattr(h, "name", "") == "console_report"
        for h in report_logger.handlers
    )
    if not has_report_console:
        rpt_console = logging.StreamHandler(sys.stdout)
        rpt_console.setLevel(logging.INFO)
        rpt_console.setFormatter(ReportFormatter())
        rpt_console.name = "console_report"
        report_logger.addHandler(rpt_console)

    # ── هندلر فایل اختصاصی گزارش ─────────────────────────────────────────────
    has_report_file = any(
        getattr(h, "name", "") == "file_report"
        for h in report_logger.handlers
    )
    if not has_report_file:
        try:
            report_log_file.parent.mkdir(parents=True, exist_ok=True)
            rpt_file = SafeRotatingFileHandler(
                filename=report_log_file,
                maxBytes=2 * 1024 * 1024,  # 2MB برای گزارش‌ها کافی است
                backupCount=5,             # ۵ نسخه قبلی
                encoding="utf-8",
                delay=True,
            )
            rpt_file.setLevel(logging.DEBUG)
            rpt_file.setFormatter(UTCFileFormatter())
            rpt_file.name = "file_report"
            report_logger.addHandler(rpt_file)
        except (OSError, PermissionError) as exc:
            report_logger.warning("نمی‌توان فایل لاگ گزارش ایجاد کرد: %s", exc)

    # از propagate جلوگیری نمی‌کنیم — رویدادها به root هم می‌رسند
    report_logger.propagate = True

    _report_logger_setup_done = True

    report_logger.info(
        "لاگر گزارش مدیریتی راه‌اندازی شد — file=%s", report_log_file
    )

    return report_logger


# ══════════════════════════════════════════════════════════════════════════════
#  توابع کمکی برای تست
# ══════════════════════════════════════════════════════════════════════════════

def reset_logging_for_tests() -> None:
    """
    بازنشانی وضعیت لاگ برای تست‌ها.
    فقط در محیط تست استفاده شود.
    """
    global _setup_done, _report_logger_setup_done

    root = logging.getLogger()
    for h in root.handlers[:]:
        try:
            h.close()
        except Exception:
            pass
        root.removeHandler(h)

    report_logger = logging.getLogger("reports")
    for h in report_logger.handlers[:]:
        try:
            h.close()
        except Exception:
            pass
        report_logger.removeHandler(h)

    _setup_done = False
    _report_logger_setup_done = False


def get_log_summary(log_file: Optional[Path] = None) -> dict:
    """
    خلاصه‌ای از وضعیت فایل لاگ برای healthcheck.

    Args:
        log_file: مسیر فایل لاگ

    Returns:
        {
            "exists": bool,
            "size_bytes": int,
            "size_mb": float,
            "last_modified_utc": str,
            "handlers_count": int,
        }
    """
    if log_file is None:
        try:
            from src.config import LOG_FILE
            log_file = LOG_FILE
        except ImportError:
            log_file = Path("logs/agent.log")

    result: dict = {
        "exists":             False,
        "size_bytes":         0,
        "size_mb":            0.0,
        "last_modified_utc":  "",
        "handlers_count":     len(logging.getLogger().handlers),
    }

    if log_file.exists():
        stat = log_file.stat()
        result["exists"]       = True
        result["size_bytes"]   = stat.st_size
        result["size_mb"]      = round(stat.st_size / (1024 * 1024), 2)
        result["last_modified_utc"] = datetime.fromtimestamp(
            stat.st_mtime, tz=_UTC_TZ
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

    return result


# ══════════════════════════════════════════════════════════════════════════════
#  تابع لاگ یک رویداد مهم (برای استفاده در گزارش‌ها)
# ══════════════════════════════════════════════════════════════════════════════

def log_pipeline_start(logger: logging.Logger, run_id: str) -> None:
    """لاگ شروع pipeline با جداکننده بصری."""
    logger.info("=" * 60)
    logger.info("🚀 شروع pipeline — run_id=%s", run_id)
    logger.info(
        "🕐 زمان: %s تهران / %s UTC",
        datetime.now(_TEHRAN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        datetime.now(_UTC_TZ).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    logger.info("=" * 60)


def log_pipeline_end(
    logger: logging.Logger,
    run_id: str,
    status: str,
    duration_str: str,
) -> None:
    """لاگ پایان pipeline با خلاصه نتیجه."""
    icon = "✅" if status == "ok" else "⚠️" if status == "partial" else "❌"
    logger.info("─" * 60)
    logger.info(
        "%s پایان pipeline — run_id=%s status=%s duration=%s",
        icon, run_id, status, duration_str,
    )
    logger.info("─" * 60)


def log_report_start(
    logger: logging.Logger,
    session: str,
    shamsi_date: str,
) -> None:
    """لاگ شروع تولید گزارش مدیریتی."""
    session_fa = "صبحگاهی" if session == "morning" else "عصرگاهی"
    logger.info("╔" + "═" * 58 + "╗")
    logger.info("║  📊 شروع تولید گزارش %s — %s", session_fa, shamsi_date)
    logger.info("╚" + "═" * 58 + "╝")


def log_report_end(
    logger: logging.Logger,
    session: str,
    success: bool,
    pdf_path: str = "",
    docx_path: str = "",
) -> None:
    """لاگ پایان تولید گزارش مدیریتی."""
    session_fa = "صبحگاهی" if session == "morning" else "عصرگاهی"
    if success:
        logger.info("✅ گزارش %s با موفقیت تولید شد", session_fa)
        if pdf_path:
            logger.info("   📄 PDF:  %s", pdf_path)
        if docx_path:
            logger.info("   📝 Word: %s", docx_path)
    else:
        logger.error("❌ تولید گزارش %s با خطا مواجه شد", session_fa)


# ══════════════════════════════════════════════════════════════════════════════
#  __all__
# ══════════════════════════════════════════════════════════════════════════════

__all__ = [
    # فرمترها
    "TehranFormatter",
    "UTCFileFormatter",
    "ReportFormatter",
    # هندلر
    "SafeRotatingFileHandler",
    # توابع اصلی
    "setup_logging",
    "setup_report_logging",
    "redact",
    # کمکی
    "reset_logging_for_tests",
    "get_log_summary",
    # لاگ رویداد
    "log_pipeline_start",
    "log_pipeline_end",
    "log_report_start",
    "log_report_end",
]
