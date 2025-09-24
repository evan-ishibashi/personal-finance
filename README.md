# Personal Finance Tracking System

A comprehensive, automated personal finance tracking system that aggregates transactions from multiple sources (banks and Venmo) and stores them in Google Sheets for analysis, pivot tables, and visualization. The system automatically links reimbursements with specific expenses and provides detailed financial insights.

## Features

- **Multi-Source Integration**: Fetches transactions from multiple banks via Teller API
- **Venmo Integration**: Parses Venmo transactions from Gmail emails
- **Google Sheets Storage**: Automatically syncs data to Google Sheets with organized tabs
- **Reimbursement Linking**: Intelligently matches reimbursements with expenses
- **Automated Scheduling**: Runs on configurable schedules for hands-off operation
- **Extensible Design**: Easy to add new banks, payment apps, and features
- **Comprehensive Logging**: Detailed logging for monitoring and debugging

## System Architecture

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   Bank APIs     │    │   Gmail API     │    │  Google Sheets  │
│  (Teller API)   │    │  (Venmo Emails) │    │      API        │
└─────────┬───────┘    └─────────┬───────┘    └─────────┬───────┘
          │                      │                      │
          ▼                      ▼                      ▼
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   banks.py      │    │   venmo.py      │    │   sheets.py     │
│                 │    │                 │    │                 │
└─────────┬───────┘    └─────────┬───────┘    └─────────┬───────┘
          │                      │                      │
          └──────────────────────┼──────────────────────┘
                                 ▼
                    ┌─────────────────┐
                    │  reimbursements │
                    │      .py        │
                    └─────────┬───────┘
                              │
                              ▼
                    ┌─────────────────┐
                    │    main.py      │
                    │  (Orchestrator) │
                    └─────────────────┘
```

## Quick Start

### 1. Installation

```bash
# Clone or download the project
cd personal-finance

# Install dependencies
pip install -r requirements.txt

# Run setup
python setup.py
```

### 2. Configuration

Edit the `.env` file created by setup:

```bash
# Teller API Configuration
TELLER_ACCESS_TOKEN=your_teller_access_token_here
TELLER_ENVIRONMENT=sandbox  # or production

# Google API Configuration
GOOGLE_CREDENTIALS_FILE=path/to/your/credentials.json
GOOGLE_SHEET_ID=your_google_sheet_id_here

# Bank Account IDs (from Teller API)
CAPITAL_ONE_ACCOUNT_ID=your_capital_one_account_id
CHASE_ACCOUNT_ID=your_chase_account_id
USC_CREDIT_UNION_ACCOUNT_ID=your_usc_credit_union_account_id
```

### 3. API Setup

#### Google APIs Setup
1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create a new project or select existing one
3. Enable the following APIs:
   - Google Sheets API
   - Gmail API
4. Create credentials (OAuth 2.0 Client ID)
5. Download the credentials JSON file
6. Update `GOOGLE_CREDENTIALS_FILE` in `.env`

#### Teller API Setup
1. Go to [Teller API](https://teller.io/)
2. Sign up for an account
3. Get your access token from the dashboard
4. Update `TELLER_ACCESS_TOKEN` in `.env`
5. Get your account IDs from the Teller API

### 4. Google Sheet Setup

1. Create a new Google Sheet
2. Copy the Sheet ID from the URL
3. Update `GOOGLE_SHEET_ID` in `.env`
4. The system will automatically create the required tabs

### 5. Run the System

```bash
# Run a full synchronization
python main.py --mode sync --type full

# Run only bank transactions
python main.py --mode sync --type bank

# Run only Venmo transactions
python main.py --mode sync --type venmo

# Run only reimbursement linking
python main.py --mode sync --type link

# Start automated scheduling
python main.py --mode schedule

