# src/sender.py
# ECO Intelligence v5.1 — ارسال اخبار به کانال تلگرام

from __future__ import annotations

import time
from typing import List, Optional

import requests

from src.config import (
    MAX_SEND_PER_RUN,
    SEND_RATE_LIMIT_MAX,
    TELEGRAM_API_BASE,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHANNEL_ID,
    TELEGRAM_MAX_RETRIES,
    TELEGRAM_MAX_TEXT_LEN,
    TELEGRAM_RETRY_DELAY,
    TELEGRAM_TIMEOUT,
    TELEGRAM_TOPIC_ID,
)
from src.models import NewsItem

try:
    from src.logging_setup import setup_pipeline_logger
    log = setup_pipeline_logger()
except Exception:
    import logging
    log = logging.getLogger(__name__)


def _priority_emoji(priority: str) -> str:
    return {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}.get(priority, "⚪")


def _sentiment_emoji(sentiment: str) -> str:
    return {"negative": "📉", "positive": "📈", "neutral": "➡️"}.get(sentiment, "➡️")


def _geo_label(geo_scope: str) -> str:
    return {"local": "📍 محلی", "national": "🇮🇷 ملی", "international": "🌍 بین‌المللی"}.get(geo_scope, "🇮🇷 ملی")


def _format_news_message(item: NewsItem) -> str:
    lines = [
        f"{_priority_emoji(item.priority)} <b>{item.title}</b>",
        "",
        f"📰 {item.source_name}",
        f"{_sentiment_emoji(item.sentiment)} {item.sentiment} | {_geo_label(item.geo_scope)}",
    ]

    if item.summary:
        lines += ["", f"📝 {item.summary}"]

    if item.keywords:
        kws = " · ".join(item.keywords[:5])
        lines += ["", f"🏷 {kws}"]

    lines += ["", f'🔗 <a href="{item.url}">مشاهده خبر</a>']
    text = "\n".join(lines)
    return text[:TELEGRAM_MAX_TEXT_LEN - 4] + "\n..." if len(text) > TELEGRAM_MAX_TEXT_LEN else text


def _api_url(method: str) -> str:
    return f"{TELEGRAM_API_BASE}{TELEGRAM_BOT_TOKEN}/{method}"


def _post_json(method: str, payload: dict) -> bool:
    url = _api_url(method)
    for attempt in range(1, TELEGRAM_MAX_RETRIES + 1):
        try:
            resp = requests.post(url, json=payload, timeout=TELEGRAM_TIMEOUT)
            data = resp.json()
            if resp.status_code == 200 and data.get("ok"):
                return True
            if resp.status_code == 429:
                retry_after = data.get("parameters", {}).get("retry_after", TELEGRAM_RETRY_DELAY)
                time.sleep(float(retry_after))
                continue
        except Exception as e:
            log.error("خطای ارسال تلگرام: %s (تلاش %d/%d)", e, attempt, TELEGRAM_MAX_RETRIES)
        if attempt < TELEGRAM_MAX_RETRIES:
            time.sleep(TELEGRAM_RETRY_DELAY)
    return False


def send_to_telegram(item: NewsItem) -> bool:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        return False
    payload = {
        "chat_id": TELEGRAM_CHANNEL_ID,
        "text": _format_news_message(item),
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    if TELEGRAM_TOPIC_ID:
        try:
            payload["message_thread_id"] = int(TELEGRAM_TOPIC_ID)
        except ValueError:
            pass
    return _post_json("sendMessage", payload)


def send_text_message(text: str, chat_id: Optional[str] = None) -> bool:
    if not TELEGRAM_BOT_TOKEN:
        return False
    target = chat_id or TELEGRAM_CHANNEL_ID
    if not target:
        return False
    return _post_json("sendMessage", {"chat_id": target, "text": text[:TELEGRAM_MAX_TEXT_LEN], "parse_mode": "HTML"})
