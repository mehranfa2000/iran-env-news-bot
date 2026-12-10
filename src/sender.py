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


# ─── formatters ───────────────────────────────────────────────────────────────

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


def _format_news_message(item: NewsItem) -> str:
    """فرمت‌بندی پیام تلگرام برای یک خبر."""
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
    if len(text) > TELEGRAM_MAX_TEXT_LEN:
        text = text[: TELEGRAM_MAX_TEXT_LEN - 4] + "\n..."
    return text


# ─── low-level API call ───────────────────────────────────────────────────────

def _api_url(method: str) -> str:
    return f"{TELEGRAM_API_BASE}{TELEGRAM_BOT_TOKEN}/{method}"


def _thread_id() -> Optional[int]:
    """شناسه topic (message_thread_id) در صورت تنظیم."""
    if TELEGRAM_TOPIC_ID:
        try:
            return int(TELEGRAM_TOPIC_ID)
        except (ValueError, TypeError):
            pass
    return None


def _post_json(method: str, payload: dict) -> bool:
    """
    ارسال یک درخواست POST به Bot API با مکانیزم retry.

    Returns
    -------
    bool — True اگر موفق بود
    """
    url = _api_url(method)

    for attempt in range(1, TELEGRAM_MAX_RETRIES + 1):
        try:
            resp = requests.post(url, json=payload, timeout=TELEGRAM_TIMEOUT)
            data = resp.json()

            if resp.status_code == 200 and data.get("ok"):
                return True

            # rate limit
            if resp.status_code == 429:
                retry_after = (
                    data.get("parameters", {}).get("retry_after", TELEGRAM_RETRY_DELAY)
                )
                log.warning(
                    "Rate limit — صبر %ds (attempt %d/%d)",
                    retry_after, attempt, TELEGRAM_MAX_RETRIES,
                )
                time.sleep(float(retry_after))
                continue

            log.warning(
                "خطای API: %s | attempt %d/%d",
                data.get("description", resp.status_code),
                attempt, TELEGRAM_MAX_RETRIES,
            )

        except requests.exceptions.Timeout:
            log.warning("Timeout | attempt %d/%d", attempt, TELEGRAM_MAX_RETRIES)

        except Exception as e:
            log.error("خطای ارسال: %s | attempt %d/%d", e, attempt, TELEGRAM_MAX_RETRIES)

        if attempt < TELEGRAM_MAX_RETRIES:
            time.sleep(TELEGRAM_RETRY_DELAY)

    return False


def _post_file(method: str, data: dict, file_field: str, file_path: str) -> bool:
    """
    ارسال یک فایل به Bot API با مکانیزم retry.
    """
    url = _api_url(method)

    for attempt in range(1, TELEGRAM_MAX_RETRIES + 1):
        try:
            with open(file_path, "rb") as f:
                resp = requests.post(
                    url,
                    data=data,
                    files={file_field: f},
                    timeout=TELEGRAM_TIMEOUT * 4,
                )
            rdata = resp.json()

            if resp.status_code == 200 and rdata.get("ok"):
                return True

            if resp.status_code == 429:
                retry_after = (
                    rdata.get("parameters", {}).get("retry_after", TELEGRAM_RETRY_DELAY)
                )
                time.sleep(float(retry_after))
                continue

            log.warning(
                "خطای ارسال فایل: %s | attempt %d/%d",
                rdata.get("description", resp.status_code),
                attempt, TELEGRAM_MAX_RETRIES,
            )

        except FileNotFoundError:
            log.error("فایل یافت نشد: %s", file_path)
            return False

        except requests.exceptions.Timeout:
            log.warning("Timeout ارسال فایل | attempt %d/%d", attempt, TELEGRAM_MAX_RETRIES)

        except Exception as e:
            log.error("خطای ارسال فایل: %s | attempt %d/%d", e, attempt, TELEGRAM_MAX_RETRIES)

        if attempt < TELEGRAM_MAX_RETRIES:
            time.sleep(TELEGRAM_RETRY_DELAY)

    return False


