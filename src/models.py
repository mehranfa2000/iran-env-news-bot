"""
src/models.py
═══════════════════════════════════════════════════════════════════════════════
 سامانه پایش هوشمند اخبار محیط‌زیست ایران — نسخه ۵.۰
 تعریف یکپارچه تمام ساختارهای داده (Single Source of Truth for Models)

 مشکل قبلی:
   - NewsItem در ۳ فایل جداگانه تعریف شده بود (storage.py, agent.py, main.py)
   - RawArticle فقط در collector.py بود
   - RunStats در agent.py با فرمت متفاوت از main.py بود
   - FilterResult فقط در filter.py بود
   - HealthEvent فقط در source_health.py بود

 راه‌حل نسخه ۵:
   - همه اینجا تعریف می‌شوند
   - همه از جنس dataclass با متدهای to_dict / from_dict
   - همه timezone-aware (UTC)
   - همه دارای validation داخلی

 آذر ۱۴۰۵
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  ابزارهای کمکی داخلی
# ══════════════════════════════════════════════════════════════════════════════

def _utcnow() -> datetime:
    """زمان فعلی UTC با timezone-aware."""
    return datetime.now(tz=timezone.utc)


def _parse_dt(value: Any) -> Optional[datetime]:
    """
    تبدیل رشته ISO 8601 به datetime timezone-aware.
    اگر مقدار None یا نامعتبر بود، None برمی‌گرداند.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        # اگر naive بود، UTC فرض می‌کنیم
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
        # فرمت‌های رایج ISO 8601
        for fmt in (
            "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%S.%f%z",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S.%fZ",
            "%Y-%m-%d %H:%M:%S%z",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
        ):
            try:
                dt = datetime.strptime(value, fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except ValueError:
                continue
        logger.debug("_parse_dt: نمی‌توان '%s' را تجزیه کرد.", value)
        return None
    return None


def _dt_to_str(dt: Optional[datetime]) -> Optional[str]:
    """تبدیل datetime به رشته ISO 8601 با پسوند Z."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# ══════════════════════════════════════════════════════════════════════════════
#  Enums
# ══════════════════════════════════════════════════════════════════════════════

class RunStatus(str, Enum):
    """وضعیت اجرای pipeline اصلی."""
    OK        = "ok"
    PARTIAL   = "partial"   # بعضی مراحل با خطا مواجه شدند
    FAILED    = "failed"
    SKIPPED   = "skipped"   # مثلاً وقتی봇 pause است


class AnalysisStatus(str, Enum):
    """وضعیت تحلیل هوش مصنوعی برای یک خبر."""
    PENDING  = "pending"
    DONE     = "done"
    SKIPPED  = "skipped"   # به علت سهمیه یا عدم نیاز
    FAILED   = "failed"


class HealthEventType(str, Enum):
    """نوع رویداد سلامت منابع RSS."""
    DISABLED  = "disabled"
    RECOVERED = "recovered"
    DEGRADED  = "degraded"


# ══════════════════════════════════════════════════════════════════════════════
#  RawArticle — خروجی مستقیم collector، قبل از فیلتر
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class RawArticle:
    """
    خبر خام دریافت‌شده از RSS — قبل از فیلتر و ذخیره.
    uid = sha256(link)[:16] — شناسه یکتا برای جلوگیری از تکرار.
    """
    link: str
    title: str
    source_name: str
    source_url: str

    # فیلدهای اختیاری
    summary: str = ""
    published_dt: Optional[datetime] = None   # timezone-aware UTC
    image_url: str = ""
    language: str = "fa"
    feed_dedicated: bool = False
    feed_weight_boost: float = 1.0

    # محاسبه‌شده
    uid: str = field(default="", init=False)

    def __post_init__(self) -> None:
        # uid را از روی لینک می‌سازیم
        self.uid = hashlib.sha256(
            self.link.encode("utf-8", errors="replace")
        ).hexdigest()[:16]

        # اگر published_dt ندارد، زمان حال را می‌گذاریم
        if self.published_dt is None:
            self.published_dt = _utcnow()
        elif self.published_dt.tzinfo is None:
            self.published_dt = self.published_dt.replace(tzinfo=timezone.utc)

    # ── سریال‌سازی ──────────────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid":              self.uid,
            "link":             self.link,
            "title":            self.title,
            "summary":          self.summary,
            "source_name":      self.source_name,
            "source_url":       self.source_url,
            "published_utc":    _dt_to_str(self.published_dt),
            "image_url":        self.image_url,
            "language":         self.language,
            "feed_dedicated":   self.feed_dedicated,
            "feed_weight_boost": self.feed_weight_boost,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RawArticle":
        obj = cls(
            link=d.get("link", ""),
            title=d.get("title", ""),
            source_name=d.get("source_name", ""),
            source_url=d.get("source_url", ""),
            summary=d.get("summary", ""),
            published_dt=_parse_dt(d.get("published_utc")),
            image_url=d.get("image_url", ""),
            language=d.get("language", "fa"),
            feed_dedicated=bool(d.get("feed_dedicated", False)),
            feed_weight_boost=float(d.get("feed_weight_boost", 1.0)),
        )
        return obj

    def __repr__(self) -> str:
        pub = _dt_to_str(self.published_dt) or "?"
        return f"<RawArticle uid={self.uid} source={self.source_name!r} pub={pub}>"


# ══════════════════════════════════════════════════════════════════════════════
#  FilterResult — خروجی فیلتر، پیش از تبدیل به NewsItem
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class FilterResult:
    """
    نتیجه فیلتر یک RawArticle.
    اگر passed=False بود، article وارد pipeline نمی‌شود.
    """
    article:        RawArticle
    passed:         bool
    score:          float = 0.0
    category:       str   = "policy"       # کلید CategoryConfig.key
    matched_keywords: list[str] = field(default_factory=list)
    is_critical:    bool  = False
    reject_reason:  str   = ""             # فقط اگر passed=False

    def to_dict(self) -> dict[str, Any]:
        return {
            "uid":              self.article.uid,
            "passed":           self.passed,
            "score":            round(self.score, 3),
            "category":         self.category,
            "matched_keywords": self.matched_keywords,
            "is_critical":      self.is_critical,
            "reject_reason":    self.reject_reason,
        }

    def __repr__(self) -> str:
        status = "✅" if self.passed else f"❌({self.reject_reason})"
        return (
            f"<FilterResult {status} uid={self.article.uid} "
            f"score={self.score:.2f} cat={self.category}>"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  NewsItem — خبر نهایی ذخیره‌شده در news.json / SQLite
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class NewsItem:
    """
    خبر کامل پس از فیلتر، تحلیل و ذخیره.
    این تنها تعریف NewsItem در کل پروژه است.

    تغییرات نسبت به نسخه قبلی:
      - همه datetime ها timezone-aware UTC
      - analysis_status از Enum استفاده می‌کند
      - فیلدهای crisis به‌صورت یکپارچه
      - متد category_label و category_emoji از config می‌خوانند
    """
    # ── شناسه‌ها ─────────────────────────────────────────────────────────────
    uid:            str               # sha256(link)[:16]
    link:           str

    # ── محتوا ────────────────────────────────────────────────────────────────
    title:          str
    summary:        str = ""
    ai_summary:     str = ""          # خلاصه تولیدشده توسط Gemini

    # ── منبع ─────────────────────────────────────────────────────────────────
    source_name:    str = ""
    source_url:     str = ""
    image_url:      str = ""
    language:       str = "fa"

    # ── زمان ─────────────────────────────────────────────────────────────────
    published_dt:   Optional[datetime] = None   # UTC timezone-aware
    collected_dt:   Optional[datetime] = None   # UTC — زمان جمع‌آوری
    sent_dt:        Optional[datetime] = None   # UTC — زمان ارسال به کانال

    # تاریخ شمسی (رشته) — محاسبه‌شده از published_dt
    shamsi_date:    str = ""

    # ── دسته‌بندی و امتیاز ───────────────────────────────────────────────────
    category:       str   = "policy"  # کلید CategoryConfig.key
    score:          float = 0.0
    is_critical:    bool  = False
    matched_keywords: list[str] = field(default_factory=list)

    # ── تحلیل هوش مصنوعی ─────────────────────────────────────────────────────
    analysis_status: str = AnalysisStatus.PENDING.value

    # فیلدهای تحلیل بحران (فقط برای is_critical=True)
    crisis_severity:    str = ""   # low / medium / high / critical
    crisis_region:      str = ""   # منطقه جغرافیایی
    crisis_impact:      str = ""   # توضیح تأثیر
    crisis_causes:      str = ""   # علل احتمالی
    crisis_solutions:   str = ""   # راهکارها
    crisis_urgency:     str = ""   # فوریت اقدام
    crisis_references:  str = ""   # منابع مرتبط
    crisis_confidence:  float = 0.0  # اطمینان مدل (0-1)

    # ── وضعیت ارسال ──────────────────────────────────────────────────────────
    sent_telegram:  bool = False
    sent_bale:      bool = False

    # ── پرچم‌ها ───────────────────────────────────────────────────────────────
    is_duplicate:   bool = False
    feed_dedicated: bool = False

    # ── post-init ────────────────────────────────────────────────────────────

    def __post_init__(self) -> None:
        # اطمینان از timezone-aware بودن datetime ها
        for attr in ("published_dt", "collected_dt", "sent_dt"):
            dt = getattr(self, attr)
            if isinstance(dt, datetime) and dt.tzinfo is None:
                setattr(self, attr, dt.replace(tzinfo=timezone.utc))

        # اگر collected_dt نداریم، زمان حال می‌گذاریم
        if self.collected_dt is None:
            self.collected_dt = _utcnow()

        # اگر shamsi_date خالی است، محاسبه می‌کنیم
        if not self.shamsi_date and self.published_dt:
            self.shamsi_date = _to_shamsi(self.published_dt)

        # اعتبارسنجی analysis_status
        valid_statuses = {s.value for s in AnalysisStatus}
        if self.analysis_status not in valid_statuses:
            logger.warning(
                "NewsItem uid=%s: analysis_status نامعتبر '%s'، "
                "به 'pending' تغییر یافت.",
                self.uid, self.analysis_status,
            )
            self.analysis_status = AnalysisStatus.PENDING.value

        # اعتبارسنجی crisis_severity
        if self.crisis_severity not in ("", "low", "medium", "high", "critical"):
            self.crisis_severity = ""

    # ── خواص محاسبه‌شده ──────────────────────────────────────────────────────

    @property
    def category_label(self) -> str:
        """برچسب فارسی دسته‌بندی."""
        # import داخلی برای جلوگیری از circular import
        from src.config import CATEGORY_MAP, DEFAULT_CATEGORY
        cat = CATEGORY_MAP.get(self.category) or CATEGORY_MAP.get(DEFAULT_CATEGORY)
        return cat.label_fa if cat else self.category

    @property
    def category_emoji(self) -> str:
        """ایموجی دسته‌بندی."""
        from src.config import CATEGORY_MAP, DEFAULT_CATEGORY
        cat = CATEGORY_MAP.get(self.category) or CATEGORY_MAP.get(DEFAULT_CATEGORY)
        return cat.emoji if cat else "📰"

    @property
    def is_sent(self) -> bool:
        """آیا حداقل به یک کانال ارسال شده؟"""
        return self.sent_telegram or self.sent_bale

    @property
    def age_hours(self) -> float:
        """سن خبر به ساعت (از زمان انتشار تا حال)."""
        if self.published_dt is None:
            return 0.0
        now = _utcnow()
        delta = now - self.published_dt
        return delta.total_seconds() / 3600

    # ── سریال‌سازی ────────────────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """تبدیل به دیکشنری برای ذخیره JSON."""
        return {
            # شناسه‌ها
            "uid":                  self.uid,
            "link":                 self.link,
            # محتوا
            "title":                self.title,
            "summary":              self.summary,
            "ai_summary":           self.ai_summary,
            # منبع
            "source_name":          self.source_name,
            "source_url":           self.source_url,
            "image_url":            self.image_url,
            "language":             self.language,
            # زمان
            "published_utc":        _dt_to_str(self.published_dt),
            "collected_utc":        _dt_to_str(self.collected_dt),
            "sent_utc":             _dt_to_str(self.sent_dt),
            "shamsi_date":          self.shamsi_date,
            # دسته‌بندی
            "category":             self.category,
            "score":                round(self.score, 3),
            "is_critical":          self.is_critical,
            "matched_keywords":     self.matched_keywords,
            # تحلیل
            "analysis_status":      self.analysis_status,
            "crisis_severity":      self.crisis_severity,
            "crisis_region":        self.crisis_region,
            "crisis_impact":        self.crisis_impact,
            "crisis_causes":        self.crisis_causes,
            "crisis_solutions":     self.crisis_solutions,
            "crisis_urgency":       self.crisis_urgency,
            "crisis_references":    self.crisis_references,
            "crisis_confidence":    self.crisis_confidence,
            # ارسال
            "sent_telegram":        self.sent_telegram,
            "sent_bale":            self.sent_bale,
            # پرچم‌ها
            "is_duplicate":         self.is_duplicate,
            "feed_dedicated":       self.feed_dedicated,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "NewsItem":
        """ساخت NewsItem از دیکشنری (بارگذاری از JSON)."""
        return cls(
            uid=d.get("uid", ""),
            link=d.get("link", ""),
            title=d.get("title", ""),
            summary=d.get("summary", ""),
            ai_summary=d.get("ai_summary", ""),
            source_name=d.get("source_name", ""),
            source_url=d.get("source_url", ""),
            image_url=d.get("image_url", ""),
            language=d.get("language", "fa"),
            published_dt=_parse_dt(d.get("published_utc")),
            collected_dt=_parse_dt(d.get("collected_utc")),
            sent_dt=_parse_dt(d.get("sent_utc")),
            shamsi_date=d.get("shamsi_date", ""),
            category=d.get("category", "policy"),
            score=float(d.get("score", 0.0)),
            is_critical=bool(d.get("is_critical", False)),
            matched_keywords=list(d.get("matched_keywords", [])),
            analysis_status=d.get("analysis_status", AnalysisStatus.PENDING.value),
            crisis_severity=d.get("crisis_severity", ""),
            crisis_region=d.get("crisis_region", ""),
            crisis_impact=d.get("crisis_impact", ""),
            crisis_causes=d.get("crisis_causes", ""),
            crisis_solutions=d.get("crisis_solutions", ""),
            crisis_urgency=d.get("crisis_urgency", ""),
            crisis_references=d.get("crisis_references", ""),
            crisis_confidence=float(d.get("crisis_confidence", 0.0)),
            sent_telegram=bool(d.get("sent_telegram", False)),
            sent_bale=bool(d.get("sent_bale", False)),
            is_duplicate=bool(d.get("is_duplicate", False)),
            feed_dedicated=bool(d.get("feed_dedicated", False)),
        )

    @classmethod
    def from_raw(
        cls,
        raw: RawArticle,
        result: FilterResult,
        shamsi_date: str = "",
    ) -> "NewsItem":
        """
        ساخت NewsItem از RawArticle + FilterResult.
        این متد در main.py بعد از فیلتر صدا زده می‌شود.
        """
        return cls(
            uid=raw.uid,
            link=raw.link,
            title=raw.title,
            summary=raw.summary,
            source_name=raw.source_name,
            source_url=raw.source_url,
            image_url=raw.image_url,
            language=raw.language,
            published_dt=raw.published_dt,
            collected_dt=_utcnow(),
            shamsi_date=shamsi_date,
            category=result.category,
            score=result.score,
            is_critical=result.is_critical,
            matched_keywords=result.matched_keywords,
            feed_dedicated=raw.feed_dedicated,
            analysis_status=AnalysisStatus.PENDING.value,
        )

    def __repr__(self) -> str:
        return (
            f"<NewsItem uid={self.uid} "
            f"cat={self.category} "
            f"score={self.score:.1f} "
            f"critical={self.is_critical} "
            f"title={self.title[:40]!r}>"
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, NewsItem):
            return NotImplemented
        return self.uid == other.uid

    def __hash__(self) -> int:
        return hash(self.uid)


# ══════════════════════════════════════════════════════════════════════════════
#  RunStats — آمار هر بار اجرای pipeline
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class RunStats:
    """
    آمار یک بار اجرای کامل pipeline.
    فرمت یکپارچه‌شده برای همه مصرف‌کنندگان:
      - main.py (نویسنده)
      - healthcheck.py (خواننده)
      - index.html (خواننده)
      - admin_bot.py (خواننده)
      - daily_report.py (خواننده)

    مشکل قبلی: run_stats.json گاهی list بود، گاهی dict،
    و field names در ۴ فایل فرق داشتند.
    نسخه ۵: همیشه LIST از این objectها ذخیره می‌شود.
    """
    # ── زمان ─────────────────────────────────────────────────────────────────
    run_id:         str               # uuid4 یا timestamp
    started_utc:    Optional[datetime] = None
    finished_utc:   Optional[datetime] = None
    shamsi_date:    str = ""

    # ── وضعیت ────────────────────────────────────────────────────────────────
    status:         str = RunStatus.OK.value  # RunStatus enum value
    error_message:  str = ""

    # ── آمار جمع‌آوری ─────────────────────────────────────────────────────────
    feeds_total:    int = 0
    feeds_ok:       int = 0
    feeds_failed:   int = 0
    articles_raw:   int = 0     # قبل از فیلتر
    articles_new:   int = 0     # بعد از فیلتر (جدید، تکراری نیست)
    articles_duplicate: int = 0

    # ── آمار ارسال ────────────────────────────────────────────────────────────
    sent_ok:        int = 0
    sent_fail:      int = 0

    # ── آمار هوش مصنوعی ───────────────────────────────────────────────────────
    ai_analysis_done:   int = 0
    ai_summary_done:    int = 0
    ai_used_today:      int = 0   # مجموع مصرف روزانه (از usage.json)
    ai_quota_remaining: int = 0

    # ── آمار منابع ────────────────────────────────────────────────────────────
    sources_active:   int = 0
    sources_disabled: int = 0

    # ── مدت اجرا ──────────────────────────────────────────────────────────────
    duration_seconds: float = 0.0

    def __post_init__(self) -> None:
        for attr in ("started_utc", "finished_utc"):
            dt = getattr(self, attr)
            if isinstance(dt, datetime) and dt.tzinfo is None:
                setattr(self, attr, dt.replace(tzinfo=timezone.utc))

        # اعتبارسنجی status
        valid = {s.value for s in RunStatus}
        if self.status not in valid:
            self.status = RunStatus.FAILED.value

    # ── خواص ─────────────────────────────────────────────────────────────────

    @property
    def send_fail_ratio(self) -> float:
        """نسبت شکست ارسال."""
        total = self.sent_ok + self.sent_fail
        return self.sent_fail / total if total > 0 else 0.0

    @property
    def duration_str(self) -> str:
        """مدت اجرا به شکل خوانا."""
        s = int(self.duration_seconds)
        if s < 60:
            return f"{s}s"
        return f"{s // 60}m{s % 60:02d}s"

    # ── سریال‌سازی ────────────────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id":               self.run_id,
            "started_utc":          _dt_to_str(self.started_utc),
            "finished_utc":         _dt_to_str(self.finished_utc),
            "shamsi_date":          self.shamsi_date,
            "status":               self.status,
            "error_message":        self.error_message,
            "feeds_total":          self.feeds_total,
            "feeds_ok":             self.feeds_ok,
            "feeds_failed":         self.feeds_failed,
            "articles_raw":         self.articles_raw,
            "articles_new":         self.articles_new,
            "articles_duplicate":   self.articles_duplicate,
            "sent_ok":              self.sent_ok,
            "sent_fail":            self.sent_fail,
            "send_fail_ratio":      round(self.send_fail_ratio, 3),
            "ai_analysis_done":     self.ai_analysis_done,
            "ai_summary_done":      self.ai_summary_done,
            "ai_used_today":        self.ai_used_today,
            "ai_quota_remaining":   self.ai_quota_remaining,
            "sources_active":       self.sources_active,
            "sources_disabled":     self.sources_disabled,
            "duration_seconds":     round(self.duration_seconds, 2),
            "duration_str":         self.duration_str,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RunStats":
        return cls(
            run_id=d.get("run_id", ""),
            started_utc=_parse_dt(d.get("started_utc")),
            finished_utc=_parse_dt(d.get("finished_utc")),
            shamsi_date=d.get("shamsi_date", ""),
            status=d.get("status", RunStatus.OK.value),
            error_message=d.get("error_message", ""),
            feeds_total=int(d.get("feeds_total", 0)),
            feeds_ok=int(d.get("feeds_ok", 0)),
            feeds_failed=int(d.get("feeds_failed", 0)),
            articles_raw=int(d.get("articles_raw", 0)),
            articles_new=int(d.get("articles_new", 0)),
            articles_duplicate=int(d.get("articles_duplicate", 0)),
            sent_ok=int(d.get("sent_ok", 0)),
            sent_fail=int(d.get("sent_fail", 0)),
            ai_analysis_done=int(d.get("ai_analysis_done", 0)),
            ai_summary_done=int(d.get("ai_summary_done", 0)),
            ai_used_today=int(d.get("ai_used_today", 0)),
            ai_quota_remaining=int(d.get("ai_quota_remaining", 0)),
            sources_active=int(d.get("sources_active", 0)),
            sources_disabled=int(d.get("sources_disabled", 0)),
            duration_seconds=float(d.get("duration_seconds", 0.0)),
        )

    @classmethod
    def new(cls) -> "RunStats":
        """ساخت یک RunStats جدید با run_id و زمان شروع."""
        import uuid
        from src.utils import now_shamsi
        return cls(
            run_id=str(uuid.uuid4())[:8],
            started_utc=_utcnow(),
            shamsi_date=now_shamsi(),
        )

    def finish(self, status: RunStatus = RunStatus.OK) -> None:
        """ثبت زمان پایان و مدت اجرا."""
        self.finished_utc = _utcnow()
        self.status = status.value
        if self.started_utc:
            self.duration_seconds = (
                self.finished_utc - self.started_utc
            ).total_seconds()

    def __repr__(self) -> str:
        return (
            f"<RunStats id={self.run_id} status={self.status} "
            f"new={self.articles_new} sent={self.sent_ok}/{self.sent_ok + self.sent_fail} "
            f"dur={self.duration_str}>"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  HealthEvent — رویداد سلامت منبع RSS
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class HealthEvent:
    """
    رویداد سلامت یک منبع RSS.
    توسط source_health.py تولید می‌شود و به alerts.py ارسال می‌شود.
    """
    source_name:  str
    event_type:   str              # HealthEventType enum value
    message:      str = ""
    occurred_utc: Optional[datetime] = None
    cooldown_h:   float = 0.0     # ساعت‌های cooldown برای این منبع

    def __post_init__(self) -> None:
        if self.occurred_utc is None:
            self.occurred_utc = _utcnow()
        elif (
            isinstance(self.occurred_utc, datetime)
            and self.occurred_utc.tzinfo is None
        ):
            self.occurred_utc = self.occurred_utc.replace(tzinfo=timezone.utc)

        valid = {e.value for e in HealthEventType}
        if self.event_type not in valid:
            self.event_type = HealthEventType.DEGRADED.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_name":  self.source_name,
            "event_type":   self.event_type,
            "message":      self.message,
            "occurred_utc": _dt_to_str(self.occurred_utc),
            "cooldown_h":   self.cooldown_h,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "HealthEvent":
        return cls(
            source_name=d.get("source_name", ""),
            event_type=d.get("event_type", HealthEventType.DEGRADED.value),
            message=d.get("message", ""),
            occurred_utc=_parse_dt(d.get("occurred_utc")),
            cooldown_h=float(d.get("cooldown_h", 0.0)),
        )

    def __repr__(self) -> str:
        return (
            f"<HealthEvent {self.event_type} source={self.source_name!r} "
            f"at={_dt_to_str(self.occurred_utc)}>"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  تابع کمکی تبدیل تاریخ شمسی (بدون import مدور)
# ══════════════════════════════════════════════════════════════════════════════

def _to_shamsi(dt: datetime) -> str:
    """
    تبدیل datetime UTC به رشته تاریخ شمسی.
    از jdatetime استفاده می‌کند.
    در صورت خطا رشته خالی برمی‌گرداند.
    """
    try:
        import jdatetime
        # اطمینان از naive local برای jdatetime (در UTC نگه می‌داریم)
        dt_local = dt.astimezone()     # به timezone سیستم تبدیل می‌کنیم
        jd = jdatetime.datetime.fromgregorian(datetime=dt_local)
        return jd.strftime("%Y/%m/%d")
    except Exception as exc:  # noqa: BLE001
        logger.debug("_to_shamsi خطا: %s", exc)
        return ""


# ══════════════════════════════════════════════════════════════════════════════
#  __all__ — صادرات صریح
# ══════════════════════════════════════════════════════════════════════════════

__all__ = [
    # Enums
    "RunStatus",
    "AnalysisStatus",
    "HealthEventType",
    # Models
    "RawArticle",
    "FilterResult",
    "NewsItem",
    "RunStats",
    "HealthEvent",
    # Helpers (قابل استفاده از بیرون)
    "_utcnow",
    "_parse_dt",
    "_dt_to_str",
    "_to_shamsi",
]
