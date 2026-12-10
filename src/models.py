"""
Smart Media Monitoring System v5.1.0
File: src/models.py
Description: All shared data models, enums, and dataclasses.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


# ══════════════════════════════════════════════════════════════
# Enums
# ══════════════════════════════════════════════════════════════

class RunStatus(str, Enum):
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED  = "failed"


class AnalysisStatus(str, Enum):
    PENDING   = "pending"
    DONE      = "done"
    FAILED    = "failed"
    SKIPPED   = "skipped"


class Sentiment(str, Enum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL  = "neutral"


class GeoScope(str, Enum):
    NATIONAL      = "national"
    PROVINCIAL    = "provincial"
    INTERNATIONAL = "international"


class Priority(str, Enum):
    CRITICAL = "critical"
    HIGH     = "high"
    MEDIUM   = "medium"
    LOW      = "low"


class MediaReach(str, Enum):
    NATIONAL      = "national"
    REGIONAL      = "regional"
    LOCAL         = "local"
    INTERNATIONAL = "international"


class HealthEventType(str, Enum):
    OK      = "ok"
    FAIL    = "fail"
    TIMEOUT = "timeout"
    EMPTY   = "empty"


class ReportSession(str, Enum):
    MORNING = "morning"
    EVENING = "evening"


# ══════════════════════════════════════════════════════════════
# RawArticle
# ══════════════════════════════════════════════════════════════

@dataclass
class RawArticle:
    link:              str
    title:             str
    source_name:       str
    source_url:        str
    summary:           str              = ""
    published_dt:      Optional[datetime] = None
    image_url:         Optional[str]    = None
    language:          str              = "fa"
    feed_dedicated:    bool             = False
    feed_weight_boost: float            = 1.0
    feed_geo_scope:    str              = "national"
    feed_province:     Optional[str]    = None
    uid:               str              = field(default="", init=False)

    def __post_init__(self) -> None:
        self.uid = hashlib.sha256(self.link.encode()).hexdigest()[:16]


# ══════════════════════════════════════════════════════════════
# FilterResult
# ══════════════════════════════════════════════════════════════

@dataclass
class FilterResult:
    article:          RawArticle
    passed:           bool
    score:            float
    category:         str              = "policy"
    matched_keywords: List[str]        = field(default_factory=list)
    is_critical:      bool             = False
    related_to_org:   bool             = False
    reject_reason:    Optional[str]    = None


# ══════════════════════════════════════════════════════════════
# NewsItem
# ══════════════════════════════════════════════════════════════

@dataclass
class NewsItem:
    # شناسه
    uid:              str
    link:             str
    title:            str
    source_name:      str
    source_url:       str

    # محتوا
    summary:          str              = ""
    published_dt:     Optional[datetime] = None
    image_url:        Optional[str]    = None
    language:         str              = "fa"

    # فیلتر
    score:            float            = 0.0
    category:         str              = "policy"
    matched_keywords: List[str]        = field(default_factory=list)
    is_critical_news: bool             = False
    related_to_org:   bool             = False

    # تحلیل
    sentiment:        str              = Sentiment.NEUTRAL
    geo_scope:        str              = GeoScope.NATIONAL
    geo_province:     Optional[str]    = None
    priority:         str              = Priority.MEDIUM
    media_reach:      str              = MediaReach.NATIONAL
    is_opportunity:   bool             = False
    is_followup:      bool             = False
    topic_cluster:    Optional[str]    = None

    # feed اصلی
    feed_dedicated:    bool            = False
    feed_weight_boost: float           = 1.0
    feed_geo_scope:    str             = "national"
    feed_province:     Optional[str]   = None

    # ارسال
    sent_ok:          bool             = False
    sent_at_utc:      Optional[datetime] = None

    # ── properties ────────────────────────────────────────────

    @property
    def category_label(self) -> str:
        from src.config import CATEGORY_MAP, DEFAULT_CATEGORY
        cfg = CATEGORY_MAP.get(self.category) or CATEGORY_MAP.get(DEFAULT_CATEGORY)
        return cfg.label_fa if cfg else self.category

    @property
    def category_emoji(self) -> str:
        from src.config import CATEGORY_MAP, DEFAULT_CATEGORY
        cfg = CATEGORY_MAP.get(self.category) or CATEGORY_MAP.get(DEFAULT_CATEGORY)
        return cfg.emoji if cfg else "📰"

    @property
    def priority_label(self) -> str:
        return {
            Priority.CRITICAL: "بحرانی",
            Priority.HIGH:     "بالا",
            Priority.MEDIUM:   "متوسط",
            Priority.LOW:      "پایین",
        }.get(self.priority, self.priority)

    @property
    def sentiment_label(self) -> str:
        return {
            Sentiment.POSITIVE: "مثبت",
            Sentiment.NEGATIVE: "منفی",
            Sentiment.NEUTRAL:  "خنثی",
        }.get(self.sentiment, self.sentiment)

    @property
    def geo_scope_label(self) -> str:
        return {
            GeoScope.NATIONAL:      "ملی",
            GeoScope.PROVINCIAL:    "استانی",
            GeoScope.INTERNATIONAL: "بین‌المللی",
        }.get(self.geo_scope, self.geo_scope)

    @property
    def is_sent(self) -> bool:
        return self.sent_ok

    @property
    def age_hours(self) -> float:
        if not self.published_dt:
            return 0.0
        from src.utils import utcnow
        delta = utcnow() - self.published_dt
        return delta.total_seconds() / 3600

    # ── serialization ─────────────────────────────────────────

    def to_dict(self) -> Dict[str, Any]:
        return {
            "uid":              self.uid,
            "link":             self.link,
            "title":            self.title,
            "source_name":      self.source_name,
            "source_url":       self.source_url,
            "summary":          self.summary,
            "published_dt":     self.published_dt.isoformat() if self.published_dt else None,
            "image_url":        self.image_url,
            "language":         self.language,
            "score":            self.score,
            "category":         self.category,
            "matched_keywords": self.matched_keywords,
            "is_critical_news": self.is_critical_news,
            "related_to_org":   self.related_to_org,
            "sentiment":        self.sentiment,
            "geo_scope":        self.geo_scope,
            "geo_province":     self.geo_province,
            "priority":         self.priority,
            "media_reach":      self.media_reach,
            "is_opportunity":   self.is_opportunity,
            "is_followup":      self.is_followup,
            "topic_cluster":    self.topic_cluster,
            "feed_dedicated":   self.feed_dedicated,
            "feed_weight_boost":self.feed_weight_boost,
            "feed_geo_scope":   self.feed_geo_scope,
            "feed_province":    self.feed_province,
            "sent_ok":          self.sent_ok,
            "sent_at_utc":      self.sent_at_utc.isoformat() if self.sent_at_utc else None,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "NewsItem":
        from src.utils import ensure_utc
        pub = d.get("published_dt")
        if isinstance(pub, str):
            try:
                pub = ensure_utc(datetime.fromisoformat(pub))
            except Exception:
                pub = None

        sent_at = d.get("sent_at_utc")
        if isinstance(sent_at, str):
            try:
                sent_at = ensure_utc(datetime.fromisoformat(sent_at))
            except Exception:
                sent_at = None

        return cls(
            uid              = d.get("uid", ""),
            link             = d.get("link", ""),
            title            = d.get("title", ""),
            source_name      = d.get("source_name", ""),
            source_url       = d.get("source_url", ""),
            summary          = d.get("summary", ""),
            published_dt     = pub,
            image_url        = d.get("image_url"),
            language         = d.get("language", "fa"),
            score            = float(d.get("score", 0.0)),
            category         = d.get("category", "policy"),
            matched_keywords = d.get("matched_keywords", []),
            is_critical_news = bool(d.get("is_critical_news", False)),
            related_to_org   = bool(d.get("related_to_org", False)),
            sentiment        = d.get("sentiment", Sentiment.NEUTRAL),
            geo_scope        = d.get("geo_scope", GeoScope.NATIONAL),
            geo_province     = d.get("geo_province"),
            priority         = d.get("priority", Priority.MEDIUM),
            media_reach      = d.get("media_reach", MediaReach.NATIONAL),
            is_opportunity   = bool(d.get("is_opportunity", False)),
            is_followup      = bool(d.get("is_followup", False)),
            topic_cluster    = d.get("topic_cluster"),
            feed_dedicated   = bool(d.get("feed_dedicated", False)),
            feed_weight_boost= float(d.get("feed_weight_boost", 1.0)),
            feed_geo_scope   = d.get("feed_geo_scope", "national"),
            feed_province    = d.get("feed_province"),
            sent_ok          = bool(d.get("sent_ok", False)),
            sent_at_utc      = sent_at,
        )

    @classmethod
    def from_raw(cls, raw: RawArticle, result: FilterResult) -> "NewsItem":
        return cls(
            uid              = raw.uid,
            link             = raw.link,
            title            = raw.title,
            source_name      = raw.source_name,
            source_url       = raw.source_url,
            summary          = raw.summary,
            published_dt     = raw.published_dt,
            image_url        = raw.image_url,
            language         = raw.language,
            score            = result.score,
            category         = result.category,
            matched_keywords = result.matched_keywords,
            is_critical_news = result.is_critical,
            related_to_org   = result.related_to_org,
            feed_dedicated   = raw.feed_dedicated,
            feed_weight_boost= raw.feed_weight_boost,
            feed_geo_scope   = raw.feed_geo_scope,
            feed_province    = raw.feed_province,
        )


# ══════════════════════════════════════════════════════════════
# RunStats
# ══════════════════════════════════════════════════════════════

@dataclass
class RunStats:
    run_id:                 str
    started_utc:            datetime
    finished_utc:           Optional[datetime]  = None
    shamsi_date:            str                 = ""
    status:                 str                 = RunStatus.RUNNING

    error_message:          Optional[str]        = None

    feeds_total:            int                  = 0
    feeds_ok:               int                  = 0
    feeds_failed:           int                  = 0

    articles_raw:           int                  = 0
    articles_new:           int                  = 0
    articles_duplicate:     int                  = 0

    sent_ok:                int                  = 0
    sent_fail:              int                  = 0

    ai_analysis_done:       int                  = 0
    ai_summary_done:        int                  = 0
    ai_used_today:          int                  = 0
    ai_quota_remaining:     int                  = 0

    sources_active:         int                  = 0
    sources_disabled:       int                  = 0

    duration_seconds:       float                = 0.0

    @classmethod
    def new(cls) -> "RunStats":
        from src.utils import utcnow, now_shamsi
        return cls(
            run_id      = uuid.uuid4().hex[:8],
            started_utc = utcnow(),
            shamsi_date = now_shamsi(),
        )

    def finish(self, status: str) -> None:
        from src.utils import utcnow
        self.finished_utc    = utcnow()
        self.status          = status
        self.duration_seconds = (
            self.finished_utc - self.started_utc
        ).total_seconds()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_id":               self.run_id,
            "started_utc":          self.started_utc.isoformat(),
            "finished_utc":         self.finished_utc.isoformat() if self.finished_utc else None,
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
            "ai_analysis_done":     self.ai_analysis_done,
            "ai_summary_done":      self.ai_summary_done,
            "ai_used_today":        self.ai_used_today,
            "ai_quota_remaining":   self.ai_quota_remaining,
            "sources_active":       self.sources_active,
            "sources_disabled":     self.sources_disabled,
            "duration_seconds":     self.duration_seconds,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RunStats":
        from src.utils import ensure_utc
        started = d.get("started_utc")
        if isinstance(started, str):
            try:
                started = ensure_utc(datetime.fromisoformat(started))
            except Exception:
                from src.utils import utcnow
                started = utcnow()

        finished = d.get("finished_utc")
        if isinstance(finished, str):
            try:
                finished = ensure_utc(datetime.fromisoformat(finished))
            except Exception:
                finished = None

        obj = cls(
            run_id              = d.get("run_id", uuid.uuid4().hex[:8]),
            started_utc         = started,
            finished_utc        = finished,
            shamsi_date         = d.get("shamsi_date", ""),
            status              = d.get("status", RunStatus.RUNNING),
            error_message       = d.get("error_message"),
            feeds_total         = int(d.get("feeds_total", 0)),
            feeds_ok            = int(d.get("feeds_ok", 0)),
            feeds_failed        = int(d.get("feeds_failed", 0)),
            articles_raw        = int(d.get("articles_raw", 0)),
            articles_new        = int(d.get("articles_new", 0)),
            articles_duplicate  = int(d.get("articles_duplicate", 0)),
            sent_ok             = int(d.get("sent_ok", 0)),
            sent_fail           = int(d.get("sent_fail", 0)),
            ai_analysis_done    = int(d.get("ai_analysis_done", 0)),
            ai_summary_done     = int(d.get("ai_summary_done", 0)),
            ai_used_today       = int(d.get("ai_used_today", 0)),
            ai_quota_remaining  = int(d.get("ai_quota_remaining", 0)),
            sources_active      = int(d.get("sources_active", 0)),
            sources_disabled    = int(d.get("sources_disabled", 0)),
            duration_seconds    = float(d.get("duration_seconds", 0.0)),
        )
        return obj


# ══════════════════════════════════════════════════════════════
# ReportStats
# ══════════════════════════════════════════════════════════════

@dataclass
class ReportStats:
    total_news:        int              = 0
    positive_news:     int              = 0
    negative_news:     int              = 0
    neutral_news:      int              = 0
    org_related_news:  int              = 0
    critical_news:     int              = 0
    disaster_news:     int              = 0
    national_news:     int              = 0
    provincial_news:   int              = 0
    high_priority:     int              = 0
    opportunity_news:  int              = 0
    top_sources:       List[tuple]      = field(default_factory=list)
    by_category:       Dict[str, int]   = field(default_factory=dict)
    by_province:       Dict[str, int]   = field(default_factory=dict)


# ══════════════════════════════════════════════════════════════
# ReportData
# ══════════════════════════════════════════════════════════════

@dataclass
class ReportData:
    report_id:          str
    session:            str
    generated_utc:      datetime
    shamsi_date:        str
    shamsi_time:        str

    window_start_utc:   Optional[datetime]  = None
    window_end_utc:     Optional[datetime]  = None
    window_start_shamsi:str                 = ""
    window_end_shamsi:  str                 = ""

    stats:              ReportStats         = field(default_factory=ReportStats)
    executive_summary:  str                 = ""
    qualitative_analysis: str               = ""
    management_actions: str                 = ""

    top_news:           List[NewsItem]      = field(default_factory=list)
    followup_topics:    List[str]           = field(default_factory=list)

    json_path:          Optional[str]       = None
    pdf_path:           Optional[str]       = None
    docx_path:          Optional[str]       = None

    ai_used:            bool                = False
    fallback_used:      bool                = False
    error_message:      Optional[str]       = None


# ══════════════════════════════════════════════════════════════
# HealthEvent
# ══════════════════════════════════════════════════════════════

@dataclass
class HealthEvent:
    source_name:  str
    event_type:   str
    message:      str               = ""
    occurred_utc: Optional[datetime] = None
    cooldown_h:   float             = 6.0

    def __post_init__(self) -> None:
        if self.occurred_utc is None:
            from src.utils import utcnow
            self.occurred_utc = utcnow()
