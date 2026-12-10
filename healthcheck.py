import sys
import os
import logging
from pathlib import Path
from google import genai
from src.config import (
    GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, 
    TELEGRAM_CHANNEL_ID, DATA_DIR, ASSETS_DIR
)
from src.source_health import SourceHealthTracker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("HealthCheck")

def check_environment():
    """بررسی متغیرهای محیطی و کلیدهای دسترسی."""
    logger.info("🔍 Checking Environment Variables...")
    missing = []
    if not GEMINI_API_KEY: missing.append("GEMINI_API_KEY")
    if not TELEGRAM_BOT_TOKEN: missing.append("TELEGRAM_BOT_TOKEN")
    if not TELEGRAM_CHANNEL_ID: missing.append("TELEGRAM_CHANNEL_ID")
    
    if missing:
        logger.error(f"❌ Missing keys: {', '.join(missing)}")
        return False
    logger.info("✅ Environment keys present.")
    return True

def check_directories():
    """بررسی وجود پوشه‌های ضروری و فونت‌ها."""
    logger.info("🔍 Checking Directories & Assets...")
    dirs = [DATA_DIR, ASSETS_DIR, "logs", "data/reports/morning", "data/reports/evening"]
    for d in dirs:
        if not Path(d).exists():
            Path(d).mkdir(parents=True, exist_ok=True)
            logger.info(f"📁 Created directory: {d}")
    
    # بررسی فونت
    font_path = Path(ASSETS_DIR) / "Vazirmatn-Regular.ttf"
    if not font_path.exists():
        logger.warning(f"⚠️ Font not found at {font_path}. PDF generation will use defaults.")
    else:
        logger.info("✅ Persian fonts found.")
    return True

def test_ai_connectivity():
    """تست اتصال به Google Gemini API."""
    logger.info("🔍 Testing AI Connectivity (Gemini)...")
    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        response = client.models.generate_content(
            model="gemini-1.5-flash",
            contents="سلام. تست سیستم."
        )
        if response.text:
            logger.info("✅ AI Connection successful.")
            return True
    except Exception as e:
        logger.error(f"❌ AI Connection failed: {e}")
        return False

def check_sources():
    """بررسی آخرین وضعیت سلامت منابع اخبار."""
    logger.info("🔍 Checking Source Health...")
    tracker = SourceHealthTracker()
    summary = tracker.get_health_summary()
    total = summary["total_sources"]
    active = summary["active_sources"]
    
    if total == 0:
        logger.warning("⚠️ No source health data yet. Run main.py first.")
    else:
        logger.info(f"📊 Sources: {active}/{total} active.")
        if active / total < 0.5:
            logger.error("❌ More than 50% of sources are failing!")
            return False
    return True

def main():
    logger.info("=== ECO Intelligence v5.1.0 System Health Check ===")
    results = [
        check_environment(),
        check_directories(),
        test_ai_connectivity(),
        check_sources()
    ]
    
    if all(results):
        logger.info("🚀 SYSTEM READY: All checks passed.")
        sys.exit(0)
    else:
        logger.error("🛑 SYSTEM UNREADY: Some checks failed.")
        sys.exit(1)

if __name__ == "__main__":
    main()
