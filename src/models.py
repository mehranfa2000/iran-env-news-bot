# src/models.py
# ECO Intelligence v5.1 — مدل‌های داده مرکزی

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional


class RunStatus(str, Enum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED  = "failed"
    PARTIAL = "partial"


@dataclass
class NewsItem:
    """یک خبر محیط زیستی."""
    uid:           str
    title:         str
    url:           str
    source_name:   str
    language:      str                   = "fa"
    published_at: Optional[datetime]  = None
    fetched_at:    Optional[datetime]   = None
    summary:       str                   = ""
    full_text:     str                   = ""
    keywords:      List[str]             = field(default_factory=list)
    sentiment:     str                   = "neutral"   # positive/negative/neutral
    priority:      str                   = "medium"    # critical/high/medium/low
    geo_scope:     str                   = "national"  # local/national/international
    topics:        List[str]             = field(default_factory=list)
    ai_analyzed:   bool                  = False
    sent_at:       Optional[datetime]    = None
    keyword_score: int                 = 0


@dataclass
class RunStats:
    """آمار یک اجرای pipeline."""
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


@dataclass
class ReportData:
    """داده‌های گزارش مدیریتی."""
    session:           str                        # morning / evening
    shamsi_date:       str
    generated_at:      datetime
    window_hours:      int
    total_articles:    int
    new_articles:      int
    sources_active:    int
    sources_total:     int
    top_news:          List[NewsItem]             = field(default_factory=list)
    topics_summary:    List[dict]                 = field(default_factory=list)
    sentiment_counts:  dict                       = field(default_factory=dict)
    priority_counts:   dict                       = field(default_factory=dict)
    geo_counts:        dict                       = field(default_factory=dict)
    source_stats:      List[dict]                 = field(default_factory=list)
    ai_summary:        str                        = ""
    recommendations:   List[str]                  = field(default_factory=list)
    run_stats:         Optional[RunStats]          = None
