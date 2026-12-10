# src/models.py
# ECO Intelligence v6.0 — مدل‌های داده مرکزی و ضدخطا (Type-Safe Dataclasses)

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Union


def _coerce_datetime(val: Union[datetime, str, None]) -> Optional[datetime]:
    """تبدیل ایمن رشته ISO یا شیء datetime به datetime دارای منطقه زمانی UTC."""
    if val is None or val == "":
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
    if isinstance(val, str):
        cleaned = val.strip()
        if not cleaned:
            return None
        try:
            if cleaned.endswith("Z"):
                cleaned = cleaned[:-1] + "+00:00"
            dt = datetime.fromisoformat(cleaned)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return None
    return None


class RunStatus(str, Enum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED  = "failed"
    PARTIAL = "partial"

    @classmethod
    def normalize(cls, val: Union["RunStatus", str, None]) -> "RunStatus":
        """نرمال‌سازی وضعیت اجرا بدون حساسیت به حروف بزرگ و کوچک."""
        if isinstance(val, cls):
            return val
        if isinstance(val, str):
            low = val.strip().lower()
            for member in cls:
                if member.value == low:
                    return member
        return cls.RUNNING


@dataclass
class NewsItem:
    """
    مدل استاندارد یک خبر محیط‌زیستی.
    توجه امنیتی و اخلاقی:
    - فیلد `summary` همیشه حاوی متن/خلاصه اصلی منبع خبری است.
    - فیلد `ai_summary` منحصراً برای خلاصه تولیدشده توسط هوش مصنوعی است.
    """
    uid:              str
    title:            str
    url:              str
    source_name:      str
    language:         str                = "fa"
    published_at:     Optional[datetime] = None
    fetched_at:       Optional[datetime] = None
    summary:          str                = ""   # متن/خلاصه اصلی دریافت‌شده از منبع
    full_text:        str                = ""   # متن کامل در صورت استخراج
    ai_summary:       str                = ""   # خلاصه تولیدشده توسط AI (کاملاً متمایز)
    confidence_score: float              = 0.0  # میزان اطمینان تحلیل (0.0 تا 1.0)
    ai_model:         str                = ""   # نام مدل تحلیل‌گر (مثلاً gemini-2.5-flash یا rule-based)
    keywords:         List[str]          = field(default_factory=list)
    sentiment:        str                = "neutral"   # positive / negative / neutral
    priority:         str                = "medium"    # critical / high / medium / low
    geo_scope:        str                = "national"  # local / national / international
    province:         str                = ""          # نام استان (در صورت استانی بودن خبر)
    topics:           List[str]          = field(default_factory=list)
    ai_analyzed:      bool               = False
    sent_at:          Optional[datetime] = None
    keyword_score:    int                = 0
    canonical_url:    str                = ""
    content_hash:     str                = ""
    is_ad:            bool               = False

    def __post_init__(self) -> None:
        self.published_at = _coerce_datetime(self.published_at)
        self.fetched_at   = _coerce_datetime(self.fetched_at)
        self.sent_at      = _coerce_datetime(self.sent_at)

        # نرمال‌سازی مقادیر اولویت
        p = str(self.priority or "medium").strip().lower()
        self.priority = p if p in ("critical", "high", "medium", "low") else "medium"

        # نرمال‌سازی مقادیر احساسات
        s = str(self.sentiment or "neutral").strip().lower()
        self.sentiment = s if s in ("positive", "negative", "neutral") else "neutral"

        # نرمال‌سازی قلمرو جغرافیایی (پشتیبانی از مقدار قدیمی provincial)
        g = str(self.geo_scope or "national").strip().lower()
        if g == "provincial":
            g = "local"
        self.geo_scope = g if g in ("local", "national", "international") else "national"

        # اطمینان از محدوده مجاز ضریب اطمینان
        try:
            self.confidence_score = round(max(0.0, min(1.0, float(self.confidence_score))), 2)
        except (ValueError, TypeError):
            self.confidence_score = 0.0

        if not isinstance(self.keywords, list):
            self.keywords = list(self.keywords) if self.keywords else []
        if not isinstance(self.topics, list):
            self.topics = list(self.topics) if self.topics else []

    @property
    def effective_dt(self) -> datetime:
        """زمان مؤثر خبر برای مرتب‌سازی و فیلتر بازه زمانی (هرگز None برنمی‌گرداند)."""
        return self.published_at or self.fetched_at or datetime.now(tz=timezone.utc)

    def to_dict(self) -> Dict[str, Any]:
        """تبدیل به دیکشنری استاندارد قابل سریال‌سازی در JSON."""
        return {
            "uid":              self.uid,
            "title":            self.title,
            "url":              self.url,
            "source_name":      self.source_name,
            "language":         self.language,
            "published_at":     self.published_at.isoformat() if self.published_at else None,
            "fetched_at":       self.fetched_at.isoformat()   if self.fetched_at   else None,
            "summary":          self.summary,
            "full_text":        self.full_text,
            "ai_summary":       self.ai_summary,
            "confidence_score": self.confidence_score,
            "ai_model":         self.ai_model,
            "keywords":         self.keywords,
            "sentiment":        self.sentiment,
            "priority":         self.priority,
            "geo_scope":        self.geo_scope,
            "province":         self.province,
            "topics":           self.topics,
            "ai_analyzed":      bool(self.ai_analyzed),
            "sent_at":          self.sent_at.isoformat() if self.sent_at else None,
            "keyword_score":    int(self.keyword_score),
            "canonical_url":    self.canonical_url,
            "content_hash":     self.content_hash,
            "is_ad":            bool(self.is_ad),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "NewsItem":
        """ساخت شیء NewsItem از دیکشنری (با سازگاری کامل عقب‌رو)."""
        return cls(
            uid=str(d.get("uid", "")),
            title=str(d.get("title", "")),
            url=str(d.get("url", "")),
            source_name=str(d.get("source_name", "")),
            language=str(d.get("language", "fa")),
            published_at=d.get("published_at"),
            fetched_at=d.get("fetched_at"),
            summary=str(d.get("summary", "") or ""),
            full_text=str(d.get("full_text", "") or ""),
            ai_summary=str(d.get("ai_summary", "") or ""),
            confidence_score=float(d.get("confidence_score", 0.0) or 0.0),
            ai_model=str(d.get("ai_model", "") or ""),
            keywords=list(d.get("keywords", []) or []),
            sentiment=str(d.get("sentiment", "neutral") or "neutral"),
            priority=str(d.get("priority", "medium") or "medium"),
            geo_scope=str(d.get("geo_scope", "national") or "national"),
            province=str(d.get("province", "") or ""),
            topics=list(d.get("topics", []) or []),
            ai_analyzed=bool(d.get("ai_analyzed", False)),
            sent_at=d.get("sent_at"),
            keyword_score=int(d.get("keyword_score", 0) or 0),
            canonical_url=str(d.get("canonical_url", "") or ""),
            content_hash=str(d.get("content_hash", "") or ""),
            is_ad=bool(d.get("is_ad", False)),
        )


@dataclass
class RunStats:
    """آمار یک اجرای خط لوله (Pipeline)."""
    started_at:        Optional[datetime] = None
    finished_at:       Optional[datetime] = None
    duration_seconds:  float              = 0.0
    status:            RunStatus          = RunStatus.RUNNING
    note:              str                = ""
    feeds_attempted:   int                = 0
    feeds_successful:  int                = 0
    articles_fetched:  int                = 0
    articles_filtered: int                = 0
    articles_new:      int                = 0
    articles_dupes:    int                = 0
    articles_analyzed: int                = 0
    articles_sent:     int                = 0

    def __post_init__(self) -> None:
        self.started_at  = _coerce_datetime(self.started_at)
        self.finished_at = _coerce_datetime(self.finished_at)
        self.status      = RunStatus.normalize(self.status)
        try:
            self.duration_seconds = round(float(self.duration_seconds), 2)
        except (ValueError, TypeError):
            self.duration_seconds = 0.0

    def to_dict(self) -> Dict[str, Any]:
        status_val = self.status.value if isinstance(self.status, RunStatus) else str(self.status).lower()
        return {
            "started_at":        self.started_at.isoformat()  if self.started_at  else None,
            "finished_at":       self.finished_at.isoformat() if self.finished_at else None,
            "duration_seconds":  round(self.duration_seconds, 2),
            "status":            status_val,
            "note":              self.note,
            "feeds_attempted":   int(self.feeds_attempted),
            "feeds_successful":  int(self.feeds_successful),
            "articles_fetched":  int(self.articles_fetched),
            "articles_filtered": int(self.articles_filtered),
            "articles_new":      int(self.articles_new),
            "articles_dupes":    int(self.articles_dupes),
            "articles_analyzed": int(self.articles_analyzed),
            "articles_sent":     int(self.articles_sent),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RunStats":
        return cls(
            started_at=d.get("started_at"),
            finished_at=d.get("finished_at"),
            duration_seconds=float(d.get("duration_seconds", 0.0) or 0.0),
            status=RunStatus.normalize(d.get("status", "running")),
            note=str(d.get("note", "") or ""),
            feeds_attempted=int(d.get("feeds_attempted", 0) or 0),
            feeds_successful=int(d.get("feeds_successful", 0) or 0),
            articles_fetched=int(d.get("articles_fetched", 0) or 0),
            articles_filtered=int(d.get("articles_filtered", 0) or 0),
            articles_new=int(d.get("articles_new", 0) or 0),
            articles_dupes=int(d.get("articles_dupes", 0) or 0),
            articles_analyzed=int(d.get("articles_analyzed", 0) or 0),
            articles_sent=int(d.get("articles_sent", 0) or 0),
        )


@dataclass
class ReportData:
    """داده‌های تجمیع‌شده گزارش مدیریتی صبح/عصر."""
    session:          str                        # morning / evening
    shamsi_date:      str
    generated_at:     datetime
    window_hours:     int
    total_articles:   int
    new_articles:     int
    sources_active:   int
    sources_total:    int
    top_news:         List[NewsItem]             = field(default_factory=list)
    topics_summary:   List[dict]                 = field(default_factory=list)
    sentiment_counts: dict                       = field(default_factory=dict)
    priority_counts:  dict                       = field(default_factory=dict)
    geo_counts:       dict                       = field(default_factory=dict)
    source_stats:     Union[List[dict], dict]    = field(default_factory=list)
    ai_summary:       str                        = ""
    recommendations:  List[str]                  = field(default_factory=list)
    run_stats:        Optional[Union[RunStats, List[dict]]] = None

    def __post_init__(self) -> None:
        coerced = _coerce_datetime(self.generated_at)
        self.generated_at = coerced if coerced is not None else datetime.now(tz=timezone.utc)
