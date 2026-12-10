# src/archive_manager.py
# ECO Intelligence v5.1 — مدیریت آرشیو گزارش‌ها

from __future__ import annotations

import json
from pathlib import Path
from src.config import ARCHIVE_INDEX_FILE, ARCHIVE_MAX_REPORTS

class ArchiveManager:
    def __init__(self):
        self.index_file = Path(ARCHIVE_INDEX_FILE)

    def register_report(self, report_id: str, file_path: str):
        reports = self._load_index()
        reports.append({"id": report_id, "path": file_path})
        if len(reports) > ARCHIVE_MAX_REPORTS:
            oldest = reports.pop(0)
            p = Path(oldest["path"])
            if p.exists():
                p.unlink()
        self._save_index(reports)

    def _load_index(self) -> list:
        if self.index_file.exists():
            try:
                with open(self.index_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return []

    def _save_index(self, data: list):
        self.index_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.index_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
