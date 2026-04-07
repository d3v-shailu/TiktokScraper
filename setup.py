#!/usr/bin/env python3
"""
Setup script for TikTok Automation System
Handles installation and configuration
"""
import os
import subprocess
import sys
from pathlib import Path


def print_header(text):
    """Print formatted header"""
    print(f"\n{'='*60}")
    print(f"  {text}")
    print(f"{'='*60}\n")


def print_step(num, text):
    """Print step number"""
    print(f"\n[Step {num}] {text}")


def run_command(cmd, check=True):
    """Run shell command"""
    print(f"  Running: {cmd}")
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and result.returncode != 0:
        print(f"  Error: {result.stderr}")
        return False
    return True


def check_python_version():
    """Check Python version"""
    version = sys.version_info
    if version.major < 3 or (version.major == 3 and version.minor < 9):
        print("Error: Python 3.9+ is required")
        return False
    print(f"  Python version: {version.major}.{version.minor}.{version.micro} ✓")
    return True


def install_dependencies():
    """Install Python dependencies"""
    print("  Installing Python packages...")
    return run_command("pip install -r requirements.txt")


def install_playwright():
    """Install Playwright browsers"""
    print("  Installing Playwright browsers (this may take a few minutes)...")
    return run_command("playwright install chromium")


def create_env_file():
    """Create .env file template"""
    env_file = Path(".env")
    
    if env_file.exists():
        print("  .env file already exists, skipping...")
        return True
    
    template = """# TikTok Automation Environment Variables

# Google Drive folder ID (from URL: https://drive.google.com/drive/folders/YOUR_FOLDER_ID)
DRIVE_FOLDER_ID=

# Google Sheets spreadsheet ID (from URL: https://docs.google.com/spreadsheets/d/YOUR_SPREADSHEET_ID)
SPREADSHEET_ID=

# Proxy configuration (optional but recommended)
# Format: http://username:password@host:port
PROXY_SERVER=
"""
    
    with open(env_file, "w") as f:
        f.write(template)
    
    print("  Created .env file template")
    return True


def print_google_setup_instructions():
    """Print Google API setup instructions"""
    print("""
╔════════════════════════════════════════════════════════════════╗
║                  GOOGLE API SETUP REQUIRED                     ║
╠════════════════════════════════════════════════════════════════╣
║                                                                ║
║  To use Google Drive & Sheets integration, you need to:       ║
║                                                                ║
║  1. Go to: https://console.cloud.google.com                   ║
║                                                                ║
║  2. Create a new project (or select existing)                 ║
║                                                                ║
║  3. Enable these APIs:                                        ║
║     - Google Drive API                                        ║
║     - Google Sheets API                                       ║
║                                                                ║
║  4. Create credentials:                                       ║
║                                                                ║
║     OPTION A: Service Account (Recommended for automation)    ║
║     ─────────────────────────────────────────────────────     ║
║     • Go to "Credentials" → "Create Credentials"              ║
║     • Select "Service Account"                                ║
║     • Download JSON key                                       ║
║     • Save as: service_account.json                           ║
║     • Share your Drive folder & Sheet with service account    ║
║       email (found in the JSON file)                          ║
║                                                                ║
║     OPTION B: OAuth2 (For personal use)                       ║
║     ────────────────────────────────────                      ║
║     • Go to "Credentials" → "Create Credentials"              ║
║     • Select "OAuth client ID" (Desktop app)                  ║
║     • Download JSON                                           ║
║     • Save as: credentials.json                               ║
║     • Run with --oauth flag                                   ║
║                                                                ║
║  5. Update .env file with your IDs:                           ║
║     • DRIVE_FOLDER_ID (from Drive folder URL)                 ║
║     • SPREADSHEET_ID (from Sheets URL)                        ║
║                                                                ║
╚════════════════════════════════════════════════════════════════╝
""")


def print_usage_instructions():
    """Print usage instructions"""
    print("""
╔════════════════════════════════════════════════════════════════╗
║                        USAGE GUIDE                             ║
╠════════════════════════════════════════════════════════════════╣
║                                                                ║
║  BASIC USAGE:                                                  ║
║  ────────────                                                  ║
║                                                                ║
║  # Process single user (continuous mode)                      ║
║  python main.py username                                       ║
║                                                                ║
║  # Process multiple users                                      ║
║  python main.py user1 user2 user3                              ║
║                                                                ║
║  # Single batch then exit                                      ║
║  python main.py username --once                                ║
║                                                                ║
║  # Custom batch size (default: 25)                             ║
║  python main.py username -b 10                                 ║
║                                                                ║
║  # Custom interval between batches (default: 300s)             ║
║  python main.py username -i 600                                ║
║                                                                ║
║  # Run without Google integration (local only)                 ║
║  python main.py username --no-google                           ║
║                                                                ║
║  # Use OAuth instead of service account                        ║
║  python main.py username --oauth                               ║
║                                                                ║
║  # Limit number of batches                                     ║
║  python main.py username -m 5                                  ║
║                                                                ║
║  CRON JOB (Run every 30 minutes):                              ║
║  ────────────────────────────────                              ║
║  */30 * * * * cd /path/to/tiktok && python main.py user --once ║
║                                                                ║
║  GRACEFUL SHUTDOWN:                                            ║
║  ──────────────────                                            ║
║  Press Ctrl+C to stop after current video completes            ║
║                                                                ║
╚════════════════════════════════════════════════════════════════╝
""")


def main():
    """Main setup function"""
    print_header("TikTok Automation System - Setup")
    
    # Step 1: Check Python
    print_step(1, "Checking Python version...")
    if not check_python_version():
        sys.exit(1)
    
    # Step 2: Install dependencies
    print_step(2, "Installing Python dependencies...")
    if not install_dependencies():
        print("  Warning: Some packages may have failed to install")
    
    # Step 3: Install Playwright
    print_step(3, "Installing Playwright browser...")
    if not install_playwright():
        print("  Warning: Playwright installation may have issues")
    
    # Step 4: Create .env file
    print_step(4, "Creating configuration files...")
    create_env_file()
    
    # Step 5: Create directories
    print_step(5, "Creating directories...")
    for dir_name in ["data", "downloads", "logs"]:
        Path(dir_name).mkdir(exist_ok=True)
        print(f"  Created: {dir_name}/")
    
    # Print instructions
    print_header("Setup Complete!")
    print_google_setup_instructions()
    print_usage_instructions()
    
    print("\n✅ Setup complete! Configure your Google API credentials and run:")
    print("   python main.py <username>\n")


if __name__ == "__main__":
    main()
