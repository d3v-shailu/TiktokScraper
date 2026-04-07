"""
Configuration settings for TikTok Automation System
"""
import os
from pathlib import Path

# Base paths
BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DOWNLOADS_DIR = BASE_DIR / "downloads"
LOGS_DIR = BASE_DIR / "logs"

# Create directories if they don't exist
for dir_path in [DATA_DIR, DOWNLOADS_DIR, LOGS_DIR]:
    dir_path.mkdir(exist_ok=True)

# TikTok Settings
TIKTOK_BASE_URL = "https://www.tiktok.com"
BATCH_SIZE = 25  # Videos per batch (20-30 recommended)
SCROLL_DELAY_MIN = 2  # Minimum delay between scrolls (seconds)
SCROLL_DELAY_MAX = 4  # Maximum delay between scrolls (seconds)
PAGE_LOAD_TIMEOUT = 30000  # Page load timeout (ms)
BATCH_INTERVAL = 300  # Delay between batches (seconds) - 5 minutes

# Proxy Configuration (set your proxy here)
PROXY_CONFIG = {
    "enabled": False,
    "server": os.getenv("PROXY_SERVER", ""),  # e.g., "http://user:pass@host:port"
}

# Browser Settings
BROWSER_CONFIG = {
    "headless": False,  # Set to True for production, False for debugging
    "slow_mo": 100,  # Slow down actions by this many ms
    "viewport": {"width": 1280, "height": 720},
    "user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
}

# Google API Settings
GOOGLE_CREDENTIALS_FILE = BASE_DIR / "credentials.json"
GOOGLE_TOKEN_FILE = DATA_DIR / "token.json"
GOOGLE_SERVICE_ACCOUNT_FILE = BASE_DIR / "service_account.json"

# Google Drive Settings
DRIVE_FOLDER_ID = os.getenv("DRIVE_FOLDER_ID", "")  # Target folder ID in Drive

# Google Sheets Settings
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID", "")  # Your Google Sheet ID
SHEET_NAME = "TikTok Videos"  # Sheet tab name

# Database / Deduplication
PROCESSED_DB_FILE = DATA_DIR / "processed_videos.json"

# Retry Settings
MAX_RETRIES = 3
RETRY_DELAY = 5  # seconds

# Logging
LOG_FILE = LOGS_DIR / "automation.log"
LOG_LEVEL = "INFO"

# Video Download Settings
DOWNLOAD_TIMEOUT = 120  # seconds
MAX_CONCURRENT_DOWNLOADS = 2
