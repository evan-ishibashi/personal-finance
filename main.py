"""
Main orchestrator for the personal finance tracking system.
Coordinates fetching, processing, and storing of transaction data.
"""

import schedule
import time
import structlog
from datetime import datetime, timedelta
from typing import Dict, List, Any
import pandas as pd
import traceback

# Import our modules
from config import config
from banks import BankTransactionFetcher
from venmo import VenmoTransactionParser
from sheets import TransactionSheetManager
from reimbursements import ReimbursementLinker

# Configure logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer()
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger(__name__)

class PersonalFinanceOrchestrator:
    """Main orchestrator class for the personal finance system."""

    def __init__(self):
        """Initialize the orchestrator."""
        self.bank_fetcher = BankTransactionFetcher()
        self.venmo_parser = VenmoTransactionParser()
        self.sheet_manager = TransactionSheetManager(config.GOOGLE_SHEET_ID)
        self.reimbursement_linker = ReimbursementLinker()

        # Statistics tracking
        self.stats = {
            'last_run': None,
            'total_bank_transactions': 0,
            'total_venmo_transactions': 0,
            'total_linked_pairs': 0,
            'errors': []
        }

    def run_full_sync(self) -> Dict[str, Any]:
        """
        Run a complete synchronization of all data sources.

        Returns:
            Dictionary with sync results and statistics
        """
        logger.info("Starting full synchronization")
        start_time = datetime.now()

        results = {
            'start_time': start_time.isoformat(),
            'bank_transactions': [],
            'venmo_transactions': [],
            'linked_expenses': [],
            'errors': [],
            'success': True
        }

        try:
            # Step 1: Fetch bank transactions
            logger.info("Fetching bank transactions")
            bank_transactions = self.bank_fetcher.fetch_all_bank_transactions(incremental=True)
            results['bank_transactions'] = bank_transactions

            if bank_transactions:
                self.sheet_manager.update_bank_transactions(bank_transactions)
                logger.info("Updated bank transactions in sheet", count=len(bank_transactions))

            # Step 2: Parse Venmo transactions
            logger.info("Parsing Venmo transactions")
            venmo_transactions = self.venmo_parser.parse_venmo_emails(incremental=True)
            results['venmo_transactions'] = venmo_transactions

            if venmo_transactions:
                self.sheet_manager.update_venmo_transactions(venmo_transactions)
                logger.info("Updated Venmo transactions in sheet", count=len(venmo_transactions))

            # Step 3: Link reimbursements
            if bank_transactions and venmo_transactions:
                logger.info("Linking reimbursements with expenses")

                # Convert to DataFrames
                bank_df = self.bank_fetcher.get_transactions_dataframe(bank_transactions)
                venmo_df = self.venmo_parser.get_transactions_dataframe(venmo_transactions)

                # Link reimbursements
                linked_df = self.reimbursement_linker.link_reimbursements(bank_df, venmo_df)

                if not linked_df.empty:
                    # Convert back to list of dicts for sheet storage
                    linked_expenses = linked_df.to_dict('records')
                    results['linked_expenses'] = linked_expenses

                    self.sheet_manager.update_linked_expenses(linked_expenses)
                    logger.info("Updated linked expenses in sheet", count=len(linked_expenses))

            # Step 4: Update summary
            self.sheet_manager.create_summary_tab()

            # Update statistics
            self.stats['last_run'] = start_time
            self.stats['total_bank_transactions'] += len(bank_transactions)
            self.stats['total_venmo_transactions'] += len(venmo_transactions)
            self.stats['total_linked_pairs'] += len([x for x in results['linked_expenses'] if x['is_linked']])

            end_time = datetime.now()
            results['end_time'] = end_time.isoformat()
            results['duration_seconds'] = (end_time - start_time).total_seconds()

            logger.info("Full synchronization completed successfully",
                       duration=results['duration_seconds'],
                       bank_transactions=len(bank_transactions),
                       venmo_transactions=len(venmo_transactions),
                       linked_pairs=len([x for x in results['linked_expenses'] if x['is_linked']]))

        except Exception as e:
            error_msg = f"Error during full sync: {str(e)}"
            logger.error("Full synchronization failed", error=error_msg, traceback=traceback.format_exc())
            results['errors'].append(error_msg)
            results['success'] = False
            self.stats['errors'].append({
                'timestamp': datetime.now().isoformat(),
                'error': error_msg,
                'type': 'full_sync'
            })

        return results

    def run_bank_sync(self) -> Dict[str, Any]:
        """
        Run synchronization for bank transactions only.

        Returns:
            Dictionary with sync results
        """
        logger.info("Starting bank transaction synchronization")
        start_time = datetime.now()

        results = {
            'start_time': start_time.isoformat(),
            'transactions': [],
            'success': True,
            'errors': []
        }

        try:
            bank_transactions = self.bank_fetcher.fetch_all_bank_transactions(incremental=True)
            results['transactions'] = bank_transactions

            if bank_transactions:
                self.sheet_manager.update_bank_transactions(bank_transactions)
                logger.info("Bank sync completed", count=len(bank_transactions))
            else:
                logger.info("No new bank transactions found")

            end_time = datetime.now()
            results['end_time'] = end_time.isoformat()
            results['duration_seconds'] = (end_time - start_time).total_seconds()

        except Exception as e:
            error_msg = f"Error during bank sync: {str(e)}"
            logger.error("Bank synchronization failed", error=error_msg)
            results['errors'].append(error_msg)
            results['success'] = False

        return results

    def run_venmo_sync(self) -> Dict[str, Any]:
        """
        Run synchronization for Venmo transactions only.

        Returns:
            Dictionary with sync results
        """
        logger.info("Starting Venmo transaction synchronization")
        start_time = datetime.now()

        results = {
            'start_time': start_time.isoformat(),
            'transactions': [],
            'success': True,
            'errors': []
        }

        try:
            venmo_transactions = self.venmo_parser.parse_venmo_emails(incremental=True)
            results['transactions'] = venmo_transactions

            if venmo_transactions:
                self.sheet_manager.update_venmo_transactions(venmo_transactions)
                logger.info("Venmo sync completed", count=len(venmo_transactions))
            else:
                logger.info("No new Venmo transactions found")

            end_time = datetime.now()
            results['end_time'] = end_time.isoformat()
            results['duration_seconds'] = (end_time - start_time).total_seconds()

        except Exception as e:
            error_msg = f"Error during Venmo sync: {str(e)}"
            logger.error("Venmo synchronization failed", error=error_msg)
            results['errors'].append(error_msg)
            results['success'] = False

        return results

    def run_reimbursement_linking(self) -> Dict[str, Any]:
        """
        Run reimbursement linking process.

        Returns:
            Dictionary with linking results
        """
        logger.info("Starting reimbursement linking")
        start_time = datetime.now()

        results = {
            'start_time': start_time.isoformat(),
            'linked_expenses': [],
            'success': True,
            'errors': []
        }

        try:
            # Get existing data from sheets
            all_data = self.sheet_manager.get_all_transactions()
            bank_df = all_data.get('bank_transactions', pd.DataFrame())
            venmo_df = all_data.get('venmo_transactions', pd.DataFrame())

            if bank_df.empty or venmo_df.empty:
                logger.warning("Insufficient data for reimbursement linking")
                return results

            # Link reimbursements
            linked_df = self.reimbursement_linker.link_reimbursements(bank_df, venmo_df)

            if not linked_df.empty:
                linked_expenses = linked_df.to_dict('records')
                results['linked_expenses'] = linked_expenses

                self.sheet_manager.update_linked_expenses(linked_expenses)
                logger.info("Reimbursement linking completed", count=len(linked_expenses))
            else:
                logger.info("No linked expenses found")

            end_time = datetime.now()
            results['end_time'] = end_time.isoformat()
            results['duration_seconds'] = (end_time - start_time).total_seconds()

        except Exception as e:
            error_msg = f"Error during reimbursement linking: {str(e)}"
            logger.error("Reimbursement linking failed", error=error_msg)
            results['errors'].append(error_msg)
            results['success'] = False

        return results

    def get_system_status(self) -> Dict[str, Any]:
        """
        Get current system status and statistics.

        Returns:
            Dictionary with system status
        """
        status = {
            'timestamp': datetime.now().isoformat(),
            'stats': self.stats.copy(),
            'config_valid': config.validate_config(),
            'last_errors': self.stats['errors'][-5:] if self.stats['errors'] else []
        }

        # Add sheet data counts
        try:
            all_data = self.sheet_manager.get_all_transactions()
            status['sheet_counts'] = {
                tab_name: len(df) for tab_name, df in all_data.items()
            }
        except Exception as e:
            status['sheet_counts'] = {'error': str(e)}

        return status

    def setup_scheduling(self) -> None:
        """Set up automated scheduling for the system."""
        logger.info("Setting up automated scheduling")

        # Schedule full sync daily
        schedule.every().day.at("06:00").do(self._scheduled_full_sync)

        # Schedule bank sync every 6 hours
        schedule.every(6).hours.do(self._scheduled_bank_sync)

        # Schedule Venmo sync every 3 hours
        schedule.every(3).hours.do(self._scheduled_venmo_sync)

        # Schedule reimbursement linking every 12 hours
        schedule.every(12).hours.do(self._scheduled_reimbursement_linking)

        logger.info("Scheduling setup completed")

    def _scheduled_full_sync(self) -> None:
        """Wrapper for scheduled full sync."""
        try:
            self.run_full_sync()
        except Exception as e:
            logger.error("Scheduled full sync failed", error=str(e))

    def _scheduled_bank_sync(self) -> None:
        """Wrapper for scheduled bank sync."""
        try:
            self.run_bank_sync()
        except Exception as e:
            logger.error("Scheduled bank sync failed", error=str(e))

    def _scheduled_venmo_sync(self) -> None:
        """Wrapper for scheduled Venmo sync."""
        try:
            self.run_venmo_sync()
        except Exception as e:
            logger.error("Scheduled Venmo sync failed", error=str(e))

    def _scheduled_reimbursement_linking(self) -> None:
        """Wrapper for scheduled reimbursement linking."""
        try:
            self.run_reimbursement_linking()
        except Exception as e:
            logger.error("Scheduled reimbursement linking failed", error=str(e))

    def run_scheduler(self) -> None:
        """Run the scheduler continuously."""
        logger.info("Starting scheduler")

        while True:
            try:
                schedule.run_pending()
                time.sleep(60)  # Check every minute
            except KeyboardInterrupt:
                logger.info("Scheduler stopped by user")
                break
            except Exception as e:
                logger.error("Scheduler error", error=str(e))
                time.sleep(60)  # Wait before retrying

