import logging
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

_logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

class GoogleSheetService:
    def __init__(self, credentials_path, spreadsheet_id, sheet_name):
        self.credentials_path = credentials_path
        self.spreadsheet_id = spreadsheet_id
        self.sheet_name = sheet_name

    def _get_service(self):
        credentials = Credentials.from_service_account_file(
            self.credentials_path, scopes=SCOPES,
        )
        return build(
            "sheets", "v4", credentials=credentials, cache_discovery=False,
        )

    def append_row(self, row):
        service = self._get_service()
        safe_sheet_name = self.sheet_name.replace("'", "''")
        range_name = f"'{safe_sheet_name}'!A:K"
        result = (
            service.spreadsheets().values().append(
                spreadsheetId=self.spreadsheet_id,
                range=range_name,
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": [row]},
            ).execute()
        )
        _logger.info(
            "Google Sheet row appended successfully: %s", result.get("updates", {}),
        )
        return result