# src/sender.py
# ECO Intelligence v5.1 — ارسال اخبار به تلگرام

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


# ─── helpers ──────────────────────────────────────────────────────────────────

def _api_url(method: str) -> str:
    return f"{TELEGRAM_API_BASE}{TELEGRAM_BOT_TOKEN}/{method}"


def _priority_emoji(priority: str) -> str:
    return {
        "critical": "🔴",
        "high":     "🟠",
        "medium":   "🟡",
        "low":      "🟢",
    }.get(priority, "⚪")


def _sentiment_emoji(sentiment: str) -> str:
    return {
        "negative": "📉",
        "positive": "📈",
        "neutral":  "➡️",
    }.get(sentiment, "➡️")


def _geo_label(geo_scope: str) -> str:
    return {
        "local":         "📍 محلی",
        "national":      "🇮🇷 ملی",
        "international": "🌍 بین‌المللی",
    }.get(geo_scope, "🇮🇷 ملی")


def _format_message(item: NewsItem) -> str:
    """فرمت‌بندی پیام تلگرام برای یک خبر."""
    p_emoji = _priority_emoji(item.priority)
    s_emoji = _sentiment_emoji(item.sentiment)
    geo     = _geo_label(item.geo_scope)

    lines = [
        f"{p_emoji} <b>{item.title}</b>",
        "",
        f"📰 منبع: {item.source_name}",
        f"{s_emoji} احساس: {item.sentiment} | {geo}",
    ]

    if item.summary:
        lines.append("")
        lines.append(f"📝 {item.summary}")

    if item.keywords:
        kws = " | ".join(item.keywords[:5])
        lines.append("")
        lines.append(f"🏷 {kws}")

    lines.append("")
    lines.append(f"🔗 <a href='{item.url}'>مشاهده خبر</a>")

    text = "\n".join(lines)

    # کوتاه‌سازی در صورت نیاز
    if len(text) > TELEGRAM_MAX_TEXT_LEN:
        text = text[:TELEGRAM_MAX_TEXT_LEN - 10] + "\n..."

    return text


# ─── low-level API ────────────────────────────────────────────────────────────

def _post(method: str, payload: dict, retries: int = TELEGRAM_MAX_RETRIES) -> bool:
    """ارسال یک درخواست به Bot API تلگرام با retry."""
    url = _api_url(method)

    for attempt in range(1, retries + 1):
        try:
            resp = requests.post(
                url,
                json=payload,
                timeout=TELEGRAM_TIMEOUT,
            )
            data = resp.json()

            if resp.status_code == 200 and data.get("ok"):
                return True

            # rate limit
            if resp.status_code == 429:
                retry_after = data.get("parameters", {}).get("retry_after", TELEGRAM_RETRY_DELAY)
                log.warning("Rate limit — صبر %ds (attempt %d/%d)", retry_after, attempt, retries)
                time.sleep(retry_after)
                continue

            log.warning(
                "خطای API تلگرام: %s | attempt %d/%d",
                data.get("description", resp.status_code),
                attempt, retries,
            )

            if attempt < retries:
                time.sleep(TELEGRAM_RETRY_DELAY)

        except requests.exceptions.Timeout:
            log.warning("Timeout در ارسال — attempt %d/%d", attempt, retries)
            if attempt < retries:
                time.sleep(TELEGRAM_RETRY_DELAY)

        except Exception as e:
            log.error("خطای ارسال: %s — attempt %d/%d", e, attempt, retries)
            if attempt < retries:
                time.sleep(TELEGRAM_RETRY_DELAY)

    return False


# ─── public API ───────────────────────────────────────────────────────────────