# Check system status
python main.py --mode status
```

## Google Sheets Structure

The system creates and maintains the following tabs in your Google Sheet:

### 1. Bank Transactions
- Date, Amount, Description, Merchant, Type, Status
- Account Name, Category, Subcategory, Source, Fetched At

### 2. Venmo Transactions
- Date, Amount, Description, Counterparty, Type
- Is Reimbursement, Subject, Email Date, Source, Fetched At

### 3. Reimbursements
- Date, Amount, Description, Counterparty, Type
- Is Reimbursement, Source, Fetched At

### 4. Linked Expenses
- Expense ID, Reimbursement ID, Expense Date, Reimbursement Date
- Expense Amount, Reimbursement Amount, Expense Description
- Reimbursement Description, Expense Merchant, Reimbursement Counterparty
- Expense Account, Is Linked, Net Amount, Reimbursement Status

### 5. Summary
- Transaction counts, monthly spending, system statistics

## Scheduling

The system includes automated scheduling with the following defaults:

- **Full Sync**: Daily at 6:00 AM
- **Bank Sync**: Every 6 hours
- **Venmo Sync**: Every 3 hours
- **Reimbursement Linking**: Every 12 hours

You can customize these schedules by modifying the `setup_scheduling()` method in `main.py`.

## Reimbursement Linking Algorithm

The system uses a sophisticated algorithm to match reimbursements with expenses:

1. **Amount Matching** (40% weight): Exact or partial amount matches
2. **Text Similarity** (30% weight): Description and merchant name matching
3. **Date Proximity** (20% weight): Reimbursements should occur after expenses
4. **Counterparty Matching** (10% weight): Person/entity matching

The algorithm looks for reimbursements within 7 days of the expense and requires a minimum similarity score of 0.6.

## Extensibility

### Adding New Banks
1. Add new account IDs to `config.BANK_ACCOUNTS`
2. Update `_get_account_name()` method in `banks.py`
3. No other changes needed - Teller API handles different banks uniformly

### Adding New Payment Apps
1. Create a new parser class similar to `VenmoTransactionParser`
2. Add email search queries to config
3. Update the orchestrator to include the new parser

### Custom Categorization
1. Extend `_standardize_transaction()` in `banks.py`
2. Add category mapping based on merchant names
3. Consider integrating with services like Plaid's categorization

### Additional Google Sheet Features
1. Add conditional formatting for transaction types
2. Implement data validation rules
3. Add charts and pivot tables programmatically

## File Structure

```
personal-finance/
├── main.py                 # Main orchestrator and scheduler
├── config.py              # Configuration management
├── banks.py               # Bank transaction fetching (Teller API)
├── venmo.py               # Venmo transaction parsing (Gmail API)
├── sheets.py              # Google Sheets integration
├── reimbursements.py      # Reimbursement linking logic
├── setup.py               # Initial setup and configuration
├── requirements.txt       # Python dependencies
├── .env                   # Environment variables (created by setup)
├── .gitignore            # Git ignore rules
├── README.md             # This file
└── google_sheet_template.json  # Sheet structure template
```

## Logging

The system uses structured logging with JSON format. Logs include:

- Transaction fetch summaries
- Error details with stack traces
- Performance metrics
- Reimbursement linking results

Logs are written to `personal_finance.log` by default.

## Error Handling

The system includes comprehensive error handling:

- API failures with retry logic
- Data validation and sanitization
- Graceful degradation when services are unavailable
- Detailed error logging for debugging

## Security Considerations

- API credentials are stored in environment variables
- Google OAuth tokens are automatically refreshed
- Sensitive data is not logged
- All API communications use HTTPS

## Troubleshooting

### Common Issues

1. **Authentication Errors**
   - Verify API credentials in `.env`
   - Check Google API permissions
   - Ensure Teller API token is valid

2. **No Transactions Found**
   - Check date ranges in incremental fetching
   - Verify account IDs are correct
   - Check Gmail search query for Venmo emails

3. **Sheet Permission Errors**
   - Ensure Google Sheet is shared with the service account
   - Check Google Sheets API is enabled
   - Verify sheet ID is correct

4. **Reimbursement Linking Issues**
   - Adjust similarity threshold in `reimbursements.py`
   - Check date tolerance settings
   - Review transaction descriptions for matching

### Debug Mode

Enable debug logging by setting `LOG_LEVEL=DEBUG` in `.env`.

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Support

For issues and questions:
1. Check the troubleshooting section
2. Review the logs for error details
3. Open an issue with detailed information

## Roadmap

- [ ] Web interface for manual matching
- [ ] Machine learning for better categorization
- [ ] Support for additional payment apps (PayPal, Zelle)
- [ ] Receipt matching and OCR
- [ ] Budget tracking and alerts
- [ ] Tax reporting features
- [ ] Mobile app companion
