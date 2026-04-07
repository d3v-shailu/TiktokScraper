"""
Google API Authentication Module
Handles authentication for Google Drive and Google Sheets APIs
"""
import json
import logging
from pathlib import Path
from typing import Optional

from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build, Resource

from config import (
    GOOGLE_CREDENTIALS_FILE,
    GOOGLE_TOKEN_FILE,
    GOOGLE_SERVICE_ACCOUNT_FILE,
)

logger = logging.getLogger(__name__)

# Scopes required for Drive and Sheets
SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]


class GoogleAuth:
    """Handles Google API authentication"""
    
    def __init__(self, use_service_account: bool = True):
        """
        Initialize Google Auth
        
        Args:
            use_service_account: If True, use service account auth (recommended for automation)
                                If False, use OAuth2 flow (requires browser interaction first time)
        """
        self.use_service_account = use_service_account
        self._credentials: Optional[Credentials] = None
        self._drive_service: Optional[Resource] = None
        self._sheets_service: Optional[Resource] = None
    
    def authenticate(self) -> bool:
        """
        Authenticate with Google APIs
        
        Returns:
            True if authentication successful
        """
        try:
            if self.use_service_account:
                self._authenticate_service_account()
            else:
                self._authenticate_oauth()
            
            logger.info("Google authentication successful")
            return True
        except Exception as e:
            logger.error(f"Google authentication failed: {e}")
            return False
    
    def _authenticate_service_account(self):
        """Authenticate using service account credentials"""
        if not GOOGLE_SERVICE_ACCOUNT_FILE.exists():
            raise FileNotFoundError(
                f"Service account file not found: {GOOGLE_SERVICE_ACCOUNT_FILE}\n"
                "Please download your service account JSON from Google Cloud Console "
                "and save it as 'service_account.json' in the project root."
            )
        
        self._credentials = service_account.Credentials.from_service_account_file(
            str(GOOGLE_SERVICE_ACCOUNT_FILE),
            scopes=SCOPES
        )
        logger.info("Authenticated using service account")
    
    def _authenticate_oauth(self):
        """Authenticate using OAuth2 flow"""
        creds = None
        
        # Check for existing token
        if GOOGLE_TOKEN_FILE.exists():
            creds = Credentials.from_authorized_user_file(str(GOOGLE_TOKEN_FILE), SCOPES)
        
        # If no valid credentials, get new ones
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not GOOGLE_CREDENTIALS_FILE.exists():
                    raise FileNotFoundError(
                        f"OAuth credentials file not found: {GOOGLE_CREDENTIALS_FILE}\n"
                        "Please download your OAuth2 credentials from Google Cloud Console "
                        "and save it as 'credentials.json' in the project root."
                    )
                
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(GOOGLE_CREDENTIALS_FILE), SCOPES
                )
                creds = flow.run_local_server(port=0)
            
            # Save the credentials for next run
            GOOGLE_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(GOOGLE_TOKEN_FILE, "w") as token:
                token.write(creds.to_json())
        
        self._credentials = creds
        logger.info("Authenticated using OAuth2")
    
    @property
    def credentials(self) -> Credentials:
        """Get the authenticated credentials"""
        if not self._credentials:
            raise RuntimeError("Not authenticated. Call authenticate() first.")
        return self._credentials
    
    def get_drive_service(self) -> Resource:
        """Get Google Drive API service"""
        if not self._drive_service:
            self._drive_service = build("drive", "v3", credentials=self.credentials)
        return self._drive_service
    
    def get_sheets_service(self) -> Resource:
        """Get Google Sheets API service"""
        if not self._sheets_service:
            self._sheets_service = build("sheets", "v4", credentials=self.credentials)
        return self._sheets_service


def create_google_auth(use_service_account: bool = True) -> GoogleAuth:
    """
    Factory function to create and authenticate GoogleAuth instance
    
    Args:
        use_service_account: Use service account (True) or OAuth (False)
    
    Returns:
        Authenticated GoogleAuth instance
    """
    auth = GoogleAuth(use_service_account=use_service_account)
    auth.authenticate()
    return auth
