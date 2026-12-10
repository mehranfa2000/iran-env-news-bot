# src/sender.py
# -*- coding: utf-8 -*-
"""
Sender (v5.1)
-------------
وظیفه: ارسال NewsItem های تأیید‌شده به کانال/گروه تلگرام.

ویژگی‌های کلیدی:
- ارسال با Telegram Bot API (requests - رایگان، بدون کتابخانه اضافه)
- فرمت‌بندی پیام فارسی با HTML parse_mode
- مدیریت rate limit 429 (بدون حلقه بی‌نهایت): حداکثر SEND_RATE_LIMIT_MAX بار
- backoff نمایی بین تلاش‌های مجدد
- پشتیبانی از ارسال تصویر (sendPhoto) و fallback به sendMessage
- ثبت وضعیت ارسال در NewsItem.sent_ok / sent_at_utc
- ارسال برخی دسته‌ها با ایموجی و برچسب اولویت
- تمام ثابت‌ها از config.py (بدون تعریف موازی)
"""

from __future__ import annotations

import logging
import time
from typing import Dict, Iterable, List, Optional, Tuple

import requests

from .config import (
    SEND_RATE_LIMIT_MAX,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHANNEL_ID,
    TELEGRAM_TOPIC_ID,
    ORG_NAME,
    CATEGORY_MAP,
    DEFAULT_CATEGORY,
)
from .models import NewsItem, Priority, Sentiment
from .utils import (
    escape_html,
    gregorian_to_shamsi_full,
    is_image_url,
    is_valid_url,
    truncate,
    utcnow,
)

log = logging.getLogger(__name__)

# -------------------------
# ثابت‌های ارسال
# -------------------------

_TG_API = "https://api.telegram.org/bot{token}/{method}"
_DEFAULT_TIMEOUT = 20          # ثانیه برای هر درخواست
_RETRY_DELAYS = (5, 15, 30, 60, 120)  # backoff بین retryها (ثانیه)
_MAX_CAPTION_LEN = 1024        # محدودیت تلگرام برای caption عکس
_MAX_MSG_LEN = 4096            # محدودیت تلگرام برای متن پیام
_CONNECT_TIMEOUT = 10          # ثانیه برای مرحله اتصال


# -------------------------
# ایموجی و برچسب
# -------------------------

_PRIORITY_EMOJI: Dict[str, str] = {
    Priority.CRITICAL.value: "🚨",
    Priority.HIGH.value:     "🔴",
    Priority.MEDIUM.value:   "🟡",
    Priority.LOW.value:      "⚪",
}

_SENTIMENT_EMOJI: Dict[str, str] = {
    Sentiment.POSITIVE.value: "✅",
    Sentiment.NEGATIVE.value: "⚠️",
    Sentiment.NEUTRAL.value:  "ℹ️",
}


def _priority_emoji(item: NewsItem) -> str:
    return _PRIORITY_EMOJI.get(item.priority, "🟡")


def _sentiment_emoji(item: NewsItem) -> str:
    return _SENTIMENT_EMOJI.get(item.sentiment, "")


def _category_emoji(item: NewsItem) -> str:
    cfg = CATEGORY_MAP.get(item.category or DEFAULT_CATEGORY)
    if cfg:
        return getattr(cfg, "emoji", "📰") or "📰"
    return "📰"


def _category_label(item: NewsItem) -> str:
    cfg = CATEGORY_MAP.get(item.category or DEFAULT_CATEGORY)
    if cfg:
        return getattr(cfg, "label_fa", item.category) or item.category or ""
    return item.category or ""


# -------------------------
# فرمت‌بندی پیام
# -------------------------

def _geo_line(item: NewsItem) -> str:
    if item.geo_scope == "provincial" and item.geo_province:
        return f"📍 {escape_html(item.geo_province)}"
    if item.geo_scope == "international":
        return "🌍 بین‌المللی"
    return "🇮🇷 ملی"


