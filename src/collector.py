# src/collector.py
# ECO Intelligence v5.1 — جمع‌آوری اخبار از همه منابع RSS

from __future__ import annotations

import hashlib
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import List, Optional

import requests

from src.config import (
    FEED_TIMEOUT_SECONDS,
    HTTP_HEADERS,
    MAX_ITEMS_PER_FEED,
    get_all_feeds,
)
from src.models import NewsItem
from src.utils import _utcnow

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


def _make_uid(url: str, title: str) -> str:
    raw = f"{url.strip()}::{title.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _clean_html(text: str) -> str:
    if not text:
        return ""
    try:
        from bs4 import BeautifulSoup
        return BeautifulSoup(text, "html.parser").get_text(separator=" ").strip()
    except Exception:
        clean = re.sub(r'<[^>]+>', ' ', text)
        return re.sub(r'\s+', ' ', clean).strip()


def _parse_xml_fallback(xml_content: bytes, feed_name: str, lang: str) -> List[NewsItem]:
    items: List[NewsItem] = []
    try:
        root = ET.fromstring(xml_content)
        channel = root.find('channel')
        entries = channel.findall('item') if channel is not None else root.findall('{http://www.w3.org/2005/Atom}entry')
        
        for entry in entries[:MAX_ITEMS_PER_FEED]:
            title_el = entry.find('title') or entry.find('{http://www.w3.org/2005/Atom}title')
            link_el = entry.find('link') or entry.find('{http://www.w3.org/2005/Atom}link')
            desc_el = entry.find('description') or entry.find('{http://www.w3.org/2005/Atom}summary')
            
            title = title_el.text.strip() if title_el is not None and title_el.text else ""
            url = link_el.text.strip() if link_el is not None and link_el.text else (link_el.attrib.get('href', '') if link_el is not None else "")
                
            if not title or not url:
                continue
                
            summary = _clean_html(desc_el.text) if desc_el is not None and desc_el.text else ""
            if len(summary) > 500:
                summary = summary[:497] + "..."
                
            items.append(NewsItem(
                uid=_make_uid(url, title),
                title=title,
                url=url,
                source_name=feed_name,
                language=lang,
                published_at=_utcnow(),
                fetched_at=_utcnow(),
                summary=summary,
                full_text="",
                keywords=[],
                sentiment="neutral",
                priority="medium",
                geo_scope="national",
                topics=[],
                ai_analyzed=False,
                sent_at=None,
                keyword_score=0,
            ))
    except Exception as e:
        log.debug("خطا در پارس XML fallback: %s", e)
    return items


def _fetch_feed(feed_cfg: dict) -> dict:
    feed_name = feed_cfg.get("name", "unknown")
    url       = feed_cfg.get("url",  "")
    lang      = feed_cfg.get("lang", "fa")
    start     = time.monotonic()

    if not url:
        return {"feed_name": feed_name, "success": False, "items": [], "error": "URL خالی", "elapsed_ms": 0}

    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=FEED_TIMEOUT_SECONDS, allow_redirects=True)
        elapsed_ms = int((time.monotonic() - start) * 1000)

        if resp.status_code != 200:
            log.warning("❌ %s | HTTP %s | %dms", feed_name, resp.status_code, elapsed_ms)
            return {"feed_name": feed_name, "success": False, "items": [], "error": f"HTTP {resp.status_code}", "elapsed_ms": elapsed_ms}

        items: List[NewsItem] = []
        try:
            import feedparser
            parsed = feedparser.parse(resp.content)
            entries = parsed.get("entries", [])
            for entry in entries[:MAX_ITEMS_PER_FEED]:
                title = getattr(entry, "title", "").strip()
                link = getattr(entry, "link", "").strip()
                if title and link:
                    summary = ""
                    for attr in ("summary", "description", "content"):
                        raw = getattr(entry, attr, None)
                        if raw:
                            if isinstance(raw, list) and raw:
                                raw = raw[0].get("value", "")
                            summary = _clean_html(str(raw))
                            if summary:
                                break
                    if len(summary) > 500:
                        summary = summary[:497] + "..."
                    items.append(NewsItem(
                        uid=_make_uid(link, title),
                        title=title,
                        url=link,
                        source_name=feed_name,
                        language=lang,
                        published_at=_utcnow(),
                        fetched_at=_utcnow(),
                        summary=summary,
                        full_text="",
                        keywords=[],
                        sentiment="neutral",
                        priority="medium",
                        geo_scope="national",
                        topics=[],
                        ai_analyzed=False,
                        sent_at=None,
                        keyword_score=0,
                    ))
        except ImportError:
            items = _parse_xml_fallback(resp.content, feed_name, lang)

        log.info("✅ %s | %d خبر | %dms", feed_name, len(items), elapsed_ms)
        return {"feed_name": feed_name, "success": True, "items": items, "error": "", "elapsed_ms": elapsed_ms}

    except Exception as e:
        elapsed_ms = int((time.monotonic() - start) * 1000)
        log.warning("❌ %s | %s | %dms", feed_name, e, elapsed_ms)
        return {"feed_name": feed_name, "success": False, "items": [], "error": str(e), "elapsed_ms": elapsed_ms}


def collect_all_feeds() -> List[dict]:
    all_feeds = get_all_feeds()
    log.info("شروع جمع‌آوری از %d منبع", len(all_feeds))
    results = [_fetch_feed(f) for f in all_feeds]
    successful = sum(1 for r in results if r["success"])
    total_items = sum(len(r["items"]) for r in results)
    log.info("جمع‌آوری تمام شد: %d/%d منبع موفق | %d خبر", successful, len(all_feeds), total_items)
    return results
