"""
Deduplication System
Tracks processed videos to avoid reprocessing using multiple storage backends
"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Set, Dict, Any, Optional

from config import PROCESSED_DB_FILE

logger = logging.getLogger(__name__)


class DeduplicationManager:
    """
    Manages deduplication of processed videos
    Uses local JSON file as primary storage with optional Sheets sync
    """
    
    def __init__(self, db_file: Path = None):
        """
        Initialize deduplication manager
        
        Args:
            db_file: Path to JSON database file
        """
        self.db_file = db_file or PROCESSED_DB_FILE
        self.db_file.parent.mkdir(parents=True, exist_ok=True)
        self._data: Dict[str, Dict[str, Any]] = {}
        self._load()
    
    def _load(self):
        """Load data from JSON file"""
        try:
            if self.db_file.exists():
                with open(self.db_file, "r") as f:
                    self._data = json.load(f)
                logger.info(f"Loaded {len(self._data)} processed video records")
            else:
                self._data = {}
                logger.info("No existing database, starting fresh")
        except Exception as e:
            logger.error(f"Error loading database: {e}")
            self._data = {}
    
    def _save(self):
        """Save data to JSON file"""
        try:
            with open(self.db_file, "w") as f:
                json.dump(self._data, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving database: {e}")
    
    def is_processed(self, video_id: str) -> bool:
        """
        Check if a video has been processed
        
        Args:
            video_id: Video ID to check
        
        Returns:
            True if already processed
        """
        return video_id in self._data
    
    def mark_processed(
        self,
        video_id: str,
        username: str,
        url: str,
        drive_link: str = "",
        status: str = "completed"
    ):
        """
        Mark a video as processed
        
        Args:
            video_id: Video ID
            username: TikTok username
            url: Original TikTok URL
            drive_link: Google Drive link (if uploaded)
            status: Processing status
        """
        self._data[video_id] = {
            "username": username,
            "url": url,
            "drive_link": drive_link,
            "status": status,
            "processed_at": datetime.now().isoformat(),
        }
        self._save()
        logger.debug(f"Marked video {video_id} as processed")
    
    def mark_failed(self, video_id: str, username: str, url: str, error: str = ""):
        """
        Mark a video as failed
        
        Args:
            video_id: Video ID
            username: TikTok username
            url: Original TikTok URL
            error: Error message
        """
        self._data[video_id] = {
            "username": username,
            "url": url,
            "status": "failed",
            "error": error,
            "processed_at": datetime.now().isoformat(),
        }
        self._save()
        logger.debug(f"Marked video {video_id} as failed")
    
    def get_processed_ids(self, username: str = None) -> Set[str]:
        """
        Get set of processed video IDs
        
        Args:
            username: Filter by username (optional)
        
        Returns:
            Set of video IDs
        """
        if username:
            return {
                vid for vid, data in self._data.items()
                if data.get("username") == username
            }
        return set(self._data.keys())
    
    def get_status(self, video_id: str) -> Optional[str]:
        """
        Get processing status of a video
        
        Args:
            video_id: Video ID
        
        Returns:
            Status string or None
        """
        if video_id in self._data:
            return self._data[video_id].get("status")
        return None
    
    def get_stats(self, username: str = None) -> Dict[str, int]:
        """
        Get processing statistics
        
        Args:
            username: Filter by username (optional)
        
        Returns:
            Dict with stats
        """
        if username:
            data = {
                vid: info for vid, info in self._data.items()
                if info.get("username") == username
            }
        else:
            data = self._data
        
        stats = {
            "total": len(data),
            "completed": sum(1 for d in data.values() if d.get("status") == "completed"),
            "failed": sum(1 for d in data.values() if d.get("status") == "failed"),
        }
        return stats
    
    def sync_from_sheets(self, sheets_manager):
        """
        Sync processed IDs from Google Sheets
        
        Args:
            sheets_manager: SheetsManager instance
        """
        try:
            sheet_ids = sheets_manager.get_processed_video_ids()
            
            # Add missing entries
            added = 0
            for video_id in sheet_ids:
                if video_id not in self._data:
                    self._data[video_id] = {
                        "status": "completed",
                        "synced_from_sheets": True,
                        "processed_at": datetime.now().isoformat(),
                    }
                    added += 1
            
            if added > 0:
                self._save()
                logger.info(f"Synced {added} video IDs from Sheets")
                
        except Exception as e:
            logger.error(f"Error syncing from sheets: {e}")
    
    def filter_new_videos(self, video_urls: list) -> list:
        """
        Filter out already processed videos
        
        Args:
            video_urls: List of video URLs or VideoInfo objects
        
        Returns:
            List of new (unprocessed) items
        """
        new_videos = []
        
        for item in video_urls:
            # Handle both URLs and VideoInfo objects
            if hasattr(item, 'video_id'):
                video_id = item.video_id
            else:
                # Extract from URL
                import re
                match = re.search(r'/video/(\d+)', str(item))
                video_id = match.group(1) if match else None
            
            if video_id and not self.is_processed(video_id):
                new_videos.append(item)
        
        skipped = len(video_urls) - len(new_videos)
        if skipped > 0:
            logger.info(f"Filtered out {skipped} already processed videos")
        
        return new_videos
    
    def clear(self, username: str = None):
        """
        Clear processed records
        
        Args:
            username: Only clear for specific username (optional)
        """
        if username:
            self._data = {
                vid: data for vid, data in self._data.items()
                if data.get("username") != username
            }
        else:
            self._data = {}
        
        self._save()
        logger.info(f"Cleared processed records{' for ' + username if username else ''}")
    
    def export_report(self) -> str:
        """
        Export a summary report
        
        Returns:
            Report string
        """
        stats = self.get_stats()
        
        # Group by username
        by_user = {}
        for vid, data in self._data.items():
            user = data.get("username", "unknown")
            if user not in by_user:
                by_user[user] = {"completed": 0, "failed": 0}
            
            status = data.get("status", "unknown")
            if status == "completed":
                by_user[user]["completed"] += 1
            elif status == "failed":
                by_user[user]["failed"] += 1
        
        lines = [
            "=== TikTok Processing Report ===",
            f"Total Videos: {stats['total']}",
            f"Completed: {stats['completed']}",
            f"Failed: {stats['failed']}",
            "",
            "By Username:",
        ]
        
        for user, counts in sorted(by_user.items()):
            lines.append(f"  @{user}: {counts['completed']} completed, {counts['failed']} failed")
        
        return "\n".join(lines)
