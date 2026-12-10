# src/models.py
# ECO INTELLIGENCE v5.1 — مدل‌های داده سیستم

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional


# ══════════════════════════════════════════════════════════════════════
#  RunStatus
# ══════════════════════════════════════════════════════════════════════

class RunStatus(str, Enum):
    """وضعیت اجرای pipeline."""
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED  = "failed"
    RUNNING = "running"


# ══════════════════════════════════════════════════════════════════════
#  NewsItem
# ══════════════════════════════════════════════════════════════════════

@dataclass
class NewsItem:
    """یک خبر جمع‌آوری‌شده از RSS."""

    # ── فیلدهای اجباری ───────────────────────────────────────────────
    uid:         str
    title:       str
    url:         str

    # ── فیلدهای اختیاری — منبع ───────────────────────────────────────
    summary:     str               = ""
    source_name: str               = ""
    language:    str               = "fa"
    geo_scope:   str               = "national"
    category:    List[str]         = field(default_factory=list)

    # ── زمان ─────────────────────────────────────────────────────────
    published_at: Optional[datetime] = None
    fetched_at:   Optional[datetime] = None

    # ── امتیازدهی ────────────────────────────────────────────────────
    keyword_score:  float = 0.0
    priority_score: float = 0.0

    # ── تحلیل AI ─────────────────────────────────────────────────────
    sentiment:     Optional[str] = None   # "مثبت" | "منفی" | "خنثی"
    topics:        List[str]     = field(default_factory=list)
    ai_analyzed:   bool          = False
    ai_summary:    Optional[str] = None
    action_needed: Optional[str] = None

    # ── ارسال ────────────────────────────────────────────────────────
    sent_to_telegram: bool = False

    def __post_init__(self) -> None:
        # اطمینان از نوع صحیح لیست‌ها
        if self.category is None:
            self.category = []
        if self.topics is None:
            self.topics = []

    @property
    def is_high_priority(self) -> bool:
        from src.config import PIPELINE_PRIORITY_HIGH_SCORE
        return (self.priority_score or 0) >= PIPELINE_PRIORITY_HIGH_SCORE

    @property
    def is_national(self) -> bool:
        return self.geo_scope in ("national", "provincial")

    def __repr__(self) -> str:
        return (
            f"NewsItem(uid={self.uid[:8]}, "
            f"score={self.priority_score:.1f}, "
            f"title={self.title[:40]!r})"
        )


# ══════════════════════════════════════════════════════════════════════
#  RunStats
# ══════════════════════════════════════════════════════════════════════

@dataclass
class RunStats:
    """آمار یک اجرای pipeline."""

    # ── زمان ─────────────────────────────────────────────────────────
    started_at:       Optional[datetime] = None
    finished_at:      Optional[datetime] = None
    duration_seconds: float              = 0.0

    # ── وضعیت ────────────────────────────────────────────────────────
    status: RunStatus = RunStatus.RUNNING
    note:   str       = ""

    # ── منابع ────────────────────────────────────────────────────────
    feeds_attempted:  int = 0
    feeds_successful: int = 0

    # ── اخبار ────────────────────────────────────────────────────────
    articles_fetched:  int = 0
    articles_filtered: int = 0
    articles_new:      int = 0
    articles_dupes:    int = 0
    articles_analyzed: int = 0
    articles_sent:     int = 0

    def __repr__(self) -> str:
        return (
            f"RunStats(status={self.status}, "
            f"fetched={self.articles_fetched}, "
            f"sent={self.articles_sent}, "
            f"duration={self.duration_seconds:.1f}s)"
        )


# ══════════════════════════════════════════════════════════════════════
#  ReportSession
# ══════════════════════════════════════════════════════════════════════

class ReportSession(str, Enum):
    """نوع session گزارش مدیریتی."""
    MORNING = "morning"
    EVENING = "evening"
