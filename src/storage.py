# src/storage.py
# ECO Intelligence v5.1 — ذخیره‌سازی اخبار و آمار اجرا

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.config import (
    MAX_NEWS_ITEMS,
    NEWS_FILE,
    RUN_STATS_FILE,
    SEEN_UIDS_FILE,
)
from src.models import NewsItem, RunStats
from src.utils import _utcnow

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


# ─── JSON helpers ─────────────────────────────────────────────────────────────

def _load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    os.replace(tmp, str(path))


# ─── NewsItem serialization ───────────────────────────────────────────────────

def _item_to_dict(item: NewsItem) -> dict:
    return {
        "uid":           item.uid,
        "title":         item.title,
        "url":           item.url,
        "source_name":   item.source_name,
        "language":      item.language,
        "published_at":  item.published_at.isoformat() if item.published_at else None,
        "fetched_at":    item.fetched_at.isoformat()   if item.fetched_at   else None,
        "summary":       item.summary,
        "full_text":     item.full_text,
        "keywords":      item.keywords,
        "sentiment":     item.sentiment,
        "priority":      item.priority,
        "geo_scope":     item.geo_scope,
        "topics":        item.topics,
        "ai_analyzed":   item.ai_analyzed,
        "sent_at":       item.sent_at.isoformat() if item.sent_at else None,
        "keyword_score": item.keyword_score,
    }


def _dict_to_item(d: dict) -> NewsItem:
    def _dt(val) -> Optional[datetime]:
        if not val:
            return None
        try:
            dt = datetime.fromisoformat(val)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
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
        keyword_score=d.get("keyword_score", 0),
    )
    return item


# ─── Storage ─────────────────────────────────────────────────────────────────

class Storage:
    """مدیریت مرکزی ذخیره‌سازی."""

    def __init__(self) -> None:
        Path(NEWS_FILE).parent.mkdir(parents=True, exist_ok=True)

    # ══ seen UIDs ══════════════════════════════════════════════════════════════

    def _load_seen(self) -> set[str]:
        raw = _load_json(Path(SEEN_UIDS_FILE), {})
        if isinstance(raw, list):
            return set(raw)
        return set(raw.get("uids", []))

    def _save_seen(self, seen: set[str]) -> None:
        _save_json(Path(SEEN_UIDS_FILE), {
            "schema_version": "5.1",
            "updated_at":     _utcnow().isoformat(),
            "uids":           sorted(seen),
        })

    # ══ news items ═════════════════════════════════════════════════════════════

    def load_news_items(self) -> List[NewsItem]:
        raw = _load_json(Path(NEWS_FILE), {})
        if isinstance(raw, list):
            rows = raw
        else:
            rows = raw.get("items", [])
        items = []
        for d in rows:
            try:
                items.append(_dict_to_item(d))
            except Exception:
                pass
        return items

    def save_news_items(self, items: List[NewsItem]) -> None:
        trimmed = items[-MAX_NEWS_ITEMS:]
        _save_json(Path(NEWS_FILE), {
            "schema_version": "5.1",
            "updated_at":     _utcnow().isoformat(),
            "total":          len(trimmed),
            "items":          [_item_to_dict(i) for i in trimmed],
        })

    def add_news_items(
        self, candidates: List[NewsItem]
    ) -> Tuple[List[NewsItem], int]:
        """
        افزودن خبرهای غیرتکراری.

        Returns
        -------
        (new_items, dupes_count)
        """
        seen     = self._load_seen()
        existing = self.load_news_items()
        new_items: List[NewsItem] = []
        dupes = 0

        for item in candidates:
            if item.uid in seen:
                dupes += 1
            else:
                new_items.append(item)
                seen.add(item.uid)

        if new_items:
            self.save_news_items(existing + new_items)
            self._save_seen(seen)

        return new_items, dupes

    def get_recent_items(
        self, hours: int = 24, limit: int = 500
    ) -> List[NewsItem]:
        from datetime import timedelta
        cutoff = _utcnow() - timedelta(hours=hours)
        return [
            i for i in self.load_news_items()
            if i.fetched_at and i.fetched_at >= cutoff
        ][-limit:]

    def get_unsent_items(self, limit: int = 50) -> List[NewsItem]:
        return [
            i for i in self.load_news_items()
            if i.ai_analyzed and not i.sent_at
        ][-limit:]

    def mark_items_sent(self, uids: List[str]) -> None:
        uid_set = set(uids)
        now     = _utcnow()
        items   = self.load_news_items()
        changed = False
        for item in items:
            if item.uid in uid_set and not item.sent_at:
                item.sent_at = now
                changed = True
        if changed:
            self.save_news_items(items)

    def mark_items_analyzed(self, analyzed: List[NewsItem]) -> None:
        uid_map = {i.uid: i for i in analyzed}
        items   = self.load_news_items()
        changed = False
        for idx, item in enumerate(items):
            if item.uid in uid_map:
                src = uid_map[item.uid]
                item.summary     = src.summary     or item.summary
                item.sentiment   = src.sentiment   or item.sentiment
                item.priority    = src.priority    or item.priority
                item.geo_scope   = src.geo_scope   or item.geo_scope
                item.topics      = src.topics      or item.topics
                item.keywords    = src.keywords    or item.keywords
                item.ai_analyzed = src.ai_analyzed
                items[idx] = item
                changed = True
        if changed:
            self.save_news_items(items)

    # ══ run stats ══════════════════════════════════════════════════════════════

    def load_run_stats(self) -> List[dict]:
        raw = _load_json(Path(RUN_STATS_FILE), {})
        if isinstance(raw, list):
            return [r for r in raw if isinstance(r, dict)]
        runs = raw.get("runs", [])
        return [r for r in runs if isinstance(r, dict)]

    def save_run_stats(self, stats: RunStats) -> None:
        runs = self.load_run_stats()
        status_val = (
            stats.status.value
            if hasattr(stats.status, "value")
            else str(stats.status)
        )
        entry = {
            "started_at":        stats.started_at.isoformat()  if stats.started_at  else None,
            "finished_at":       stats.finished_at.isoformat() if stats.finished_at else None,
            "duration_seconds":  round(stats.duration_seconds, 2),
            "status":            status_val,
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
        _save_json(Path(RUN_STATS_FILE), {
            "schema_version": "5.1",
            "updated_at":     _utcnow().isoformat(),
            "runs":           runs[-100:],
        })

    def get_last_run(self) -> Optional[dict]:
        runs = self.load_run_stats()
        return runs[-1] if runs else None

    def get_success_rate_24h(self) -> float:
        from datetime import timedelta
        cutoff = _utcnow() - timedelta(hours=24)
        recent = []
        for r in self.load_run_stats():
            try:
                dt = datetime.fromisoformat(r.get("started_at", ""))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt >= cutoff:
                    recent.append(r)
            except Exception:
                pass
        if not recent:
            return 1.0
        ok = sum(1 for r in recent if r.get("status") == "success")
        return ok / len(recent)
