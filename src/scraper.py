"""
TikTok Profile Scraper using Playwright
Handles scrolling, link extraction, and metadata collection with anti-bot measures
"""
import asyncio
import logging
import random
import re
from dataclasses import dataclass, field
from typing import Optional, Set, List, Dict, Any
from urllib.parse import urlparse

from playwright.async_api import async_playwright, Page, Browser, BrowserContext

from config import (
    TIKTOK_BASE_URL,
    BATCH_SIZE,
    SCROLL_DELAY_MIN,
    SCROLL_DELAY_MAX,
    PAGE_LOAD_TIMEOUT,
    BROWSER_CONFIG,
    PROXY_CONFIG,
    MAX_RETRIES,
    RETRY_DELAY,
)

logger = logging.getLogger(__name__)


@dataclass
class VideoInfo:
    """Data class for video information"""
    video_id: str
    url: str
    username: str
    title: str = ""
    description: str = ""
    hashtags: List[str] = field(default_factory=list)
    likes: str = ""
    comments: str = ""
    shares: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            "video_id": self.video_id,
            "url": self.url,
            "username": self.username,
            "title": self.title,
            "description": self.description,
            "hashtags": self.hashtags,
            "likes": self.likes,
            "comments": self.comments,
            "shares": self.shares,
        }


