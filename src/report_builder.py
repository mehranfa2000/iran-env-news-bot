# src/report_builder.py
# -*- coding: utf-8 -*-
"""
Report Builder (v5.1)
---------------------
وظیفه: ساخت داده‌ی کامل گزارش مدیریتی (ReportData) برای هر session (صبح/عصر).

این ماژول:
- دریافت NewsItem های بازه زمانی session از StorageManager
- محاسبه ReportStats (آمار کمی کامل)
- تولید executive_summary با AI (Gemini) + fallback rule-based
- تولید qualitative_analysis با AI + fallback
- تولید management_actions با AI + fallback
- انتخاب top_news (۵ خبر مهم)
- شناسایی followup_topics
- ساخت ReportData کامل برای pdf_generator و word_generator

نکات طراحی:
- بدون AI هم گزارش کامل تولید می‌شود (fallback همیشه فعال).
- سهمیه AI مدیریت می‌شود: یک call برای هر سه بخش AI.
- timezone رسمی: Asia/Tehran (zoneinfo).
- همه ثابت‌ها از config.py.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Dict, List, Optional, Tuple

from .config import (
    AI_MAX_PER_DAY,
    AI_MODEL,
    AI_REPORT_MAX_TOKENS,
    CATEGORY_MAP,
    EVENING_REPORTS_DIR,
    MORNING_REPORTS_DIR,
    ORG_NAME,
    ORG_REPORT_TITLE,
    REPORTS_DIR,
    TEHRAN_TZ,
)
from .models import (
    NewsItem,
    Priority,
    ReportData,
    ReportSession,
    ReportStats,
    Sentiment,
)
from .storage import StorageManager, get_storage
from .usage import (
    AI_CALL_REPORT,
    can_use_ai,
    record_report,
)
from .utils import (
    build_shamsi_report_id,
    detect_report_session,
    escape_html,
    filter_news_for_session,
    get_report_window,
    gregorian_to_shamsi_full,
    now_shamsi,
    now_shamsi_full,
    now_utc_iso,
    shamsi_date_label,
    shamsi_time_str,
    sort_news_by_priority,
    to_tehran,
    truncate,
    utcnow,
    window_label_shamsi,
)

log = logging.getLogger(__name__)

# -------------------------
# ثابت‌های محلی
# -------------------------

_TOP_NEWS_COUNT      = 5     # تعداد خبرهای برتر در گزارش
_FOLLOWUP_MIN_SCORE  = 2.0   # حداقل امتیاز برای followup
_MAX_PROMPT_NEWS     = 20    # حداکثر خبر در prompt AI
_MAX_TITLE_IN_PROMPT = 180   # حداکثر کاراکتر عنوان در prompt


# ─────────────────────────────────────────────
# آمار کمی
# ─────────────────────────────────────────────

def _build_stats(items: List[NewsItem]) -> ReportStats:
    total        = len(items)
    positive     = sum(1 for i in items if i.sentiment == Sentiment.POSITIVE.value)
    negative     = sum(1 for i in items if i.sentiment == Sentiment.NEGATIVE.value)
    neutral      = sum(1 for i in items if i.sentiment == Sentiment.NEUTRAL.value)
    org_related  = sum(1 for i in items if i.related_to_org)
    critical     = sum(1 for i in items if i.is_critical_news)
    disaster     = sum(1 for i in items if i.category == "disaster")
    national     = sum(1 for i in items if i.geo_scope == "national")
    provincial   = sum(1 for i in items if i.geo_scope == "provincial")
    high_pri     = sum(1 for i in items if i.priority in (Priority.CRITICAL.value, Priority.HIGH.value))
    opportunity  = sum(1 for i in items if i.is_opportunity)

    # منابع برتر (top 10)
    source_counts: Dict[str, int] = {}
    for it in items:
        name = it.source_name or ""
        source_counts[name] = source_counts.get(name, 0) + 1
    top_sources = sorted(source_counts.items(), key=lambda x: x[1], reverse=True)[:10]

    # توزیع دسته
    by_cat: Dict[str, int] = {}
    for it in items:
        cat = it.category or "policy"
        by_cat[cat] = by_cat.get(cat, 0) + 1

    # توزیع استان
    by_prov: Dict[str, int] = {}
    for it in items:
        p = it.geo_province or ""
        if p:
            by_prov[p] = by_prov.get(p, 0) + 1

    return ReportStats(
        total_news       = total,
        positive_news    = positive,
        negative_news    = negative,
        neutral_news     = neutral,
        org_related_news = org_related,
        critical_news    = critical,
        disaster_news    = disaster,
        national_news    = national,
        provincial_news  = provincial,
        high_priority    = high_pri,
        opportunity_news = opportunity,
        top_sources      = [{"name": n, "count": c} for n, c in top_sources],
        by_category      = by_cat,
        by_province      = by_prov,
    )


# ─────────────────────────────────────────────
# انتخاب خبرهای برتر
# ─────────────────────────────────────────────

def _select_top_news(items: List[NewsItem], n: int = _TOP_NEWS_COUNT) -> List[NewsItem]:
    """
    ۵ خبر مهم بر اساس:
    - priority (critical > high > medium > low)
    - is_critical_news
    - related_to_org
    - filter score (اگر موجود باشد)
    تنوع منبع هم لحاظ می‌شود.
    """
    priority_rank = {
        Priority.CRITICAL.value: 0,
        Priority.HIGH.value:     1,
        Priority.MEDIUM.value:   2,
        Priority.LOW.value:      3,
        "":                      4,
    }

    def score_item(it: NewsItem) -> Tuple:
        p = priority_rank.get(it.priority or "", 4)
        c = 0 if it.is_critical_news else 1
        o = 0 if it.related_to_org else 1
        return (p, c, o)

    sorted_items = sorted(items, key=score_item)

    # تنوع منبع: از هر منبع حداکثر ۲ خبر
    seen_sources: Dict[str, int] = {}
    top: List[NewsItem] = []
    for it in sorted_items:
        src = it.source_name or ""
        cnt = seen_sources.get(src, 0)
        if cnt >= 2:
            continue
        seen_sources[src] = cnt + 1
        top.append(it)
        if len(top) >= n:
            break

    # اگر کم بود، بدون محدودیت منبع تکمیل می‌کنیم
    if len(top) < n:
        for it in sorted_items:
            if it not in top:
                top.append(it)
            if len(top) >= n:
                break

    return top[:n]


# ─────────────────────────────────────────────
# followup topics
# ─────────────────────────────────────────────

def _extract_followup_topics(items: List[NewsItem]) -> List[str]:
    """
    موضوعات پیگیری = خبرهایی که:
    - is_followup=True
    یا - is_critical_news=True
    یا - priority=critical/high + related_to_org
    """
    topics: List[str] = []
    seen: set = set()

    for it in items:
        is_fu = bool(
            it.is_followup
            or it.is_critical_news
            or (it.priority in (Priority.CRITICAL.value, Priority.HIGH.value) and it.related_to_org)
        )
        if not is_fu:
            continue

        label = truncate(it.title or "", 120).strip()
        if not label or label in seen:
            continue

        seen.add(label)
        topics.append(label)
        if len(topics) >= 10:
            break

    return topics


# ─────────────────────────────────────────────
# Fallback rule-based texts
# ─────────────────────────────────────────────

def _session_label_fa(session: str) -> str:
    return "صبح" if session == ReportSession.MORNING.value else "عصر"


def _fallback_executive_summary(
    stats: ReportStats,
    session: str,
    shamsi_date: str,
    start_label: str,
    end_label: str,
) -> str:
    """
    خلاصه مدیریتی rule-based بدون AI.
    """
    s_lbl = _session_label_fa(session)
    total = stats.total_news
    neg   = stats.negative_news
    pos   = stats.positive_news
    crit  = stats.critical_news
    org   = stats.org_related_news
    opp   = stats.opportunity_news

    neg_pct = round(neg / total * 100) if total else 0
    pos_pct = round(pos / total * 100) if total else 0

    # وضعیت کلی
    if crit >= 3 or (total > 0 and neg_pct >= 60):
        overall = "وضعیت رسانه‌ای در این بازه نگران‌کننده ارزیابی می‌شود."
    elif neg_pct >= 40:
        overall = "فضای رسانه‌ای این بازه نسبتاً منفی بوده و نیاز به توجه دارد."
    elif pos_pct >= 50:
        overall = "فضای رسانه‌ای این بازه مثبت ارزیابی می‌شود."
    else:
        overall = "فضای رسانه‌ای این بازه متعادل بوده است."

    lines = [
        f"گزارش پایش رسانه‌ای {s_lbl} مورخ {shamsi_date} ({start_label} تا {end_label}):",
        "",
        f"در این بازه زمانی مجموعاً {total} خبر مرتبط با حوزه محیط‌زیست رصد و تحلیل شد. "
        f"{overall}",
        "",
        f"از این تعداد، {pos} خبر ({pos_pct}٪) با رویکرد مثبت، "
        f"{neg} خبر ({neg_pct}٪) با رویکرد منفی "
        f"و {stats.neutral_news} خبر با لحن خنثی بودند.",
    ]

    if crit > 0:
        lines.append(f"\n⚠️ {crit} خبر بحرانی شناسایی شد که نیاز به پیگیری فوری دارد.")

    if org > 0:
        lines.append(f"\n{org} خبر مستقیماً مرتبط با {ORG_NAME} بود.")

    if opp > 0:
        lines.append(f"\n{opp} خبر حاوی فرصت یا رویداد مثبت برای سازمان شناسایی شد.")

    return "\n".join(lines)


def _fallback_qualitative_analysis(
    stats: ReportStats,
    top_news: List[NewsItem],
) -> str:
    lines = [
        "تحلیل کیفی اخبار این بازه:",
        "",
    ]

    # دسته‌بندی غالب
    if stats.by_category:
        top_cat = max(stats.by_category.items(), key=lambda x: x[1])
        cfg = CATEGORY_MAP.get(top_cat[0])
        cat_lbl = cfg.label_fa if cfg else top_cat[0]
        lines.append(f"• دسته موضوعی غالب: {cat_lbl} ({top_cat[1]} خبر)")

    # جغرافیا
    if stats.provincial_news > 0:
        lines.append(f"• {stats.provincial_news} خبر استانی دریافت شد.")
        if stats.by_province:
            top_prov = max(stats.by_province.items(), key=lambda x: x[1])
            lines.append(f"  بیشترین تمرکز: استان {top_prov[0]} ({top_prov[1]} خبر)")

    # منابع
    if stats.top_sources:
        src_txt = "، ".join(s["name"] for s in stats.top_sources[:3])
        lines.append(f"• منابع فعال‌تر: {src_txt}")

    # خبرهای برتر
    if top_news:
        lines.append("\nمهم‌ترین رویدادهای این بازه:")
        for i, it in enumerate(top_news[:3], 1):
            title = truncate(it.title or "", 100)
            lines.append(f"{i}. {title}")

    return "\n".join(lines)


def _fallback_management_actions(
    stats: ReportStats,
    top_news: List[NewsItem],
    followups: List[str],
) -> str:
    actions: List[str] = []

    if stats.critical_news > 0:
        actions.append(
            f"۱. پیگیری فوری {stats.critical_news} خبر بحرانی شناسایی‌شده "
            f"و ارائه موضع رسمی سازمان در صورت نیاز."
        )

    if stats.negative_news > 0 and stats.total_news > 0:
        neg_pct = round(stats.negative_news / stats.total_news * 100)
        if neg_pct >= 40:
            actions.append(
                f"۲. بررسی علل افزایش اخبار منفی ({neg_pct}٪ از کل اخبار) "
                f"و تهیه راهکار ارتباطی مناسب."
            )

    if stats.org_related_news > 0:
        actions.append(
            f"۳. بررسی {stats.org_related_news} خبر مرتبط با سازمان "
            f"و واکنش مناسب به موارد نیازمند توضیح."
        )

    if stats.opportunity_news > 0:
        actions.append(
            f"۴. پیگیری {stats.opportunity_news} فرصت شناسایی‌شده "
            f"جهت بهره‌برداری رسانه‌ای یا عملیاتی."
        )

    if followups:
        actions.append(
            f"۵. پیگیری موضوعات ادامه‌دار: "
            + " / ".join(followups[:3])
        )

    if not actions:
        actions.append("وضعیت رسانه‌ای در این بازه نیاز به اقدام فوری خاصی ندارد.")

    return "\n".join(actions)


# ─────────────────────────────────────────────
# AI texts (Gemini)
# ─────────────────────────────────────────────

def _build_ai_prompt(
    items: List[NewsItem],
    stats: ReportStats,
    session: str,
    shamsi_date: str,
    start_label: str,
    end_label: str,
) -> str:
    """
    ساخت prompt یکپارچه برای سه بخش گزارش.
    یک call → سه بخش → صرفه‌جویی در سهمیه.
    """
    s_lbl = _session_label_fa(session)

    # لیست خبرها برای prompt
    news_lines: List[str] = []
    for idx, it in enumerate(items[:_MAX_PROMPT_NEWS], 1):
        title  = truncate(it.title or "", _MAX_TITLE_IN_PROMPT)
        source = it.source_name or ""
        sent   = it.sentiment_label if hasattr(it, "sentiment_label") else it.sentiment or ""
        pri    = it.priority_label  if hasattr(it, "priority_label")  else it.priority  or ""
        cat_cfg = CATEGORY_MAP.get(it.category or "")
        cat    = cat_cfg.label_fa if cat_cfg else (it.category or "")
        line   = f"{idx}. [{pri}][{cat}][{sent}] {title}  (منبع: {source})"
        news_lines.append(line)

    news_block = "\n".join(news_lines)

    prompt = f"""تو یک تحلیل‌گر ارشد رسانه‌ای {ORG_NAME} هستی.