def send_to_telegram(item: NewsItem) -> bool:
    """
    ارسال یک خبر به کانال تلگرام.

    Returns
    -------
    bool — True اگر ارسال موفق بود
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        log.warning("TELEGRAM_BOT_TOKEN یا TELEGRAM_CHANNEL_ID تنظیم نشده")
        return False

    text    = _format_message(item)
    payload = {
        "chat_id":    TELEGRAM_CHANNEL_ID,
        "text":       text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }

    # اگر topic_id تنظیم شده باشد
    if TELEGRAM_TOPIC_ID:
        try:
            payload["message_thread_id"] = int(TELEGRAM_TOPIC_ID)
        except (ValueError, TypeError):
            pass

    ok = _post("sendMessage", payload)
    if ok:
        log.info("✅ ارسال موفق: %s", item.title[:50])
    else:
        log.warning("❌ ارسال ناموفق: %s", item.title[:50])
    return ok


def send_text_message(
    text: str,
    chat_id: Optional[str] = None,
    parse_mode: str = "HTML",
) -> bool:
    """
    ارسال پیام متنی دلخواه به تلگرام.

    Parameters
    ----------
    text      : متن پیام
    chat_id   : اگر None باشد، از TELEGRAM_CHANNEL_ID استفاده می‌شود
    parse_mode: HTML یا Markdown
    """
    if not TELEGRAM_BOT_TOKEN:
        return False

    target = chat_id or TELEGRAM_CHANNEL_ID
    if not target:
        return False

    payload = {
        "chat_id":    target,
        "text":       text[:TELEGRAM_MAX_TEXT_LEN],
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }

    if TELEGRAM_TOPIC_ID and target == TELEGRAM_CHANNEL_ID:
        try:
            payload["message_thread_id"] = int(TELEGRAM_TOPIC_ID)
        except (ValueError, TypeError):
            pass

    return _post("sendMessage", payload)


def send_document(
    file_path: str,
    caption:   str = "",
    chat_id:   Optional[str] = None,
) -> bool:
    """
    ارسال فایل (PDF/Word) به تلگرام.

    Parameters
    ----------
    file_path : مسیر کامل فایل
    caption   : توضیح فایل
    chat_id   : اگر None باشد، از TELEGRAM_CHANNEL_ID استفاده می‌شود
    """
    if not TELEGRAM_BOT_TOKEN:
        return False

    target = chat_id or TELEGRAM_CHANNEL_ID
    if not target:
        return False

    url = _api_url("sendDocument")

    payload = {
        "chat_id":    target,
        "parse_mode": "HTML",
    }

    if caption:
        payload["caption"] = caption[:1024]

    if TELEGRAM_TOPIC_ID and target == TELEGRAM_CHANNEL_ID:
        try:
            payload["message_thread_id"] = int(TELEGRAM_TOPIC_ID)
        except (ValueError, TypeError):
            pass

    for attempt in range(1, TELEGRAM_MAX_RETRIES + 1):
        try:
            with open(file_path, "rb") as f:
                resp = requests.post(
                    url,
                    data=payload,
                    files={"document": f},
                    timeout=TELEGRAM_TIMEOUT * 3,  # فایل‌ها زمان بیشتری نیاز دارند
                )
            data = resp.json()
            if resp.status_code == 200 and data.get("ok"):
                log.info("✅ فایل ارسال شد: %s", file_path)
                return True

            if resp.status_code == 429:
                retry_after = data.get("parameters", {}).get("retry_after", TELEGRAM_RETRY_DELAY)
                log.warning("Rate limit فایل — صبر %ds", retry_after)
                time.sleep(retry_after)
                continue

            log.warning("خطای ارسال فایل: %s", data.get("description", resp.status_code))
            if attempt < TELEGRAM_MAX_RETRIES:
                time.sleep(TELEGRAM_RETRY_DELAY)

        except FileNotFoundError:
            log.error("فایل یافت نشد: %s", file_path)
            return False

        except Exception as e:
            log.error("خطای ارسال فایل attempt %d/%d: %s", attempt, TELEGRAM_MAX_RETRIES, e)
            if attempt < TELEGRAM_MAX_RETRIES:
                time.sleep(TELEGRAM_RETRY_DELAY)

    return False


def send_items_batch(
    items:          List[NewsItem],
    delay_seconds:  float = 0.5,
) -> int:
    """
    ارسال دسته‌ای اخبار با رعایت rate limit.

    Returns
    -------
    int — تعداد اخبار ارسال‌شده موفق
    """
    sent      = 0
    errors    = 0
    to_send   = items[:MAX_SEND_PER_RUN]

    for idx, item in enumerate(to_send):
        if errors >= SEND_RATE_LIMIT_MAX:
            log.warning("حد مجاز خطا رسید (%d) — توقف ارسال", SEND_RATE_LIMIT_MAX)
            break

        ok = send_to_telegram(item)
        if ok:
            sent += 1
        else:
            errors += 1

        if idx < len(to_send) - 1:
            time.sleep(delay_seconds)

    log.info("ارسال دسته‌ای: %d موفق / %d تلاش", sent, len(to_send))
    return sent