class TikTokScraper:
    """
    Playwright-based TikTok scraper with anti-bot measures
    """
    
    def __init__(self, username: str):
        """
        Initialize scraper for a specific TikTok username
        
        Args:
            username: TikTok username (without @)
        """
        self.username = username.lstrip("@")
        self.profile_url = f"{TIKTOK_BASE_URL}/@{self.username}"
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._collected_links: Set[str] = set()
    
    async def __aenter__(self):
        """Async context manager entry"""
        await self.start_browser()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self.close_browser()
    
    async def start_browser(self):
        """Start Playwright browser with anti-bot configuration"""
        logger.info("Starting browser...")
        
        playwright = await async_playwright().start()
        
        # Browser launch options
        launch_options = {
            "headless": BROWSER_CONFIG["headless"],
            "slow_mo": BROWSER_CONFIG["slow_mo"],
        }
        
        # Add proxy if enabled
        if PROXY_CONFIG["enabled"] and PROXY_CONFIG["server"]:
            launch_options["proxy"] = {"server": PROXY_CONFIG["server"]}
            logger.info(f"Using proxy: {PROXY_CONFIG['server'][:30]}...")
        
        self.browser = await playwright.chromium.launch(**launch_options)
        
        # Create context with anti-detection settings
        self.context = await self.browser.new_context(
            viewport=BROWSER_CONFIG["viewport"],
            user_agent=BROWSER_CONFIG["user_agent"],
            locale="en-US",
            timezone_id="America/New_York",
            # Avoid detection
            java_script_enabled=True,
            bypass_csp=True,
        )
        
        # Add stealth scripts to avoid detection
        await self.context.add_init_script("""
            // Override webdriver property
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            
            // Override plugins
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5]
            });
            
            // Override languages
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en']
            });
            
            // Override platform
            Object.defineProperty(navigator, 'platform', {
                get: () => 'Win32'
            });
        """)
        
        self.page = await self.context.new_page()
        logger.info("Browser started successfully")
    
    async def close_browser(self):
        """Close browser and cleanup"""
        if self.browser:
            await self.browser.close()
            logger.info("Browser closed")
    
    async def _random_delay(self, min_sec: float = None, max_sec: float = None):
        """Add random delay to appear more human-like"""
        min_sec = min_sec or SCROLL_DELAY_MIN
        max_sec = max_sec or SCROLL_DELAY_MAX
        delay = random.uniform(min_sec, max_sec)
        await asyncio.sleep(delay)
    
    async def _human_scroll(self):
        """Perform human-like scrolling"""
        # Random scroll distance
        scroll_distance = random.randint(300, 800)
        
        # Smooth scroll
        await self.page.evaluate(f"""
            window.scrollBy({{
                top: {scroll_distance},
                behavior: 'smooth'
            }});
        """)
        
        await self._random_delay()
    
    async def navigate_to_profile(self) -> bool:
        """
        Navigate to TikTok profile page
        
        Returns:
            True if navigation successful
        """
        for attempt in range(MAX_RETRIES):
            try:
                logger.info(f"Navigating to profile: {self.profile_url}")
                
                await self.page.goto(
                    self.profile_url,
                    wait_until="domcontentloaded",
                    timeout=PAGE_LOAD_TIMEOUT
                )
                
                # Wait for video grid to load
                await self._random_delay(2, 4)
                
                # Check if profile exists
                if await self.page.query_selector('[data-e2e="user-post-item"]'):
                    logger.info("Profile loaded successfully")
                    return True
                
                # Alternative check for video links
                video_links = await self.page.query_selector_all('a[href*="/video/"]')
                if video_links:
                    logger.info(f"Profile loaded with {len(video_links)} videos visible")
                    return True
                
                # Check for private or no videos
                no_videos = await self.page.query_selector('[data-e2e="no-content"]')
                if no_videos:
                    logger.warning("Profile has no public videos")
                    return False
                
                logger.warning(f"Could not verify profile load, attempt {attempt + 1}")
                
            except Exception as e:
                logger.error(f"Navigation error (attempt {attempt + 1}): {e}")
                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(RETRY_DELAY)
        
        return False
    
    def _extract_video_id(self, url: str) -> Optional[str]:
        """Extract video ID from TikTok URL"""
        match = re.search(r'/video/(\d+)', url)
        return match.group(1) if match else None
    
    async def _extract_video_links(self) -> Set[str]:
        """Extract all visible video links from the page"""
        links = set()
        
        try:
            # Get all video links
            elements = await self.page.query_selector_all('a[href*="/video/"]')
            
            for element in elements:
                href = await element.get_attribute("href")
                if href:
                    # Normalize URL
                    if not href.startswith("http"):
                        href = f"{TIKTOK_BASE_URL}{href}"
                    
                    # Verify it's a valid video URL
                    if self._extract_video_id(href):
                        links.add(href)
            
        except Exception as e:
            logger.error(f"Error extracting links: {e}")
        
        return links
    
    async def collect_video_links(self, target_count: int = None) -> List[str]:
        """
        Scroll and collect video links from profile
        
        Args:
            target_count: Number of links to collect (default: BATCH_SIZE)
        
        Returns:
            List of video URLs
        """
        target_count = target_count or BATCH_SIZE
        logger.info(f"Collecting up to {target_count} video links...")
        
        max_scroll_attempts = 50  # Prevent infinite scrolling
        no_new_links_count = 0
        scroll_count = 0
        
        while len(self._collected_links) < target_count and scroll_count < max_scroll_attempts:
            # Get current scroll position
            prev_height = await self.page.evaluate("document.body.scrollHeight")
            
            # Extract visible links
            new_links = await self._extract_video_links()
            prev_count = len(self._collected_links)
            self._collected_links.update(new_links)
            
            # Log progress
            if len(self._collected_links) > prev_count:
                logger.info(f"Collected {len(self._collected_links)} links so far...")
                no_new_links_count = 0
            else:
                no_new_links_count += 1
            
            # If no new links for several scrolls, we might have reached the end
            if no_new_links_count >= 5:
                logger.info("No new links found, possibly reached end of content")
                break
            
            # Scroll down
            await self._human_scroll()
            scroll_count += 1
            
            # Check if page height changed (more content loaded)
            new_height = await self.page.evaluate("document.body.scrollHeight")
            if new_height == prev_height:
                await self._random_delay(1, 2)  # Wait a bit more for loading
        
        result = list(self._collected_links)[:target_count]
        logger.info(f"Collection complete: {len(result)} video links")
        return result
    
    async def get_video_metadata(self, video_url: str) -> Optional[VideoInfo]:
        """
        Extract metadata from a video page
        
        Args:
            video_url: Full URL of the TikTok video
        
        Returns:
            VideoInfo object or None if extraction failed
        """
        video_id = self._extract_video_id(video_url)
        if not video_id:
            logger.error(f"Invalid video URL: {video_url}")
            return None
        
        for attempt in range(MAX_RETRIES):
            try:
                logger.info(f"Fetching metadata for video {video_id}")
                
                await self.page.goto(
                    video_url,
                    wait_until="domcontentloaded",
                    timeout=PAGE_LOAD_TIMEOUT
                )
                
                await self._random_delay(2, 3)
                
                # Extract metadata using various selectors
                video_info = VideoInfo(
                    video_id=video_id,
                    url=video_url,
                    username=self.username
                )
                
                # Try to get title/description
                # TikTok uses various selectors, try multiple
                description_selectors = [
                    '[data-e2e="browse-video-desc"]',
                    '[data-e2e="video-desc"]',
                    'h1[data-e2e="browse-video-desc"]',
                    '.tiktok-1ejylhp-DivContainer',
                    'meta[property="og:description"]',
                ]
                
                for selector in description_selectors:
                    try:
                        if selector.startswith('meta'):
                            element = await self.page.query_selector(selector)
                            if element:
                                video_info.description = await element.get_attribute("content") or ""
                                break
                        else:
                            element = await self.page.query_selector(selector)
                            if element:
                                video_info.description = await element.inner_text() or ""
                                break
                    except:
                        continue
                
                # Extract title from page title or og:title
                try:
                    og_title = await self.page.query_selector('meta[property="og:title"]')
                    if og_title:
                        video_info.title = await og_title.get_attribute("content") or ""
                except:
                    video_info.title = await self.page.title() or ""
                
                # Extract hashtags from description
                if video_info.description:
                    video_info.hashtags = re.findall(r'#(\w+)', video_info.description)
                
                # Try to get engagement metrics
                stat_selectors = {
                    'likes': '[data-e2e="like-count"]',
                    'comments': '[data-e2e="comment-count"]',
                    'shares': '[data-e2e="share-count"]',
                }
                
                for stat_name, selector in stat_selectors.items():
                    try:
                        element = await self.page.query_selector(selector)
                        if element:
                            setattr(video_info, stat_name, await element.inner_text() or "")
                    except:
                        continue
                
                logger.info(f"Metadata extracted for video {video_id}")
                return video_info
                
            except Exception as e:
                logger.error(f"Metadata extraction error (attempt {attempt + 1}): {e}")
                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(RETRY_DELAY)
        
        return None
    
    async def scrape_batch(
        self,
        batch_size: int = None,
        skip_ids: Set[str] = None
    ) -> List[VideoInfo]:
        """
        Scrape a batch of videos with metadata
        
        Args:
            batch_size: Number of videos to scrape
            skip_ids: Set of video IDs to skip (already processed)
        
        Returns:
            List of VideoInfo objects
        """
        batch_size = batch_size or BATCH_SIZE
        skip_ids = skip_ids or set()
        
        # Navigate to profile
        if not await self.navigate_to_profile():
            logger.error("Failed to navigate to profile")
            return []
        
        # Collect links
        all_links = await self.collect_video_links(batch_size + len(skip_ids))
        
        # Filter out already processed videos
        new_links = []
        for link in all_links:
            video_id = self._extract_video_id(link)
            if video_id and video_id not in skip_ids:
                new_links.append(link)
                if len(new_links) >= batch_size:
                    break
        
        logger.info(f"Processing {len(new_links)} new videos (skipped {len(skip_ids)} already processed)")
        
        # Get metadata for each video
        results = []
        for i, link in enumerate(new_links):
            logger.info(f"Processing video {i + 1}/{len(new_links)}")
            video_info = await self.get_video_metadata(link)
            if video_info:
                results.append(video_info)
            
            # Random delay between videos
            await self._random_delay(1, 3)
        
        return results


async def test_scraper():
    """Test function for the scraper"""
    logging.basicConfig(level=logging.INFO)
    
    async with TikTokScraper("tiktok") as scraper:
        videos = await scraper.scrape_batch(batch_size=5)
        for video in videos:
            print(f"\n{video.video_id}: {video.title[:50]}...")
            print(f"  Hashtags: {video.hashtags}")


if __name__ == "__main__":
    asyncio.run(test_scraper())
