"""
TikTok Video Downloader
Multiple methods for downloading TikTok videos with fallback support
"""
import asyncio
import aiohttp
import logging
import re
import json
from pathlib import Path
from typing import Optional, Dict, Any
from urllib.parse import urlparse

from playwright.async_api import async_playwright, Page

from config import (
    DOWNLOADS_DIR,
    DOWNLOAD_TIMEOUT,
    MAX_RETRIES,
    RETRY_DELAY,
    BROWSER_CONFIG,
    PROXY_CONFIG,
)

logger = logging.getLogger(__name__)


class VideoDownloader:
    """
    Downloads TikTok videos using multiple methods:
    1. Direct API extraction
    2. Network request interception
    3. Third-party services (fallback)
    """
    
    def __init__(self, download_dir: Path = None):
        """
        Initialize downloader
        
        Args:
            download_dir: Directory to save downloaded videos
        """
        self.download_dir = download_dir or DOWNLOADS_DIR
        self.download_dir.mkdir(parents=True, exist_ok=True)
    
    async def download(
        self,
        video_url: str,
        video_id: str,
        username: str
    ) -> Optional[Path]:
        """
        Download a TikTok video
        
        Args:
            video_url: Full TikTok video URL
            video_id: Video ID
            username: Username for filename
        
        Returns:
            Path to downloaded file or None if failed
        """
        filename = f"{username}_{video_id}.mp4"
        output_path = self.download_dir / filename
        
        # Skip if already downloaded
        if output_path.exists():
            logger.info(f"Video already downloaded: {filename}")
            return output_path
        
        # Try multiple download methods
        methods = [
            ("network_intercept", self._download_via_network_intercept),
            ("api_extract", self._download_via_api),
            ("ssstik", self._download_via_ssstik),
        ]
        
        for method_name, method in methods:
            try:
                logger.info(f"Trying download method: {method_name}")
                result = await method(video_url, output_path)
                if result and result.exists() and result.stat().st_size > 0:
                    logger.info(f"Download successful via {method_name}: {filename}")
                    return result
            except Exception as e:
                logger.warning(f"Method {method_name} failed: {e}")
                continue
        
        logger.error(f"All download methods failed for video {video_id}")
        return None
    
    async def _download_via_network_intercept(
        self,
        video_url: str,
        output_path: Path
    ) -> Optional[Path]:
        """
        Download by intercepting network requests for video URL
        """
        video_src = None
        
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=True,
                slow_mo=50,
            )
            
            context = await browser.new_context(
                user_agent=BROWSER_CONFIG["user_agent"],
                viewport=BROWSER_CONFIG["viewport"],
            )
            
            page = await context.new_page()
            
            # Track video URLs from network requests
            async def handle_response(response):
                nonlocal video_src
                url = response.url
                content_type = response.headers.get("content-type", "")
                
                # Look for video content
                if "video" in content_type or ".mp4" in url:
                    if "tiktokcdn" in url or "byteoversea" in url or "tiktokv" in url:
                        video_src = url
                        logger.debug(f"Found video URL: {url[:100]}...")
            
            page.on("response", handle_response)
            
            try:
                await page.goto(video_url, wait_until="networkidle", timeout=30000)
                await asyncio.sleep(3)  # Wait for video to load
                
                # Also try to extract from page source
                if not video_src:
                    video_src = await self._extract_video_url_from_page(page)
                
            finally:
                await browser.close()
        
        if video_src:
            return await self._download_file(video_src, output_path)
        
        return None
    
    async def _extract_video_url_from_page(self, page: Page) -> Optional[str]:
        """Extract video URL from page content"""
        try:
            # Try to find video element src
            video_element = await page.query_selector('video source')
            if video_element:
                src = await video_element.get_attribute('src')
                if src:
                    return src
            
            video_element = await page.query_selector('video')
            if video_element:
                src = await video_element.get_attribute('src')
                if src:
                    return src
            
            # Try to extract from page scripts (SIGI_STATE or similar)
            content = await page.content()
            
            # Look for playAddr in the page
            patterns = [
                r'"playAddr":"([^"]+)"',
                r'"downloadAddr":"([^"]+)"',
                r'"play_addr":\s*\{\s*"url_list":\s*\["([^"]+)"',
            ]
            
            for pattern in patterns:
                match = re.search(pattern, content)
                if match:
                    url = match.group(1)
                    # Unescape unicode
                    url = url.encode().decode('unicode_escape')
                    return url
            
        except Exception as e:
            logger.debug(f"Error extracting video URL from page: {e}")
        
        return None
    
    async def _download_via_api(
        self,
        video_url: str,
        output_path: Path
    ) -> Optional[Path]:
        """
        Download using TikTok's internal API endpoints
        """
        # Extract video ID
        match = re.search(r'/video/(\d+)', video_url)
        if not match:
            return None
        
        video_id = match.group(1)
        
        # Try TikTok's item detail API
        api_url = f"https://www.tiktok.com/api/item/detail/?itemId={video_id}"
        
        headers = {
            "User-Agent": BROWSER_CONFIG["user_agent"],
            "Accept": "application/json",
            "Referer": video_url,
        }
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(
                    api_url,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30)
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        
                        # Navigate to video URL in response
                        item_info = data.get("itemInfo", {}).get("itemStruct", {})
                        video_data = item_info.get("video", {})
                        
                        # Try different URL fields
                        video_src = (
                            video_data.get("downloadAddr") or
                            video_data.get("playAddr") or
                            video_data.get("bitrateInfo", [{}])[0].get("PlayAddr", {}).get("UrlList", [None])[0]
                        )
                        
                        if video_src:
                            return await self._download_file(video_src, output_path)
                        
            except Exception as e:
                logger.debug(f"API download failed: {e}")
        
        return None
    
    async def _download_via_ssstik(
        self,
        video_url: str,
        output_path: Path
    ) -> Optional[Path]:
        """
        Download using ssstik.io service (fallback method)
        """
        api_url = "https://ssstik.io/abc?url=dl"
        
        headers = {
            "User-Agent": BROWSER_CONFIG["user_agent"],
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": "https://ssstik.io",
            "Referer": "https://ssstik.io/",
        }
        
        async with aiohttp.ClientSession() as session:
            try:
                # First, get the page to extract any tokens
                async with session.get(
                    "https://ssstik.io/",
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30)
                ) as response:
                    page_content = await response.text()
                    
                    # Extract token if present
                    token_match = re.search(r'name="tt"\s+value="([^"]+)"', page_content)
                    token = token_match.group(1) if token_match else ""
                
                # Make download request
                data = {
                    "id": video_url,
                    "locale": "en",
                    "tt": token,
                }
                
                async with session.post(
                    api_url,
                    data=data,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30)
                ) as response:
                    if response.status == 200:
                        result = await response.text()
                        
                        # Parse download link from response
                        download_match = re.search(
                            r'<a[^>]*href="([^"]*)"[^>]*>.*?Without watermark',
                            result,
                            re.IGNORECASE | re.DOTALL
                        )
                        
                        if download_match:
                            download_url = download_match.group(1)
                            return await self._download_file(download_url, output_path)
                        
            except Exception as e:
                logger.debug(f"ssstik download failed: {e}")
        
        return None
    
    async def _download_file(
        self,
        url: str,
        output_path: Path
    ) -> Optional[Path]:
        """
        Download file from URL
        
        Args:
            url: Direct URL to video file
            output_path: Path to save file
        
        Returns:
            Output path if successful
        """
        headers = {
            "User-Agent": BROWSER_CONFIG["user_agent"],
            "Referer": "https://www.tiktok.com/",
        }
        
        for attempt in range(MAX_RETRIES):
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(
                        url,
                        headers=headers,
                        timeout=aiohttp.ClientTimeout(total=DOWNLOAD_TIMEOUT)
                    ) as response:
                        if response.status == 200:
                            # Write to file
                            with open(output_path, "wb") as f:
                                async for chunk in response.content.iter_chunked(8192):
                                    f.write(chunk)
                            
                            # Verify file
                            if output_path.exists() and output_path.stat().st_size > 0:
                                logger.info(f"Downloaded: {output_path.name} ({output_path.stat().st_size} bytes)")
                                return output_path
                            else:
                                output_path.unlink(missing_ok=True)
                        else:
                            logger.warning(f"Download failed with status {response.status}")
                            
            except Exception as e:
                logger.warning(f"Download attempt {attempt + 1} failed: {e}")
                if attempt < MAX_RETRIES - 1:
                    await asyncio.sleep(RETRY_DELAY)
        
        return None
    
    async def download_batch(
        self,
        videos: list,
        max_concurrent: int = 2
    ) -> Dict[str, Optional[Path]]:
        """
        Download multiple videos with concurrency limit
        
        Args:
            videos: List of VideoInfo objects
            max_concurrent: Maximum concurrent downloads
        
        Returns:
            Dict mapping video_id to download path
        """
        results = {}
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def download_with_semaphore(video):
            async with semaphore:
                path = await self.download(
                    video.url,
                    video.video_id,
                    video.username
                )
                return video.video_id, path
        
        tasks = [download_with_semaphore(v) for v in videos]
        completed = await asyncio.gather(*tasks, return_exceptions=True)
        
        for result in completed:
            if isinstance(result, Exception):
                logger.error(f"Download error: {result}")
            else:
                video_id, path = result
                results[video_id] = path
        
        return results


async def test_downloader():
    """Test the downloader"""
    logging.basicConfig(level=logging.INFO)
    
    downloader = VideoDownloader()
    
    # Test with a sample video
    test_url = "https://www.tiktok.com/@tiktok/video/7000000000000000000"
    result = await downloader.download(test_url, "7000000000000000000", "test")
    print(f"Download result: {result}")


if __name__ == "__main__":
    asyncio.run(test_downloader())
