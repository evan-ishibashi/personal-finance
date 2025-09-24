"""
Venmo transaction parsing module using Gmail API.
Fetches and parses Venmo transaction emails to extract transaction data.
"""

import re
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
import structlog
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from bs4 import BeautifulSoup
import base64
from config import config

logger = structlog.get_logger(__name__)

# Gmail API scopes
SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']

class GmailClient:
    """Client for interacting with Gmail API."""

    def __init__(self, credentials_file: str):
        """
        Initialize Gmail API client.

        Args:
            credentials_file: Path to Google credentials JSON file
        """
        self.credentials_file = credentials_file
        self.service = None
        self._authenticate()

    def _authenticate(self) -> None:
        """Authenticate with Gmail API."""
        creds = None
        token_file = 'gmail_token.json'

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

        self.service = build('gmail', 'v1', credentials=creds)

    def search_emails(self, query: str, max_results: int = 100) -> List[Dict[str, Any]]:
        """
        Search for emails matching the query.

        Args:
            query: Gmail search query
            max_results: Maximum number of results to return

        Returns:
            List of email message dictionaries
        """
        try:
            results = self.service.users().messages().list(
                userId='me', q=query, maxResults=max_results
            ).execute()

            messages = results.get('messages', [])

            # Fetch full message details
            full_messages = []
            for message in messages:
                msg = self.service.users().messages().get(
                    userId='me', id=message['id']
                ).execute()
                full_messages.append(msg)

            return full_messages

        except HttpError as e:
            logger.error("Failed to search emails", error=str(e))
            raise

    def get_email_content(self, message: Dict[str, Any]) -> str:
        """
        Extract text content from email message.

        Args:
            message: Gmail message dictionary

        Returns:
            Email content as string
        """
        try:
            payload = message['payload']

            # Handle different email structures
            if 'parts' in payload:
                # Multipart message
                for part in payload['parts']:
                    if part['mimeType'] == 'text/html':
                        data = part['body']['data']
                        html_content = base64.urlsafe_b64decode(data).decode('utf-8')
                        # Convert HTML to text
                        soup = BeautifulSoup(html_content, 'html.parser')
                        return soup.get_text()
                    elif part['mimeType'] == 'text/plain':
                        data = part['body']['data']
                        return base64.urlsafe_b64decode(data).decode('utf-8')
            else:
                # Single part message
                if payload['mimeType'] == 'text/html':
                    data = payload['body']['data']
                    html_content = base64.urlsafe_b64decode(data).decode('utf-8')
                    soup = BeautifulSoup(html_content, 'html.parser')
                    return soup.get_text()
                elif payload['mimeType'] == 'text/plain':
                    data = payload['body']['data']
                    return base64.urlsafe_b64decode(data).decode('utf-8')

            return ""

        except Exception as e:
            logger.error("Failed to extract email content", error=str(e))
            return ""

