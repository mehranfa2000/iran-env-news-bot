import logging
from docx import Document
from docx.shared import Pt, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from src.config import ORGANIZATION_NAME, REPORT_VERSION
from src.models import ReportData

logger = logging.getLogger("ECO-Intelligence")

class WordGenerator:
    """
    تولیدکننده گزارش Word با تنظیمات راست‌چین (RTL) خودکار.
    """

    def __init__(self):
        pass

    def _set_rtl(self, paragraph):
        """تنظیم پاراگراف به صورت راست‌چین و جهت متن RTL."""
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p_obj = paragraph._p
        pPr = p_obj.get_or_add_pPr()
        bidi = qn('w:bidi')
        if not pPr.xpath(f'./{bidi}'):
            pPr.append(p_obj.makeelement(bidi))

    def generate(self, data: ReportData, output_path: str):
        """ساخت فایل Word بر اساس داده‌های گزارش."""
        doc = Document()
        
        # تنظیم استایل کلی فونت (در صورت نصب بودن روی سیستم میزبان)
        style = doc.styles['Normal']
        style.font.name = 'Vazirmatn'
        style.font.size = Pt(11)

        # ۱. عنوان گزارش
        title = doc.add_heading(f"گزارش مدیریتی پایش محیط‌زیست", 0)
        self._set_rtl(title)

        # ۲. اطلاعات پایه
        p = doc.add_paragraph()
        self._set_rtl(p)
        p.add_run(f"سازمان: {ORGANIZATION_NAME}").bold = True
        p.add_run(f"\nتاریخ گزارش: {data.shamsi_date}")
        p.add_run(f"\nبازه زمانی: {data.window_hours} ساعت گذشته")

        # ۳. خلاصه هوشمند
        doc.add_heading("خلاصه تحلیلی (هوش مصنوعی)", level=1)
        summary_p = doc.add_paragraph(data.ai_summary)
        self._set_rtl(summary_p)

        # ۴. جدول آمار
        doc.add_heading("شاخص‌های کلیدی", level=1)
        table = doc.add_table(rows=1, cols=2)
        table.style = 'Table Grid'
        hdr_cells = table.rows[0].cells
        hdr_cells[1].text = 'شاخص'
        hdr_cells[0].text = 'مقدار'
        
        stats = [
            ("اخبار کل", str(data.new_articles)),
            ("بیشترین موضوع", data.topics_summary[0]['name'] if data.topics_summary else "---"),
            ("اخبار منفی", str(data.sentiment_counts.get('negative', 0))),
            ("اخبار فوری", str(data.priority_counts.get('high', 0)))
        ]

        for label, val in stats:
            row_cells = table.add_row().cells
            row_cells[1].text = label
            row_cells[0].text = val

        # ۵. موضوعات داغ
        doc.add_heading("موضوعات پرتکرار رسانه‌ای", level=1)
        for topic in data.topics_summary[:5]:
            tp = doc.add_paragraph(style='List Bullet')
            tp.add_run(f"{topic['name']}: ").bold = True
            tp.add_run(f"{topic['count']} خبر (وضعیت: {topic['sentiment']})")
            self._set_rtl(tp)

        # ۶. عناوین برگزیده
        doc.add_heading("عناوین پیشنهادی برای بررسی", level=1)
        for news in data.top_news:
            np = doc.add_paragraph(style='List Number')
            np.add_run(news.title).bold = True
            np.add_run(f"\nمنبع: {news.source_name} | لینک: {news.url}")
            self._set_rtl(np)

        # ۷. پیشنهادها
        if data.recommendations:
            doc.add_heading("پیشنهاد اقدام", level=1)
            for rec in data.recommendations:
                rp = doc.add_paragraph(f"• {rec}")
                self._set_rtl(rp)

        # فوتر
        section = doc.sections[0]
        footer = section.footer
        fp = footer.paragraphs[0]
        fp.text = f"سامانه ECO Intelligence v{REPORT_VERSION} - آذر ۱۴۰۵"
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER

        try:
            doc.save(output_path)
            logger.info(f"Word report generated: {output_path}")
        except Exception as e:
            logger.error(f"Error saving Word document: {e}")