def main():
    """Main entry point for the application."""
    import argparse

    parser = argparse.ArgumentParser(description='Personal Finance Tracking System')
    parser.add_argument('--mode', choices=['sync', 'schedule', 'status'],
                       default='sync', help='Operation mode')
    parser.add_argument('--type', choices=['full', 'bank', 'venmo', 'link'],
                       default='full', help='Sync type (for sync mode)')

    args = parser.parse_args()

    # Validate configuration
    if not config.validate_config():
        logger.error("Configuration validation failed")
        return 1

    # Initialize orchestrator
    orchestrator = PersonalFinanceOrchestrator()

    try:
        if args.mode == 'sync':
            if args.type == 'full':
                result = orchestrator.run_full_sync()
            elif args.type == 'bank':
                result = orchestrator.run_bank_sync()
            elif args.type == 'venmo':
                result = orchestrator.run_venmo_sync()
            elif args.type == 'link':
                result = orchestrator.run_reimbursement_linking()

            if result['success']:
                logger.info("Sync completed successfully")
                return 0
            else:
                logger.error("Sync completed with errors")
                return 1

        elif args.mode == 'schedule':
            orchestrator.setup_scheduling()
            orchestrator.run_scheduler()

        elif args.mode == 'status':
            status = orchestrator.get_system_status()
            print(f"System Status: {status}")
            return 0

    except Exception as e:
        logger.error("Application error", error=str(e), traceback=traceback.format_exc())
        return 1

if __name__ == "__main__":
    exit(main())
