# src/pdf_generator.py
# -*- coding: utf-8 -*-
"""
PDF Generator (v5.1)
--------------------
وظیفه: تولید گزارش مدیریتی به فرمت PDF از ReportData.

ویژگی‌ها:
- کتابخانه: reportlab==4.2.5 (رایگان، بدون وابستگی تجاری)
- فونت فارسی: Vazirmatn-Regular.ttf / Vazirmatn-Bold.ttf (از assets/)
- راست‌به‌چپ با arabic_reshaper + python-bidi
- ساختار گزارش:
    ۱. صفحه اول: لوگو + عنوان + اطلاعات بازه
    ۲. خلاصه مدیریتی
    ۳. آمار کمی (جدول)
    ۴. تحلیل کیفی
    ۵. ۵ خبر مهم
    ۶. پیشنهاد اقدام
    ۷. موضوعات پیگیری
    ۸. وضعیت منابع (اختیاری)
- fallback: اگر فونت یا ltr نبود، با فونت پیش‌فرض ادامه می‌دهد
- atomic write: ابتدا در tmp می‌نویسد سپس جایگزین می‌کند

نکته:
- arabic_reshaper و python-bidi برای راست‌به‌چپ نیاز هستند.
  اگر نصب نباشند، متن بدون reshape ارائه می‌شود (degraded mode).
- وابستگی‌ها از requirements.txt مدیریت می‌شوند.
"""

from __future__ import annotations

import logging
import os
import tempfile
from typing import List, Optional

from .config import (
    ASSETS_DIR,
    CATEGORY_MAP,
    ORG_LOGO_PATH,
    ORG_NAME,
    ORG_REPORT_TITLE,
    PDF_FONT_BOLD,
    PDF_FONT_REGULAR,
)
from .models import NewsItem, ReportData, ReportStats
from .utils import (
    gregorian_to_shamsi_full,
    truncate,
    utcnow,
)

log = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# وابستگی‌های اختیاری
# ─────────────────────────────────────────────

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    _BIDI_OK = True
except ImportError:
    _BIDI_OK = False
    log.warning("pdf_generator: arabic_reshaper/python-bidi نصب نیست — متن بدون RTL")

try:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm, mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        HRFlowable,
        Image,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )
    _RL_OK = True
except ImportError:
    _RL_OK = False
    log.error("pdf_generator: reportlab نصب نیست — PDF غیرفعال")


# ─────────────────────────────────────────────
# ثابت‌های صفحه
# ─────────────────────────────────────────────

_PAGE_W, _PAGE_H = A4 if _RL_OK else (595, 842)
_MARGIN          = 2.0 * cm if _RL_OK else 56
_INNER_W         = _PAGE_W - 2 * _MARGIN

# رنگ‌ها
_COLOR_PRIMARY   = colors.HexColor("#1a5276") if _RL_OK else None   # آبی تیره سازمانی
_COLOR_SECONDARY = colors.HexColor("#2e86c1") if _RL_OK else None   # آبی روشن‌تر
_COLOR_ACCENT    = colors.HexColor("#e74c3c") if _RL_OK else None   # قرمز بحرانی
_COLOR_GOLD      = colors.HexColor("#d4ac0d") if _RL_OK else None   # طلایی (هدر جدول)
_COLOR_LIGHT     = colors.HexColor("#eaf4fb") if _RL_OK else None   # پس‌زمینه سبک
_COLOR_WHITE     = colors.white if _RL_OK else None
_COLOR_BLACK     = colors.black if _RL_OK else None
_COLOR_GRAY      = colors.HexColor("#7f8c8d") if _RL_OK else None

# ─────────────────────────────────────────────
# فونت
# ─────────────────────────────────────────────

_FONT_REG  = "Vazirmatn"
_FONT_BOLD = "VazirmatnBold"
_FONT_REGISTERED = False


def _register_fonts() -> bool:
    global _FONT_REGISTERED
    if _FONT_REGISTERED:
        return True
    if not _RL_OK:
        return False

    reg_path  = PDF_FONT_REGULAR
    bold_path = PDF_FONT_BOLD

    if not (os.path.isfile(reg_path) and os.path.isfile(bold_path)):
        log.warning(
            "pdf_generator: فونت Vazirmatn یافت نشد — از Helvetica استفاده می‌شود\n"
            "  Regular: %s\n  Bold: %s", reg_path, bold_path
        )
        return False

    try:
        pdfmetrics.registerFont(TTFont(_FONT_REG, reg_path))
        pdfmetrics.registerFont(TTFont(_FONT_BOLD, bold_path))
        _FONT_REGISTERED = True
        log.debug("pdf_generator: فونت Vazirmatn ثبت شد")
        return True
    except Exception as e:
        log.warning("pdf_generator: ثبت فونت ناموفق — %s", e)
        return False


