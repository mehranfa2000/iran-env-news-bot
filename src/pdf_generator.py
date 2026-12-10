import logging
from pathlib import Path
from datetime import datetime
import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from src.config import ORGANIZATION_NAME, REPORT_AUTHOR, REPORT_VERSION, ASSETS_DIR
from src.models import ReportData

logger = logging.getLogger("ECO-Intelligence")

class PDFGenerator:
    """
    تولیدکننده گزارش PDF با پشتیبانی کامل از زبان فارسی و راست‌چین.
    """

    def __init__(self):
        self.assets_path = Path(ASSETS_DIR)
        self.font_name = "Vazirmatn"
        self.font_bold_name = "Vazirmatn-Bold"
        self._register_fonts()

    def _register_fonts(self):
        """ثبت فونت‌های فارسی برای استفاده در ReportLab."""
        try:
            regular_path = self.assets_path / "Vazirmatn-Regular.ttf"
            bold_path = self.assets_path / "Vazirmatn-Bold.ttf"
            
            if regular_path.exists():
                pdfmetrics.registerFont(TTFont(self.font_name, str(regular_path)))
            if bold_path.exists():
                pdfmetrics.registerFont(TTFont(self.font_bold_name, str(bold_path)))
        except Exception as e:
            logger.error(f"Failed to register fonts: {e}. PDF may have display issues.")

    def _f(self, text: str) -> str:
        """آماده‌سازی متن فارسی (Reshape + Bidi) برای خروجی PDF."""
        if not text: return ""
        reshaped_text = arabic_reshaper.reshape(str(text))
        return get_display(reshaped_text)

    def generate(self, data: ReportData, output_path: str):
        """ساخت فایل PDF بر اساس داده‌های تجمیع شده."""
        doc = SimpleDocTemplate(
            output_path,
            pagesize=A4,
            rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30
        )
        
        styles = getSampleStyleSheet()
        # تعریف استایل‌های اختصاصی فارسی
        fa_style = ParagraphStyle(
            'PersianStyle',
            fontName=self.font_name,
            fontSize=12,
            leading=18,
            alignment=2, # Right alignment
            wordWrap='RTL'
        )
        title_style = ParagraphStyle(
            'TitleStyle',
            fontName=self.font_bold_name,
            fontSize=18,
            leading=22,
            alignment=1, # Center
            spaceAfter=20
        )
        header_style = ParagraphStyle(
            'HeaderStyle',
            fontName=self.font_bold_name,
            fontSize=14,
            leading=18,
            alignment=2,
            textColor=colors.teal,
            spaceBefore=15,
            spaceAfter=10
        )

        elements = []

        # ۱. هدر و لوگو
        logo_path = self.assets_path / "logo.png"
        if logo_path.exists():
            img = Image(str(logo_path), width=60, height=60)
            elements.append(img)
        
        elements.append(Paragraph(self._f(f"گزارش پایش هوشمند رسانه‌ای"), title_style))
        elements.append(Paragraph(self._f(f"{ORGANIZATION_NAME}"), fa_style))
        elements.append(Paragraph(self._f(f"تاریخ: {data.shamsi_date} | نوبت: {data.session}"), fa_style))
        elements.append(Spacer(1, 20))

        # ۲. خلاصه مدیریتی (AI)
        elements.append(Paragraph(self._f("خلاصه مدیریتی (تحلیل هوشمند)"), header_style))
        elements.append(Paragraph(self._f(data.ai_summary), fa_style))
        elements.append(Spacer(1, 15))

        # ۳. آمار کمی در قالب جدول
        elements.append(Paragraph(self._f("آمار عملکرد در ۲۴ ساعت گذشته"), header_style))
        table_data = [
            [self._f("مقدار"), self._f("شاخص")],
            [str(data.new_articles), self._f("اخبار جدید رصد شده")],
            [str(data.sources_active), self._f("منابع فعال")],
            [str(data.sentiment_counts.get('negative', 0)), self._f("اخبار با بار منفی")],
            [str(data.priority_counts.get('high', 0)), self._f("اخبار اولویت بالا (فوری)")]
        ]
        
        t = Table(table_data, colWidths=[100, 200])
        t.setStyle(TableStyle([
            ('FONT', (0, 0), (-1, -1), self.font_name),
            ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        elements.append(t)
        elements.append(Spacer(1, 20))

        # ۴. پیشنهادهای اقدام
        if data.recommendations:
            elements.append(Paragraph(self._f("پیشنهادهای اجرایی"), header_style))
            for rec in data.recommendations:
                elements.append(Paragraph(self._f(f"• {rec}"), fa_style))
        
        elements.append(PageBreak())

        # ۵. ۵ خبر برتر
        elements.append(Paragraph(self._f("عناوین مهم‌ترین اخبار"), header_style))
        for i, item in enumerate(data.top_news, 1):
            elements.append(Paragraph(self._f(f"{i}. {item.title}"), fa_style))
            elements.append(Paragraph(self._f(f"منبع: {item.source_name} | اولویت: {item.priority}"), fa_style))
            elements.append(Spacer(1, 8))

        # فوتر
        elements.append(Spacer(1, 40))
        footer_text = f"نسخه {REPORT_VERSION} | تولید شده توسط {REPORT_AUTHOR} | آذر ۱۴۰۵"
        elements.append(Paragraph(self._f(footer_text), fa_style))

        try:
            doc.build(elements)
            logger.info(f"PDF report generated: {output_path}")
        except Exception as e:
            logger.error(f"Error building PDF: {e}")
