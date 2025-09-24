"""
Setup script for the personal finance tracking system.
Handles initial configuration and environment setup.
"""

import os
import json
import sys
from pathlib import Path
from typing import Dict, Any

def create_env_file() -> None:
    """Create a .env file with default configuration."""
    env_content = """# Teller API Configuration
TELLER_ACCESS_TOKEN=your_teller_access_token_here
TELLER_ENVIRONMENT=sandbox  # or production

# Google API Configuration
GOOGLE_CREDENTIALS_FILE=path/to/your/credentials.json
GOOGLE_SHEET_ID=your_google_sheet_id_here

# Gmail API Configuration
GMAIL_QUERY=from:venmo@venmo.com OR from:payments@venmo.com

# Bank Account IDs (from Teller API)
CAPITAL_ONE_ACCOUNT_ID=your_capital_one_account_id
CHASE_ACCOUNT_ID=your_chase_account_id
USC_CREDIT_UNION_ACCOUNT_ID=your_usc_credit_union_account_id

# Scheduling Configuration
FETCH_INTERVAL_HOURS=24
VENMO_CHECK_INTERVAL_HOURS=6

# Logging Configuration
LOG_LEVEL=INFO
LOG_FILE=personal_finance.log
"""

    env_file = Path('.env')
    if env_file.exists():
        print("⚠️  .env file already exists. Skipping creation.")
        return

    with open(env_file, 'w') as f:
        f.write(env_content)

    print("✅ Created .env file with default configuration")
    print("📝 Please edit .env file with your actual API keys and configuration")

def create_google_sheet_template() -> Dict[str, Any]:
    """Create a template for the Google Sheet structure."""
    template = {
        "sheets": [
            {
                "title": "Bank Transactions",
                "headers": [
                    "Date", "Amount", "Description", "Merchant", "Type", "Status",
                    "Account Name", "Category", "Subcategory", "Source", "Fetched At"
                ]
            },
            {
                "title": "Venmo Transactions",
                "headers": [
                    "Date", "Amount", "Description", "Counterparty", "Type",
                    "Is Reimbursement", "Subject", "Email Date", "Source", "Fetched At"
                ]
            },
            {
                "title": "Reimbursements",
                "headers": [
                    "Date", "Amount", "Description", "Counterparty", "Type",
                    "Is Reimbursement", "Source", "Fetched At"
                ]
            },
            {
                "title": "Linked Expenses",
                "headers": [
                    "Expense ID", "Reimbursement ID", "Expense Date", "Reimbursement Date",
                    "Expense Amount", "Reimbursement Amount", "Expense Description",
                    "Reimbursement Description", "Expense Merchant", "Reimbursement Counterparty",
                    "Expense Account", "Is Linked", "Net Amount", "Reimbursement Status"
                ]
            },
            {
                "title": "Summary",
                "headers": [
                    "Metric", "Value"
                ]
            }
        ]
    }

    template_file = Path('google_sheet_template.json')
    with open(template_file, 'w') as f:
        json.dump(template, f, indent=2)

    print("✅ Created Google Sheet template (google_sheet_template.json)")
    return template

def create_directories() -> None:
    """Create necessary directories for the application."""
    directories = [
        'logs',
        'data',
        'backups'
    ]

    for directory in directories:
        Path(directory).mkdir(exist_ok=True)
        print(f"✅ Created directory: {directory}")

def check_dependencies() -> bool:
    """Check if all required dependencies are installed."""
    required_packages = [
        'pandas', 'numpy', 'google-api-python-client', 'google-auth-oauthlib',
        'google-auth-httplib2', 'requests', 'beautifulsoup4', 'schedule',
        'python-dotenv', 'structlog'
    ]

    missing_packages = []

    for package in required_packages:
        try:
            __import__(package.replace('-', '_'))
        except ImportError:
            missing_packages.append(package)

    if missing_packages:
        print("❌ Missing required packages:")
        for package in missing_packages:
            print(f"   - {package}")
        print("\n💡 Install missing packages with:")
        print("   pip install -r requirements.txt")
        return False

    print("✅ All required dependencies are installed")
    return True

def setup_google_credentials() -> None:
    """Guide user through Google API credentials setup."""
    print("\n🔧 Google API Setup Instructions:")
    print("1. Go to Google Cloud Console (https://console.cloud.google.com/)")
    print("2. Create a new project or select existing one")
    print("3. Enable the following APIs:")
    print("   - Google Sheets API")
    print("   - Gmail API")
    print("4. Create credentials (OAuth 2.0 Client ID)")
    print("5. Download the credentials JSON file")
    print("6. Update GOOGLE_CREDENTIALS_FILE in .env with the path to your credentials file")
    print("7. Update GOOGLE_SHEET_ID in .env with your Google Sheet ID")

def setup_teller_api() -> None:
    """Guide user through Teller API setup."""
    print("\n🔧 Teller API Setup Instructions:")
    print("1. Go to Teller API (https://teller.io/)")
    print("2. Sign up for an account")
    print("3. Get your access token from the dashboard")
    print("4. Update TELLER_ACCESS_TOKEN in .env with your access token")
    print("5. Get your account IDs from the Teller API")
    print("6. Update the account ID variables in .env")

def main():
    """Main setup function."""
    print("🚀 Personal Finance Tracking System Setup")
    print("=" * 50)

    # Check dependencies
    if not check_dependencies():
        return 1

    # Create directories
    create_directories()

    # Create environment file
    create_env_file()

    # Create Google Sheet template
    create_google_sheet_template()

    # Provide setup instructions
    setup_google_credentials()
    setup_teller_api()

    print("\n✅ Setup completed!")
    print("\n📋 Next steps:")
    print("1. Edit .env file with your API keys and configuration")
    print("2. Set up your Google Sheet using the template")
    print("3. Run: python main.py --mode sync --type full")
    print("4. Or run: python main.py --mode schedule (for automated scheduling)")

    return 0

if __name__ == "__main__":
    exit(main())
