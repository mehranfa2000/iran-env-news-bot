# src/word_generator.py
# ECO INTELLIGENCE v5.1 — تولید گزارش Word با python-docx

from __future__ import annotations

import logging
import os
from typing import Optional

from src.config import (
    LOGO_PATH,
    MORNING_DIR,
    EVENING_DIR,
    REPORT_ORGANIZATION_NAME,
)
from src.report_builder import ReportData
from src.utils import _utcnow

log = logging.getLogger("eco.pipeline.word_generator")


# ══════════════════════════════════════════════════════════════════════
#  تابع اصلی
# ══════════════════════════════════════════════════════════════════════

def generate_word(report: ReportData) -> Optional[str]:
    """
    گزارش مدیریتی Word می‌سازد.

    Args:
        report: ReportData از report_builder

    Returns:
        مسیر فایل .docx یا None در صورت خطا
    """
    try:
        from docx import Document
        from docx.shared import Pt, Cm, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml.ns import qn
        from docx.oxml import OxmlElement
        import arabic_reshaper
        from bidi.algorithm import get_display
    except ImportError as exc:
        log.error("کتابخانه Word یافت نشد: %s", exc)
        return None

    def _fa(text: str) -> str:
        """متن فارسی را برای Word آماده می‌کند."""
        if not text:
            return ""
        try:
            reshaped = arabic_reshaper.reshape(str(text))
            return get_display(reshaped)
        except Exception:
            return str(text)

    def _rtl_para(para) -> None:
        """پاراگراف را RTL می‌کند."""
        pPr = para._p.get_or_add_pPr()
        bidi = OxmlElement("w:bidi")
        pPr.append(bidi)
        jc = OxmlElement("w:jc")
        jc.set(qn("w:val"), "right")
        pPr.append(jc)

    def _add_heading(doc, text: str, level: int = 1) -> None:
        p = doc.add_paragraph()
        _rtl_para(p)
        run = p.add_run(_fa(text))
        run.bold = True
        if level == 1:
            run.font.size = Pt(16)
            run.font.color.rgb = RGBColor(0x1A, 0x52, 0x76)
        elif level == 2:
            run.font.size = Pt(13)
            run.font.color.rgb = RGBColor(0x2E, 0x86, 0xC1)
        else:
            run.font.size = Pt(11)

    def _add_para(doc, text: str, bold: bool = False,
                  size: int = 11) -> None:
        p = doc.add_paragraph()
        _rtl_para(p)
        run = p.add_run(_fa(text))
        run.bold = bold
        run.font.size = Pt(size)

    def _add_bullet(doc, text: str) -> None:
        p = doc.add_paragraph(style="List Bullet")
        _rtl_para(p)
        run = p.add_run(_fa(text))
        run.font.size = Pt(11)

    # ── مسیر خروجی ───────────────────────────────────────────────────
    out_dir  = MORNING_DIR if report.session == "morning" else EVENING_DIR
    os.makedirs(out_dir, exist_ok=True)

    timestamp = _utcnow().strftime("%Y%m%d_%H%M")
    filename  = f"report_{report.session}_{timestamp}.docx"
    out_path  = os.path.join(out_dir, filename)

    # ── ساخت سند ─────────────────────────────────────────────────────
    doc = Document()

    # تنظیم صفحه A4
    section = doc.sections[0]
    section.page_height = Cm(29.7)
    section.page_width  = Cm(21.0)
    section.top_margin    = Cm(2.5)
    section.bottom_margin = Cm(2.0)
    section.right_margin  = Cm(2.0)
    section.left_margin   = Cm(2.0)

    try:
        # ── لوگو ─────────────────────────────────────────────────────
        if os.path.exists(LOGO_PATH):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run()
            run.add_picture(LOGO_PATH, width=Cm(2.5))

        # ── عنوان ────────────────────────────────────────────────────
        session_label = "صبح" if report.session == "morning" else "عصر"
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(_fa(f"گزارش پایش رسانه‌ای {session_label}"))
        run.bold = True
        run.font.size = Pt(18)
        run.font.color.rgb = RGBColor(0x1A, 0x52, 0x76)

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(_fa(REPORT_ORGANIZATION_NAME))
        run.font.size = Pt(12)

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(_fa(f"تاریخ: {report.shamsi_datetime}"))
        run.font.size = Pt(11)

        doc.add_paragraph()

        # ── بخش ۱: خلاصه مدیریتی ─────────────────────────────────
        _add_heading(doc, "۱. خلاصه مدیریتی", level=1)
        _add_para(doc, report.executive_summary)
        doc.add_paragraph()

        # ── بخش ۲: آمار کمی ──────────────────────────────────────
        _add_heading(doc, "۲. آمار کمی", level=1)

        table = doc.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        hdr = table.rows[0].cells
        hdr[0].text = _fa("شاخص")
        hdr[1].text = _fa("مقدار")

        rows_data = [
            ("مجموع اخبار",           str(report.total_news)),
            ("اخبار داخلی",           str(report.national_news)),
            ("اخبار بین‌المللی",       str(report.international_news)),
            ("اولویت بالا",           str(report.high_priority_count)),
            ("اولویت متوسط",          str(report.medium_priority_count)),
            ("اولویت پایین",          str(report.low_priority_count)),
            ("فضای منفی",             str(report.negative_sentiment)),
            ("فضای مثبت",             str(report.positive_sentiment)),
            ("تحلیل AI",              str(report.ai_analyzed_count)),
            ("منابع فعال",
             f"{report.source_health.get('healthy', 0)}/"
             f"{report.source_health.get('total_sources', 0)}"),
        ]
        for label, value in rows_data:
            row = table.add_row().cells
            row[0].text = _fa(label)
            row[1].text = _fa(value)

        doc.add_paragraph()

        # ── بخش ۳: یافته‌های کلیدی ───────────────────────────────
        if report.key_findings:
            _add_heading(doc, "۳. یافته‌های کلیدی", level=1)
            for finding in report.key_findings:
                _add_bullet(doc, finding)
            doc.add_paragraph()

        # ── بخش ۴: مهم‌ترین اخبار ────────────────────────────────
        if report.top_news:
            _add_heading(doc, "۴. مهم‌ترین اخبار", level=1)
            for idx, item in enumerate(report.top_news, start=1):
                _add_heading(
                    doc,
                    f"{idx}. {item.title or ''}",
                    level=2,
                )
                text = item.ai_summary or (item.summary or "")[:300]
                if text:
                    _add_para(doc, text)

                meta = f"منبع: {item.source_name or ''}"
                if item.priority_score:
                    meta += f" | امتیاز: {item.priority_score:.1f}"
                if item.sentiment:
                    meta += f" | فضا: {item.sentiment}"
                _add_para(doc, meta, size=9)

                if item.action_needed:
                    _add_para(doc, f"📌 اقدام: {item.action_needed}")

                doc.add_paragraph()

        # ── بخش ۵: پیشنهادات ─────────────────────────────────────
        if report.recommendations:
            _add_heading(doc, "۵. پیشنهادات اقدام", level=1)
            for rec in report.recommendations:
                _add_bullet(doc, rec)
            doc.add_paragraph()

        # ── بخش ۶: موضوعات ───────────────────────────────────────
        if report.topics:
            _add_heading(doc, "۶. موضوعات داغ", level=1)
            for topic in report.topics[:6]:
                label = topic.get("label", topic.get("key", ""))
                count = topic.get("count", 0)
                _add_bullet(doc, f"{label} ({count} خبر)")
            doc.add_paragraph()

        # ── فوتر ─────────────────────────────────────────────────
        _add_para(
            doc,
            f"سیستم پایش هوشمند رسانه‌ای | "
            f"{REPORT_ORGANIZATION_NAME} | نسخه ۵.۱",
            size=9,
        )

        doc.save(out_path)
        log.info("Word ساخته شد: %s", out_path)
        return out_path

    except Exception as exc:
        log.error("خطا در ساخت Word: %s", exc)
        return None
