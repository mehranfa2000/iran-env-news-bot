# src/storage.py
# ECO Intelligence v5.1 — Storage Manager
# add_news_items → (List[NewsItem], int): لیست خبرهای جدید + تعداد تکراری

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.config import (
    NEWS_FILE,
    RUN_STATS_FILE,
    SEEN_UIDS_FILE,
    USAGE_FILE,
    MAX_NEWS_ITEMS,
)
from src.models import NewsItem, RunStats
from src.utils import _utcnow


# ─── helpers ──────────────────────────────────────────────────────────────────

def _load_json(path: str | Path, default):
    p = Path(path)
    if not p.exists():
        return default
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: str | Path, data, indent: int = 2) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent, default=str)
    os.replace(tmp, str(p))


# ─── NewsItem serialization ────────────────────────────────────────────────────

def _item_to_dict(item: NewsItem) -> dict:
    d = {
        "uid":         item.uid,
        "title":       item.title,
        "url":         item.url,
        "source_name": item.source_name,
        "language":    item.language,
        "published_at": item.published_at.isoformat() if item.published_at else None,
        "fetched_at":  item.fetched_at.isoformat() if item.fetched_at else None,
        "summary":     item.summary,
        "full_text":   item.full_text,
        "keywords":    item.keywords,
        "sentiment":   item.sentiment,
        "priority":    item.priority,
        "geo_scope":   item.geo_scope,
        "topics":      item.topics,
        "ai_analyzed": item.ai_analyzed,
        "sent_at":     item.sent_at.isoformat() if item.sent_at else None,
        "keyword_score": getattr(item, "keyword_score", 0),
    }
    return d


def _dict_to_item(d: dict) -> NewsItem:
    def _dt(val) -> Optional[datetime]:
        if not val:
            return None
        try:
            dt = datetime.fromisoformat(val)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            return None

    item = NewsItem(
        uid=d.get("uid", ""),
        title=d.get("title", ""),
        url=d.get("url", ""),
        source_name=d.get("source_name", ""),
        language=d.get("language", "fa"),
        published_at=_dt(d.get("published_at")),
        fetched_at=_dt(d.get("fetched_at")),
        summary=d.get("summary", ""),
        full_text=d.get("full_text", ""),
        keywords=d.get("keywords", []),
        sentiment=d.get("sentiment", "neutral"),
        priority=d.get("priority", "medium"),
        geo_scope=d.get("geo_scope", "national"),
        topics=d.get("topics", []),
        ai_analyzed=d.get("ai_analyzed", False),
        sent_at=_dt(d.get("sent_at")),
    )
    item.keyword_score = d.get("keyword_score", 0)
    return item


# ─── Storage class ────────────────────────────────────────────────────────────