def _fr() -> str:
    """نام فونت regular (با fallback)."""
    return _FONT_REG if _FONT_REGISTERED else "Helvetica"


def _fb() -> str:
    """نام فونت bold (با fallback)."""
    return _FONT_BOLD if _FONT_REGISTERED else "Helvetica-Bold"


# ─────────────────────────────────────────────
# متن RTL
# ─────────────────────────────────────────────

def _rtl(text: str) -> str:
    """
    آماده‌سازی متن فارسی برای ReportLab.
    - reshape حروف عربی/فارسی
    - اعمال bidi algorithm
    """
    if not text:
        return ""
    if not _BIDI_OK:
        return text
    try:
        reshaped = arabic_reshaper.reshape(text)
        return get_display(reshaped)
    except Exception:
        return text


def _rtl_lines(text: str) -> str:
    """
    متن چندخطی را خط به خط RTL می‌کند.
    """
    if not text:
        return ""
    lines = text.splitlines()
    return "\n".join(_rtl(ln) for ln in lines)


# ─────────────────────────────────────────────
# استایل‌ها
# ─────────────────────────────────────────────

def _make_styles() -> dict:
    """
    ساخت ParagraphStyle های مورد نیاز.
    """
    fr = _fr()
    fb = _fb()

    base = dict(
        fontName=fr,
        fontSize=11,
        leading=18,
        alignment=TA_RIGHT,
        rightIndent=0,
        leftIndent=0,
        spaceAfter=4,
        spaceBefore=2,
        textColor=_COLOR_BLACK,
        wordWrap="RTL",
    )

    return {
        "normal": ParagraphStyle("normal", **base),

        "body": ParagraphStyle(
            "body", **{**base, "fontSize": 10, "leading": 17}
        ),

        "bold": ParagraphStyle(
            "bold", **{**base, "fontName": fb, "fontSize": 11}
        ),

        "title": ParagraphStyle(
            "title",
            fontName=fb,
            fontSize=18,
            leading=28,
            alignment=TA_CENTER,
            textColor=_COLOR_PRIMARY,
            spaceAfter=6,
        ),

        "subtitle": ParagraphStyle(
            "subtitle",
            fontName=fb,
            fontSize=13,
            leading=20,
            alignment=TA_CENTER,
            textColor=_COLOR_SECONDARY,
            spaceAfter=4,
        ),

        "section_header": ParagraphStyle(
            "section_header",
            fontName=fb,
            fontSize=12,
            leading=20,
            alignment=TA_RIGHT,
            textColor=_COLOR_WHITE,
            backColor=_COLOR_PRIMARY,
            spaceBefore=10,
            spaceAfter=6,
            leftPadding=6,
            rightPadding=6,
            topPadding=4,
            bottomPadding=4,
        ),

        "news_title": ParagraphStyle(
            "news_title",
            fontName=fb,
            fontSize=10,
            leading=16,
            alignment=TA_RIGHT,
            textColor=_COLOR_PRIMARY,
            spaceAfter=2,
        ),

        "news_meta": ParagraphStyle(
            "news_meta",
            fontName=fr,
            fontSize=8,
            leading=13,
            alignment=TA_RIGHT,
            textColor=_COLOR_GRAY,
            spaceAfter=4,
        ),

        "critical_label": ParagraphStyle(
            "critical_label",
            fontName=fb,
            fontSize=9,
            leading=14,
            alignment=TA_RIGHT,
            textColor=_COLOR_ACCENT,
        ),

        "footer": ParagraphStyle(
            "footer",
            fontName=fr,
            fontSize=8,
            leading=12,
            alignment=TA_CENTER,
            textColor=_COLOR_GRAY,
        ),
    }


# ─────────────────────────────────────────────
# اجزای گزارش
# ─────────────────────────────────────────────

