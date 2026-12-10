# src/word_generator.py
# ECO Intelligence v5.1 — تولید سند Word (.docx)

from __future__ import annotations

import docx
from src.models import ReportData

class WordGenerator:
    def generate(self, data: ReportData, output_path: str):
        doc = docx.Document()
        doc.add_heading(f"گزارش مدیریتی پایش اخبار محیط‌زیست — {data.shamsi_date}", 0)

        doc.add_heading("اطلاعات کلی گزارش", level=1)
        doc.add_paragraph(f"نوبت گزارش: {data.session}")
        doc.add_paragraph(f"تعداد اخبار دریافتی: {data.total_articles}")

        doc.add_heading("خلاصه هوش مصنوعی", level=1)
        doc.add_paragraph(data.ai_summary)

        doc.add_heading("عناوین اخبار برگزیده", level=1)
        for news in data.top_news:
            doc.add_paragraph(f"{news.title} — منبع: {news.source_name}", style='List Bullet')

        doc.save(output_path)
