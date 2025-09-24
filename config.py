"""
Configuration module for personal finance tracking system.
Loads environment variables and provides configuration constants.
"""

import os
from dotenv import load_dotenv
from typing import Dict, List

# Load environment variables from .env file
load_dotenv()

class Config:
    """Configuration class for the personal finance system."""

    # Teller API Configuration
    TELLER_ACCESS_TOKEN = os.getenv('TELLER_ACCESS_TOKEN')
    TELLER_ENVIRONMENT = os.getenv('TELLER_ENVIRONMENT', 'sandbox')

    # Google API Configuration
    GOOGLE_CREDENTIALS_FILE = os.getenv('GOOGLE_CREDENTIALS_FILE')
    GOOGLE_SHEET_ID = os.getenv('GOOGLE_SHEET_ID')

    # Gmail API Configuration
    GMAIL_QUERY = os.getenv('GMAIL_QUERY', 'from:venmo@venmo.com OR from:payments@venmo.com')

    # Bank Account IDs (from Teller API)
    BANK_ACCOUNTS = {
        'capital_one': os.getenv('CAPITAL_ONE_ACCOUNT_ID'),
        'chase': os.getenv('CHASE_ACCOUNT_ID'),
        'usc_credit_union': os.getenv('USC_CREDIT_UNION_ACCOUNT_ID')
    }

    # Scheduling Configuration
    FETCH_INTERVAL_HOURS = int(os.getenv('FETCH_INTERVAL_HOURS', '24'))
    VENMO_CHECK_INTERVAL_HOURS = int(os.getenv('VENMO_CHECK_INTERVAL_HOURS', '6'))

    # Logging Configuration
    LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
    LOG_FILE = os.getenv('LOG_FILE', 'personal_finance.log')

    # Google Sheets Configuration
    SHEET_TABS = {
        'bank_transactions': 'Bank Transactions',
        'venmo_transactions': 'Venmo Transactions',
        'reimbursements': 'Reimbursements',
        'linked_expenses': 'Linked Expenses'
    }

    @classmethod
    def validate_config(cls) -> bool:
        """Validate that all required configuration is present."""
        required_vars = [
            'TELLER_ACCESS_TOKEN',
            'GOOGLE_CREDENTIALS_FILE',
            'GOOGLE_SHEET_ID'
        ]

        missing_vars = []
        for var in required_vars:
            if not getattr(cls, var):
                missing_vars.append(var)

        if missing_vars:
            print(f"Missing required environment variables: {', '.join(missing_vars)}")
            return False

        return True

# Global config instance
config = Config()
