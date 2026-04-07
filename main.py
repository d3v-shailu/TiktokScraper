"""
Main Automation Orchestrator
Coordinates all components for the full TikTok automation pipeline
"""
import asyncio
import logging
import signal
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Set

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    BATCH_SIZE,
    BATCH_INTERVAL,
    LOG_FILE,
    LOG_LEVEL,
    MAX_CONCURRENT_DOWNLOADS,
    DOWNLOADS_DIR,
)
from src.google_auth import create_google_auth, GoogleAuth
from src.scraper import TikTokScraper, VideoInfo
from src.downloader import VideoDownloader
from src.drive_upload import DriveUploader, create_drive_uploader
from src.sheets_manager import SheetsManager, create_sheets_manager
from src.dedup import DeduplicationManager

# Setup logging
def setup_logging():
    """Configure logging for the application"""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE),
            logging.StreamHandler(sys.stdout),
        ]
    )

logger = logging.getLogger(__name__)


class TikTokAutomation:
    """
    Main automation class that orchestrates the entire pipeline:
    1. Scrape TikTok profiles
    2. Download videos
    3. Upload to Google Drive
    4. Store metadata in Google Sheets
    """
    
    def __init__(
        self,
        usernames: List[str],
        use_google: bool = True,
        use_service_account: bool = True,
    ):
        """
        Initialize automation
        
        Args:
            usernames: List of TikTok usernames to process
            use_google: Enable Google Drive/Sheets integration
            use_service_account: Use service account auth (vs OAuth)
        """
        self.usernames = [u.lstrip("@") for u in usernames]
        self.use_google = use_google
        self.use_service_account = use_service_account
        
        # Components
        self.google_auth: Optional[GoogleAuth] = None
        self.drive_uploader: Optional[DriveUploader] = None
        self.sheets_manager: Optional[SheetsManager] = None
        self.dedup_manager = DeduplicationManager()
        self.downloader = VideoDownloader()
        
        # State
        self._running = False
        self._shutdown_requested = False
    
    async def initialize(self) -> bool:
        """
        Initialize all components
        
        Returns:
            True if initialization successful
        """
        logger.info("Initializing TikTok Automation System...")
        
        try:
            # Initialize Google APIs if enabled
            if self.use_google:
                logger.info("Authenticating with Google APIs...")
                self.google_auth = create_google_auth(
                    use_service_account=self.use_service_account
                )
                
                self.drive_uploader = create_drive_uploader(self.google_auth)
                self.sheets_manager = create_sheets_manager(self.google_auth)
                
                # Initialize sheet
                if not self.sheets_manager.initialize_sheet():
                    logger.warning("Failed to initialize Google Sheet")
                
                # Sync dedup from sheets
                self.dedup_manager.sync_from_sheets(self.sheets_manager)
            
            logger.info("Initialization complete!")
            return True
            
        except Exception as e:
            logger.error(f"Initialization failed: {e}")
            return False
    
    async def process_video(
        self,
        video_info: VideoInfo,
    ) -> bool:
        """
        Process a single video through the pipeline
        
        Args:
            video_info: VideoInfo object with video metadata
        
        Returns:
            True if processing successful
        """
        video_id = video_info.video_id
        username = video_info.username
        
        logger.info(f"Processing video {video_id} from @{username}")
        
        try:
            # 1. Download video
            logger.info(f"Downloading video {video_id}...")
            download_path = await self.downloader.download(
                video_url=video_info.url,
                video_id=video_id,
                username=username
            )
            
            if not download_path:
                logger.error(f"Failed to download video {video_id}")
                self.dedup_manager.mark_failed(
                    video_id, username, video_info.url,
                    error="Download failed"
                )
                if self.sheets_manager:
                    self.sheets_manager.add_video_from_info(
                        video_info,
                        status="Download Failed"
                    )
                return False
            
            # 2. Upload to Google Drive
            drive_link = ""
            if self.drive_uploader:
                logger.info(f"Uploading video {video_id} to Google Drive...")
                upload_result = self.drive_uploader.upload_video(
                    file_path=download_path,
                    username=username,
                    video_id=video_id
                )
                
                if upload_result:
                    drive_link = upload_result.get("webViewLink", "")
                    logger.info(f"Upload successful: {drive_link}")
                else:
                    logger.warning(f"Failed to upload video {video_id} to Drive")
            
            # 3. Store in Google Sheets
            if self.sheets_manager:
                logger.info(f"Storing metadata for video {video_id} in Sheets...")
                self.sheets_manager.add_video_from_info(
                    video_info,
                    drive_link=drive_link,
                    status="Completed"
                )
            
            # 4. Mark as processed
            self.dedup_manager.mark_processed(
                video_id=video_id,
                username=username,
                url=video_info.url,
                drive_link=drive_link
            )
            
            logger.info(f"Successfully processed video {video_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error processing video {video_id}: {e}")
            self.dedup_manager.mark_failed(
                video_id, username, video_info.url,
                error=str(e)
            )
            return False
    
    async def process_batch(
        self,
        username: str,
        batch_size: int = None
    ) -> dict:
        """
        Process a batch of videos for a username
        
        Args:
            username: TikTok username
            batch_size: Number of videos to process
        
        Returns:
            Dict with batch results
        """
        batch_size = batch_size or BATCH_SIZE
        username = username.lstrip("@")
        
        logger.info(f"=== Starting batch for @{username} (target: {batch_size} videos) ===")
        
        results = {
            "username": username,
            "total": 0,
            "success": 0,
            "failed": 0,
            "skipped": 0,
        }
        
        try:
            # Get already processed IDs
            processed_ids = self.dedup_manager.get_processed_ids(username)
            logger.info(f"Already processed {len(processed_ids)} videos for @{username}")
            
            # Scrape videos
            async with TikTokScraper(username) as scraper:
                videos = await scraper.scrape_batch(
                    batch_size=batch_size + len(processed_ids),
                    skip_ids=processed_ids
                )
            
            # Filter new videos
            new_videos = self.dedup_manager.filter_new_videos(videos)
            results["total"] = len(new_videos)
            results["skipped"] = len(videos) - len(new_videos)
            
            if not new_videos:
                logger.info(f"No new videos to process for @{username}")
                return results
            
            logger.info(f"Found {len(new_videos)} new videos to process")
            
            # Process each video
            for i, video_info in enumerate(new_videos[:batch_size]):
                if self._shutdown_requested:
                    logger.info("Shutdown requested, stopping batch")
                    break
                
                logger.info(f"Processing video {i + 1}/{len(new_videos[:batch_size])}")
                
                success = await self.process_video(video_info)
                
                if success:
                    results["success"] += 1
                else:
                    results["failed"] += 1
                
                # Small delay between videos
                await asyncio.sleep(2)
            
            logger.info(
                f"Batch complete for @{username}: "
                f"{results['success']} success, {results['failed']} failed"
            )
            
        except Exception as e:
            logger.error(f"Batch error for @{username}: {e}")
        
        return results
    
    async def run_continuous(
        self,
        batch_interval: int = None,
        max_batches: int = None
    ):
        """
        Run continuous automation loop
        
        Args:
            batch_interval: Seconds between batches
            max_batches: Maximum batches to run (None = infinite)
        """
        batch_interval = batch_interval or BATCH_INTERVAL
        
        logger.info("Starting continuous automation mode...")
        logger.info(f"Processing users: {', '.join('@' + u for u in self.usernames)}")
        logger.info(f"Batch interval: {batch_interval} seconds")
        
        self._running = True
        batch_count = 0
        
        while self._running:
            if self._shutdown_requested:
                break
            
            if max_batches and batch_count >= max_batches:
                logger.info(f"Reached max batches ({max_batches})")
                break
            
            batch_count += 1
            logger.info(f"\n{'='*50}")
            logger.info(f"BATCH #{batch_count} - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            logger.info(f"{'='*50}\n")
            
            # Process each username
            for username in self.usernames:
                if self._shutdown_requested:
                    break
                
                try:
                    results = await self.process_batch(username)
                    logger.info(f"Results for @{username}: {results}")
                except Exception as e:
                    logger.error(f"Error processing @{username}: {e}")
            
            # Print summary
            stats = self.dedup_manager.get_stats()
            logger.info(f"\nTotal processed: {stats['total']} videos")
            logger.info(f"Completed: {stats['completed']}, Failed: {stats['failed']}")
            
            # Wait before next batch
            if self._running and not self._shutdown_requested:
                logger.info(f"\nWaiting {batch_interval} seconds before next batch...")
                await asyncio.sleep(batch_interval)
        
        logger.info("Automation stopped")
    
    async def run_once(self, batch_size: int = None):
        """
        Run a single batch for all usernames
        
        Args:
            batch_size: Videos per user
        """
        logger.info("Running single batch mode...")
        
        all_results = []
        for username in self.usernames:
            results = await self.process_batch(username, batch_size)
            all_results.append(results)
        
        # Summary
        total_success = sum(r["success"] for r in all_results)
        total_failed = sum(r["failed"] for r in all_results)
        
        logger.info(f"\n=== FINAL SUMMARY ===")
        logger.info(f"Total successful: {total_success}")
        logger.info(f"Total failed: {total_failed}")
        
        return all_results
    
    def request_shutdown(self):
        """Request graceful shutdown"""
        logger.info("Shutdown requested...")
        self._shutdown_requested = True
        self._running = False


async def main():
    """Main entry point"""
    import argparse
    
    setup_logging()
    
    parser = argparse.ArgumentParser(
        description="TikTok Automation System - Scrape, Download, Upload"
    )
    parser.add_argument(
        "usernames",
        nargs="+",
        help="TikTok username(s) to process"
    )
    parser.add_argument(
        "--batch-size", "-b",
        type=int,
        default=BATCH_SIZE,
        help=f"Number of videos per batch (default: {BATCH_SIZE})"
    )
    parser.add_argument(
        "--interval", "-i",
        type=int,
        default=BATCH_INTERVAL,
        help=f"Seconds between batches (default: {BATCH_INTERVAL})"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run single batch then exit"
    )
    parser.add_argument(
        "--max-batches", "-m",
        type=int,
        default=None,
        help="Maximum batches to run"
    )
    parser.add_argument(
        "--no-google",
        action="store_true",
        help="Disable Google Drive/Sheets integration"
    )
    parser.add_argument(
        "--oauth",
        action="store_true",
        help="Use OAuth instead of service account"
    )
    
    args = parser.parse_args()
    
    # Create automation instance
    automation = TikTokAutomation(
        usernames=args.usernames,
        use_google=not args.no_google,
        use_service_account=not args.oauth,
    )
    
    # Setup signal handlers for graceful shutdown
    def signal_handler(sig, frame):
        automation.request_shutdown()
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # Initialize
    if not await automation.initialize():
        logger.error("Failed to initialize, exiting")
        sys.exit(1)
    
    # Run
    try:
        if args.once:
            await automation.run_once(batch_size=args.batch_size)
        else:
            await automation.run_continuous(
                batch_interval=args.interval,
                max_batches=args.max_batches
            )
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    finally:
        logger.info("Automation finished")


if __name__ == "__main__":
    asyncio.run(main())