def _make_message_html(item: NewsItem, include_summary: bool = True) -> str:
    """
    ساخت پیام HTML برای تلگرام.
    """
    p_em  = _priority_emoji(item)
    s_em  = _sentiment_emoji(item)
    c_em  = _category_emoji(item)
    c_lbl = _category_label(item)

    # خط اول: اولویت + دسته + sentiment
    header = f"{p_em} {c_em} <b>{escape_html(c_lbl)}</b>"
    if s_em:
        header += f"  {s_em}"

    # عنوان
    title_txt = escape_html(truncate(item.title or "(بدون عنوان)", 220))
    title_line = f"\n📌 <b>{title_txt}</b>"

    # خلاصه
    summary_line = ""
    if include_summary and item.summary:
        summary_txt = escape_html(truncate(item.summary, 400))
        summary_line = f"\n\n{summary_txt}"

    # جغرافیا
    geo_line = f"\n\n{_geo_line(item)}"

    # منبع + تاریخ
    source_name = escape_html(item.source_name or "")
    published_fa = gregorian_to_shamsi_full(item.published_dt) if item.published_dt else ""
    source_line = f"\n🗞 {source_name}"
    if published_fa:
        source_line += f"  |  🕐 {escape_html(published_fa)}"

    # لینک
    link_line = ""
    if item.link and is_valid_url(item.link):
        link_line = f"\n🔗 <a href=\"{item.link}\">ادامه خبر</a>"

    # برچسب سازمان
    org_tag = ""
    if item.related_to_org:
        org_tag = f"\n\n🏛 <i>مرتبط با {escape_html(ORG_NAME)}</i>"

    # برچسب فرصت
    opp_tag = ""
    if item.is_opportunity:
        opp_tag = "\n💡 <i>فرصت</i>"

    # footer
    footer = f"\n\n<code>#{item.uid}</code>"

    full = "".join([
        header,
        title_line,
        summary_line,
        geo_line,
        source_line,
        link_line,
        org_tag,
        opp_tag,
        footer,
    ])

    return truncate(full, _MAX_MSG_LEN, suffix="…")


def _make_caption_html(item: NewsItem) -> str:
    """
    نسخه کوتاه‌شده برای caption عکس (۱۰۲۴ کاراکتر).
    """
    full = _make_message_html(item, include_summary=False)
    return truncate(full, _MAX_CAPTION_LEN, suffix="…")


# -------------------------
# API call helper
# -------------------------

def _api_url(method: str) -> str:
    return _TG_API.format(token=TELEGRAM_BOT_TOKEN, method=method)


def _post(method: str, payload: dict, timeout: int = _DEFAULT_TIMEOUT) -> Tuple[bool, dict]:
    """
    یک POST به Telegram API می‌زند.
    خروجی: (ok:bool, response_json:dict)
    """
    url = _api_url(method)
    try:
        resp = requests.post(url, json=payload, timeout=(_CONNECT_TIMEOUT, timeout))
        data = resp.json()
        ok = bool(data.get("ok"))
        return ok, data
    except Exception as e:
        log.debug("TG API exception: %s", e, exc_info=True)
        return False, {"description": str(e)}


def _build_base_payload(text_or_caption: str, is_caption: bool = False) -> dict:
    """
    payload پایه برای chat_id / message_thread_id.
    """
    key = "caption" if is_caption else "text"
    p: dict = {
        "chat_id": TELEGRAM_CHANNEL_ID,
        "parse_mode": "HTML",
        key: text_or_caption,
        "disable_web_page_preview": False,
    }
    if TELEGRAM_TOPIC_ID:
        try:
            p["message_thread_id"] = int(TELEGRAM_TOPIC_ID)
        except (ValueError, TypeError):
            pass
    return p


# -------------------------
# ارسال با retry (بدون حلقه بی‌نهایت)
# -------------------------