def _cover_elements(data: ReportData, styles: dict) -> list:
    """
    صفحه اول: لوگو + عنوان + اطلاعات بازه.
    """
    elems = []
    elems.append(Spacer(1, 1.5 * cm))

    # لوگو
    if os.path.isfile(ORG_LOGO_PATH):
        try:
            img = Image(ORG_LOGO_PATH, width=4 * cm, height=4 * cm)
            img.hAlign = "CENTER"
            elems.append(img)
            elems.append(Spacer(1, 0.5 * cm))
        except Exception:
            pass

    # نام سازمان
    elems.append(Paragraph(_rtl(ORG_NAME), styles["title"]))
    elems.append(Spacer(1, 0.3 * cm))

    # عنوان گزارش
    elems.append(Paragraph(_rtl(ORG_REPORT_TITLE), styles["subtitle"]))
    elems.append(Spacer(1, 0.5 * cm))

    # خط جدا
    elems.append(HRFlowable(width="90%", thickness=2, color=_COLOR_PRIMARY, spaceAfter=10))

    # جلسه
    session_fa = "صبح (۰۶:۰۰)" if data.session == "morning" else "عصر (۱۸:۰۰)"
    elems.append(Paragraph(_rtl(f"گزارش {session_fa}"), styles["subtitle"]))
    elems.append(Spacer(1, 0.3 * cm))

    # تاریخ شمسی
    elems.append(Paragraph(_rtl(f"تاریخ: {data.shamsi_date}"), styles["bold"]))
    elems.append(Paragraph(
        _rtl(f"بازه پوشش: {data.window_start_shamsi} تا {data.window_end_shamsi}"),
        styles["normal"]
    ))
    elems.append(Spacer(1, 0.3 * cm))

    # وضعیت AI
    if data.ai_used:
        ai_note = "✓ تحلیل با هوش مصنوعی"
    else:
        ai_note = "⚠ تحلیل بر اساس الگوریتم (بدون AI)"
    elems.append(Paragraph(_rtl(ai_note), styles["footer"]))

    elems.append(PageBreak())
    return elems


def _section_header(title: str, styles: dict) -> list:
    return [
        Spacer(1, 0.3 * cm),
        Paragraph(_rtl(title), styles["section_header"]),
        Spacer(1, 0.2 * cm),
    ]