بر اساس داده‌های زیر، گزارش پایش رسانه‌ای {s_lbl} را برای ریاست سازمان تهیه کن.

══════════ آمار بازه ══════════
تاریخ: {shamsi_date}
بازه: {start_label} تا {end_label}
کل اخبار: {stats.total_news}
مثبت: {stats.positive_news} | منفی: {stats.negative_news} | خنثی: {stats.neutral_news}
بحرانی: {stats.critical_news} | مرتبط با سازمان: {stats.org_related_news}
ملی: {stats.national_news} | استانی: {stats.provincial_news}
فرصت: {stats.opportunity_news} | اولویت بالا: {stats.high_priority}

══════════ اخبار مهم ══════════
{news_block}

══════════ خواسته ══════════
سه بخش زیر را جداگانه، با عنوان دقیق، به فارسی رسمی و مناسب ریاست سازمان بنویس:

[خلاصه_مدیریتی]
(یک پاراگراف ۱۵۰ تا ۲۵۰ کلمه‌ای. وضعیت کلی فضای رسانه‌ای، مهم‌ترین رویدادها و جمع‌بندی.)

[تحلیل_کیفی]
(یک تا دو پاراگراف. الگوهای موضوعی، جغرافیایی، رویکرد رسانه‌ها، نکات قابل توجه.)

