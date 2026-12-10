# src/sender.py
# ECO INTELLIGENCE v5.1 — ارسال خبر به تلگرام

from __future__ import annotations

import logging
import time
from typing import List, Optional

import requests

from src.config import (
    SEND_MAX_PER_RUN,
    SEND_RATE_LIMIT_DELAY,
    SEND_RATE_LIMIT_MAX,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHANNEL_ID,
    TELEGRAM_TOPIC_ID,
)
from src.models import NewsItem
from src.utils import truncate

log = logging.getLogger("eco.pipeline.sender")

# endpoint تلگرام
_TG_API = "https://api.telegram.org/bot{token}/{method}"

# حداکثر طول پیام تلگرام
_MAX_MSG_LEN = 4096


# ══════════════════════════════════════════════════════════════════════
#  تابع اصلی
# ══════════════════════════════════════════════════════════════════════

def send_to_telegram(items: List[NewsItem]) -> int:
    """
    خبرها را به کانال تلگرام ارسال می‌کند.

    Args:
        items: لیست NewsItem — باید از قبل فیلتر و مرتب شده باشد

    Returns:
        تعداد پیام‌های ارسال‌شده
    """
    if not items:
        log.info("هیچ خبری برای ارسال وجود ندارد")
        return 0

    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        log.error("TELEGRAM_BOT_TOKEN یا TELEGRAM_CHANNEL_ID تنظیم نشده")
        return 0

    to_send = items[:SEND_MAX_PER_RUN]
    sent    = 0

    log.info("ارسال %d خبر به تلگرام", len(to_send))

    for idx, item in enumerate(to_send, start=1):
        text = _format_message(item)
        ok   = _send_message_with_retry(text)

        if ok:
            item.sent_to_telegram = True
            sent += 1
            log.debug("[%d/%d] ✅ ارسال شد: %s", idx, len(to_send), item.title[:50])
        else:
            log.warning("[%d/%d] ❌ ارسال ناموفق: %s", idx, len(to_send), item.title[:50])

        # تأخیر بین پیام‌ها
        if idx < len(to_send):
            time.sleep(SEND_RATE_LIMIT_DELAY)

    log.info("ارسال تمام شد: %d/%d موفق", sent, len(to_send))
    return sent


# ══════════════════════════════════════════════════════════════════════
#  فرمت پیام
# ══════════════════════════════════════════════════════════════════════

def _format_message(item: NewsItem) -> str:
    """پیام تلگرام را از NewsItem می‌سازد."""

    # ── آیکون اولویت ──────────────────────────────────────────────────
    score = item.priority_score or 0
    if score >= 7:
        icon = "🔴"
    elif score >= 4:
        icon = "🟡"
    else:
        icon = "🟢"

    # ── آیکون sentiment ───────────────────────────────────────────────
    sentiment_icon = {
        "منفی": "⚠️",
        "مثبت": "✅",
        "خنثی": "ℹ️",
    }.get(item.sentiment or "", "ℹ️")

    # ── عنوان ────────────────────────────────────────────────────────
    title = truncate(item.title or "بدون عنوان", 200)

    # ── خلاصه AI یا متن عادی ─────────────────────────────────────────
    summary_text = ""
    if item.ai_summary:
        summary_text = truncate(item.ai_summary, 300)
    elif item.summary:
        summary_text = truncate(item.summary, 250)

    # ── اقدام مورد نیاز ──────────────────────────────────────────────
    action_text = ""
    if item.action_needed:
        action_text = f"\n📌 <b>اقدام:</b> {truncate(item.action_needed, 150)}"

    # ── منبع و زمان ───────────────────────────────────────────────────
    source = item.source_name or "نامشخص"

    pub_str = ""
    if item.published_at:
        try:
            from src.utils import shamsi_date_of
            pub_str = shamsi_date_of(item.published_at)
        except Exception:
            pub_str = item.published_at.strftime("%Y-%m-%d")

    # ── ساخت پیام ────────────────────────────────────────────────────
    lines = [
        f"{icon} {sentiment_icon} <b>{_escape_html(title)}</b>",
        "",
    ]

    if summary_text:
        lines.append(_escape_html(summary_text))
        lines.append("")

    if action_text:
        lines.append(action_text)
        lines.append("")

    # footer
    footer_parts = [f"📰 {_escape_html(source)}"]
    if pub_str:
        footer_parts.append(pub_str)

    lines.append(" | ".join(footer_parts))

    if item.url:
        lines.append(f'🔗 <a href="{item.url}">مشاهده خبر</a>')

    # محدودیت طول
    msg = "\n".join(lines)
    if len(msg) > _MAX_MSG_LEN:
        msg = msg[:_MAX_MSG_LEN - 10] + "\n…"

    return msg