def _stats_table(stats: ReportStats) -> "Table":
    """
    جدول آمار کمی گزارش.
    """
    fr = _fr()
    fb = _fb()

    def cell(text: str, bold: bool = False, color=None):
        st = ParagraphStyle(
            "tc",
            fontName=fb if bold else fr,
            fontSize=10,
            leading=15,
            alignment=TA_CENTER,
            textColor=color or _COLOR_BLACK,
        )
        return Paragraph(_rtl(str(text)), st)

    # هدر
    header = [
        cell("شاخص", bold=True),
        cell("مقدار", bold=True),
        cell("شاخص", bold=True),
        cell("مقدار", bold=True),
    ]

    rows = [
        header,
        [cell("کل اخبار"),        cell(stats.total_news,       bold=True),
         cell("بحرانی"),           cell(stats.critical_news,    bold=True, color=_COLOR_ACCENT)],
        [cell("مثبت"),             cell(stats.positive_news),
         cell("منفی"),             cell(stats.negative_news,    color=_COLOR_ACCENT)],
        [cell("خنثی"),             cell(stats.neutral_news),
         cell("مرتبط سازمان"),     cell(stats.org_related_news, bold=True)],
        [cell("ملی"),              cell(stats.national_news),
         cell("استانی"),           cell(stats.provincial_news)],
        [cell("اولویت بالا"),      cell(stats.high_priority),
         cell("فرصت"),             cell(stats.opportunity_news)],
    ]

    col_w = _INNER_W / 4
    tbl = Table(rows, colWidths=[col_w] * 4, repeatRows=1)

    tbl.setStyle(TableStyle([
        # هدر
        ("BACKGROUND",    (0, 0), (-1, 0), _COLOR_PRIMARY),
        ("TEXTCOLOR",     (0, 0), (-1, 0), _COLOR_WHITE),
        ("FONTNAME",      (0, 0), (-1, 0), _fb()),
        # ردیف‌های متناوب
        ("BACKGROUND",    (0, 1), (-1, -1), _COLOR_WHITE),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [_COLOR_WHITE, _COLOR_LIGHT]),
        # کادر
        ("GRID",          (0, 0), (-1, -1), 0.5, _COLOR_SECONDARY),
        ("ALIGN",         (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return tbl


def _top_sources_table(stats: ReportStats) -> Optional["Table"]:
    """
    جدول منابع فعال.
    """
    if not stats.top_sources:
        return None

    fr = _fr()
    fb = _fb()

    def cell(text: str, bold: bool = False):
        st = ParagraphStyle(
            "sc", fontName=fb if bold else fr,
            fontSize=9, leading=14, alignment=TA_RIGHT
        )
        return Paragraph(_rtl(str(text)), st)

    rows = [[cell("منبع خبری", bold=True), cell("تعداد خبر", bold=True)]]
    for s in stats.top_sources[:8]:
        rows.append([cell(s.get("name", "")), cell(str(s.get("count", 0)))])

    col_w = [_INNER_W * 0.75, _INNER_W * 0.25]
    tbl = Table(rows, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), _COLOR_SECONDARY),
        ("TEXTCOLOR",     (0, 0), (-1, 0), _COLOR_WHITE),
        ("GRID",          (0, 0), (-1, -1), 0.4, _COLOR_SECONDARY),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [_COLOR_WHITE, _COLOR_LIGHT]),
        ("ALIGN",         (1, 0), (1, -1), "CENTER"),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return tbl


def _top_news_elements(items: List[NewsItem], styles: dict) -> list:
    """
    بخش ۵ خبر مهم.
    """
    elems = []
    priority_labels = {
        "critical": "🚨 بحرانی",
        "high":     "🔴 بالا",
        "medium":   "🟡 متوسط",
        "low":      "⚪ پایین",
    }

    for idx, it in enumerate(items, 1):
        title   = truncate(it.title or "(بدون عنوان)", 180)
        source  = it.source_name or ""
        pub_fa  = gregorian_to_shamsi_full(it.published_dt) if it.published_dt else ""
        pri_lbl = priority_labels.get(it.priority or "", "")
        cat_cfg = CATEGORY_MAP.get(it.category or "")
        cat_lbl = cat_cfg.label_fa if cat_cfg else (it.category or "")
        sent_fa = it.sentiment_label if hasattr(it, "sentiment_label") else it.sentiment or ""
        link    = it.link or ""

        # عنوان خبر
        elems.append(Paragraph(
            _rtl(f"{idx}. {title}"),
            styles["news_title"]
        ))

        # متادیتا
        meta_parts = [p for p in [source, pub_fa, pri_lbl, cat_lbl, sent_fa] if p]
        meta_line  = "  |  ".join(meta_parts)
        elems.append(Paragraph(_rtl(meta_line), styles["news_meta"]))

        # خلاصه
        if it.summary:
            summ = truncate(it.summary, 300)
            elems.append(Paragraph(_rtl(summ), styles["body"]))

        # لینک
        if link:
            elems.append(Paragraph(link, ParagraphStyle(
                "link", fontName=_fr(), fontSize=7, leading=10,
                alignment=TA_LEFT, textColor=_COLOR_SECONDARY
            )))

        # خط جدا بین خبرها
        if idx < len(items):
            elems.append(HRFlowable(
                width="100%", thickness=0.4,
                color=_COLOR_LIGHT, spaceAfter=4, spaceBefore=4
            ))

    return elems


def _multiline_paragraph(text: str, style) -> list:
    """
    تبدیل متن چندخطی به لیست Paragraph.
    """
    if not text:
        return []
    elems = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            elems.append(Spacer(1, 0.2 * cm))
            continue
        elems.append(Paragraph(_rtl(line), style))
    return elems


def _category_dist_table(by_category: dict) -> Optional["Table"]:
    if not by_category:
        return None

    fr = _fr()
    fb = _fb()

    def cell(text: str, bold: bool = False):
        st = ParagraphStyle("cc", fontName=fb if bold else fr,
                            fontSize=9, leading=14, alignment=TA_RIGHT)
        return Paragraph(_rtl(str(text)), st)

    rows = [[cell("دسته موضوعی", bold=True), cell("تعداد", bold=True)]]
    for cat_key, cnt in sorted(by_category.items(), key=lambda x: x[1], reverse=True)[:8]:
        cfg     = CATEGORY_MAP.get(cat_key)
        cat_lbl = (cfg.label_fa if cfg else cat_key) or cat_key
        rows.append([cell(cat_lbl), cell(str(cnt))])

    col_w = [_INNER_W * 0.75, _INNER_W * 0.25]
    tbl = Table(rows, colWidths=col_w, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), _COLOR_SECONDARY),
        ("TEXTCOLOR",     (0, 0), (-1, 0), _COLOR_WHITE),
        ("GRID",          (0, 0), (-1, -1), 0.4, _COLOR_SECONDARY),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1), [_COLOR_WHITE, _COLOR_LIGHT]),
        ("ALIGN",         (1, 0), (1, -1), "CENTER"),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return tbl


