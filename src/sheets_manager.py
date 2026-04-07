"""
Google Sheets Integration Module
Handles storing video metadata in Google Sheets
"""
import logging
from datetime import datetime
from typing import Optional, List, Dict, Any

from googleapiclient.errors import HttpError

from config import SPREADSHEET_ID, SHEET_NAME, MAX_RETRIES

logger = logging.getLogger(__name__)


# Sheet column headers
HEADERS = [
    "Timestamp",
    "Username",
    "Video ID",
    "Title",
    "Description",
    "Hashtags",
    "Drive Link",
    "TikTok URL",
    "Likes",
    "Comments",
    "Shares",
    "Status",
]


class SheetsManager:
    """
    Manages Google Sheets for storing video metadata
    """
    
    def __init__(self, sheets_service, spreadsheet_id: str = None):
        """
        Initialize Sheets manager
        
        Args:
            sheets_service: Google Sheets API service object
            spreadsheet_id: Target spreadsheet ID
        """
        self.service = sheets_service
        self.spreadsheet_id = spreadsheet_id or SPREADSHEET_ID
        self.sheet_name = SHEET_NAME
        self._initialized = False
    
    def initialize_sheet(self) -> bool:
        """
        Initialize the sheet with headers if needed
        
        Returns:
            True if successful
        """
        if self._initialized:
            return True
        
        try:
            # Check if sheet exists and has headers
            range_name = f"{self.sheet_name}!A1:L1"
            
            try:
                result = self.service.spreadsheets().values().get(
                    spreadsheetId=self.spreadsheet_id,
                    range=range_name
                ).execute()
                
                values = result.get("values", [])
                if values and values[0] == HEADERS:
                    logger.info("Sheet already initialized with headers")
                    self._initialized = True
                    return True
                    
            except HttpError as e:
                if e.resp.status == 404:
                    logger.info("Sheet not found, will create it")
                else:
                    raise
            
            # Create sheet if needed or add headers
            self._ensure_sheet_exists()
            self._write_headers()
            
            self._initialized = True
            logger.info("Sheet initialized successfully")
            return True
            
        except Exception as e:
            logger.error(f"Error initializing sheet: {e}")
            return False
    
    def _ensure_sheet_exists(self):
        """Ensure the sheet tab exists in the spreadsheet"""
        try:
            # Get spreadsheet metadata
            spreadsheet = self.service.spreadsheets().get(
                spreadsheetId=self.spreadsheet_id
            ).execute()
            
            # Check if our sheet exists
            sheets = spreadsheet.get("sheets", [])
            sheet_names = [s.get("properties", {}).get("title") for s in sheets]
            
            if self.sheet_name not in sheet_names:
                # Create the sheet
                request = {
                    "requests": [{
                        "addSheet": {
                            "properties": {
                                "title": self.sheet_name
                            }
                        }
                    }]
                }
                
                self.service.spreadsheets().batchUpdate(
                    spreadsheetId=self.spreadsheet_id,
                    body=request
                ).execute()
                
                logger.info(f"Created sheet: {self.sheet_name}")
                
        except HttpError as e:
            logger.error(f"Error ensuring sheet exists: {e}")
            raise
    
    def _write_headers(self):
        """Write column headers to the sheet"""
        range_name = f"{self.sheet_name}!A1:L1"
        
        body = {
            "values": [HEADERS]
        }
        
        self.service.spreadsheets().values().update(
            spreadsheetId=self.spreadsheet_id,
            range=range_name,
            valueInputOption="RAW",
            body=body
        ).execute()
        
        # Format headers (bold, freeze)
        self._format_headers()
        
        logger.info("Headers written to sheet")
    
    def _format_headers(self):
        """Apply formatting to header row"""
        try:
            # Get sheet ID
            spreadsheet = self.service.spreadsheets().get(
                spreadsheetId=self.spreadsheet_id
            ).execute()
            
            sheet_id = None
            for sheet in spreadsheet.get("sheets", []):
                if sheet.get("properties", {}).get("title") == self.sheet_name:
                    sheet_id = sheet.get("properties", {}).get("sheetId")
                    break
            
            if sheet_id is None:
                return
            
            requests = [
                # Bold headers
                {
                    "repeatCell": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": 0,
                            "endRowIndex": 1
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "textFormat": {"bold": True},
                                "backgroundColor": {"red": 0.9, "green": 0.9, "blue": 0.9}
                            }
                        },
                        "fields": "userEnteredFormat(textFormat,backgroundColor)"
                    }
                },
                # Freeze header row
                {
                    "updateSheetProperties": {
                        "properties": {
                            "sheetId": sheet_id,
                            "gridProperties": {"frozenRowCount": 1}
                        },
                        "fields": "gridProperties.frozenRowCount"
                    }
                }
            ]
            
            self.service.spreadsheets().batchUpdate(
                spreadsheetId=self.spreadsheet_id,
                body={"requests": requests}
            ).execute()
            
        except HttpError as e:
            logger.warning(f"Error formatting headers: {e}")
    
    def add_video_entry(
        self,
        username: str,
        video_id: str,
        title: str = "",
        description: str = "",
        hashtags: List[str] = None,
        drive_link: str = "",
        tiktok_url: str = "",
        likes: str = "",
        comments: str = "",
        shares: str = "",
        status: str = "Processed"
    ) -> bool:
        """
        Add a video entry to the sheet
        
        Args:
            username: TikTok username
            video_id: Video ID
            title: Video title
            description: Video description
            hashtags: List of hashtags
            drive_link: Google Drive link
            tiktok_url: Original TikTok URL
            likes: Like count
            comments: Comment count
            shares: Share count
            status: Processing status
        
        Returns:
            True if successful
        """
        if not self._initialized:
            self.initialize_sheet()
        
        # Prepare row data
        row = [
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            username,
            video_id,
            title[:500] if title else "",  # Truncate long titles
            description[:1000] if description else "",  # Truncate long descriptions
            ", ".join(hashtags) if hashtags else "",
            drive_link,
            tiktok_url,
            likes,
            comments,
            shares,
            status,
        ]
        
        for attempt in range(MAX_RETRIES):
            try:
                range_name = f"{self.sheet_name}!A:L"
                
                body = {
                    "values": [row]
                }
                
                self.service.spreadsheets().values().append(
                    spreadsheetId=self.spreadsheet_id,
                    range=range_name,
                    valueInputOption="USER_ENTERED",
                    insertDataOption="INSERT_ROWS",
                    body=body
                ).execute()
                
                logger.info(f"Added entry for video {video_id}")
                return True
                
            except HttpError as e:
                logger.warning(f"Error adding entry (attempt {attempt + 1}): {e}")
                if attempt == MAX_RETRIES - 1:
                    logger.error(f"Failed to add entry for video {video_id}")
                    return False
        
        return False
    
    def add_video_from_info(
        self,
        video_info,
        drive_link: str = "",
        status: str = "Processed"
    ) -> bool:
        """
        Add video entry from VideoInfo object
        
        Args:
            video_info: VideoInfo object from scraper
            drive_link: Google Drive link
            status: Processing status
        
        Returns:
            True if successful
        """
        return self.add_video_entry(
            username=video_info.username,
            video_id=video_info.video_id,
            title=video_info.title,
            description=video_info.description,
            hashtags=video_info.hashtags,
            drive_link=drive_link,
            tiktok_url=video_info.url,
            likes=video_info.likes,
            comments=video_info.comments,
            shares=video_info.shares,
            status=status,
        )
    
    def get_processed_video_ids(self) -> set:
        """
        Get set of already processed video IDs from the sheet
        
        Returns:
            Set of video IDs
        """
        try:
            range_name = f"{self.sheet_name}!C:C"  # Video ID column
            
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=range_name
            ).execute()
            
            values = result.get("values", [])
            
            # Skip header row, get all video IDs
            video_ids = set()
            for row in values[1:]:  # Skip header
                if row:
                    video_ids.add(row[0])
            
            logger.info(f"Found {len(video_ids)} processed video IDs in sheet")
            return video_ids
            
        except HttpError as e:
            logger.warning(f"Error getting processed video IDs: {e}")
            return set()
    
    def get_all_entries(self) -> List[Dict[str, Any]]:
        """
        Get all entries from the sheet
        
        Returns:
            List of entry dicts
        """
        try:
            range_name = f"{self.sheet_name}!A:L"
            
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=range_name
            ).execute()
            
            values = result.get("values", [])
            
            if not values or len(values) < 2:
                return []
            
            headers = values[0]
            entries = []
            
            for row in values[1:]:
                # Pad row if needed
                row = row + [""] * (len(headers) - len(row))
                entry = dict(zip(headers, row))
                entries.append(entry)
            
            return entries
            
        except HttpError as e:
            logger.error(f"Error getting entries: {e}")
            return []
    
    def update_entry_status(self, video_id: str, status: str) -> bool:
        """
        Update the status of a video entry
        
        Args:
            video_id: Video ID to update
            status: New status
        
        Returns:
            True if successful
        """
        try:
            # Find row with video ID
            range_name = f"{self.sheet_name}!C:C"
            
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=range_name
            ).execute()
            
            values = result.get("values", [])
            
            row_index = None
            for i, row in enumerate(values):
                if row and row[0] == video_id:
                    row_index = i + 1  # 1-indexed
                    break
            
            if row_index is None:
                logger.warning(f"Video ID {video_id} not found in sheet")
                return False
            
            # Update status column (L)
            status_range = f"{self.sheet_name}!L{row_index}"
            
            self.service.spreadsheets().values().update(
                spreadsheetId=self.spreadsheet_id,
                range=status_range,
                valueInputOption="RAW",
                body={"values": [[status]]}
            ).execute()
            
            logger.info(f"Updated status for {video_id}: {status}")
            return True
            
        except HttpError as e:
            logger.error(f"Error updating status: {e}")
            return False


def create_sheets_manager(google_auth) -> SheetsManager:
    """
    Factory function to create SheetsManager
    
    Args:
        google_auth: Authenticated GoogleAuth instance
    
    Returns:
        SheetsManager instance
    """
    sheets_service = google_auth.get_sheets_service()
    return SheetsManager(sheets_service)
