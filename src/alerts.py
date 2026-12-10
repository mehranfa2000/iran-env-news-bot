# src/alerts.py
# ECO Intelligence v5.1 — سیستم هشدار خودکار

from __future__ import annotations

import json
from pathlib import Path
from typing import List
from src.config import ALERT_CRITICAL_KEYWORDS, ALERT_STATE_FILE
from src.models import NewsItem
from src.sender import send_text_message
from src.utils import _utcnow

class AlertManager:
    def __init__(self) -> None:
        self.state_file = Path(ALERT_STATE_FILE)

    def process_items(self, items: List[NewsItem]) -> int:
        alerts_sent = 0
        for item in items:
            if item.priority == "critical" or any(kw in item.title for kw in ALERT_CRITICAL_KEYWORDS):
                msg = f"🚨 <b>هشدار بحران زیست‌محیطی</b>\n\n📌 <b>{item.title}</b>\n📰 منبع: {item.source_name}\n🔗 <a href='{item.url}'>مشاهده فوری</a>"
                if send_text_message(msg):
                    alerts_sent += 1
        return alerts_sent
