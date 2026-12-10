import sys
import logging
from pathlib import Path
from src.config import REPORT_MORNING_HOUR, REPORT_EVENING_HOUR, DATA_DIR
from src.storage import NewsStorage
from src.report_builder import ReportBuilder
from src.pdf_generator import PDFGenerator
from src.word_generator import WordGenerator
from src.archive import ArchiveManager
from src.sender import NewsSender
from src.admin_bot import AdminBot
from src.logging_setup import setup_logging
from src.utils import get_now

logger = setup_logging("reports")

def run_report_generation():
    """تولید و توزیع گزارش‌های مدیریتی PDF و Word."""
    now = get_now()
    hour = now.hour
    
    # تعیین نوبت گزارش
    if hour < 12:
        session = "morning"
    else:
        session = "evening"
    
    logger.info(f"=== Starting {session} report generation at {now} ===")
    
    try:
        storage = NewsStorage()
        builder = ReportBuilder(storage)
        pdf_gen = PDFGenerator()
        word_gen = WordGenerator()
        archive = ArchiveManager()
        sender = NewsSender()
        admin_bot = AdminBot()

        # ۱. تجمیع داده‌ها و تحلیل AI
        report_data = builder.build_report_data(session)
        if not report_data:
            logger.error("Failed to build report data.")
            return

        # ۲. ایجاد مسیر فایل‌های موقت
        temp_dir = Path(DATA_DIR) / "temp"
        temp_dir.mkdir(exist_ok=True)
        
        pdf_path = temp_dir / f"Report_{session}_{now.strftime('%Y%m%d')}.pdf"
        word_path = temp_dir / f"Report_{session}_{now.strftime('%Y%m%d')}.docx"

        # ۳. تولید فیزیکی فایل‌ها
        pdf_gen.generate(report_data, str(pdf_path))
        word_gen.generate(report_data, str(word_path))

        # ۴. ارسال به کانال تلگرام
        success = sender.send_full_report(report_data, str(pdf_path), str(word_path))
        
        if success:
            # ۵. آرشیو کردن گزارش در صورت ارسال موفق
            archive.add_to_archive(report_data, str(pdf_path), str(word_path))
            admin_bot.send_admin_message(f"✅ گزارش {session} با موفقیت تولید و ارسال شد.")
            logger.info(f"Report {session} sent and archived.")
        else:
            logger.error("Failed to send report to Telegram.")
            admin_bot.send_critical_alert("Report Delivery Failed", f"Session: {session}")

        # پاکسازی فایل‌های موقت
        if pdf_path.exists(): pdf_path.unlink()
        if word_path.exists(): word_path.unlink()

    except Exception as e:
        logger.error(f"Report Generation Failed: {e}", exc_info=True)
        AdminBot().send_critical_alert("Report Generation Crash", str(e))

if __name__ == "__main__":
    run_report_generation()
