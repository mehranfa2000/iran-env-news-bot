"""
src/usage.py
═══════════════════════════════════════════════════════════════════════════════
 سامانه پایش هوشمند رسانه‌ای — سازمان حفاظت محیط زیست ایران
 نسخه ۵.۱.۰ — آذر ۱۴۰۵

 مشکلات نسخه‌های قبلی:
   ❌ SDK منسوخ google-generativeai برای خواندن usage_metadata
   ❌ singleton با threading ناامن
   ❌ فقط ۱۳ counter — کافی نبود
   ❌ هیچ تفکیکی بین مصرف pipeline و گزارش مدیریتی نبود
   ❌ تاریخ bucket بر اساس UTC بود نه تهران
   ❌ report_lines فقط برای تلگرام/بله بود — برای گزارش PDF نبود
   ❌ هیچ مکانیزم reset روزانه خودکار نبود

 راه‌حل نسخه ۵.۱:
   ✅ سازگار با google-genai>=3.9.0 (GenerateContentResponse جدید)
   ✅ thread-safe با threading.Lock
   ✅ تفکیک مصرف: pipeline / report_morning / report_evening
   ✅ bucket روزانه بر اساس تاریخ تهران
   ✅ تخمین هزینه دقیق‌تر
   ✅ خروجی برای تلگرام، گزارش PDF، و healthcheck
   ✅ atomic write برای جلوگیری از corruption
   ✅ پاکسازی خودکار داده‌های قدیمی

═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  ثابت‌های محلی
# ══════════════════════════════════════════════════════════════════════════════

# نوع فراخوانی AI — برای تفکیک مصرف
AI_CALL_ANALYSIS  = "analysis"       # تحلیل بحران خبر (pipeline)
AI_CALL_SUMMARY   = "summary"        # خلاصه‌سازی خبر (pipeline)
AI_CALL_REPORT    = "report"         # گزارش مدیریتی (report_runner)
AI_CALL_SENTIMENT = "sentiment"      # تحلیل احساسات (pipeline)

_VALID_CALL_TYPES = frozenset({
    AI_CALL_ANALYSIS,
    AI_CALL_SUMMARY,
    AI_CALL_REPORT,
    AI_CALL_SENTIMENT,
})


# ══════════════════════════════════════════════════════════════════════════════
#  ساختار داده bucket روزانه
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class DailyBucket:
    """
    آمار مصرف AI در یک روز شمسی (به وقت تهران).
    هر روز یک bucket جداگانه در usage.json ذخیره می‌شود.
    """
    date_shamsi: str                   # مثال: "1403/09/15"
    date_utc:    str = ""              # مثال: "2024-12-05"

    # ── تعداد فراخوانی بر اساس نوع ───────────────────────────────────────────
    calls_analysis:  int = 0           # تحلیل بحران
    calls_summary:   int = 0           # خلاصه‌سازی
    calls_report:    int = 0           # گزارش مدیریتی
    calls_sentiment: int = 0           # تحلیل احساسات
    calls_total:     int = 0           # مجموع کل
    calls_failed:    int = 0           # شکست‌خورده

    # ── توکن‌ها ────────────────────────────────────────────────────────────────
    tokens_in:    int = 0              # توکن ورودی (prompt)
    tokens_out:   int = 0              # توکن خروجی (completion)
    tokens_total: int = 0             # مجموع

    # ── هزینه تخمینی (دلار) ───────────────────────────────────────────────────
    cost_usd: float = 0.0

    # ── خطاها ─────────────────────────────────────────────────────────────────
    quota_exceeded_count: int = 0      # تعداد دفعات خطای سهمیه
    rate_limit_count:     int = 0      # تعداد دفعات rate limit (429)
    error_count:          int = 0      # خطاهای دیگر

    # ── زمان اولین و آخرین فراخوانی ─────────────────────────────────────────
    first_call_utc: str = ""
    last_call_utc:  str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "DailyBucket":
        # فیلدهای ناشناخته را نادیده می‌گیریم (backward compatibility)
        known = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        filtered = {k: v for k, v in d.items() if k in known}
        return cls(**filtered)

    @property
    def calls_pipeline(self) -> int:
        """فراخوانی‌های pipeline اصلی (غیر از گزارش)."""
        return self.calls_analysis + self.calls_summary + self.calls_sentiment

    def __repr__(self) -> str:
        return (
            f"<DailyBucket {self.date_shamsi} "
            f"calls={self.calls_total} "
            f"tokens={self.tokens_total} "
            f"cost=${self.cost_usd:.4f}>"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  UsageTracker — کلاس اصلی
# ══════════════════════════════════════════════════════════════════════════════

class UsageTracker:
    """
    ردیاب مصرف AI — thread-safe singleton.

    مسئولیت‌ها:
      ۱. ثبت هر فراخوانی Gemini با جزئیات توکن و هزینه
      ۲. نگهداری bucket روزانه (بر اساس تاریخ تهران)
      ۳. بررسی سهمیه روزانه (AI_MAX_PER_DAY)
      ۴. تولید گزارش مصرف برای تلگرام، PDF، healthcheck
      ۵. ذخیره atomic در usage.json
      ۶. پاکسازی داده‌های قدیمی (USAGE_RETENTION_DAYS)
    """

    def __init__(self, usage_path: Optional[Path] = None) -> None:
        self._lock = threading.Lock()
        self._usage_path = usage_path or self._default_path()
        self._buckets: dict[str, DailyBucket] = {}
        self._loaded = False

    # ── مسیر پیش‌فرض ──────────────────────────────────────────────────────────

    @staticmethod
    def _default_path() -> Path:
        try:
            from src.config import USAGE_PATH
            return USAGE_PATH
        except ImportError:
            return Path(__file__).resolve().parent.parent / "data" / "usage.json"

    # ── بارگذاری و ذخیره ──────────────────────────────────────────────────────

    def _load(self) -> None:
        """بارگذاری داده‌ها از فایل (فقط یک بار)."""
        if self._loaded:
            return
        self._loaded = True

        if not self._usage_path.exists():
            logger.debug("usage.json وجود ندارد — از صفر شروع می‌شود.")
            return

        try:
            with open(self._usage_path, encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict) and "buckets" in raw:
                for date_key, bucket_data in raw["buckets"].items():
                    try:
                        self._buckets[date_key] = DailyBucket.from_dict(
                            bucket_data
                        )
                    except Exception as exc:
                        logger.warning(
                            "usage: bucket '%s' خراب است، نادیده گرفته شد: %s",
                            date_key, exc,
                        )
            logger.debug(
                "usage: %d bucket بارگذاری شد از %s",
                len(self._buckets), self._usage_path,
            )
        except (json.JSONDecodeError, OSError) as exc:
            logger.error("usage: خطا در بارگذاری %s: %s", self._usage_path, exc)

    def _save(self) -> None:
        """ذخیره atomic در usage.json."""
        try:
            self._usage_path.parent.mkdir(parents=True, exist_ok=True)

            payload: dict[str, Any] = {
                "schema_version": "5.1",
                "last_updated_utc": datetime.now(timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "buckets": {
                    k: v.to_dict() for k, v in self._buckets.items()
                },
            }

            # atomic write: نوشتن در tmp سپس rename
            tmp_fd, tmp_path = tempfile.mkstemp(
                dir=self._usage_path.parent,
                prefix=".usage_tmp_",
                suffix=".json",
            )
            try:
                with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_path, self._usage_path)
            except Exception:
                # پاک کردن tmp در صورت خطا
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise

        except Exception as exc:
            logger.error("usage: خطا در ذخیره: %s", exc)

    # ── کمک‌کننده‌های تاریخ ───────────────────────────────────────────────────

    @staticmethod
    def _today_shamsi() -> str:
        """تاریخ شمسی امروز به وقت تهران."""
        try:
            from src.utils import now_shamsi
            return now_shamsi()
        except ImportError:
            # fallback بدون jdatetime
            return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    @staticmethod
    def _today_utc() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    @staticmethod
    def _now_utc_iso() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # ── bucket جاری ───────────────────────────────────────────────────────────

    def _get_today_bucket(self) -> DailyBucket:
        """
        دریافت bucket امروز (ساخت اگر نبود).
        باید در داخل lock صدا زده شود.
        """
        self._load()
        today = self._today_shamsi()
        if today not in self._buckets:
            self._buckets[today] = DailyBucket(
                date_shamsi=today,
                date_utc=self._today_utc(),
            )
        return self._buckets[today]

    # ── API اصلی: ثبت فراخوانی ────────────────────────────────────────────────

    def record_call(
        self,
        call_type: str,
        tokens_in: int = 0,
        tokens_out: int = 0,
        success: bool = True,
        error_type: str = "",
    ) -> None:
        """
        ثبت یک فراخوانی AI.

        Args:
            call_type:  نوع فراخوانی (AI_CALL_* ثابت‌ها)
            tokens_in:  تعداد توکن ورودی
            tokens_out: تعداد توکن خروجی
            success:    آیا فراخوانی موفق بود؟
            error_type: نوع خطا: "quota" | "rate_limit" | "other" | ""
        """
        if call_type not in _VALID_CALL_TYPES:
            logger.warning("record_call: call_type نامعتبر '%s'", call_type)
            call_type = AI_CALL_ANALYSIS

        with self._lock:
            bucket = self._get_today_bucket()

            # شمارش نوع فراخوانی
            if call_type == AI_CALL_ANALYSIS:
                bucket.calls_analysis += 1
            elif call_type == AI_CALL_SUMMARY:
                bucket.calls_summary += 1
            elif call_type == AI_CALL_REPORT:
                bucket.calls_report += 1
            elif call_type == AI_CALL_SENTIMENT:
                bucket.calls_sentiment += 1

            bucket.calls_total += 1

            if not success:
                bucket.calls_failed += 1

            # ثبت توکن‌ها (فقط برای فراخوانی‌های موفق)
            if success and (tokens_in > 0 or tokens_out > 0):
                bucket.tokens_in    += max(0, tokens_in)
                bucket.tokens_out   += max(0, tokens_out)
                bucket.tokens_total += max(0, tokens_in) + max(0, tokens_out)
                bucket.cost_usd     += self._estimate_cost(tokens_in, tokens_out)

            # ثبت نوع خطا
            if error_type == "quota":
                bucket.quota_exceeded_count += 1
            elif error_type == "rate_limit":
                bucket.rate_limit_count += 1
            elif error_type == "other":
                bucket.error_count += 1

            # زمان اولین و آخرین فراخوانی
            now_iso = self._now_utc_iso()
            if not bucket.first_call_utc:
                bucket.first_call_utc = now_iso
            bucket.last_call_utc = now_iso

            self._save()

        logger.debug(
            "usage.record_call: type=%s tokens=%d+%d success=%s",
            call_type, tokens_in, tokens_out, success,
        )

    def record_ai_response(
        self,
        response: Any,
        call_type: str = AI_CALL_ANALYSIS,
    ) -> tuple[int, int]:
        """
        ثبت پاسخ Gemini و استخراج اطلاعات توکن.

        سازگار با google-genai>=3.9.0:
          response.usage_metadata.prompt_token_count
          response.usage_metadata.candidates_token_count

        Args:
            response:  شیء پاسخ از client.models.generate_content()
            call_type: نوع فراخوانی

        Returns:
            (tokens_in, tokens_out)
        """
        tokens_in  = 0
        tokens_out = 0

        try:
            # ── google-genai>=3.9.0 ───────────────────────────────────────────
            if hasattr(response, "usage_metadata") and response.usage_metadata:
                meta = response.usage_metadata
                tokens_in  = getattr(meta, "prompt_token_count",     0) or 0
                tokens_out = getattr(meta, "candidates_token_count", 0) or 0

                # برخی نسخه‌ها total_token_count دارند
                if tokens_in == 0 and tokens_out == 0:
                    total = getattr(meta, "total_token_count", 0) or 0
                    # تقسیم ۷۰/۳۰ برای تخمین
                    tokens_in  = int(total * 0.7)
                    tokens_out = int(total * 0.3)

        except Exception as exc:
            logger.debug("record_ai_response: خطا در خواندن usage_metadata: %s", exc)

        self.record_call(
            call_type=call_type,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            success=True,
        )

        return tokens_in, tokens_out

    def record_error(
        self,
        call_type: str = AI_CALL_ANALYSIS,
        error_type: str = "other",
    ) -> None:
        """
        ثبت یک فراخوانی ناموفق.

        Args:
            call_type:  نوع فراخوانی
            error_type: "quota" | "rate_limit" | "other"
        """
        self.record_call(
            call_type=call_type,
            tokens_in=0,
            tokens_out=0,
            success=False,
            error_type=error_type,
        )

    # ── بررسی سهمیه ───────────────────────────────────────────────────────────

    def can_call(self, call_type: str = AI_CALL_ANALYSIS) -> bool:
        """
        آیا هنوز می‌توان فراخوانی AI انجام داد؟

        برای pipeline: سهمیه AI_MAX_PER_DAY را بررسی می‌کند
        برای گزارش: سهمیه جداگانه دارد

        Args:
            call_type: نوع فراخوانی

        Returns:
            True اگر سهمیه باقی مانده باشد
        """
        with self._lock:
            bucket = self._get_today_bucket()

        try:
            from src.config import AI_MAX_PER_DAY, AI_REPORT_MAX_TOKENS
        except ImportError:
            AI_MAX_PER_DAY = 20

        if call_type == AI_CALL_REPORT:
            # گزارش‌ها سهمیه مجزا دارند — حداکثر ۴ گزارش در روز
            report_max = int(os.environ.get("AI_REPORT_MAX_PER_DAY", "4"))
            remaining = report_max - bucket.calls_report
        else:
            # pipeline — سهمیه اصلی
            remaining = AI_MAX_PER_DAY - bucket.calls_pipeline

        if remaining <= 0:
            logger.warning(
                "usage: سهمیه روزانه تمام شده — call_type=%s used=%d",
                call_type, bucket.calls_total,
            )
            return False
        return True

    def remaining_quota(self) -> int:
        """
        سهمیه باقی‌مانده برای pipeline امروز.

        Returns:
            عدد صحیح — اگر منفی بود ۰ برمی‌گرداند
        """
        try:
            from src.config import AI_MAX_PER_DAY
        except ImportError:
            AI_MAX_PER_DAY = 20

        with self._lock:
            bucket = self._get_today_bucket()

        return max(0, AI_MAX_PER_DAY - bucket.calls_pipeline)

    # ── آمار روزانه ───────────────────────────────────────────────────────────

    def today_stats(self) -> DailyBucket:
        """
        آمار امروز (کپی — thread-safe).

        Returns:
            DailyBucket با داده‌های امروز
        """
        with self._lock:
            bucket = self._get_today_bucket()
            # کپی برای جلوگیری از race condition
            return DailyBucket.from_dict(bucket.to_dict())

    def get_bucket(self, date_shamsi: str) -> Optional[DailyBucket]:
        """
        دریافت bucket یک روز مشخص.

        Args:
            date_shamsi: "1403/09/15"

        Returns:
            DailyBucket یا None
        """
        with self._lock:
            self._load()
            bucket = self._buckets.get(date_shamsi)
            if bucket:
                return DailyBucket.from_dict(bucket.to_dict())
        return None

    def last_n_days(self, n: int = 7) -> list[DailyBucket]:
        """
        آمار n روز اخیر.

        Args:
            n: تعداد روز

        Returns:
            لیست DailyBucket مرتب از جدیدترین به قدیمی‌ترین
        """
        with self._lock:
            self._load()
            # مرتب‌سازی bucket ها از جدید به قدیم
            sorted_buckets = sorted(
                self._buckets.values(),
                key=lambda b: b.date_shamsi,
                reverse=True,
            )
            return [
                DailyBucket.from_dict(b.to_dict())
                for b in sorted_buckets[:n]
            ]

    # ── تخمین هزینه ───────────────────────────────────────────────────────────

    @staticmethod
    def _estimate_cost(tokens_in: int, tokens_out: int) -> float:
        """
        تخمین هزینه یک فراخوانی (دلار).
        بر اساس قیمت Gemini 2.0 Flash در آذر ۱۴۰۵.

        Args:
            tokens_in:  توکن ورودی
            tokens_out: توکن خروجی

        Returns:
            هزینه تخمینی به دلار
        """
        try:
            from src.config import GEMINI_PRICE_IN_PER_M, GEMINI_PRICE_OUT_PER_M
            price_in  = GEMINI_PRICE_IN_PER_M
            price_out = GEMINI_PRICE_OUT_PER_M
        except ImportError:
            price_in  = 0.10   # دلار در میلیون توکن
            price_out = 0.40

        cost = (
            (tokens_in  / 1_000_000) * price_in +
            (tokens_out / 1_000_000) * price_out
        )
        return round(cost, 8)

    def total_cost_today(self) -> float:
        """هزینه کل امروز (دلار)."""
        return self.today_stats().cost_usd

    def total_cost_period(self, days: int = 30) -> float:
        """
        هزینه کل در n روز گذشته (دلار).

        Args:
            days: تعداد روز

        Returns:
            مجموع هزینه به دلار
        """
        return sum(b.cost_usd for b in self.last_n_days(days))

    # ── گزارش‌های متنی ────────────────────────────────────────────────────────

    def report_lines_telegram(self) -> list[str]:
        """
        گزارش مصرف برای ارسال به تلگرام/بله (HTML).

        Returns:
            لیست رشته‌های HTML — هر رشته یک خط
        """
        bucket = self.today_stats()
        remaining = self.remaining_quota()

        lines = [
            "📊 <b>آمار مصرف هوش مصنوعی — امروز</b>",
            "",
            f"🔢 <b>فراخوانی‌ها:</b>",
            f"  • تحلیل بحران: {bucket.calls_analysis}",
            f"  • خلاصه‌سازی:  {bucket.calls_summary}",
            f"  • احساسات:     {bucket.calls_sentiment}",
            f"  • گزارش:       {bucket.calls_report}",
            f"  • <b>مجموع:</b> {bucket.calls_total}",
            f"  • شکست:       {bucket.calls_failed}",
            "",
            f"🎯 <b>توکن‌ها:</b>",
            f"  • ورودی:   {bucket.tokens_in:,}",
            f"  • خروجی:  {bucket.tokens_out:,}",
            f"  • مجموع:  {bucket.tokens_total:,}",
            "",
            f"💰 <b>هزینه تخمینی:</b> ${bucket.cost_usd:.4f}",
            "",
            f"🔋 <b>سهمیه باقی‌مانده:</b> {remaining} فراخوانی",
        ]

        if bucket.quota_exceeded_count > 0:
            lines.append(
                f"⚠️ خطای سهمیه: {bucket.quota_exceeded_count} بار"
            )
        if bucket.rate_limit_count > 0:
            lines.append(
                f"⚠️ محدودیت نرخ: {bucket.rate_limit_count} بار"
            )

        return lines

    def report_text_telegram(self) -> str:
        """
        گزارش مصرف به صورت رشته آماده برای ارسال به تلگرام.

        Returns:
            رشته HTML
        """
        return "\n".join(self.report_lines_telegram())

    def report_dict_for_pdf(self) -> dict[str, Any]:
        """
        گزارش مصرف برای درج در گزارش مدیریتی PDF/Word.

        Returns:
            دیکشنری با کلیدهای فارسی برای قالب‌بندی
        """
        bucket = self.today_stats()
        last_7 = self.last_n_days(7)

        return {
            "امروز": {
                "مجموع فراخوانی":    bucket.calls_total,
                "تحلیل بحران":       bucket.calls_analysis,
                "خلاصه‌سازی":        bucket.calls_summary,
                "گزارش مدیریتی":    bucket.calls_report,
                "تحلیل احساسات":    bucket.calls_sentiment,
                "فراخوانی موفق":    bucket.calls_total - bucket.calls_failed,
                "فراخوانی ناموفق":  bucket.calls_failed,
                "توکن ورودی":       bucket.tokens_in,
                "توکن خروجی":       bucket.tokens_out,
                "مجموع توکن":       bucket.tokens_total,
                "هزینه (دلار)":     f"${bucket.cost_usd:.4f}",
                "سهمیه باقی‌مانده": self.remaining_quota(),
            },
            "هفت_روز": {
                "مجموع فراخوانی": sum(b.calls_total for b in last_7),
                "مجموع توکن":     sum(b.tokens_total for b in last_7),
                "هزینه (دلار)":   f"${sum(b.cost_usd for b in last_7):.4f}",
            },
        }

    def report_dict_for_healthcheck(self) -> dict[str, Any]:
        """
        گزارش مصرف برای healthcheck.

        Returns:
            دیکشنری با کلیدهای انگلیسی
        """
        bucket = self.today_stats()
        return {
            "calls_total":        bucket.calls_total,
            "calls_pipeline":     bucket.calls_pipeline,
            "calls_report":       bucket.calls_report,
            "calls_failed":       bucket.calls_failed,
            "tokens_total":       bucket.tokens_total,
            "cost_usd":           round(bucket.cost_usd, 6),
            "quota_remaining":    self.remaining_quota(),
            "quota_exceeded":     bucket.quota_exceeded_count,
            "rate_limit_count":   bucket.rate_limit_count,
        }

    # ── پاکسازی ───────────────────────────────────────────────────────────────

    def prune_old_buckets(self, retention_days: Optional[int] = None) -> int:
        """
        پاک کردن bucket های قدیمی‌تر از retention_days.

        Args:
            retention_days: تعداد روز نگهداری (پیش‌فرض از config)

        Returns:
            تعداد bucket های پاک‌شده
        """
        if retention_days is None:
            try:
                from src.config import USAGE_RETENTION_DAYS
                retention_days = USAGE_RETENTION_DAYS
            except ImportError:
                retention_days = 90

        with self._lock:
            self._load()

            cutoff_days_ago = retention_days
            now_utc = datetime.now(timezone.utc)

            keys_to_remove = []
            for key, bucket in self._buckets.items():
                # تبدیل date_utc به datetime برای مقایسه
                if bucket.date_utc:
                    try:
                        bucket_dt = datetime.strptime(
                            bucket.date_utc, "%Y-%m-%d"
                        ).replace(tzinfo=timezone.utc)
                        age_days = (now_utc - bucket_dt).days
                        if age_days > cutoff_days_ago:
                            keys_to_remove.append(key)
                    except ValueError:
                        pass

            for key in keys_to_remove:
                del self._buckets[key]

            if keys_to_remove:
                self._save()
                logger.info(
                    "usage: %d bucket قدیمی پاک شد.", len(keys_to_remove)
                )

        return len(keys_to_remove)

    def reset_today_for_tests(self) -> None:
        """
        بازنشانی bucket امروز — فقط برای تست.
        در production استفاده نکنید.
        """
        with self._lock:
            today = self._today_shamsi()
            if today in self._buckets:
                del self._buckets[today]
            self._save()
        logger.warning("usage: bucket امروز بازنشانی شد (فقط برای تست).")

    # ── خلاصه متنی برای لاگ ───────────────────────────────────────────────────

    def summary_line(self) -> str:
        """
        یک خط خلاصه برای لاگ pipeline.

        Returns:
            "AI امروز: ۸ فراخوانی | ۱۲,۳۴۵ توکن | سهمیه باقی: ۱۲"
        """
        bucket    = self.today_stats()
        remaining = self.remaining_quota()
        return (
            f"AI امروز: {bucket.calls_total} فراخوانی | "
            f"{bucket.tokens_total:,} توکن | "
            f"سهمیه باقی: {remaining}"
        )

    def __repr__(self) -> str:
        bucket = self.today_stats()
        return (
            f"<UsageTracker today={bucket.date_shamsi} "
            f"calls={bucket.calls_total} "
            f"quota_left={self.remaining_quota()}>"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Singleton — یک نمونه برای کل پروژه
# ══════════════════════════════════════════════════════════════════════════════

_tracker_instance: Optional[UsageTracker] = None
_tracker_lock = threading.Lock()


def tracker(usage_path: Optional[Path] = None) -> UsageTracker:
    """
    دریافت نمونه singleton از UsageTracker.

    استفاده:
        from src.usage import tracker
        t = tracker()
        t.record_call(AI_CALL_ANALYSIS, tokens_in=100, tokens_out=50)

    Args:
        usage_path: مسیر فایل (فقط برای اولین فراخوانی اثر دارد)

    Returns:
        UsageTracker singleton
    """
    global _tracker_instance

    if _tracker_instance is None:
        with _tracker_lock:
            if _tracker_instance is None:
                _tracker_instance = UsageTracker(usage_path)
                logger.debug("UsageTracker singleton ایجاد شد.")

    return _tracker_instance


def reset_tracker_for_tests(usage_path: Optional[Path] = None) -> UsageTracker:
    """
    بازنشانی کامل singleton — فقط برای تست.

    Returns:
        نمونه جدید UsageTracker
    """
    global _tracker_instance
    with _tracker_lock:
        _tracker_instance = UsageTracker(usage_path)
    return _tracker_instance


# ══════════════════════════════════════════════════════════════════════════════
#  توابع میان‌بر (برای راحتی استفاده در سایر ماژول‌ها)
# ══════════════════════════════════════════════════════════════════════════════

def record_analysis(
    response: Any,
    success: bool = True,
) -> tuple[int, int]:
    """
    میان‌بر: ثبت تحلیل بحران از پاسخ Gemini.

    Args:
        response: پاسخ client.models.generate_content()
        success:  آیا موفق بود؟

    Returns:
        (tokens_in, tokens_out)
    """
    if not success:
        tracker().record_error(AI_CALL_ANALYSIS, "other")
        return 0, 0
    return tracker().record_ai_response(response, AI_CALL_ANALYSIS)


def record_summary(
    response: Any,
    success: bool = True,
) -> tuple[int, int]:
    """
    میان‌بر: ثبت خلاصه‌سازی از پاسخ Gemini.

    Args:
        response: پاسخ client.models.generate_content()
        success:  آیا موفق بود؟

    Returns:
        (tokens_in, tokens_out)
    """
    if not success:
        tracker().record_error(AI_CALL_SUMMARY, "other")
        return 0, 0
    return tracker().record_ai_response(response, AI_CALL_SUMMARY)


def record_report(
    response: Any,
    success: bool = True,
) -> tuple[int, int]:
    """
    میان‌بر: ثبت تولید گزارش مدیریتی از پاسخ Gemini.

    Args:
        response: پاسخ client.models.generate_content()
        success:  آیا موفق بود؟

    Returns:
        (tokens_in, tokens_out)
    """
    if not success:
        tracker().record_error(AI_CALL_REPORT, "other")
        return 0, 0
    return tracker().record_ai_response(response, AI_CALL_REPORT)


def record_sentiment(
    response: Any,
    success: bool = True,
) -> tuple[int, int]:
    """
    میان‌بر: ثبت تحلیل احساسات از پاسخ Gemini.

    Returns:
        (tokens_in, tokens_out)
    """
    if not success:
        tracker().record_error(AI_CALL_SENTIMENT, "other")
        return 0, 0
    return tracker().record_ai_response(response, AI_CALL_SENTIMENT)


def can_use_ai(call_type: str = AI_CALL_ANALYSIS) -> bool:
    """
    میان‌بر: آیا می‌توان از AI استفاده کرد؟

    Args:
        call_type: نوع فراخوانی

    Returns:
        True اگر سهمیه باقی داشته باشد
    """
    return tracker().can_call(call_type)


def ai_quota_remaining() -> int:
    """
    میان‌بر: سهمیه باقی‌مانده pipeline.

    Returns:
        تعداد فراخوانی باقی‌مانده
    """
    return tracker().remaining_quota()


# ══════════════════════════════════════════════════════════════════════════════
#  __all__
# ══════════════════════════════════════════════════════════════════════════════

__all__ = [
    # کلاس‌ها
    "DailyBucket",
    "UsageTracker",
    # Singleton
    "tracker",
    "reset_tracker_for_tests",
    # ثابت‌های نوع فراخوانی
    "AI_CALL_ANALYSIS",
    "AI_CALL_SUMMARY",
    "AI_CALL_REPORT",
    "AI_CALL_SENTIMENT",
    # توابع میان‌بر
    "record_analysis",
    "record_summary",
    "record_report",
    "record_sentiment",
    "can_use_ai",
    "ai_quota_remaining",
]
