"""
Bank integration module for fetching transactions via Teller API.
Supports multiple banks: Capital One, Chase, USC Credit Union.
"""

import pandas as pd
import requests
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import structlog
from config import config

logger = structlog.get_logger(__name__)

class TellerAPIClient:
    """Client for interacting with Teller API."""

    def __init__(self, access_token: str, environment: str = 'sandbox'):
        """
        Initialize Teller API client.

        Args:
            access_token: Teller API access token
            environment: API environment ('sandbox' or 'production')
        """
        self.access_token = access_token
        self.environment = environment
        self.base_url = f"https://api.teller.io" if environment == 'production' else "https://sandbox.teller.io"
        self.headers = {
            'Authorization': f'Bearer {access_token}',
            'Content-Type': 'application/json'
        }

    def get_accounts(self) -> List[Dict[str, Any]]:
        """
        Fetch all accounts associated with the access token.

        Returns:
            List of account dictionaries
        """
        try:
            response = requests.get(
                f"{self.base_url}/accounts",
                headers=self.headers
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error("Failed to fetch accounts", error=str(e))
            raise

    def get_transactions(self, account_id: str, from_date: Optional[str] = None,
                        to_date: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Fetch transactions for a specific account.

        Args:
            account_id: Account identifier
            from_date: Start date in YYYY-MM-DD format (optional)
            to_date: End date in YYYY-MM-DD format (optional)

        Returns:
            List of transaction dictionaries
        """
        try:
            params = {}
            if from_date:
                params['from'] = from_date
            if to_date:
                params['to'] = to_date

            response = requests.get(
                f"{self.base_url}/accounts/{account_id}/transactions",
                headers=self.headers,
                params=params
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error("Failed to fetch transactions",
                        account_id=account_id, error=str(e))
            raise

class BankTransactionFetcher:
    """Main class for fetching and processing bank transactions."""

    def __init__(self):
        """Initialize the bank transaction fetcher."""
        self.client = TellerAPIClient(
            config.TELLER_ACCESS_TOKEN,
            config.TELLER_ENVIRONMENT
        )
        self.last_fetch_file = 'last_bank_fetch.txt'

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
            # If file doesn't exist or invalid date, return None
            # This will cause a full fetch (last 30 days)
            return None

    def save_last_fetch_date(self, date: datetime) -> None:
        """
        Save the last successful fetch date to file.

        Args:
            date: Date to save
        """
        with open(self.last_fetch_file, 'w') as f:
            f.write(date.isoformat())

    def fetch_bank_transactions(self, account_id: str,
                               incremental: bool = True) -> List[Dict[str, Any]]:
        """
        Fetch bank transactions for a specific account.

        Args:
            account_id: Bank account identifier
            incremental: If True, only fetch new transactions since last run

        Returns:
            List of standardized transaction dictionaries
        """
        logger.info("Fetching bank transactions", account_id=account_id)

        # Determine date range for fetching
        from_date = None
        if incremental:
            last_fetch = self.get_last_fetch_date()
            if last_fetch:
                from_date = last_fetch.strftime('%Y-%m-%d')
            else:
                # If no previous fetch, get last 30 days
                from_date = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')

        try:
            # Fetch raw transactions from Teller API
            raw_transactions = self.client.get_transactions(
                account_id, from_date=from_date
            )

            # Standardize transaction format
            standardized_transactions = []
            for tx in raw_transactions:
                standardized_tx = self._standardize_transaction(tx, account_id)
                standardized_transactions.append(standardized_tx)

            # Update last fetch date
            self.save_last_fetch_date(datetime.now())

            logger.info("Successfully fetched transactions",
                       account_id=account_id,
                       count=len(standardized_transactions))

            return standardized_transactions

        except Exception as e:
            logger.error("Failed to fetch bank transactions",
                        account_id=account_id, error=str(e))
            raise

    def _standardize_transaction(self, raw_transaction: Dict[str, Any],
                                account_id: str) -> Dict[str, Any]:
        """
        Standardize transaction format across different banks.

        Args:
            raw_transaction: Raw transaction from Teller API
            account_id: Account identifier

        Returns:
            Standardized transaction dictionary
        """
        return {
            'id': raw_transaction.get('id'),
            'date': raw_transaction.get('date'),
            'amount': float(raw_transaction.get('amount', 0)),
            'description': raw_transaction.get('description', ''),
            'merchant': raw_transaction.get('counterparty', {}).get('name', ''),
            'type': raw_transaction.get('type', ''),
            'status': raw_transaction.get('status', ''),
            'account_id': account_id,
            'account_name': self._get_account_name(account_id),
            'category': raw_transaction.get('category', ''),
            'subcategory': raw_transaction.get('subcategory', ''),
            'raw_data': raw_transaction,  # Keep original for debugging
            'source': 'bank',
            'fetched_at': datetime.now().isoformat()
        }

    def _get_account_name(self, account_id: str) -> str:
        """
        Get human-readable account name from account ID.

        Args:
            account_id: Account identifier

        Returns:
            Account name
        """
        # Map account IDs to names based on configuration
        account_mapping = {
            config.BANK_ACCOUNTS.get('capital_one'): 'Capital One',
            config.BANK_ACCOUNTS.get('chase'): 'Chase',
            config.BANK_ACCOUNTS.get('usc_credit_union'): 'USC Credit Union'
        }
        return account_mapping.get(account_id, f'Account {account_id}')

    def fetch_all_bank_transactions(self, incremental: bool = True) -> List[Dict[str, Any]]:
        """
        Fetch transactions from all configured bank accounts.

        Args:
            incremental: If True, only fetch new transactions since last run

        Returns:
            List of all standardized transactions
        """
        all_transactions = []

        for bank_name, account_id in config.BANK_ACCOUNTS.items():
            if account_id:  # Skip if account ID not configured
                try:
                    transactions = self.fetch_bank_transactions(
                        account_id, incremental=incremental
                    )
                    all_transactions.extend(transactions)
                except Exception as e:
                    logger.error("Failed to fetch transactions for bank",
                               bank=bank_name, error=str(e))
                    # Continue with other banks even if one fails
                    continue

        logger.info("Completed fetching all bank transactions",
                   total_count=len(all_transactions))

        return all_transactions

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
def fetch_bank_transactions(account_id: str) -> List[Dict[str, Any]]:
    """
    Convenience function to fetch bank transactions.

    Args:
        account_id: Bank account identifier

    Returns:
        List of standardized transaction dictionaries
    """
    fetcher = BankTransactionFetcher()
    return fetcher.fetch_bank_transactions(account_id)

def fetch_all_bank_transactions() -> List[Dict[str, Any]]:
    """
    Convenience function to fetch all bank transactions.

    Returns:
        List of all standardized transactions
    """
    fetcher = BankTransactionFetcher()
    return fetcher.fetch_all_bank_transactions()

# Example usage and extensibility notes
"""
Extensibility Notes:

1. Adding new banks:
   - Add new account IDs to config.BANK_ACCOUNTS
   - Update _get_account_name() method to include new bank names
   - No other changes needed - Teller API handles different banks uniformly

2. Adding transaction categorization:
   - Extend _standardize_transaction() to include custom categorization logic
   - Add category mapping based on merchant names or descriptions
   - Consider integrating with services like Plaid's categorization

3. Adding transaction filtering:
   - Add filtering methods to exclude certain transaction types
   - Implement date range filtering
   - Add merchant-based filtering

4. Error handling improvements:
   - Add retry logic for API failures
   - Implement exponential backoff
   - Add circuit breaker pattern for repeated failures

5. Performance optimizations:
   - Implement parallel fetching for multiple accounts
   - Add caching for account information
   - Consider pagination for large transaction sets
"""
