# src/source_health.py
# ECO Intelligence v5.1 — پایش سلامت منابع خبری

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List

from src.config import SOURCE_HEALTH_FILE, SOURCE_HEALTH_WINDOW
from src.utils import _utcnow


def _load_health() -> dict:
    p = Path(SOURCE_HEALTH_FILE)
    if not p.exists():
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_health(data: dict) -> None:
    p = Path(SOURCE_HEALTH_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, str(p))


class SourceHealthTracker:
    def __init__(self) -> None:
        self.data = _load_health()

    def record_fetch_result(self, feed_name: str, success: bool, elapsed_ms: int = 0) -> None:
        now = _utcnow().isoformat()
        entry = self.data.setdefault(feed_name, {"total": 0, "successful": 0, "failed": 0, "history": []})
        entry["total"] += 1
        if success:
            entry["successful"] += 1
        else:
            entry["failed"] += 1
        entry["history"].append({"timestamp": now, "success": success, "elapsed_ms": elapsed_ms})
        entry["history"] = entry["history"][-50:]
        _save_health(self.data)

    def get_health_summary(self) -> List[dict]:
        summary = []
        for name, info in self.data.items():
            total = info.get("total", 0)
            ok = info.get("successful", 0)
            rate = (ok / total * 100) if total > 0 else 100.0
            summary.append({
                "name": name,
                "success_rate": round(rate, 1),
                "total_checks": total,
            })
        return summary
