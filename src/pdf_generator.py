# src/pdf_generator.py
# ECO INTELLIGENCE v5.1 — تولید گزارش PDF با ReportLab

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import List, Optional

from src.config import (
    ASSETS_DIR,
    FONT_BOLD_PATH,
    FONT_REGULAR_PATH,
    LOGO_PATH,
    MORNING_DIR,
    EVENING_DIR,
    PDF_FONT_SIZE_BODY,
    PDF_FONT_SIZE_H1,
    PDF_FONT_SIZE_H2,
    PDF_FONT_SIZE_TITLE,
    REPORT_ORGANIZATION_NAME,
)
from src.report_builder import ReportData
from src.utils import _utcnow

log = logging.getLogger("eco.pipeline.pdf_generator")


# ══════════════════════════════════════════════════════════════════════
#  تابع اصلی
# ══════════════════════════════════════════════════════════════════════

def generate_pdf(report: ReportData) -> Optional[str]:
    """
    گزارش مدیریتی PDF می‌سازد.

    Args:
        report: ReportData از report_builder

    Returns:
        مسیر فایل PDF یا None در صورت خطا
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer,
            Table, TableStyle, HRFlowable, Image,
        )
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import arabic_reshaper
        from bidi.algorithm import get_display

    except ImportError as exc:
        log.error("کتابخانه PDF یافت نشد: %s", exc)
        return None

    # ── ثبت فونت ──────────────────────────────────────────────────────
    _register_fonts(pdfmetrics, TTFont)

    # ── مسیر خروجی ───────────────────────────────────────────────────
    out_dir  = MORNING_DIR if report.session == "morning" else EVENING_DIR
    os.makedirs(out_dir, exist_ok=True)

    timestamp = _utcnow().strftime("%Y%m%d_%H%M")
    filename  = f"report_{report.session}_{timestamp}.pdf"
    out_path  = os.path.join(out_dir, filename)

    # ── تنظیمات صفحه ─────────────────────────────────────────────────
    doc = SimpleDocTemplate(
        out_path,
        pagesize=A4,
        rightMargin=2 * cm,
        leftMargin=2 * cm,
        topMargin=2.5 * cm,
        bottomMargin=2 * cm,
        title=f"گزارش محیط زیست — {report.shamsi_date}",
        author=REPORT_ORGANIZATION_NAME,
    )

    def _fa(text: str) -> str:
        """متن فارسی را برای ReportLab آماده می‌کند."""
        if not text:
            return ""
        try:
            reshaped = arabic_reshaper.reshape(str(text))
            return get_display(reshaped)
        except Exception:
            return str(text)

    def _style(
        name: str,
        font: str = "Vazirmatn",
        size: int = PDF_FONT_SIZE_BODY,
        align: str = "RIGHT",
        color=colors.black,
        bold: bool = False,
        space_before: float = 4,
        space_after: float = 4,
    ) -> ParagraphStyle:
        return ParagraphStyle(
            name=name,
            fontName="VazirmatnBold" if bold else font,
            fontSize=size,
            alignment={"RIGHT": 2, "LEFT": 0, "CENTER": 1}.get(align, 2),
            textColor=color,
            spaceAfter=space_after,
            spaceBefore=space_before,
            leading=size * 1.6,
            wordWrap="RTL",
        )

    # ── استایل‌ها ─────────────────────────────────────────────────────
    s_title    = _style("title",   size=PDF_FONT_SIZE_TITLE, bold=True,
                        color=colors.HexColor("#1a5276"), align="CENTER",
                        space_before=0, space_after=8)
    s_subtitle = _style("sub",     size=12, align="CENTER",
                        color=colors.HexColor("#555555"), space_after=16)
    s_h1       = _style("h1",      size=PDF_FONT_SIZE_H1, bold=True,
                        color=colors.HexColor("#1a5276"), space_before=14)
    s_h2       = _style("h2",      size=PDF_FONT_SIZE_H2, bold=True,
                        color=colors.HexColor("#2e86c1"), space_before=10)
    s_body     = _style("body",    size=PDF_FONT_SIZE_BODY)
    s_bullet   = _style("bullet",  size=PDF_FONT_SIZE_BODY,
                        space_before=2, space_after=2)
    s_caption  = _style("caption", size=9, color=colors.HexColor("#888888"))

    story: list = []

    # ── هدر: لوگو + عنوان ────────────────────────────────────────────
    if os.path.exists(LOGO_PATH):
        try:
            logo = Image(LOGO_PATH, width=2 * cm, height=2 * cm)
            story.append(logo)
            story.append(Spacer(1, 0.3 * cm))
        except Exception:
            pass

    session_label = "صبح" if report.session == "morning" else "عصر"
    story.append(Paragraph(
        _fa(f"گزارش پایش رسانه‌ای {session_label}"),
        s_title,
    ))
    story.append(Paragraph(
        _fa(f"{REPORT_ORGANIZATION_NAME}"),
        s_subtitle,
    ))
    story.append(Paragraph(
        _fa(f"تاریخ: {report.shamsi_datetime}"),
        s_subtitle,
    ))
    story.append(HRFlowable(
        width="100%", thickness=2,
        color=colors.HexColor("#1a5276"),
        spaceAfter=12,
    ))

    # ── بخش ۱: خلاصه مدیریتی ─────────────────────────────────────────
    story.append(Paragraph(_fa("۱. خلاصه مدیریتی"), s_h1))
    story.append(Paragraph(_fa(report.executive_summary), s_body))
    story.append(Spacer(1, 0.3 * cm))

    # ── بخش ۲: آمار کمی ──────────────────────────────────────────────
    story.append(Paragraph(_fa("۲. آمار کمی"), s_h1))

    stats_data = [
        [_fa("شاخص"), _fa("مقدار")],
        [_fa("مجموع اخبار پایش‌شده"),    str(report.total_news)],
        [_fa("اخبار داخلی"),              str(report.national_news)],
        [_fa("اخبار بین‌المللی"),          str(report.international_news)],
        [_fa("اولویت بالا 🔴"),           str(report.high_priority_count)],
        [_fa("اولویت متوسط 🟡"),         str(report.medium_priority_count)],
        [_fa("اولویت پایین 🟢"),          str(report.low_priority_count)],
        [_fa("فضای منفی"),                str(report.negative_sentiment)],
        [_fa("فضای مثبت"),                str(report.positive_sentiment)],
        [_fa("تحلیل‌شده با هوش مصنوعی"), str(report.ai_analyzed_count)],
        [_fa("منابع فعال"),
         f"{report.source_health.get('healthy', 0)}/"
         f"{report.source_health.get('total_sources', 0)}"],
    ]

    tbl = Table(stats_data, colWidths=[10 * cm, 4 * cm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND",   (0, 0), (-1, 0), colors.HexColor("#1a5276")),
        ("TEXTCOLOR",    (0, 0), (-1, 0), colors.white),
        ("FONTNAME",     (0, 0), (-1, 0), "VazirmatnBold"),
        ("FONTSIZE",     (0, 0), (-1, 0), 11),
        ("ALIGN",        (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME",     (0, 1), (-1, -1), "Vazirmatn"),
        ("FONTSIZE",     (0, 1), (-1, -1), 10),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.HexColor("#eaf2ff"), colors.white]),
        ("GRID",         (0, 0), (-1, -1), 0.5, colors.HexColor("#aaaaaa")),
        ("TOPPADDING",   (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 0.4 * cm))

    # ── بخش ۳: یافته‌های کلیدی ───────────────────────────────────────
    if report.key_findings:
        story.append(Paragraph(_fa("۳. یافته‌های کلیدی"), s_h1))
        for finding in report.key_findings:
            story.append(Paragraph(_fa(f"• {finding}"), s_bullet))
        story.append(Spacer(1, 0.3 * cm))

    # ── بخش ۴: ۵ خبر مهم ────────────────────────────────────────────
    if report.top_news:
        story.append(Paragraph(_fa("۴. مهم‌ترین اخبار"), s_h1))
        for idx, item in enumerate(report.top_news, start=1):
            story.append(Paragraph(
                _fa(f"{idx}. {item.title or ''}"),
                s_h2,
            ))
            if item.ai_summary or item.summary:
                text = item.ai_summary or (item.summary or "")[:300]
                story.append(Paragraph(_fa(text), s_body))

            meta_parts = [f"منبع: {item.source_name or ''}"]
            if item.priority_score:
                meta_parts.append(f"امتیاز: {item.priority_score:.1f}")
            if item.sentiment:
                meta_parts.append(f"فضا: {item.sentiment}")
            story.append(Paragraph(_fa(" | ".join(meta_parts)), s_caption))

            if item.action_needed:
                story.append(Paragraph(
                    _fa(f"📌 اقدام: {item.action_needed}"),
                    s_bullet,
                ))
            story.append(Spacer(1, 0.2 * cm))

    # ── بخش ۵: پیشنهادات اقدام ───────────────────────────────────────
    if report.recommendations:
        story.append(Paragraph(_fa("۵. پیشنهادات اقدام"), s_h1))
        for rec in report.recommendations:
            story.append(Paragraph(_fa(f"← {rec}"), s_bullet))
        story.append(Spacer(1, 0.3 * cm))

    # ── بخش ۶: موضوعات داغ ───────────────────────────────────────────
    if report.topics:
        story.append(Paragraph(_fa("۶. موضوعات داغ"), s_h1))
        for topic in report.topics[:6]:
            label = topic.get("label", topic.get("key", ""))
            count = topic.get("count", 0)
            story.append(Paragraph(
                _fa(f"• {label} ({count} خبر)"),
                s_bullet,
            ))
        story.append(Spacer(1, 0.3 * cm))

    # ── فوتر ─────────────────────────────────────────────────────────
    story.append(HRFlowable(
        width="100%", thickness=1,
        color=colors.HexColor("#aaaaaa"),
        spaceBefore=12,
    ))
    story.append(Paragraph(
        _fa(
            f"سیستم پایش هوشمند رسانه‌ای | "
            f"{REPORT_ORGANIZATION_NAME} | "
            f"نسخه ۵.۱"
        ),
        s_caption,
    ))

    # ── ساخت PDF ─────────────────────────────────────────────────────
    try:
        doc.build(story)
        log.info("PDF ساخته شد: %s", out_path)
        return out_path
    except Exception as exc:
        log.error("خطا در ساخت PDF: %s", exc)
        return None


def _register_fonts(pdfmetrics, TTFont) -> None:
    """فونت‌های Vazirmatn را ثبت می‌کند."""
    # فونت Regular
    if os.path.exists(FONT_REGULAR_PATH):
        try:
            pdfmetrics.registerFont(
                TTFont("Vazirmatn", FONT_REGULAR_PATH)
            )
        except Exception as exc:
            log.warning("ثبت فونت Regular خطا: %s", exc)
    else:
        log.warning("فونت Regular یافت نشد: %s", FONT_REGULAR_PATH)

    # فونت Bold
    if os.path.exists(FONT_BOLD_PATH):
        try:
            pdfmetrics.registerFont(
                TTFont("VazirmatnBold", FONT_BOLD_PATH)
            )
        except Exception as exc:
            log.warning("ثبت فونت Bold خطا: %s", exc)
    else:
        # fallback: از Regular به جای Bold
        try:
            pdfmetrics.registerFont(
                TTFont("VazirmatnBold", FONT_REGULAR_PATH)
            )
        except Exception:
            pass