[پیشنهاد_اقدام]
(حداکثر ۵ بند نکته‌ای. اقدامات پیشنهادی اولویت‌بندی‌شده برای مدیریت.)

فقط سه بخش درخواست‌شده را بنویس. از اعداد یا نشانگرهای اضافه استفاده نکن.
"""
    return prompt


def _parse_ai_response(text: str) -> Tuple[str, str, str]:
    """
    تجزیه پاسخ AI به سه بخش.
    خروجی: (executive_summary, qualitative_analysis, management_actions)
    """
    def _extract(tag: str, t: str) -> str:
        pattern = rf"\[{tag}\](.*?)(?=\[|$)"
        m = re.search(pattern, t, flags=re.DOTALL)
        if m:
            return m.group(1).strip()
        return ""

    exec_sum  = _extract("خلاصه_مدیریتی",  text)
    qual_anal = _extract("تحلیل_کیفی",     text)
    mgmt_act  = _extract("پیشنهاد_اقدام",  text)

    # اگر parse ناموفق بود (مدل ساختار را رعایت نکرد)
    # کل پاسخ را به خلاصه می‌دهیم
    if not exec_sum and not qual_anal and not mgmt_act:
        return text.strip(), "", ""

    return exec_sum, qual_anal, mgmt_act


def _generate_ai_texts(
    items: List[NewsItem],
    stats: ReportStats,
    session: str,
    shamsi_date: str,
    start_label: str,
    end_label: str,
) -> Tuple[str, str, str, bool]:
    """
    تولید متون AI.
    خروجی: (exec_summary, qual_analysis, mgmt_actions, used_ai)
    """
    if not can_use_ai(AI_CALL_REPORT):
        log.info("ReportBuilder: سهمیه AI موجود نیست — fallback")
        return "", "", "", False

    try:
        from google import genai  # google-genai==3.9.0
        from .config import GEMINI_API_KEY

        client = genai.Client(api_key=GEMINI_API_KEY)
        prompt = _build_ai_prompt(
            items=items,
            stats=stats,
            session=session,
            shamsi_date=shamsi_date,
            start_label=start_label,
            end_label=end_label,
        )

        resp = client.models.generate_content(
            model=AI_MODEL,
            contents=prompt,
            config={
                "max_output_tokens": AI_REPORT_MAX_TOKENS,
                "temperature": 0.4,
            },
        )

        record_report(resp, success=True)

        raw_text = getattr(resp, "text", "") or ""
        if not raw_text.strip():
            log.warning("ReportBuilder: AI پاسخ خالی داد — fallback")
            return "", "", "", False

        exec_sum, qual_anal, mgmt_act = _parse_ai_response(raw_text)
        return exec_sum, qual_anal, mgmt_act, True

    except Exception as e:
        try:
            record_report(None, success=False)  # type: ignore[arg-type]
        except Exception:
            pass
        log.warning("ReportBuilder: AI خطا داد — fallback | %s", e, exc_info=True)
        return "", "", "", False


# ─────────────────────────────────────────────
# مسیر فایل خروجی
# ─────────────────────────────────────────────

def _report_dir(session: str) -> str:
    if session == ReportSession.MORNING.value:
        return MORNING_REPORTS_DIR
    return EVENING_REPORTS_DIR


def _report_paths(report_id: str, session: str) -> Tuple[str, str, str]:
    """
    خروجی: (json_path, pdf_path, docx_path)
    """
    d = _report_dir(session)
    base = os.path.join(d, report_id)
    return f"{base}.json", f"{base}.pdf", f"{base}.docx"


# ─────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────

def build_report(
    session: Optional[str] = None,
    reference_dt=None,
    storage: Optional[StorageManager] = None,
) -> ReportData:
    """
    ساخت کامل ReportData برای یک session.

    پارامترها:
      session:      "morning" یا "evening" (اگر None → auto-detect)
      reference_dt: datetime UTC برای محاسبه بازه (اگر None → utcnow())
      storage:      StorageManager (اگر None → singleton)

    خروجی: ReportData کامل (شامل مسیرهای pdf/docx که هنوز تولید نشده‌اند)
    """
    # ── زمان مرجع
    ref = reference_dt or utcnow()

    # ── session
    if session is None:
        session = detect_report_session(ref, tolerance_minutes=90)
    if session is None:
        # خارج از پنجره زمانی → عصر را پیش‌فرض می‌گذاریم
        log.warning("ReportBuilder: session تشخیص داده نشد — پیش‌فرض evening")
        session = ReportSession.EVENING.value

    # ── بازه زمانی
    start_utc, end_utc = get_report_window(session, ref)
    start_label, end_label = window_label_shamsi(session, ref)

    # ── تاریخ و شناسه
    report_id   = build_shamsi_report_id(session, ref)
    shamsi_date = shamsi_date_label(ref)
    now_tehran  = to_tehran(ref)
    shamsi_time = shamsi_time_str(ref)

    log.info(
        "ReportBuilder: session=%s | id=%s | window=%s → %s",
        session, report_id, start_utc.isoformat(), end_utc.isoformat(),
    )

    # ── دریافت اخبار از storage
    if storage is None:
        storage = get_storage()

    all_news = storage.get_news_in_window(start_utc, end_utc)
    items    = list(all_news)
    log.info("ReportBuilder: %s خبر در بازه یافت شد", len(items))

    # ── آمار کمی
    stats = _build_stats(items)

    # ── خبرهای برتر
    top_news    = _select_top_news(items, n=_TOP_NEWS_COUNT)

    # ── followup topics
    followups   = _extract_followup_topics(items)

    # ── تولید متون
    exec_sum, qual_anal, mgmt_act, used_ai = _generate_ai_texts(
        items       = sort_news_by_priority(items)[:_MAX_PROMPT_NEWS],
        stats       = stats,
        session     = session,
        shamsi_date = shamsi_date,
        start_label = start_label,
        end_label   = end_label,
    )

    # ── fallback هر بخش که خالی ماند
    fallback_used = False

    if not exec_sum:
        exec_sum     = _fallback_executive_summary(stats, session, shamsi_date, start_label, end_label)
        fallback_used = True

    if not qual_anal:
        qual_anal    = _fallback_qualitative_analysis(stats, top_news)
        fallback_used = True

    if not mgmt_act:
        mgmt_act     = _fallback_management_actions(stats, top_news, followups)
        fallback_used = True

    # ── مسیرهای خروجی
    json_path, pdf_path, docx_path = _report_paths(report_id, session)
    os.makedirs(_report_dir(session), exist_ok=True)

    # ── ساخت ReportData
    data = ReportData(
        report_id          = report_id,
        session            = session,
        generated_utc      = utcnow().isoformat(),
        shamsi_date        = shamsi_date,
        shamsi_time        = shamsi_time,
        window_start_utc   = start_utc.isoformat(),
        window_end_utc     = end_utc.isoformat(),
        window_start_shamsi= start_label,
        window_end_shamsi  = end_label,
        stats              = stats,
        executive_summary  = exec_sum,
        qualitative_analysis = qual_anal,
        management_actions = mgmt_act,
        top_news           = top_news,
        followup_topics    = followups,
        json_path          = json_path,
        pdf_path           = pdf_path,
        docx_path          = docx_path,
        ai_used            = bool(used_ai),
        fallback_used      = bool(fallback_used),
        error_message      = "",
    )

    # ── ذخیره JSON
    _save_report_json(data, json_path)

    log.info(
        "ReportBuilder: گزارش آماده | id=%s | ai=%s | fallback=%s | json=%s",
        report_id, used_ai, fallback_used, json_path,
    )

    return data


def _save_report_json(data: ReportData, path: str) -> None:
    """
    ذخیره ReportData به صورت JSON (برای آرشیو و healthcheck).
    """
    import tempfile

    try:
        payload = {
            "report_id":           data.report_id,
            "session":             data.session,
            "generated_utc":       data.generated_utc,
            "shamsi_date":         data.shamsi_date,
            "shamsi_time":         data.shamsi_time,
            "window_start_utc":    data.window_start_utc,
            "window_end_utc":      data.window_end_utc,
            "window_start_shamsi": data.window_start_shamsi,
            "window_end_shamsi":   data.window_end_shamsi,
            "ai_used":             data.ai_used,
            "fallback_used":       data.fallback_used,
            "error_message":       data.error_message,
            "stats":               _stats_to_dict(data.stats),
            "executive_summary":   data.executive_summary,
            "qualitative_analysis":data.qualitative_analysis,
            "management_actions":  data.management_actions,
            "followup_topics":     data.followup_topics,
            "top_news_uids":       [it.uid for it in (data.top_news or [])],
            "paths": {
                "json": data.json_path,
                "pdf":  data.pdf_path,
                "docx": data.docx_path,
            },
        }
        dir_ = os.path.dirname(path) or "."
        fd, tmp = tempfile.mkstemp(dir=dir_, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except Exception as e:
        log.error("ReportBuilder: ذخیره JSON ناموفق — %s", e, exc_info=True)


def _stats_to_dict(s: ReportStats) -> dict:
    return {
        "total_news":       s.total_news,
        "positive_news":    s.positive_news,
        "negative_news":    s.negative_news,
        "neutral_news":     s.neutral_news,
        "org_related_news": s.org_related_news,
        "critical_news":    s.critical_news,
        "disaster_news":    s.disaster_news,
        "national_news":    s.national_news,
        "provincial_news":  s.provincial_news,
        "high_priority":    s.high_priority,
        "opportunity_news": s.opportunity_news,
        "top_sources":      s.top_sources,
        "by_category":      s.by_category,
        "by_province":      s.by_province,
    }


def load_report_json(path: str) -> Optional[dict]:
    """
    بارگذاری گزارش از JSON (برای آرشیو و بازیابی).
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except Exception as e:
        log.error("ReportBuilder: خطا در خواندن JSON — %s | %s", path, e)
        return None


__all__ = [
    "build_report",
    "load_report_json",
]