# ─── public API ───────────────────────────────────────────────────────────────

def send_to_telegram(item: NewsItem) -> bool:
    """
    ارسال یک خبر به کانال تلگرام.

    Returns
    -------
    bool — True اگر موفق بود
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        log.warning("TELEGRAM_BOT_TOKEN یا TELEGRAM_CHANNEL_ID تنظیم نشده")
        return False

    payload: dict = {
        "chat_id":                  TELEGRAM_CHANNEL_ID,
        "text":                     _format_news_message(item),
        "parse_mode":               "HTML",
        "disable_web_page_preview": False,
    }

    tid = _thread_id()
    if tid:
        payload["message_thread_id"] = tid

    ok = _post_json("sendMessage", payload)
    if ok:
        log.info("✅ ارسال موفق: %s", item.title[:50])
    else:
        log.warning("❌ ارسال ناموفق: %s", item.title[:50])
    return ok


def send_text_message(
    text:       str,
    chat_id:    Optional[str] = None,
    parse_mode: str = "HTML",
    disable_preview: bool = True,
) -> bool:
    """
    ارسال پیام متنی دلخواه.

    Parameters
    ----------
    text            : متن پیام
    chat_id         : اگر None باشد TELEGRAM_CHANNEL_ID استفاده می‌شود
    parse_mode      : HTML یا Markdown
    disable_preview : غیرفعال‌کردن پیش‌نمایش لینک
    """
    if not TELEGRAM_BOT_TOKEN:
        return False

    target = chat_id or TELEGRAM_CHANNEL_ID
    if not target:
        return False

    payload: dict = {
        "chat_id":                  target,
        "text":                     text[:TELEGRAM_MAX_TEXT_LEN],
        "parse_mode":               parse_mode,
        "disable_web_page_preview": disable_preview,
    }

    tid = _thread_id()
    if tid and target == TELEGRAM_CHANNEL_ID:
        payload["message_thread_id"] = tid

    return _post_json("sendMessage", payload)


def send_document(
    file_path: str,
    caption:   str = "",
    chat_id:   Optional[str] = None,
) -> bool:
    """
    ارسال فایل (PDF / Word) به تلگرام.

    Parameters
    ----------
    file_path : مسیر کامل فایل روی دیسک
    caption   : توضیح کوتاه فایل (اختیاری)
    chat_id   : اگر None باشد TELEGRAM_CHANNEL_ID استفاده می‌شود
    """
    if not TELEGRAM_BOT_TOKEN:
        return False

    target = chat_id or TELEGRAM_CHANNEL_ID
    if not target:
        return False

    data: dict = {
        "chat_id":    target,
        "parse_mode": "HTML",
    }
    if caption:
        data["caption"] = caption[:1024]

    tid = _thread_id()
    if tid and target == TELEGRAM_CHANNEL_ID:
        data["message_thread_id"] = str(tid)

    ok = _post_file("sendDocument", data, "document", file_path)
    if ok:
        log.info("✅ فایل ارسال شد: %s", file_path)
    else:
        log.warning("❌ ارسال فایل ناموفق: %s", file_path)
    return ok


def send_items_batch(
    items:         List[NewsItem],
    delay_seconds: float = 0.5,
) -> int:
    """
    ارسال دسته‌ای اخبار با رعایت rate limit.

    Returns
    -------
    int — تعداد اخبار ارسال‌شده موفق
    """
    sent   = 0
    errors = 0
    batch  = items[:MAX_SEND_PER_RUN]

    for idx, item in enumerate(batch):
        if errors >= SEND_RATE_LIMIT_MAX:
            log.warning("حد مجاز خطا (%d) — توقف ارسال", SEND_RATE_LIMIT_MAX)
            break

        ok = send_to_telegram(item)
        if ok:
            sent += 1
        else:
            errors += 1

        if idx < len(batch) - 1:
            time.sleep(delay_seconds)

    log.info("ارسال دسته‌ای: %d موفق / %d تلاش", sent, len(batch))
    return sent
