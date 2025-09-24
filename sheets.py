"""
Google Sheets integration module for storing and managing transaction data.
Handles authentication, data synchronization, and sheet management.
"""

import pandas as pd
from datetime import datetime
from typing import Dict, List, Optional, Any, Union
import structlog
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from config import config

logger = structlog.get_logger(__name__)

# Google Sheets API scopes
SCOPES = ['https://www.googleapis.com/auth/spreadsheets']

class GoogleSheetsClient:
    """Client for interacting with Google Sheets API."""

    def __init__(self, credentials_file: str):
        """
        Initialize Google Sheets API client.

        Args:
            credentials_file: Path to Google credentials JSON file
        """
        self.credentials_file = credentials_file
        self.service = None
        self._authenticate()

    def _authenticate(self) -> None:
        """Authenticate with Google Sheets API."""
        creds = None
        token_file = 'sheets_token.json'

        # Load existing token
        try:
            creds = Credentials.from_authorized_user_file(token_file, SCOPES)
        except FileNotFoundError:
            pass

        # If no valid credentials, get new ones
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.credentials_file, SCOPES)
                creds = flow.run_local_server(port=0)

            # Save credentials for next run
            with open(token_file, 'w') as token:
                token.write(creds.to_json())

        self.service = build('sheets', 'v4', credentials=creds)

    def get_sheet_info(self, sheet_id: str) -> Dict[str, Any]:
        """
        Get information about a Google Sheet.

        Args:
            sheet_id: Google Sheet ID

        Returns:
            Sheet metadata dictionary
        """
        try:
            sheet_metadata = self.service.spreadsheets().get(
                spreadsheetId=sheet_id
            ).execute()
            return sheet_metadata
        except HttpError as e:
            logger.error("Failed to get sheet info", error=str(e))
            raise

    def create_sheet_tab(self, sheet_id: str, tab_name: str) -> None:
        """
        Create a new tab in the Google Sheet.

        Args:
            sheet_id: Google Sheet ID
            tab_name: Name of the new tab
        """
        try:
            request_body = {
                'requests': [{
                    'addSheet': {
                        'properties': {
                            'title': tab_name
                        }
                    }
                }]
            }

            self.service.spreadsheets().batchUpdate(
                spreadsheetId=sheet_id,
                body=request_body
            ).execute()

            logger.info("Created new sheet tab", tab_name=tab_name)

        except HttpError as e:
            if "already exists" in str(e):
                logger.info("Sheet tab already exists", tab_name=tab_name)
            else:
                logger.error("Failed to create sheet tab",
                           tab_name=tab_name, error=str(e))
                raise

    def get_sheet_data(self, sheet_id: str, tab_name: str,
                      range_name: Optional[str] = None) -> List[List[str]]:
        """
        Get data from a Google Sheet tab.

        Args:
            sheet_id: Google Sheet ID
            tab_name: Name of the tab
            range_name: Specific range (optional, defaults to entire tab)

        Returns:
            List of rows (each row is a list of values)
        """
        try:
            if range_name:
                range_str = f"{tab_name}!{range_name}"
            else:
                range_str = tab_name

            result = self.service.spreadsheets().values().get(
                spreadsheetId=sheet_id,
                range=range_str
            ).execute()

            return result.get('values', [])

        except HttpError as e:
            logger.error("Failed to get sheet data",
                        tab_name=tab_name, error=str(e))
            raise

    def append_data(self, sheet_id: str, tab_name: str,
                   data: List[List[str]]) -> None:
        """
        Append data to a Google Sheet tab.

        Args:
            sheet_id: Google Sheet ID
            tab_name: Name of the tab
            data: List of rows to append
        """
        try:
            range_name = f"{tab_name}!A:Z"  # Append to columns A through Z

            body = {
                'values': data
            }

            self.service.spreadsheets().values().append(
                spreadsheetId=sheet_id,
                range=range_name,
                valueInputOption='USER_ENTERED',
                body=body
            ).execute()

            logger.info("Appended data to sheet",
                       tab_name=tab_name, rows=len(data))

        except HttpError as e:
            logger.error("Failed to append data to sheet",
                        tab_name=tab_name, error=str(e))
            raise

    def update_data(self, sheet_id: str, tab_name: str,
                   range_name: str, data: List[List[str]]) -> None:
        """
        Update data in a specific range of a Google Sheet tab.

        Args:
            sheet_id: Google Sheet ID
            tab_name: Name of the tab
            range_name: Range to update (e.g., 'A1:C10')
            data: Data to write
        """
        try:
            range_str = f"{tab_name}!{range_name}"

            body = {
                'values': data
            }

            self.service.spreadsheets().values().update(
                spreadsheetId=sheet_id,
                range=range_str,
                valueInputOption='USER_ENTERED',
                body=body
            ).execute()

            logger.info("Updated sheet data",
                       tab_name=tab_name, range=range_name)

        except HttpError as e:
            logger.error("Failed to update sheet data",
                        tab_name=tab_name, error=str(e))
            raise