def _send_with_retry(method: str, payload: dict) -> Tuple[bool, str]:
    """
    ارسال با حداکثر SEND_RATE_LIMIT_MAX بار تلاش مجدد در صورت 429.
    هر خطای غیر 429 بعد از یک تلاش نتیجه می‌دهد.

    خروجی: (success, error_msg)
    """
    max_rate_retries = max(1, int(SEND_RATE_LIMIT_MAX))
    rate_retries = 0

    while True:
        ok, data = _post(method, payload)

        if ok:
            return True, ""

        # بررسی 429
        error_code = data.get("error_code")
        description = str(data.get("description") or "")

        is_rate_limit = (
            error_code == 429
            or "too many requests" in description.lower()
            or "retry_after" in description.lower()
        )

        if is_rate_limit:
            rate_retries += 1
            if rate_retries >= max_rate_retries:
                # از حلقه خارج می‌شویم — بدون گیر کردن
                msg = f"rate_limit: از سقف تلاش مجدد ({max_rate_retries}) گذشتیم"
                log.warning("Sender: %s", msg)
                return False, msg

            # retry_after از تلگرام (اگر داد)
            retry_after = data.get("parameters", {}).get("retry_after")
            if retry_after:
                delay = max(1, int(retry_after)) + 2
            else:
                # backoff از لیست از پیش‌تعریف‌شده
                delay_index = min(rate_retries - 1, len(_RETRY_DELAYS) - 1)
                delay = _RETRY_DELAYS[delay_index]

            log.info("Sender: 429 rate limit — sleep %ss (try %s/%s)", delay, rate_retries, max_rate_retries)
            time.sleep(delay)
            continue  # تلاش مجدد

        # خطای غیر rate-limit: یک بار با متن کوتاه‌تر تلاش نمی‌کنیم (تلاش مجدد غیر ضروری)
        msg = f"error_code={error_code} | {description[:200]}"
        log.warning("Sender: TG API error — %s", msg)
        return False, msg


# -------------------------
# ارسال یک خبر
# -------------------------

def send_one(item: NewsItem) -> bool:
    """
    ارسال یک NewsItem به تلگرام.
    - اگر تصویر داشت و URL معتبر بود: sendPhoto
    - وگرنه: sendMessage
    - نتیجه ارسال در item.sent_ok و item.sent_at_utc ثبت می‌شود.

    خروجی: True اگر موفق
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        log.error("Sender: TELEGRAM_BOT_TOKEN یا TELEGRAM_CHANNEL_ID تنظیم نشده")
        item.sent_ok = False
        return False

    # انتخاب روش ارسال
    has_image = bool(item.image_url and is_valid_url(item.image_url) and is_image_url(item.image_url))

    if has_image:
        caption = _make_caption_html(item)
        payload = _build_base_payload(caption, is_caption=True)
        payload["photo"] = item.image_url

        ok, err = _send_with_retry("sendPhoto", payload)

        if not ok:
            # fallback به sendMessage اگر ارسال عکس شکست خورد
            log.info("Sender: sendPhoto failed (%s) — fallback به sendMessage", err)
            has_image = False

    if not has_image:
        text = _make_message_html(item, include_summary=True)
        payload = _build_base_payload(text, is_caption=False)
        ok, err = _send_with_retry("sendMessage", payload)

    # ثبت وضعیت در item
    item.sent_ok = ok
    item.sent_at_utc = utcnow() if ok else None

    if ok:
        log.info("Sender: ✅ ارسال موفق | uid=%s | %s", item.uid, truncate(item.title or "", 60))
    else:
        log.warning("Sender: ❌ ارسال ناموفق | uid=%s | %s", item.uid, err)

    return ok


# -------------------------
# ارسال دسته‌ای
# -------------------------

def send_many(items: Iterable[NewsItem], delay_between: float = 1.5) -> Tuple[int, int]:
    """
    ارسال مجموعه‌ای از NewsItem ها.
    - بین هر ارسال delay_between ثانیه صبر می‌کند (رعایت rate limit تلگرام).
    - فقط آیتم‌هایی که هنوز ارسال نشده‌اند را ارسال می‌کند.

    خروجی: (sent_ok, sent_fail)
    """
    pending = [i for i in items if not i.is_sent]
    total = len(pending)

    if total == 0:
        log.info("Sender: هیچ خبر جدیدی برای ارسال وجود ندارد")
        return 0, 0

    log.info("Sender: شروع ارسال %s خبر", total)

    sent_ok = 0
    sent_fail = 0

    for idx, item in enumerate(pending, start=1):
        ok = send_one(item)

        if ok:
            sent_ok += 1
        else:
            sent_fail += 1

        # delay بین ارسال‌ها — آخرین آیتم نیازی به sleep ندارد
        if idx < total:
            time.sleep(max(0.0, float(delay_between)))

    log.info(
        "Sender: پایان ارسال | موفق=%s | ناموفق=%s | از %s",
        sent_ok, sent_fail, total,
    )
    return sent_ok, sent_fail


# -------------------------
# ارسال پیام ساده (برای هشدار/گزارش کوتاه)
# -------------------------

def send_text(text: str, disable_preview: bool = True) -> bool:
    """
    ارسال یک پیام متنی ساده (HTML) به کانال.
    برای هشدارها، گزارش‌های کوتاه admin_bot و healthcheck.
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        log.error("Sender: TELEGRAM_BOT_TOKEN یا TELEGRAM_CHANNEL_ID تنظیم نشده")
        return False

    payload = _build_base_payload(truncate(text, _MAX_MSG_LEN, suffix="…"), is_caption=False)
    payload["disable_web_page_preview"] = disable_preview

    ok, err = _send_with_retry("sendMessage", payload)

    if not ok:
        log.warning("Sender: send_text ناموفق — %s", err)

    return ok


