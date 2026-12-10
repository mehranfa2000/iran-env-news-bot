# src/pdf_generator.py
# ECO Intelligence v5.1 — تولید فیزیکی فایل PDF

from __future__ import annotations

from typing import List
from reportlab.lib.pagesizes import A4
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from src.models import ReportData

class PDFGenerator:
    def generate(self, data: ReportData, output_path: str):
        doc = SimpleDocTemplate(output_path, pagesize=A4)
        styles = getSampleStyleSheet()
        story = []

        title_style = ParagraphStyle('TitleStyle', parent=styles['Heading1'], alignment=1)
        story.append(Paragraph(f"گزارش مدیریتی پایش محیط‌زیست ({data.session})", title_style))
        story.append(Spacer(1, 20))

        story.append(Paragraph(f"تاریخ شمسی: {data.shamsi_date}", styles['Normal']))
        story.append(Paragraph(f"تعداد کل اخبار: {data.total_articles}", styles['Normal']))
        story.append(Spacer(1, 15))

        story.append(Paragraph("<b>خلاصه مدیریتی:</b>", styles['Heading2']))
        story.append(Paragraph(data.ai_summary, styles['Normal']))
        story.append(Spacer(1, 15))

        story.append(Paragraph("<b>اخبار برتر:</b>", styles['Heading2']))
        for item in data.top_news:
            story.append(Paragraph(f"• {item.title} ({item.source_name})", styles['Normal']))

        try:
            doc.build(story)
        except Exception as e:
            print(f"خطا در ساخت PDF: {e}")