class VenmoTransactionParser:
    """Parser for Venmo transaction emails."""

    def __init__(self):
        """Initialize the Venmo transaction parser."""
        self.gmail_client = GmailClient(config.GOOGLE_CREDENTIALS_FILE)
        self.last_fetch_file = 'last_venmo_fetch.txt'

        # Regex patterns for parsing Venmo emails
        self.patterns = {
            'payment_sent': re.compile(
                r'You paid \$([\d,]+\.?\d*)\s+to\s+([^\.]+)',
                re.IGNORECASE
            ),
            'payment_received': re.compile(
                r'([^\.]+)\s+paid you \$([\d,]+\.?\d*)',
                re.IGNORECASE
            ),
            'request_sent': re.compile(
                r'You requested \$([\d,]+\.?\d*)\s+from\s+([^\.]+)',
                re.IGNORECASE
            ),
            'request_received': re.compile(
                r'([^\.]+)\s+requested \$([\d,]+\.?\d*)\s+from you',
                re.IGNORECASE
            ),
            'description': re.compile(
                r'for\s+"([^"]*)"',
                re.IGNORECASE
            ),
            'date': re.compile(
                r'(\w+ \d{1,2}, \d{4})',
                re.IGNORECASE
            )
        }

    def get_last_fetch_date(self) -> Optional[datetime]:
        """
        Get the last successful fetch date from file.

        Returns:
            Last fetch date or None if not found
        """
        try:
            with open(self.last_fetch_file, 'r') as f:
                date_str = f.read().strip()
                return datetime.fromisoformat(date_str)
        except (FileNotFoundError, ValueError):
            return None

    def save_last_fetch_date(self, date: datetime) -> None:
        """
        Save the last successful fetch date to file.

        Args:
            date: Date to save
        """
        with open(self.last_fetch_file, 'w') as f:
            f.write(date.isoformat())

    def parse_venmo_emails(self, incremental: bool = True) -> List[Dict[str, Any]]:
        """
        Parse Venmo transaction emails from Gmail.

        Args:
            incremental: If True, only fetch new emails since last run

        Returns:
            List of standardized Venmo transaction dictionaries
        """
        logger.info("Parsing Venmo emails")

        # Build Gmail search query
        query = config.GMAIL_QUERY
        if incremental:
            last_fetch = self.get_last_fetch_date()
            if last_fetch:
                # Add date filter to query
                date_str = last_fetch.strftime('%Y/%m/%d')
                query += f' after:{date_str}'

        try:
            # Search for Venmo emails
            emails = self.gmail_client.search_emails(query)
            logger.info("Found Venmo emails", count=len(emails))

            # Parse each email
            transactions = []
            for email in emails:
                try:
                    transaction = self._parse_email(email)
                    if transaction:
                        transactions.append(transaction)
                except Exception as e:
                    logger.error("Failed to parse email",
                               email_id=email.get('id'), error=str(e))
                    continue

            # Update last fetch date
            self.save_last_fetch_date(datetime.now())

            logger.info("Successfully parsed Venmo transactions",
                       count=len(transactions))

            return transactions

        except Exception as e:
            logger.error("Failed to parse Venmo emails", error=str(e))
            raise

    def _parse_email(self, email: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Parse a single Venmo email to extract transaction data.

        Args:
            email: Gmail message dictionary

        Returns:
            Standardized transaction dictionary or None if parsing fails
        """
        try:
            # Extract email content
            content = self.gmail_client.get_email_content(email)
            if not content:
                return None

            # Extract email metadata
            headers = email['payload'].get('headers', [])
            subject = self._get_header(headers, 'Subject')
            date_str = self._get_header(headers, 'Date')

            # Parse transaction type and details
            transaction_type, amount, counterparty = self._parse_transaction_content(content)
            if not transaction_type:
                return None

            # Extract description
            description = self._extract_description(content)

            # Parse date
            email_date = self._parse_email_date(date_str)

            # Determine if this is a reimbursement
            is_reimbursement = self._is_reimbursement(content, transaction_type)

            return {
                'id': email['id'],
                'date': email_date.isoformat() if email_date else None,
                'amount': amount,
                'description': description,
                'counterparty': counterparty,
                'type': transaction_type,
                'is_reimbursement': is_reimbursement,
                'subject': subject,
                'email_date': date_str,
                'source': 'venmo',
                'fetched_at': datetime.now().isoformat(),
                'raw_content': content[:500]  # Keep first 500 chars for debugging
            }

        except Exception as e:
            logger.error("Failed to parse email", error=str(e))
            return None

    def _get_header(self, headers: List[Dict[str, str]], name: str) -> str:
        """Extract header value by name."""
        for header in headers:
            if header['name'].lower() == name.lower():
                return header['value']
        return ""

    def _parse_transaction_content(self, content: str) -> Tuple[Optional[str], Optional[float], Optional[str]]:
        """
        Parse transaction content to extract type, amount, and counterparty.

        Args:
            content: Email content string

        Returns:
            Tuple of (transaction_type, amount, counterparty)
        """
        # Try different patterns
        for pattern_name, pattern in self.patterns.items():
            if 'payment' in pattern_name or 'request' in pattern_name:
                match = pattern.search(content)
                if match:
                    if 'sent' in pattern_name:
                        amount = float(match.group(1).replace(',', ''))
                        counterparty = match.group(2).strip()
                        return 'payment_sent', amount, counterparty
                    elif 'received' in pattern_name:
                        counterparty = match.group(1).strip()
                        amount = float(match.group(2).replace(',', ''))
                        return 'payment_received', amount, counterparty
                    elif 'request_sent' in pattern_name:
                        amount = float(match.group(1).replace(',', ''))
                        counterparty = match.group(2).strip()
                        return 'request_sent', amount, counterparty
                    elif 'request_received' in pattern_name:
                        counterparty = match.group(1).strip()
                        amount = float(match.group(2).replace(',', ''))
                        return 'request_received', amount, counterparty

        return None, None, None

    def _extract_description(self, content: str) -> str:
        """Extract transaction description from email content."""
        match = self.patterns['description'].search(content)
        if match:
            return match.group(1).strip()
        return ""

    def _parse_email_date(self, date_str: str) -> Optional[datetime]:
        """Parse email date string to datetime object."""
        try:
            # Try different date formats
            formats = [
                '%a, %d %b %Y %H:%M:%S %z',
                '%a, %d %b %Y %H:%M:%S %Z',
                '%d %b %Y %H:%M:%S %z',
                '%d %b %Y %H:%M:%S %Z'
            ]

            for fmt in formats:
                try:
                    return datetime.strptime(date_str, fmt)
                except ValueError:
                    continue

            # If all formats fail, return None
            return None

        except Exception:
            return None

    def _is_reimbursement(self, content: str, transaction_type: str) -> bool:
        """
        Determine if a transaction is a reimbursement.

        Args:
            content: Email content
            transaction_type: Type of transaction

        Returns:
            True if this appears to be a reimbursement
        """
        # Look for reimbursement keywords
        reimbursement_keywords = [
            'reimbursement', 'reimburse', 'paying you back',
            'splitting', 'split', 'shared', 'shared expense',
            'dinner', 'lunch', 'coffee', 'drinks', 'uber', 'lyft',
            'gas', 'ticket', 'movie', 'concert'
        ]

        content_lower = content.lower()

        # Check if it's a payment received (money coming in)
        if transaction_type == 'payment_received':
            # Check for reimbursement keywords
            for keyword in reimbursement_keywords:
                if keyword in content_lower:
                    return True

        return False

    def get_transactions_dataframe(self, transactions: List[Dict[str, Any]]) -> pd.DataFrame:
        """
        Convert transactions list to pandas DataFrame.

        Args:
            transactions: List of transaction dictionaries

        Returns:
            Pandas DataFrame with transactions
        """
        if not transactions:
            return pd.DataFrame()

        df = pd.DataFrame(transactions)

        # Convert date column to datetime
        if 'date' in df.columns:
            df['date'] = pd.to_datetime(df['date'])

        # Sort by date (newest first)
        df = df.sort_values('date', ascending=False)

        return df

# Convenience functions for easy importing
def parse_venmo_emails() -> List[Dict[str, Any]]:
    """
    Convenience function to parse Venmo emails.

    Returns:
        List of standardized Venmo transaction dictionaries
    """
    parser = VenmoTransactionParser()
    return parser.parse_venmo_emails()

# Example usage and extensibility notes
"""
Extensibility Notes:

1. Adding new payment apps:
   - Create similar parser classes for other apps (PayPal, Zelle, etc.)
   - Update email search queries in config
   - Add new regex patterns for different email formats

2. Improving transaction categorization:
   - Add machine learning models to categorize transactions
   - Use merchant name matching for better categorization
   - Implement custom rules for specific transaction types

3. Adding more transaction metadata:
   - Extract location information if available
   - Parse additional fields from email content
   - Add transaction status tracking

4. Error handling improvements:
   - Add retry logic for Gmail API failures
   - Implement better email parsing fallbacks
   - Add validation for parsed transaction data

5. Performance optimizations:
   - Implement email caching to avoid re-parsing
   - Add batch processing for large email sets
   - Consider using Gmail push notifications for real-time updates
"""