class Storage:
    """مدیریت ذخیره‌سازی اخبار، آمار اجرا و شناسه‌های دیده‌شده."""

    def __init__(self) -> None:
        # اطمینان از وجود پوشه data
        Path(NEWS_FILE).parent.mkdir(parents=True, exist_ok=True)

    # ── seen UIDs ──────────────────────────────────────────────────────────────

    def _load_seen(self) -> set[str]:
        data = _load_json(SEEN_UIDS_FILE, {"uids": []})
        return set(data.get("uids", []))

    def _save_seen(self, seen: set[str]) -> None:
        _save_json(SEEN_UIDS_FILE, {"uids": sorted(seen)})

    # ── news items ─────────────────────────────────────────────────────────────

    def load_news_items(self) -> List[NewsItem]:
        """بارگذاری همه اخبار ذخیره‌شده."""
        data = _load_json(NEWS_FILE, {"items": []})
        items = []
        for d in data.get("items", []):
            try:
                items.append(_dict_to_item(d))
            except Exception:
                pass
        return items

    def save_news_items(self, items: List[NewsItem]) -> None:
        """ذخیره لیست اخبار (بیشینه MAX_NEWS_ITEMS)."""
        trimmed = items[-MAX_NEWS_ITEMS:]
        _save_json(NEWS_FILE, {
            "schema_version": "5.1",
            "updated_at": _utcnow().isoformat(),
            "total": len(trimmed),
            "items": [_item_to_dict(i) for i in trimmed],
        })

    def add_news_items(
        self, candidates: List[NewsItem]
    ) -> Tuple[List[NewsItem], int]:
        """
        افزودن خبرهای جدید (غیرتکراری) به ذخیره‌گاه.

        Returns
        -------
        (new_items, dupes_count)
            new_items    : لیست خبرهایی که واقعاً جدید بودند و ذخیره شدند
            dupes_count  : تعداد تکراری‌هایی که نادیده گرفته شدند
        """
        seen: set[str] = self._load_seen()
        existing: List[NewsItem] = self.load_news_items()

        new_items: List[NewsItem] = []
        dupes: int = 0

        for item in candidates:
            if item.uid in seen:
                dupes += 1
            else:
                new_items.append(item)
                seen.add(item.uid)

        if new_items:
            combined = existing + new_items
            self.save_news_items(combined)
            self._save_seen(seen)

        return new_items, dupes

    def get_recent_items(
        self,
        hours: int = 24,
        limit: int = 500,
    ) -> List[NewsItem]:
        """اخبار N ساعت اخیر را برمی‌گرداند."""
        from datetime import timedelta
        cutoff = _utcnow() - timedelta(hours=hours)
        all_items = self.load_news_items()
        recent = [
            i for i in all_items
            if i.fetched_at and i.fetched_at >= cutoff
        ]
        return recent[-limit:]

    def get_unsent_items(self, limit: int = 50) -> List[NewsItem]:
        """اخبار تحلیل‌شده ولی ارسال‌نشده."""
        all_items = self.load_news_items()
        unsent = [
            i for i in all_items
            if i.ai_analyzed and not i.sent_at
        ]
        return unsent[-limit:]

    def mark_items_sent(self, uids: List[str]) -> None:
        """ثبت زمان ارسال برای خبرهای مشخص‌شده."""
        uid_set = set(uids)
        now = _utcnow()
        items = self.load_news_items()
        changed = False
        for item in items:
            if item.uid in uid_set and not item.sent_at:
                item.sent_at = now
                changed = True
        if changed:
            self.save_news_items(items)

    def mark_items_analyzed(self, analyzed: List[NewsItem]) -> None:
        """به‌روزرسانی اطلاعات تحلیل‌شده برای خبرها."""
        uid_map = {i.uid: i for i in analyzed}
        items = self.load_news_items()
        changed = False
        for idx, item in enumerate(items):
            if item.uid in uid_map:
                updated = uid_map[item.uid]
                item.summary     = updated.summary     or item.summary
                item.sentiment   = updated.sentiment   or item.sentiment
                item.priority    = updated.priority    or item.priority
                item.geo_scope   = updated.geo_scope   or item.geo_scope
                item.topics      = updated.topics      or item.topics
                item.keywords    = updated.keywords    or item.keywords
                item.ai_analyzed = updated.ai_analyzed
                items[idx] = item
                changed = True
        if changed:
            self.save_news_items(items)

    # ── run stats ──────────────────────────────────────────────────────────────

    def load_run_stats(self) -> List[dict]:
        """بارگذاری تاریخچه اجراها."""
        data = _load_json(RUN_STATS_FILE, {"runs": []})
        return data.get("runs", [])

    def save_run_stats(self, stats: RunStats) -> None:
        """افزودن آمار یک اجرا به تاریخچه (بیشینه ۱۰۰ اجرا)."""
        runs = self.load_run_stats()
        entry = {
            "started_at":        stats.started_at.isoformat() if stats.started_at else None,
            "finished_at":       stats.finished_at.isoformat() if stats.finished_at else None,
            "duration_seconds":  round(stats.duration_seconds, 2),
            "status":            str(stats.status.value) if hasattr(stats.status, "value") else str(stats.status),
            "note":              stats.note,
            "feeds_attempted":   stats.feeds_attempted,
            "feeds_successful":  stats.feeds_successful,
            "articles_fetched":  stats.articles_fetched,
            "articles_filtered": stats.articles_filtered,
            "articles_new":      stats.articles_new,
            "articles_dupes":    stats.articles_dupes,
            "articles_analyzed": stats.articles_analyzed,
            "articles_sent":     stats.articles_sent,
        }
        runs.append(entry)
        runs = runs[-100:]
        _save_json(RUN_STATS_FILE, {
            "schema_version": "5.1",
            "updated_at": _utcnow().isoformat(),
            "runs": runs,
        })

    def get_last_run(self) -> Optional[dict]:
        """آخرین اجرای ثبت‌شده."""
        runs = self.load_run_stats()
        return runs[-1] if runs else None

    def get_success_rate_24h(self) -> float:
        """نرخ موفقیت اجراهای ۲۴ ساعت اخیر."""
        from datetime import timedelta
        cutoff = _utcnow() - timedelta(hours=24)
        runs = self.load_run_stats()
        recent = []
        for r in runs:
            try:
                started = datetime.fromisoformat(r.get("started_at", ""))
                if started.tzinfo is None:
                    started = started.replace(tzinfo=timezone.utc)
                if started >= cutoff:
                    recent.append(r)
            except Exception:
                pass
        if not recent:
            return 1.0
        ok = sum(1 for r in recent if r.get("status") == "success")
        return ok / len(recent)