def _escape_html(text: str) -> str:
    """کاراکترهای خاص HTML را escape می‌کند."""
    return (
        text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


# ══════════════════════════════════════════════════════════════════════
#  ارسال به API تلگرام
# ══════════════════════════════════════════════════════════════════════

def _send_message_with_retry(text: str) -> bool:
    """
    پیام را با retry برای خطای ۴۲۹ ارسال می‌کند.

    Returns:
        True اگر موفق، False در غیر این صورت
    """
    for attempt in range(1, SEND_RATE_LIMIT_MAX + 1):
        status, retry_after = _send_message(text)

        if status == "ok":
            return True

        if status == "rate_limit":
            wait = retry_after or (10 * attempt)
            log.warning(
                "429 rate limit (تلاش %d/%d) — صبر %ds",
                attempt, SEND_RATE_LIMIT_MAX, wait,
            )
            time.sleep(wait)
            continue

        if status == "error":
            return False

    log.error("ارسال بعد از %d تلاش ناموفق بود", SEND_RATE_LIMIT_MAX)
    return False


def _send_message(
    text: str,
    parse_mode: str = "HTML",
    disable_web_page_preview: bool = False,
) -> tuple[str, Optional[int]]:
    """
    یک درخواست sendMessage به API تلگرام می‌زند.

    Returns:
        ("ok", None) | ("rate_limit", retry_after) | ("error", None)
    """
    url = _TG_API.format(token=TELEGRAM_BOT_TOKEN, method="sendMessage")

    payload: dict = {
        "chat_id":                  TELEGRAM_CHANNEL_ID,
        "text":                     text,
        "parse_mode":               parse_mode,
        "disable_web_page_preview": disable_web_page_preview,
    }

    # اگر TOPIC_ID تنظیم شده (supergroup با topic)
    if TELEGRAM_TOPIC_ID:
        try:
            payload["message_thread_id"] = int(TELEGRAM_TOPIC_ID)
        except ValueError:
            pass

    try:
        resp = requests.post(url, json=payload, timeout=15)

        if resp.status_code == 200:
            return "ok", None

        if resp.status_code == 429:
            # زمان انتظار از هدر یا body
            retry_after = None
            try:
                data = resp.json()
                retry_after = (
                    data.get("parameters", {}).get("retry_after")
                    or data.get("retry_after")
                )
            except Exception:
                pass
            return "rate_limit", retry_after

        # سایر خطاها
        try:
            err_data = resp.json()
            desc = err_data.get("description", resp.text[:100])
        except Exception:
            desc = resp.text[:100]

        log.error("تلگرام خطا %d: %s", resp.status_code, desc)
        return "error", None

    except requests.Timeout:
        log.warning("تلگرام timeout")
        return "error", None

    except requests.RequestException as exc:
        log.error("تلگرام connection error: %s", exc)
        return "error", None


# ══════════════════════════════════════════════════════════════════════
#  ارسال پیام ساده (برای گزارش‌ها و هشدارها)
# ══════════════════════════════════════════════════════════════════════

def send_text_message(
    text: str,
    parse_mode: str = "HTML",
    disable_web_page_preview: bool = True,
) -> bool:
    """
    یک پیام متنی ساده به کانال ارسال می‌کند.
    برای گزارش‌های مدیریتی و هشدارها استفاده می‌شود.

    Returns:
        True اگر موفق
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        log.error("کلیدهای تلگرام تنظیم نشده‌اند")
        return False

    # تقسیم پیام‌های بلند
    chunks = _split_message(text)
    success = True

    for idx, chunk in enumerate(chunks, start=1):
        status, retry_after = _send_message(
            chunk,
            parse_mode=parse_mode,
            disable_web_page_preview=disable_web_page_preview,
        )
        if status != "ok":
            # یک بار retry برای rate limit
            if status == "rate_limit":
                time.sleep(retry_after or 10)
                status, _ = _send_message(chunk, parse_mode=parse_mode)
            if status != "ok":
                success = False
                log.error("ارسال chunk %d ناموفق", idx)

        if idx < len(chunks):
            time.sleep(SEND_RATE_LIMIT_DELAY)

    return success


def send_document(
    file_path: str,
    caption: str = "",
) -> bool:
    """
    یک فایل (PDF یا Word) به کانال ارسال می‌کند.

    Returns:
        True اگر موفق
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        return False

    if not __import__("os").path.exists(file_path):
        log.error("فایل یافت نشد: %s", file_path)
        return False

    url = _TG_API.format(token=TELEGRAM_BOT_TOKEN, method="sendDocument")

    params: dict = {"chat_id": TELEGRAM_CHANNEL_ID}
    if caption:
        params["caption"] = truncate(caption, 1024)
    if TELEGRAM_TOPIC_ID:
        try:
            params["message_thread_id"] = int(TELEGRAM_TOPIC_ID)
        except ValueError:
            pass

    try:
        with open(file_path, "rb") as fh:
            resp = requests.post(
                url,
                data=params,
                files={"document": fh},
                timeout=60,
            )

        if resp.status_code == 200:
            log.info("فایل ارسال شد: %s", file_path)
            return True

        log.error("ارسال فایل خطا %d: %s", resp.status_code, resp.text[:100])
        return False

    except Exception as exc:
        log.error("ارسال فایل exception: %s", exc)
        return False


def _split_message(text: str, max_len: int = _MAX_MSG_LEN) -> List[str]:
    """پیام بلند را به chunk های مجاز تقسیم می‌کند."""
    if len(text) <= max_len:
        return [text]

    chunks = []
    while text:
        if len(text) <= max_len:
            chunks.append(text)
            break
        # برش در آخرین newline قبل از حد مجاز
        cut = text.rfind("\n", 0, max_len)
        if cut == -1:
            cut = max_len
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")

    return chunks