class TransactionSheetManager:
    """Manager for handling transaction data in Google Sheets."""

    def __init__(self, sheet_id: str):
        """
        Initialize the transaction sheet manager.

        Args:
            sheet_id: Google Sheet ID
        """
        self.sheet_id = sheet_id
        self.client = GoogleSheetsClient(config.GOOGLE_CREDENTIALS_FILE)
        self._ensure_tabs_exist()

    def _ensure_tabs_exist(self) -> None:
        """Ensure all required tabs exist in the sheet."""
        for tab_name in config.SHEET_TABS.values():
            try:
                self.client.create_sheet_tab(self.sheet_id, tab_name)
            except Exception as e:
                logger.error("Failed to ensure tab exists",
                           tab_name=tab_name, error=str(e))

    def _prepare_transaction_data(self, transactions: List[Dict[str, Any]],
                                 include_headers: bool = True) -> List[List[str]]:
        """
        Prepare transaction data for Google Sheets format.

        Args:
            transactions: List of transaction dictionaries
            include_headers: Whether to include header row

        Returns:
            List of rows ready for Google Sheets
        """
        if not transactions:
            return []

        # Define column order
        columns = [
            'date', 'amount', 'description', 'merchant', 'type', 'status',
            'account_name', 'category', 'subcategory', 'source', 'fetched_at'
        ]

        rows = []

        # Add headers if requested
        if include_headers:
            rows.append(columns)

        # Add transaction data
        for tx in transactions:
            row = []
            for col in columns:
                value = tx.get(col, '')
                # Convert to string and handle None values
                if value is None:
                    row.append('')
                elif isinstance(value, (int, float)):
                    row.append(str(value))
                else:
                    row.append(str(value))
            rows.append(row)

        return rows

    def append_transactions_to_sheet(self, tab_name: str,
                                   transactions: List[Dict[str, Any]]) -> None:
        """
        Append transactions to a specific sheet tab.

        Args:
            tab_name: Name of the sheet tab
            transactions: List of transaction dictionaries
        """
        if not transactions:
            logger.info("No transactions to append", tab_name=tab_name)
            return

        try:
            # Check if tab has existing data to determine if we need headers
            existing_data = self.client.get_sheet_data(self.sheet_id, tab_name)
            include_headers = len(existing_data) == 0

            # Prepare data for Google Sheets
            sheet_data = self._prepare_transaction_data(
                transactions, include_headers=include_headers
            )

            # Append to sheet
            self.client.append_data(self.sheet_id, tab_name, sheet_data)

            logger.info("Successfully appended transactions to sheet",
                       tab_name=tab_name, count=len(transactions))

        except Exception as e:
            logger.error("Failed to append transactions to sheet",
                        tab_name=tab_name, error=str(e))
            raise

    def fetch_sheet_data(self, tab_name: str) -> pd.DataFrame:
        """
        Fetch data from a sheet tab and return as DataFrame.

        Args:
            tab_name: Name of the sheet tab

        Returns:
            Pandas DataFrame with sheet data
        """
        try:
            # Get raw data from sheet
            raw_data = self.client.get_sheet_data(self.sheet_id, tab_name)

            if not raw_data:
                return pd.DataFrame()

            # Convert to DataFrame
            df = pd.DataFrame(raw_data[1:], columns=raw_data[0])

            # Convert date column to datetime if it exists
            if 'date' in df.columns:
                df['date'] = pd.to_datetime(df['date'], errors='coerce')

            # Convert amount column to numeric if it exists
            if 'amount' in df.columns:
                df['amount'] = pd.to_numeric(df['amount'], errors='coerce')

            logger.info("Successfully fetched sheet data",
                       tab_name=tab_name, rows=len(df))

            return df

        except Exception as e:
            logger.error("Failed to fetch sheet data",
                        tab_name=tab_name, error=str(e))
            raise

    def update_bank_transactions(self, transactions: List[Dict[str, Any]]) -> None:
        """
        Update bank transactions in the sheet.

        Args:
            transactions: List of bank transaction dictionaries
        """
        tab_name = config.SHEET_TABS['bank_transactions']
        self.append_transactions_to_sheet(tab_name, transactions)

    def update_venmo_transactions(self, transactions: List[Dict[str, Any]]) -> None:
        """
        Update Venmo transactions in the sheet.

        Args:
            transactions: List of Venmo transaction dictionaries
        """
        tab_name = config.SHEET_TABS['venmo_transactions']
        self.append_transactions_to_sheet(tab_name, transactions)

    def update_reimbursements(self, reimbursements: List[Dict[str, Any]]) -> None:
        """
        Update reimbursements in the sheet.

        Args:
            reimbursements: List of reimbursement dictionaries
        """
        tab_name = config.SHEET_TABS['reimbursements']
        self.append_transactions_to_sheet(tab_name, reimbursements)

    def update_linked_expenses(self, linked_expenses: List[Dict[str, Any]]) -> None:
        """
        Update linked expenses in the sheet.

        Args:
            linked_expenses: List of linked expense dictionaries
        """
        tab_name = config.SHEET_TABS['linked_expenses']
        self.append_transactions_to_sheet(tab_name, linked_expenses)

    def get_all_transactions(self) -> Dict[str, pd.DataFrame]:
        """
        Get all transaction data from all tabs.

        Returns:
            Dictionary mapping tab names to DataFrames
        """
        all_data = {}

        for tab_key, tab_name in config.SHEET_TABS.items():
            try:
                df = self.fetch_sheet_data(tab_name)
                all_data[tab_key] = df
            except Exception as e:
                logger.error("Failed to fetch data for tab",
                           tab_name=tab_name, error=str(e))
                all_data[tab_key] = pd.DataFrame()

        return all_data

    def create_summary_tab(self) -> None:
        """
        Create a summary tab with aggregated transaction data.
        """
        try:
            summary_tab_name = "Summary"
            self.client.create_sheet_tab(self.sheet_id, summary_tab_name)

            # Get all transaction data
            all_data = self.get_all_transactions()

            # Create summary data
            summary_data = self._create_summary_data(all_data)

            # Write summary to sheet
            self.client.update_data(
                self.sheet_id, summary_tab_name, "A1", summary_data
            )

            logger.info("Created summary tab")

        except Exception as e:
            logger.error("Failed to create summary tab", error=str(e))
            raise

    def _create_summary_data(self, all_data: Dict[str, pd.DataFrame]) -> List[List[str]]:
        """
        Create summary data from all transaction data.

        Args:
            all_data: Dictionary of DataFrames by tab name

        Returns:
            List of rows for summary tab
        """
        summary_rows = [
            ["Personal Finance Summary", ""],
            ["Generated:", datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
            ["", ""],
            ["Transaction Counts:", ""],
        ]

        # Add transaction counts
        for tab_name, df in all_data.items():
            if not df.empty:
                summary_rows.append([f"{tab_name.replace('_', ' ').title()}:", str(len(df))])

        summary_rows.extend([
            ["", ""],
            ["Total Transactions:", str(sum(len(df) for df in all_data.values() if not df.empty))],
            ["", ""],
            ["Monthly Spending (Last 30 Days):", ""],
        ])

        # Calculate monthly spending
        try:
            bank_df = all_data.get('bank_transactions', pd.DataFrame())
            if not bank_df.empty and 'amount' in bank_df.columns and 'date' in bank_df.columns:
                # Filter last 30 days
                thirty_days_ago = datetime.now() - pd.Timedelta(days=30)
                recent_transactions = bank_df[bank_df['date'] >= thirty_days_ago]

                # Sum negative amounts (expenses)
                expenses = recent_transactions[recent_transactions['amount'] < 0]['amount'].sum()
                summary_rows.append(["Total Expenses:", f"${abs(expenses):.2f}"])
        except Exception as e:
            logger.error("Failed to calculate monthly spending", error=str(e))
            summary_rows.append(["Total Expenses:", "Error calculating"])

        return summary_rows

# Convenience functions for easy importing
def append_transactions_to_sheet(sheet_id: str, tab_name: str,
                                transactions: List[Dict[str, Any]]) -> None:
    """
    Convenience function to append transactions to a sheet.

    Args:
        sheet_id: Google Sheet ID
        tab_name: Name of the tab
        transactions: List of transaction dictionaries
    """
    manager = TransactionSheetManager(sheet_id)
    manager.append_transactions_to_sheet(tab_name, transactions)

def fetch_sheet_data(sheet_id: str, tab_name: str) -> pd.DataFrame:
    """
    Convenience function to fetch sheet data.

    Args:
        sheet_id: Google Sheet ID
        tab_name: Name of the tab

    Returns:
        Pandas DataFrame with sheet data
    """
    manager = TransactionSheetManager(sheet_id)
    return manager.fetch_sheet_data(tab_name)

# Example usage and extensibility notes
"""
Extensibility Notes:

1. Adding new sheet tabs:
   - Update config.SHEET_TABS with new tab names
   - Add corresponding methods to TransactionSheetManager
   - Update _ensure_tabs_exist() method

2. Custom data formatting:
   - Modify _prepare_transaction_data() for different column layouts
   - Add data validation before writing to sheets
   - Implement custom formatting rules

3. Advanced sheet features:
   - Add conditional formatting for transaction types
   - Implement data validation rules
   - Add charts and pivot tables programmatically

4. Performance optimizations:
   - Implement batch operations for large datasets
   - Add data caching to reduce API calls
   - Use batch updates for multiple operations

5. Error handling improvements:
   - Add retry logic for API failures
   - Implement data backup before updates
   - Add validation for sheet permissions
"""
