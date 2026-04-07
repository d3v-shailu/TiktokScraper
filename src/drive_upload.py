"""
Google Drive Upload Module
Handles uploading videos to Google Drive with folder management
"""
import logging
import mimetypes
from pathlib import Path
from typing import Optional, Dict, Any

from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError

from config import DRIVE_FOLDER_ID, MAX_RETRIES

logger = logging.getLogger(__name__)


class DriveUploader:
    """
    Handles uploading files to Google Drive
    """
    
    def __init__(self, drive_service, folder_id: str = None):
        """
        Initialize Drive uploader
        
        Args:
            drive_service: Google Drive API service object
            folder_id: Target folder ID (will create if needed)
        """
        self.service = drive_service
        self.folder_id = folder_id or DRIVE_FOLDER_ID
        self._folder_cache: Dict[str, str] = {}
    
    def create_folder(self, folder_name: str, parent_id: str = None) -> str:
        """
        Create a folder in Google Drive
        
        Args:
            folder_name: Name of the folder
            parent_id: Parent folder ID (optional)
        
        Returns:
            Folder ID
        """
        # Check cache first
        cache_key = f"{parent_id or 'root'}:{folder_name}"
        if cache_key in self._folder_cache:
            return self._folder_cache[cache_key]
        
        # Check if folder already exists
        query = f"name='{folder_name}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
        if parent_id:
            query += f" and '{parent_id}' in parents"
        
        try:
            results = self.service.files().list(
                q=query,
                spaces="drive",
                fields="files(id, name)"
            ).execute()
            
            files = results.get("files", [])
            if files:
                folder_id = files[0]["id"]
                self._folder_cache[cache_key] = folder_id
                logger.info(f"Found existing folder: {folder_name} ({folder_id})")
                return folder_id
            
        except HttpError as e:
            logger.warning(f"Error checking for folder: {e}")
        
        # Create new folder
        file_metadata = {
            "name": folder_name,
            "mimeType": "application/vnd.google-apps.folder"
        }
        
        if parent_id:
            file_metadata["parents"] = [parent_id]
        
        try:
            folder = self.service.files().create(
                body=file_metadata,
                fields="id"
            ).execute()
            
            folder_id = folder.get("id")
            self._folder_cache[cache_key] = folder_id
            logger.info(f"Created folder: {folder_name} ({folder_id})")
            return folder_id
            
        except HttpError as e:
            logger.error(f"Error creating folder: {e}")
            raise
    
    def upload_file(
        self,
        file_path: Path,
        filename: str = None,
        folder_id: str = None,
        make_public: bool = True
    ) -> Optional[Dict[str, str]]:
        """
        Upload a file to Google Drive
        
        Args:
            file_path: Path to the file
            filename: Custom filename (optional)
            folder_id: Target folder ID (optional, uses default)
            make_public: Make the file publicly accessible
        
        Returns:
            Dict with 'id', 'name', and 'webViewLink' or None if failed
        """
        if not file_path.exists():
            logger.error(f"File not found: {file_path}")
            return None
        
        folder_id = folder_id or self.folder_id
        filename = filename or file_path.name
        
        # Determine MIME type
        mime_type, _ = mimetypes.guess_type(str(file_path))
        mime_type = mime_type or "application/octet-stream"
        
        file_metadata = {
            "name": filename,
        }
        
        if folder_id:
            file_metadata["parents"] = [folder_id]
        
        for attempt in range(MAX_RETRIES):
            try:
                # Create media upload
                media = MediaFileUpload(
                    str(file_path),
                    mimetype=mime_type,
                    resumable=True
                )
                
                # Upload file
                file = self.service.files().create(
                    body=file_metadata,
                    media_body=media,
                    fields="id, name, webViewLink, webContentLink"
                ).execute()
                
                file_id = file.get("id")
                logger.info(f"Uploaded: {filename} ({file_id})")
                
                # Make public if requested
                if make_public:
                    self._make_public(file_id)
                    # Get updated link
                    file = self.service.files().get(
                        fileId=file_id,
                        fields="id, name, webViewLink, webContentLink"
                    ).execute()
                
                return {
                    "id": file.get("id"),
                    "name": file.get("name"),
                    "webViewLink": file.get("webViewLink"),
                    "webContentLink": file.get("webContentLink"),
                }
                
            except HttpError as e:
                logger.warning(f"Upload attempt {attempt + 1} failed: {e}")
                if attempt == MAX_RETRIES - 1:
                    logger.error(f"Failed to upload {filename} after {MAX_RETRIES} attempts")
                    return None
    
    def _make_public(self, file_id: str) -> bool:
        """
        Make a file publicly accessible
        
        Args:
            file_id: Google Drive file ID
        
        Returns:
            True if successful
        """
        try:
            permission = {
                "type": "anyone",
                "role": "reader"
            }
            
            self.service.permissions().create(
                fileId=file_id,
                body=permission
            ).execute()
            
            logger.debug(f"Made file public: {file_id}")
            return True
            
        except HttpError as e:
            logger.warning(f"Error making file public: {e}")
            return False
    
    def get_or_create_username_folder(self, username: str) -> str:
        """
        Get or create a folder for a specific TikTok user
        
        Args:
            username: TikTok username
        
        Returns:
            Folder ID
        """
        # Create main TikTok folder if needed
        main_folder_id = self.folder_id
        if not main_folder_id:
            main_folder_id = self.create_folder("TikTok Videos")
            self.folder_id = main_folder_id
        
        # Create user-specific subfolder
        user_folder_id = self.create_folder(f"@{username}", main_folder_id)
        return user_folder_id
    
    def upload_video(
        self,
        file_path: Path,
        username: str,
        video_id: str
    ) -> Optional[Dict[str, str]]:
        """
        Upload a TikTok video to the appropriate folder
        
        Args:
            file_path: Path to video file
            username: TikTok username
            video_id: Video ID
        
        Returns:
            Upload result dict or None
        """
        # Get user folder
        user_folder_id = self.get_or_create_username_folder(username)
        
        # Upload with descriptive filename
        filename = f"{username}_{video_id}.mp4"
        
        return self.upload_file(
            file_path=file_path,
            filename=filename,
            folder_id=user_folder_id,
            make_public=True
        )
    
    def list_files(self, folder_id: str = None, limit: int = 100) -> list:
        """
        List files in a folder
        
        Args:
            folder_id: Folder to list (default: root or configured folder)
            limit: Maximum number of files to return
        
        Returns:
            List of file metadata dicts
        """
        folder_id = folder_id or self.folder_id
        
        query = "trashed=false"
        if folder_id:
            query += f" and '{folder_id}' in parents"
        
        try:
            results = self.service.files().list(
                q=query,
                pageSize=limit,
                fields="files(id, name, mimeType, webViewLink, size, createdTime)"
            ).execute()
            
            return results.get("files", [])
            
        except HttpError as e:
            logger.error(f"Error listing files: {e}")
            return []


def create_drive_uploader(google_auth) -> DriveUploader:
    """
    Factory function to create DriveUploader
    
    Args:
        google_auth: Authenticated GoogleAuth instance
    
    Returns:
        DriveUploader instance
    """
    drive_service = google_auth.get_drive_service()
    return DriveUploader(drive_service)