# -------------------------
# ارسال فایل (PDF / Word گزارش)
# -------------------------

def send_document(
    file_path: str,
    caption: str = "",
    filename: Optional[str] = None,
) -> bool:
    """
    ارسال فایل (PDF یا DOCX) با sendDocument.
    برای گزارش‌های مدیریتی صبح/عصر.
    """
    import os

    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHANNEL_ID:
        log.error("Sender: TELEGRAM_BOT_TOKEN یا TELEGRAM_CHANNEL_ID تنظیم نشده")
        return False

    if not os.path.isfile(file_path):
        log.error("Sender: فایل یافت نشد: %s", file_path)
        return False

    url = _api_url("sendDocument")
    _fname = filename or os.path.basename(file_path)
    _caption = truncate(caption, _MAX_CAPTION_LEN, suffix="…") if caption else ""

    payload_fields: dict = {
        "chat_id": str(TELEGRAM_CHANNEL_ID),
        "parse_mode": "HTML",
    }
    if TELEGRAM_TOPIC_ID:
        try:
            payload_fields["message_thread_id"] = str(int(TELEGRAM_TOPIC_ID))
        except (ValueError, TypeError):
            pass
    if _caption:
        payload_fields["caption"] = _caption

    max_rate_retries = max(1, int(SEND_RATE_LIMIT_MAX))
    rate_retries = 0

    while True:
        try:
            with open(file_path, "rb") as f:
                resp = requests.post(
                    url,
                    data=payload_fields,
                    files={"document": (_fname, f)},
                    timeout=(_CONNECT_TIMEOUT, 60),  # آپلود ممکن است طولانی‌تر باشد
                )
            data = resp.json()
            ok = bool(data.get("ok"))
        except Exception as e:
            log.warning("Sender: send_document exception — %s", e, exc_info=True)
            return False

        if ok:
            log.info("Sender: ✅ فایل ارسال شد: %s", _fname)
            return True

        error_code = data.get("error_code")
        description = str(data.get("description") or "")
        is_rate_limit = error_code == 429 or "too many requests" in description.lower()

        if is_rate_limit:
            rate_retries += 1
            if rate_retries >= max_rate_retries:
                log.warning("Sender: send_document rate_limit سقف رسید")
                return False
            retry_after = data.get("parameters", {}).get("retry_after")
            delay = max(1, int(retry_after) + 2) if retry_after else _RETRY_DELAYS[min(rate_retries - 1, len(_RETRY_DELAYS) - 1)]
            log.info("Sender: 429 → sleep %ss", delay)
            time.sleep(delay)
            continue

        log.warning("Sender: send_document error — %s | %s", error_code, description[:200])
        return False


# -------------------------
# خلاصه متریک برای healthcheck
# -------------------------

def sender_metrics_from_items(items: Iterable[NewsItem]) -> dict:
    """
    آمار ارسال از روی NewsItem ها (برای healthcheck/RunStats).
    """
    total = 0
    ok = 0
    fail = 0

    for it in items:
        total += 1
        if it.is_sent:
            ok += 1
        elif it.sent_ok is False:
            fail += 1

    return {
        "total_items": total,
        "sent_ok": ok,
        "sent_fail": fail,
        "unsent": total - ok - fail,
    }


__all__ = [
    "send_one",
    "send_many",
    "send_text",
    "send_document",
    "sender_metrics_from_items",
]
