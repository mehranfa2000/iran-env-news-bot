# src/word_generator.py
# -*- coding: utf-8 -*-
"""
Word Generator (v5.1)
---------------------
وظیفه: تولید گزارش مدیریتی به فرمت DOCX از ReportData.

ویژگی‌ها:
- کتابخانه: python-docx==1.1.2 (رایگان، بدون وابستگی تجاری)
- فونت فارسی: Vazirmatn (تعریف در استایل‌ها؛ نیازی به فایل TTF ندارد اگر روی سیستم نصب باشد)
- راست‌به‌چپ: تنظیم paragraph.paragraph_format و XML مستقیم برای bidi
- ساختار گزارش:
    ۱. هدر سند: نام سازمان + عنوان گزارش
    ۲. اطلاعات بازه (جدول اطلاعاتی)
    ۳. خلاصه مدیریتی
    ۴. آمار کمی (جدول)
    ۵. تحلیل کیفی
    ۶. ۵ خبر مهم
    ۷. پیشنهاد اقدام
    ۸. موضوعات پیگیری
    ۹. footer: تاریخ تولید + نام سازمان
- atomic write: ابتدا در tmp می‌نویسد سپس جایگزین می‌کند
- fallback: اگر python-docx نصب نباشد، RuntimeError با پیام راهنما

نکات RTL:
- هر paragraph باید <w:bidi/> و alignment=RIGHT داشته باشد.
- جداول هم باید <w:bidiVisual/> داشته باشند.
- این‌ها را مستقیماً در XML تزریق می‌کنیم.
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
)
from .models import NewsItem, ReportData, ReportStats
from .utils import (
    gregorian_to_shamsi_full,
    truncate,
    utcnow,
)

log = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# وابستگی اختیاری
# ─────────────────────────────────────────────

try:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor, Inches
    _DOCX_OK = True
except ImportError:
    _DOCX_OK = False
    log.error("word_generator: python-docx نصب نیست — DOCX غیرفعال")


# ─────────────────────────────────────────────
# رنگ‌ها (RGB)
# ─────────────────────────────────────────────

_C_PRIMARY   = RGBColor(0x1a, 0x52, 0x76) if _DOCX_OK else None   # آبی تیره
_C_SECONDARY = RGBColor(0x2e, 0x86, 0xc1) if _DOCX_OK else None   # آبی روشن
_C_ACCENT    = RGBColor(0xe7, 0x4c, 0x3c) if _DOCX_OK else None   # قرمز بحرانی
_C_GOLD      = RGBColor(0xd4, 0xac, 0x0d) if _DOCX_OK else None   # طلایی
_C_GRAY      = RGBColor(0x7f, 0x8c, 0x8d) if _DOCX_OK else None   # خاکستری
_C_WHITE     = RGBColor(0xff, 0xff, 0xff) if _DOCX_OK else None
_C_LIGHT_BG  = RGBColor(0xea, 0xf4, 0xfb) if _DOCX_OK else None   # آبی خیلی روشن

_FONT_NAME   = "Vazirmatn"
_FONT_FALLBACK = "Arial"


# ─────────────────────────────────────────────
# کمکی‌های XML / RTL
# ─────────────────────────────────────────────

def _set_rtl_para(para) -> None:
    """
    تنظیم پاراگراف به راست‌به‌چپ با XML مستقیم.
    """
    pPr = para._p.get_or_add_pPr()

    # bidi
    bidi = OxmlElement("w:bidi")
    bidi.set(qn("w:val"), "1")
    pPr.append(bidi)

    # alignment راست
    jc = OxmlElement("w:jc")
    jc.set(qn("w:val"), "right")
    pPr.append(jc)


def _set_rtl_run(run) -> None:
    """
    تنظیم run به RTL (برای جلوگیری از معکوس شدن اعداد/نشانه‌ها).
    """
    rPr = run._r.get_or_add_rPr()
    rtl = OxmlElement("w:rtl")
    rtl.set(qn("w:val"), "1")
    rPr.append(rtl)


def _set_table_rtl(table) -> None:
    """
    تنظیم جدول به bidiVisual (ستون‌ها از راست شروع می‌شوند).
    """
    tbl = table._tbl
    tblPr = tbl.tblPr
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        tbl.insert(0, tblPr)

    bidiVisual = OxmlElement("w:bidiVisual")
    bidiVisual.set(qn("w:val"), "1")
    tblPr.append(bidiVisual)


def _set_cell_shading(cell, hex_color: str) -> None:
    """
    رنگ پس‌زمینه سلول جدول.
    hex_color مثل "1a5276" (بدون #)
    """
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color.lstrip("#").upper())
    tcPr.append(shd)


def _set_cell_vertical_align(cell, align: str = "center") -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    vAlign = OxmlElement("w:vAlign")
    vAlign.set(qn("w:val"), align)
    tcPr.append(vAlign)


def _add_page_break(doc) -> None:
    doc.add_page_break()


# ─────────────────────────────────────────────
# کمکی‌های سطح بالا
# ─────────────────────────────────────────────

def _add_heading(doc, text: str, level: int = 1, color=None) -> None:
    """
    اضافه کردن عنوان RTL با رنگ دلخواه.
    """
    para = doc.add_heading(level=level)
    _set_rtl_para(para)
    run = para.add_run(text)
    _set_rtl_run(run)

    fn = _FONT_NAME
    run.font.name = fn
    # تنظیم فونت در XML (برای فارسی)
    rPr = run._r.get_or_add_rPr()
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:ascii"),    fn)
    rFonts.set(qn("w:hAnsi"),    fn)
    rFonts.set(qn("w:cs"),       fn)
    rFonts.set(qn("w:eastAsia"), fn)
    rPr.insert(0, rFonts)

    if color:
        run.font.color.rgb = color


def _add_paragraph(
    doc,
    text: str,
    bold: bool = False,
    italic: bool = False,
    font_size: int = 11,
    color=None,
    space_before: int = 0,
    space_after: int = 6,
) -> None:
    """
    اضافه کردن پاراگراف RTL با فونت فارسی.
    """
    if not text or not text.strip():
        doc.add_paragraph("")
        return

    para = doc.add_paragraph()
    _set_rtl_para(para)
    para.paragraph_format.space_before = Pt(space_before)
    para.paragraph_format.space_after  = Pt(space_after)

    run = para.add_run(text.strip())
    _set_rtl_run(run)
    run.font.size  = Pt(font_size)
    run.font.bold  = bold
    run.font.italic = italic

    # فونت فارسی
    fn = _FONT_NAME
    rPr = run._r.get_or_add_rPr()
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:ascii"),    fn)
    rFonts.set(qn("w:hAnsi"),    fn)
    rFonts.set(qn("w:cs"),       fn)
    rFonts.set(qn("w:eastAsia"), fn)
    rPr.insert(0, rFonts)

    if color:
        run.font.color.rgb = color


def _add_multiline(doc, text: str, font_size: int = 11, bold: bool = False) -> None:
    """
    متن چندخطی را خط به خط اضافه می‌کند.
    """
    if not text:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line:
            doc.add_paragraph("")
            continue
        _add_paragraph(doc, line, font_size=font_size, bold=bold)


def _add_section_header(doc, title: str) -> None:
    """
    هدر بخش: پس‌زمینه آبی تیره + متن سفید.
    """
    para = doc.add_paragraph()
    _set_rtl_para(para)
    para.paragraph_format.space_before = Pt(10)
    para.paragraph_format.space_after  = Pt(6)

    run = para.add_run(f"  {title}  ")
    _set_rtl_run(run)
    run.font.name  = _FONT_NAME
    run.font.size  = Pt(12)
    run.font.bold  = True
    run.font.color.rgb = _C_WHITE

    # فونت فارسی
    rPr = run._r.get_or_add_rPr()
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:cs"), _FONT_NAME)
    rFonts.set(qn("w:ascii"), _FONT_NAME)
    rFonts.set(qn("w:hAnsi"), _FONT_NAME)
    rPr.insert(0, rFonts)

    # پس‌زمینه پاراگراف
    pPr = para._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"),   "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"),  "1A5276")
    pPr.append(shd)


def _add_horizontal_rule(doc) -> None:
    """
    خط افقی جداکننده.
    """
    para = doc.add_paragraph()
    pPr  = para._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"),   "single")
    bottom.set(qn("w:sz"),    "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "2E86C1")
    pBdr.append(bottom)
    pPr.append(pBdr)


# ─────────────────────────────────────────────
# صفحه اول / هدر سند
# ─────────────────────────────────────────────

def _build_cover(doc, data: ReportData) -> None:
    """
    صفحه اول: لوگو + عنوان + اطلاعات بازه.
    """
    # لوگو
    if os.path.isfile(ORG_LOGO_PATH):
        try:
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run  = para.add_run()
            run.add_picture(ORG_LOGO_PATH, width=Cm(3.5))
        except Exception:
            pass

    doc.add_paragraph("")

    # نام سازمان
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_rtl_para(para)
    run = para.add_run(ORG_NAME)
    _set_rtl_run(run)
    run.font.name  = _FONT_NAME
    run.font.size  = Pt(20)
    run.font.bold  = True
    run.font.color.rgb = _C_PRIMARY
    rPr = run._r.get_or_add_rPr()
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:cs"), _FONT_NAME)
    rPr.insert(0, rFonts)

    # عنوان گزارش
    para2 = doc.add_paragraph()
    para2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_rtl_para(para2)
    run2 = para2.add_run(ORG_REPORT_TITLE)
    _set_rtl_run(run2)
    run2.font.name  = _FONT_NAME
    run2.font.size  = Pt(14)
    run2.font.color.rgb = _C_SECONDARY
    rPr2 = run2._r.get_or_add_rPr()
    rFonts2 = OxmlElement("w:rFonts")
    rFonts2.set(qn("w:cs"), _FONT_NAME)
    rPr2.insert(0, rFonts2)

    _add_horizontal_rule(doc)

    # جدول اطلاعات بازه
    session_fa = "صبح (۰۶:۰۰)" if data.session == "morning" else "عصر (۱۸:۰۰)"
    info_rows = [
        ("جلسه گزارش",   session_fa),
        ("تاریخ",         data.shamsi_date),
        ("ابتدای بازه",   data.window_start_shamsi),
        ("انتهای بازه",   data.window_end_shamsi),
        ("وضعیت تحلیل",  "تحلیل هوشمند (AI)" if data.ai_used else "تحلیل الگوریتمی"),
    ]

    tbl = doc.add_table(rows=len(info_rows), cols=2)
    _set_table_rtl(tbl)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.style = "Table Grid"

    col_widths = [Cm(5), Cm(9)]
    for row_idx, (label, value) in enumerate(info_rows):
        row = tbl.rows[row_idx]
        row.cells[0].width = col_widths[0]
        row.cells[1].width = col_widths[1]

        # برچسب (آبی تیره)
        c0 = row.cells[0]
        _set_cell_shading(c0, "1A5276")
        _set_cell_vertical_align(c0)
        p0 = c0.paragraphs[0]
        _set_rtl_para(p0)
        r0 = p0.add_run(label)
        _set_rtl_run(r0)
        r0.font.name  = _FONT_NAME
        r0.font.size  = Pt(10)
        r0.font.bold  = True
        r0.font.color.rgb = _C_WHITE
        rPr0 = r0._r.get_or_add_rPr()
        rf0 = OxmlElement("w:rFonts"); rf0.set(qn("w:cs"), _FONT_NAME); rPr0.insert(0, rf0)

        # مقدار
        c1 = row.cells[1]
        _set_cell_shading(c1, "EAF4FB" if row_idx % 2 == 0 else "FFFFFF")
        _set_cell_vertical_align(c1)
        p1 = c1.paragraphs[0]
        _set_rtl_para(p1)
        r1 = p1.add_run(value)
        _set_rtl_run(r1)
        r1.font.name  = _FONT_NAME
        r1.font.size  = Pt(10)
        rPr1 = r1._r.get_or_add_rPr()
        rf1 = OxmlElement("w:rFonts"); rf1.set(qn("w:cs"), _FONT_NAME); rPr1.insert(0, rf1)

    _add_page_break(doc)


# ─────────────────────────────────────────────
# جدول آمار کمی
# ─────────────────────────────────────────────

def _build_stats_table(doc, stats: ReportStats) -> None:
    """
    جدول آمار کمی: ۴ ستون، رنگ‌بندی متناوب.
    """
    rows_data = [
        ("کل اخبار",        str(stats.total_news),       "بحرانی",         str(stats.critical_news)),
        ("مثبت",            str(stats.positive_news),    "منفی",           str(stats.negative_news)),
        ("خنثی",            str(stats.neutral_news),     "مرتبط سازمان",   str(stats.org_related_news)),
        ("ملی",             str(stats.national_news),    "استانی",         str(stats.provincial_news)),
        ("اولویت بالا",     str(stats.high_priority),    "فرصت",           str(stats.opportunity_news)),
    ]

    tbl = doc.add_table(rows=len(rows_data) + 1, cols=4)
    _set_table_rtl(tbl)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.style = "Table Grid"

    col_widths = [Cm(4.5), Cm(2.5), Cm(4.5), Cm(2.5)]

    def _cell_text(cell, text: str, bold: bool = False, bg: str = "FFFFFF", fg=None, font_size: int = 10):
        _set_cell_shading(cell, bg)
        _set_cell_vertical_align(cell)
        p = cell.paragraphs[0]
        _set_rtl_para(p)
        r = p.add_run(text)
        _set_rtl_run(r)
        r.font.name  = _FONT_NAME
        r.font.size  = Pt(font_size)
        r.font.bold  = bold
        if fg:
            r.font.color.rgb = fg
        rPr = r._r.get_or_add_rPr()
        rf = OxmlElement("w:rFonts"); rf.set(qn("w:cs"), _FONT_NAME); rPr.insert(0, rf)

    # هدر
    hdr_row = tbl.rows[0]
    for ci, hdr_txt in enumerate(["شاخص", "مقدار", "شاخص", "مقدار"]):
        hdr_row.cells[ci].width = col_widths[ci]
        _cell_text(hdr_row.cells[ci], hdr_txt, bold=True, bg="1A5276", fg=_C_WHITE)

    # داده
    for ri, (l1, v1, l2, v2) in enumerate(rows_data, start=1):
        row = tbl.rows[ri]
        bg  = "EAF4FB" if ri % 2 == 0 else "FFFFFF"
        row.cells[0].width = col_widths[0]
        row.cells[1].width = col_widths[1]
        row.cells[2].width = col_widths[2]
        row.cells[3].width = col_widths[3]

        _cell_text(row.cells[0], l1, bg=bg)
        # مقدار critical با رنگ قرمز
        is_crit_val = (l1 == "بحرانی" or l2 == "بحرانی")
        fg_v1 = _C_ACCENT if (l1 == "بحرانی") else None
        fg_v2 = _C_ACCENT if (l2 == "بحرانی" or l2 == "منفی") else None
        _cell_text(row.cells[1], v1, bold=True, bg=bg, fg=fg_v1)
        _cell_text(row.cells[2], l2, bg=bg)
        _cell_text(row.cells[3], v2, bold=True, bg=bg, fg=fg_v2)

    doc.add_paragraph("")


def _build_sources_table(doc, stats: ReportStats) -> None:
    if not stats.top_sources:
        return

    _add_paragraph(doc, "منابع فعال‌تر:", bold=True, font_size=10)

    tbl = doc.add_table(rows=1 + min(len(stats.top_sources), 8), cols=2)
    _set_table_rtl(tbl)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.style = "Table Grid"

    def _ct(cell, text, bold=False, bg="FFFFFF", fg=None):
        _set_cell_shading(cell, bg)
        _set_cell_vertical_align(cell)
        p = cell.paragraphs[0]
        _set_rtl_para(p)
        r = p.add_run(text)
        _set_rtl_run(r)
        r.font.name = _FONT_NAME; r.font.size = Pt(9); r.font.bold = bold
        if fg: r.font.color.rgb = fg
        rPr = r._r.get_or_add_rPr()
        rf = OxmlElement("w:rFonts"); rf.set(qn("w:cs"), _FONT_NAME); rPr.insert(0, rf)

    hdr = tbl.rows[0]
    hdr.cells[0].width = Cm(10); hdr.cells[1].width = Cm(3)
    _ct(hdr.cells[0], "منبع خبری", bold=True, bg="2E86C1", fg=_C_WHITE)
    _ct(hdr.cells[1], "تعداد",     bold=True, bg="2E86C1", fg=_C_WHITE)

    for ri, src in enumerate(stats.top_sources[:8], start=1):
        row = tbl.rows[ri]
        bg  = "EAF4FB" if ri % 2 == 0 else "FFFFFF"
        row.cells[0].width = Cm(10); row.cells[1].width = Cm(3)
        _ct(row.cells[0], str(src.get("name", "")), bg=bg)
        _ct(row.cells[1], str(src.get("count", 0)), bold=True, bg=bg)

    doc.add_paragraph("")


def _build_category_table(doc, by_category: dict) -> None:
    if not by_category:
        return

    _add_paragraph(doc, "توزیع موضوعی اخبار:", bold=True, font_size=10)

    sorted_cats = sorted(by_category.items(), key=lambda x: x[1], reverse=True)[:8]

    tbl = doc.add_table(rows=1 + len(sorted_cats), cols=2)
    _set_table_rtl(tbl)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.style = "Table Grid"

    def _ct(cell, text, bold=False, bg="FFFFFF", fg=None):
        _set_cell_shading(cell, bg)
        _set_cell_vertical_align(cell)
        p = cell.paragraphs[0]
        _set_rtl_para(p)
        r = p.add_run(text)
        _set_rtl_run(r)
        r.font.name = _FONT_NAME; r.font.size = Pt(9); r.font.bold = bold
        if fg: r.font.color.rgb = fg
        rPr = r._r.get_or_add_rPr()
        rf = OxmlElement("w:rFonts"); rf.set(qn("w:cs"), _FONT_NAME); rPr.insert(0, rf)

    hdr = tbl.rows[0]
    hdr.cells[0].width = Cm(10); hdr.cells[1].width = Cm(3)
    _ct(hdr.cells[0], "دسته موضوعی", bold=True, bg="2E86C1", fg=_C_WHITE)
    _ct(hdr.cells[1], "تعداد",       bold=True, bg="2E86C1", fg=_C_WHITE)

    for ri, (cat_key, cnt) in enumerate(sorted_cats, start=1):
        cfg     = CATEGORY_MAP.get(cat_key)
        cat_lbl = (cfg.label_fa if cfg else cat_key) or cat_key
        row = tbl.rows[ri]
        bg  = "EAF4FB" if ri % 2 == 0 else "FFFFFF"
        row.cells[0].width = Cm(10); row.cells[1].width = Cm(3)
        _ct(row.cells[0], cat_lbl, bg=bg)
        _ct(row.cells[1], str(cnt), bold=True, bg=bg)

    doc.add_paragraph("")


# ─────────────────────────────────────────────
# ۵ خبر مهم
# ─────────────────────────────────────────────

def _build_top_news(doc, items: List[NewsItem]) -> None:
    priority_labels = {
        "critical": "🚨 بحرانی",
        "high":     "🔴 بالا",
        "medium":   "🟡 متوسط",
        "low":      "⚪ پایین",
    }

    for idx, it in enumerate(items, 1):
        title   = truncate(it.title or "(بدون عنوان)", 200)
        source  = it.source_name or ""
        pub_fa  = gregorian_to_shamsi_full(it.published_dt) if it.published_dt else ""
        pri_lbl = priority_labels.get(it.priority or "", "")
        cat_cfg = CATEGORY_MAP.get(it.category or "")
        cat_lbl = cat_cfg.label_fa if cat_cfg else (it.category or "")
        sent_fa = it.sentiment_label if hasattr(it, "sentiment_label") else it.sentiment or ""
        link    = it.link or ""

        # عنوان خبر
        _add_paragraph(
            doc, f"{idx}. {title}",
            bold=True, font_size=10, color=_C_PRIMARY,
            space_before=6, space_after=2,
        )

        # متادیتا
        meta_parts = [p for p in [source, pub_fa, pri_lbl, cat_lbl, sent_fa] if p]
        if meta_parts:
            _add_paragraph(
                doc, "  |  ".join(meta_parts),
                font_size=8, color=_C_GRAY, space_after=2,
            )

        # خلاصه
        if it.summary:
            _add_paragraph(doc, truncate(it.summary, 300), font_size=10, space_after=2)

        # لینک
        if link:
            para = doc.add_paragraph()
            run  = para.add_run(link)
            run.font.name  = _FONT_FALLBACK
            run.font.size  = Pt(8)
            run.font.color.rgb = _C_SECONDARY

        # خط جدا
        if idx < len(items):
            _add_horizontal_rule(doc)


# ─────────────────────────────────────────────
# footer سند
# ─────────────────────────────────────────────

def _add_doc_footer(doc, data: ReportData) -> None:
    """
    footer سند Word: تاریخ تولید + نام سازمان.
    """
    section = doc.sections[0]
    footer  = section.footer

    para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_rtl_para(para)

    gen_time = gregorian_to_shamsi_full(utcnow())
    text = f"{ORG_NAME}  |  تاریخ تولید: {gen_time}"
    run = para.add_run(text)
    _set_rtl_run(run)
    run.font.name  = _FONT_NAME
    run.font.size  = Pt(8)
    run.font.color.rgb = _C_GRAY
    rPr = run._r.get_or_add_rPr()
    rf = OxmlElement("w:rFonts")
    rf.set(qn("w:cs"), _FONT_NAME)
    rPr.insert(0, rf)


# ─────────────────────────────────────────────
# تنظیمات صفحه
# ─────────────────────────────────────────────

def _setup_page(doc) -> None:
    """
    تنظیم حاشیه‌ها و جهت RTL کل سند.
    """
    section = doc.sections[0]
    section.page_width  = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin   = Cm(2.5)
    section.right_margin  = Cm(2.5)
    section.top_margin    = Cm(2.0)
    section.bottom_margin = Cm(2.0)

    # RTL برای کل سند
    settings = doc.settings.element
    docDefaults = settings.find(qn("w:docDefaults"))
    if docDefaults is None:
        docDefaults = OxmlElement("w:docDefaults")
        settings.append(docDefaults)

    bidi_default = OxmlElement("w:bidi")
    bidi_default.set(qn("w:val"), "1")
    settings.append(bidi_default)


# ─────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────

def generate_docx(data: ReportData, output_path: Optional[str] = None) -> str:
    """
    تولید DOCX گزارش مدیریتی.

    پارامترها:
      data:        ReportData ساخته‌شده توسط report_builder
      output_path: مسیر خروجی (اگر None → از data.docx_path استفاده می‌شود)

    خروجی: مسیر فایل DOCX تولیدشده

    استثنا:
      RuntimeError اگر python-docx نصب نباشد
    """
    if not _DOCX_OK:
        raise RuntimeError(
            "python-docx نصب نیست. لطفاً `pip install python-docx==1.1.2` را اجرا کنید."
        )

    path = output_path or data.docx_path
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)

    doc = Document()
    _setup_page(doc)

    # ── ۱. صفحه اول
    _build_cover(doc, data)

    # ── ۲. خلاصه مدیریتی
    _add_section_header(doc, "خلاصه مدیریتی")
    _add_multiline(doc, data.executive_summary or "", font_size=11)

    # ── ۳. آمار کمی
    _add_section_header(doc, "آمار کمی پایش")
    _build_stats_table(doc, data.stats)
    _build_category_table(doc, data.stats.by_category)
    _build_sources_table(doc, data.stats)

    # ── ۴. تحلیل کیفی
    _add_section_header(doc, "تحلیل کیفی")
    _add_multiline(doc, data.qualitative_analysis or "", font_size=11)

    # ── ۵. ۵ خبر مهم
    if data.top_news:
        _add_section_header(doc, "مهم‌ترین اخبار بازه")
        _build_top_news(doc, data.top_news)

    # ── ۶. پیشنهاد اقدام
    _add_section_header(doc, "پیشنهاد اقدام مدیریتی")
    _add_multiline(doc, data.management_actions or "", font_size=11)

    # ── ۷. موضوعات پیگیری
    if data.followup_topics:
        _add_section_header(doc, "موضوعات نیازمند پیگیری")
        for topic in data.followup_topics:
            _add_paragraph(doc, f"◄ {topic}", font_size=10, space_after=4)

    # ── footer
    _add_doc_footer(doc, data)

    # ── atomic write
    dir_  = os.path.dirname(path) or "."
    fd, tmp_path = tempfile.mkstemp(dir=dir_, suffix=".tmp.docx")
    os.close(fd)

    try:
        doc.save(tmp_path)
        os.replace(tmp_path, path)
        log.info("word_generator: ✅ DOCX ساخته شد → %s", path)
        return path

    except Exception as e:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        log.error("word_generator: ❌ خطا در ساخت DOCX — %s", e, exc_info=True)
        raise


__all__ = ["generate_docx"]
