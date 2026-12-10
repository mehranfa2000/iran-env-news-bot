import json
import logging
import shutil
from pathlib import Path
from typing import List, Dict, Any
from src.config import DATA_DIR, ARCHIVE_MAX_REPORTS
from src.utils import get_now

logger = logging.getLogger("ECO-Intelligence")

class ArchiveManager:
    """
    مدیریت فایل‌های گزارش و ایندکس آرشیو.
    هر گزارش در پوشه مربوط به نوبت خود (صبح/عصر) ذخیره و در یک فایل JSON ثبت می‌شود.
    """

    def __init__(self):
        self.base_dir = Path(DATA_DIR) / "reports"
        self.index_path = Path(DATA_DIR) / "archive_index.json"
        self._ensure_dirs()

    def _ensure_dirs(self):
        """ایجاد ساختار پوشه‌بندی آرشیو."""
        (self.base_dir / "morning").mkdir(parents=True, exist_ok=True)
        (self.base_dir / "evening").mkdir(parents=True, exist_ok=True)

    def _load_index(self) -> List[Dict[str, Any]]:
        """بارگذاری لیست گزارش‌های آرشیو شده."""
        if self.index_path.exists():
            try:
                with open(self.index_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Error loading archive index: {e}")
        return []

    def _save_index(self, index_data: List[Dict[str, Any]]):
        """ذخیره لیست بروز شده آرشیو."""
        try:
            with open(self.index_path, "w", encoding="utf-8") as f:
                json.dump(index_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Error saving archive index: {e}")

    def add_to_archive(self, report_data: Any, pdf_path: str, word_path: str):
        """
        ثبت فایل‌های تولید شده در آرشیو و کپی آن‌ها به پوشه دائمی.
        """
        index = self._load_index()
        
        report_entry = {
            "id": get_now().strftime("%Y%m%d_%H%M"),
            "shamsi_date": report_data.shamsi_date,
            "session": report_data.session,
            "timestamp": report_data.generated_at,
            "pdf_file": str(Path(pdf_path).name),
            "word_file": str(Path(word_path).name),
            "summary": report_data.ai_summary[:150] + "..."
        }

        # انتقال فایل‌ها به پوشه آرشیو بر اساس نوبت
        dest_folder = self.base_dir / report_data.session
        shutil.copy(pdf_path, dest_folder / report_entry["pdf_file"])
        shutil.copy(word_path, dest_folder / report_entry["word_file"])

        index.append(report_entry)
        
        # رعایت سقف تعداد گزارش‌ها (چرخش آرشیو)
        if len(index) > ARCHIVE_MAX_REPORTS:
            old_report = index.pop(0)
            self._delete_physical_files(old_report)

        self._save_index(index)
        logger.info(f"Report archived successfully for {report_data.shamsi_date}")

    def _delete_physical_files(self, report_entry: Dict):
        """حذف فیزیکی فایل‌های گزارش از روی دیسک."""
        try:
            session = report_entry["session"]
            pdf = self.base_dir / session / report_entry["pdf_file"]
            word = self.base_dir / session / report_entry["word_file"]
            
            if pdf.exists(): pdf.unlink()
            if word.exists(): word.unlink()
            logger.info(f"Old report files deleted: {report_entry['id']}")
        except Exception as e:
            logger.error(f"Error deleting old archive files: {e}")

    def get_latest_reports(self, count: int = 5) -> List[Dict]:
        """دریافت آخرین گزارش‌های ثبت شده."""
        index = self._load_index()
        return index[-count:][::-1]