def _footer(canvas, doc):
    """
    footer هر صفحه: شماره صفحه + نام سازمان.
    """
    fr = _fr()
    canvas.saveState()
    canvas.setFont(fr, 8)
    canvas.setFillColor(_COLOR_GRAY)

    page_num = canvas.getPageNumber()
    footer_txt = _rtl(f"{ORG_NAME}  |  صفحه {page_num}")
    canvas.drawCentredString(_PAGE_W / 2, 1.0 * cm, footer_txt)

    canvas.setStrokeColor(_COLOR_SECONDARY)
    canvas.setLineWidth(0.5)
    canvas.line(_MARGIN, 1.4 * cm, _PAGE_W - _MARGIN, 1.4 * cm)
    canvas.restoreState()


# ─────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────

def generate_pdf(data: ReportData, output_path: Optional[str] = None) -> str:
    """
    تولید PDF گزارش مدیریتی.

    پارامترها:
      data:        ReportData ساخته‌شده توسط report_builder
      output_path: مسیر خروجی (اگر None → از data.pdf_path استفاده می‌شود)

    خروجی: مسیر فایل PDF تولیدشده

    استثنا:
      RuntimeError اگر reportlab نصب نباشد
    """
    if not _RL_OK:
        raise RuntimeError("reportlab نصب نیست. لطفاً `pip install reportlab==4.2.5` را اجرا کنید.")

    path = output_path or data.pdf_path
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)

    # ثبت فونت
    _register_fonts()

    # ساخت استایل‌ها
    styles = _make_styles()

    # ساخت محتوا
    story = []

    # ۱. صفحه اول
    story.extend(_cover_elements(data, styles))

    # ۲. خلاصه مدیریتی
    story.extend(_section_header("خلاصه مدیریتی", styles))
    story.extend(_multiline_paragraph(data.executive_summary or "", styles["normal"]))

    # ۳. آمار کمی
    story.extend(_section_header("آمار کمی پایش", styles))
    story.append(_stats_table(data.stats))
    story.append(Spacer(1, 0.4 * cm))

    # جدول توزیع دسته
    cat_tbl = _category_dist_table(data.stats.by_category)
    if cat_tbl:
        story.append(Paragraph(_rtl("توزیع موضوعی اخبار"), styles["bold"]))
        story.append(Spacer(1, 0.2 * cm))
        story.append(cat_tbl)
        story.append(Spacer(1, 0.3 * cm))

    # جدول منابع
    src_tbl = _top_sources_table(data.stats)
    if src_tbl:
        story.append(Paragraph(_rtl("منابع فعال‌تر"), styles["bold"]))
        story.append(Spacer(1, 0.2 * cm))
        story.append(src_tbl)
        story.append(Spacer(1, 0.3 * cm))

    # ۴. تحلیل کیفی
    story.extend(_section_header("تحلیل کیفی", styles))
    story.extend(_multiline_paragraph(data.qualitative_analysis or "", styles["normal"]))

    # ۵. ۵ خبر مهم
    if data.top_news:
        story.extend(_section_header("مهم‌ترین اخبار بازه", styles))
        story.extend(_top_news_elements(data.top_news, styles))

    # ۶. پیشنهاد اقدام
    story.extend(_section_header("پیشنهاد اقدام مدیریتی", styles))
    story.extend(_multiline_paragraph(data.management_actions or "", styles["normal"]))

    # ۷. موضوعات پیگیری
    if data.followup_topics:
        story.extend(_section_header("موضوعات نیازمند پیگیری", styles))
        for topic in data.followup_topics:
            story.append(Paragraph(_rtl(f"◄ {topic}"), styles["body"]))

    # ── تولید PDF (atomic)
    dir_  = os.path.dirname(path) or "."
    fd, tmp_path = tempfile.mkstemp(dir=dir_, suffix=".tmp.pdf")
    os.close(fd)

    try:
        doc = SimpleDocTemplate(
            tmp_path,
            pagesize=A4,
            rightMargin=_MARGIN,
            leftMargin=_MARGIN,
            topMargin=_MARGIN,
            bottomMargin=1.8 * cm,
            title=f"{ORG_REPORT_TITLE} — {data.shamsi_date}",
            author=ORG_NAME,
        )
        doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
        os.replace(tmp_path, path)
        log.info("pdf_generator: ✅ PDF ساخته شد → %s", path)
        return path

    except Exception as e:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        log.error("pdf_generator: ❌ خطا در ساخت PDF — %s", e, exc_info=True)
        raise


__all__ = ["generate_pdf"]
