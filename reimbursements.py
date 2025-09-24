"""
Reimbursement linking module for associating expenses with reimbursements.
Matches Venmo reimbursements with bank transactions and tracks associated costs.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
import structlog
from difflib import SequenceMatcher
import re

logger = structlog.get_logger(__name__)

class ReimbursementLinker:
    """Main class for linking reimbursements with expenses."""

    def __init__(self):
        """Initialize the reimbursement linker."""
        self.similarity_threshold = 0.6  # Minimum similarity score for matching
        self.date_tolerance_days = 7  # Days to look back for matching expenses
        self.max_amount_difference = 0.01  # Maximum difference in amounts for exact matches

    def link_reimbursements(self, transactions_df: pd.DataFrame,
                           reimbursements_df: pd.DataFrame) -> pd.DataFrame:
        """
        Link reimbursements with their corresponding expenses.

        Args:
            transactions_df: DataFrame with bank transactions
            reimbursements_df: DataFrame with Venmo reimbursements

        Returns:
            DataFrame with linked expenses and reimbursements
        """
        logger.info("Starting reimbursement linking process")

        if transactions_df.empty or reimbursements_df.empty:
            logger.warning("Empty DataFrames provided for linking")
            return pd.DataFrame()

        # Prepare data for linking
        expenses = self._prepare_expenses(transactions_df)
        reimbursements = self._prepare_reimbursements(reimbursements_df)

        # Perform linking
        linked_data = []
        used_reimbursements = set()

        for _, expense in expenses.iterrows():
            best_match = self._find_best_reimbursement_match(
                expense, reimbursements, used_reimbursements
            )

            if best_match is not None:
                linked_entry = self._create_linked_entry(expense, best_match)
                linked_data.append(linked_entry)
                used_reimbursements.add(best_match['id'])
                logger.debug("Linked expense with reimbursement",
                           expense_id=expense['id'],
                           reimbursement_id=best_match['id'])
            else:
                # Add expense without reimbursement
                linked_entry = self._create_linked_entry(expense, None)
                linked_data.append(linked_entry)

        # Add unmatched reimbursements
        for _, reimbursement in reimbursements.iterrows():
            if reimbursement['id'] not in used_reimbursements:
                linked_entry = self._create_linked_entry(None, reimbursement)
                linked_data.append(linked_entry)

        result_df = pd.DataFrame(linked_data)

        logger.info("Completed reimbursement linking",
                   total_linked=len(result_df),
                   matched_pairs=len([x for x in linked_data if x['expense_id'] and x['reimbursement_id']]))

        return result_df

    def _prepare_expenses(self, transactions_df: pd.DataFrame) -> pd.DataFrame:
        """
        Prepare bank transactions for reimbursement linking.

        Args:
            transactions_df: Raw bank transactions DataFrame

        Returns:
            Prepared expenses DataFrame
        """
        # Filter for expenses (negative amounts)
        expenses = transactions_df[transactions_df['amount'] < 0].copy()

        if expenses.empty:
            return pd.DataFrame()

        # Convert date to datetime if needed
        if 'date' in expenses.columns:
            expenses['date'] = pd.to_datetime(expenses['date'])

        # Create searchable text for matching
        expenses['search_text'] = expenses.apply(
            lambda row: self._create_search_text(
                row.get('description', ''),
                row.get('merchant', ''),
                row.get('category', '')
            ), axis=1
        )

        # Add expense-specific fields
        expenses['expense_amount'] = abs(expenses['amount'])  # Make positive
        expenses['is_expense'] = True

        return expenses

    def _prepare_reimbursements(self, reimbursements_df: pd.DataFrame) -> pd.DataFrame:
        """
        Prepare Venmo reimbursements for linking.

        Args:
            reimbursements_df: Raw Venmo transactions DataFrame

        Returns:
            Prepared reimbursements DataFrame
        """
        # Filter for reimbursements (money received)
        reimbursements = reimbursements_df[
            (reimbursements_df['type'] == 'payment_received') &
            (reimbursements_df['is_reimbursement'] == True)
        ].copy()

        if reimbursements.empty:
            return pd.DataFrame()

        # Convert date to datetime if needed
        if 'date' in reimbursements.columns:
            reimbursements['date'] = pd.to_datetime(reimbursements['date'])

        # Create searchable text for matching
        reimbursements['search_text'] = reimbursements.apply(
            lambda row: self._create_search_text(
                row.get('description', ''),
                row.get('counterparty', ''),
                ''
            ), axis=1
        )

        # Add reimbursement-specific fields
        reimbursements['reimbursement_amount'] = reimbursements['amount']
        reimbursements['is_reimbursement'] = True

        return reimbursements

    def _create_search_text(self, description: str, merchant: str, category: str) -> str:
        """
        Create searchable text from transaction fields.

        Args:
            description: Transaction description
            merchant: Merchant name
            category: Transaction category

        Returns:
            Combined searchable text
        """
        text_parts = []

        if description:
            text_parts.append(str(description).lower())
        if merchant:
            text_parts.append(str(merchant).lower())
        if category:
            text_parts.append(str(category).lower())

        return ' '.join(text_parts)

    def _find_best_reimbursement_match(self, expense: pd.Series,
                                     reimbursements: pd.DataFrame,
                                     used_reimbursements: set) -> Optional[pd.Series]:
        """
        Find the best matching reimbursement for an expense.

        Args:
            expense: Expense row
            reimbursements: DataFrame of reimbursements
            used_reimbursements: Set of already used reimbursement IDs

        Returns:
            Best matching reimbursement or None
        """
        # Filter out used reimbursements
        available_reimbursements = reimbursements[
            ~reimbursements['id'].isin(used_reimbursements)
        ]

        if available_reimbursements.empty:
            return None

        # Filter by date range
        expense_date = expense['date']
        date_threshold = expense_date - timedelta(days=self.date_tolerance_days)

        date_filtered = available_reimbursements[
            available_reimbursements['date'] >= date_threshold
        ]

        if date_filtered.empty:
            return None

        best_match = None
        best_score = 0

        for _, reimbursement in date_filtered.iterrows():
            score = self._calculate_match_score(expense, reimbursement)

            if score > best_score and score >= self.similarity_threshold:
                best_score = score
                best_match = reimbursement

        return best_match

    def _calculate_match_score(self, expense: pd.Series,
                             reimbursement: pd.Series) -> float:
        """
        Calculate matching score between expense and reimbursement.

        Args:
            expense: Expense row
            reimbursement: Reimbursement row

        Returns:
            Match score between 0 and 1
        """
        score = 0.0

        # Amount matching (40% weight)
        amount_score = self._calculate_amount_score(
            expense['expense_amount'], reimbursement['reimbursement_amount']
        )
        score += amount_score * 0.4

        # Text similarity (30% weight)
        text_score = self._calculate_text_similarity(
            expense['search_text'], reimbursement['search_text']
        )
        score += text_score * 0.3

        # Date proximity (20% weight)
        date_score = self._calculate_date_score(
            expense['date'], reimbursement['date']
        )
        score += date_score * 0.2

        # Counterparty matching (10% weight)
        counterparty_score = self._calculate_counterparty_score(
            expense, reimbursement
        )
        score += counterparty_score * 0.1

        return score

    def _calculate_amount_score(self, expense_amount: float,
                              reimbursement_amount: float) -> float:
        """
        Calculate amount matching score.

        Args:
            expense_amount: Expense amount
            reimbursement_amount: Reimbursement amount

        Returns:
            Score between 0 and 1
        """
        if expense_amount == 0 or reimbursement_amount == 0:
            return 0.0

        # Exact match
        if abs(expense_amount - reimbursement_amount) <= self.max_amount_difference:
            return 1.0

        # Partial match (e.g., reimbursement covers part of expense)
        if reimbursement_amount <= expense_amount:
            ratio = reimbursement_amount / expense_amount
            return ratio * 0.8  # Slightly lower score for partial matches

        # Over-reimbursement (e.g., includes tip or additional costs)
        if reimbursement_amount > expense_amount:
            ratio = expense_amount / reimbursement_amount
            return ratio * 0.9  # Slightly higher score for over-reimbursement

        return 0.0

    def _calculate_text_similarity(self, expense_text: str,
                                 reimbursement_text: str) -> float:
        """
        Calculate text similarity between expense and reimbursement.

        Args:
            expense_text: Expense search text
            reimbursement_text: Reimbursement search text

        Returns:
            Similarity score between 0 and 1
        """
        if not expense_text or not reimbursement_text:
            return 0.0

        # Use SequenceMatcher for text similarity
        similarity = SequenceMatcher(None, expense_text, reimbursement_text).ratio()

        # Boost score for exact keyword matches
        expense_words = set(expense_text.split())
        reimbursement_words = set(reimbursement_text.split())

        if expense_words and reimbursement_words:
            common_words = expense_words.intersection(reimbursement_words)
            word_boost = len(common_words) / max(len(expense_words), len(reimbursement_words))
            similarity = max(similarity, word_boost * 0.8)

        return similarity

    def _calculate_date_score(self, expense_date: datetime,
                            reimbursement_date: datetime) -> float:
        """
        Calculate date proximity score.

        Args:
            expense_date: Expense date
            reimbursement_date: Reimbursement date

        Returns:
            Score between 0 and 1
        """
        if expense_date is None or reimbursement_date is None:
            return 0.0

        # Reimbursement should be after expense
        if reimbursement_date < expense_date:
            return 0.0

        days_diff = (reimbursement_date - expense_date).days

        # Score decreases with time difference
        if days_diff == 0:
            return 1.0
        elif days_diff <= 1:
            return 0.9
        elif days_diff <= 3:
            return 0.7
        elif days_diff <= 7:
            return 0.5
        else:
            return 0.2

    def _calculate_counterparty_score(self, expense: pd.Series,
                                    reimbursement: pd.Series) -> float:
        """
        Calculate counterparty matching score.

        Args:
            expense: Expense row
            reimbursement: Reimbursement row

        Returns:
            Score between 0 and 1
        """
        # This is a placeholder for more sophisticated counterparty matching
        # In a real implementation, you might:
        # - Match against known contact lists
        # - Use fuzzy string matching for names
        # - Consider transaction patterns

        return 0.5  # Default neutral score

    def _create_linked_entry(self, expense: Optional[pd.Series],
                           reimbursement: Optional[pd.Series]) -> Dict[str, Any]:
        """
        Create a linked entry combining expense and reimbursement data.

        Args:
            expense: Expense row (can be None)
            reimbursement: Reimbursement row (can be None)

        Returns:
            Dictionary with linked entry data
        """
        entry = {
            'expense_id': expense['id'] if expense is not None else None,
            'reimbursement_id': reimbursement['id'] if reimbursement is not None else None,
            'expense_date': expense['date'] if expense is not None else None,
            'reimbursement_date': reimbursement['date'] if reimbursement is not None else None,
            'expense_amount': expense['expense_amount'] if expense is not None else None,
            'reimbursement_amount': reimbursement['reimbursement_amount'] if reimbursement is not None else None,
            'expense_description': expense.get('description', '') if expense is not None else '',
            'reimbursement_description': reimbursement.get('description', '') if reimbursement is not None else '',
            'expense_merchant': expense.get('merchant', '') if expense is not None else '',
            'reimbursement_counterparty': reimbursement.get('counterparty', '') if reimbursement is not None else '',
            'expense_account': expense.get('account_name', '') if expense is not None else '',
            'is_linked': expense is not None and reimbursement is not None,
            'net_amount': None,
            'reimbursement_status': 'unlinked'
        }

        # Calculate net amount if both expense and reimbursement exist
        if entry['is_linked']:
            entry['net_amount'] = entry['expense_amount'] - entry['reimbursement_amount']
            entry['reimbursement_status'] = 'linked'
        elif expense is not None:
            entry['reimbursement_status'] = 'pending'
        elif reimbursement is not None:
            entry['reimbursement_status'] = 'unmatched'

        return entry

    def analyze_reimbursement_patterns(self, linked_df: pd.DataFrame) -> Dict[str, Any]:
        """
        Analyze reimbursement patterns and generate insights.

        Args:
            linked_df: DataFrame with linked expenses and reimbursements

        Returns:
            Dictionary with analysis results
        """
        if linked_df.empty:
            return {}

        analysis = {
            'total_expenses': len(linked_df[linked_df['expense_id'].notna()]),
            'total_reimbursements': len(linked_df[linked_df['reimbursement_id'].notna()]),
            'linked_pairs': len(linked_df[linked_df['is_linked']]),
            'pending_reimbursements': len(linked_df[linked_df['reimbursement_status'] == 'pending']),
            'unmatched_reimbursements': len(linked_df[linked_df['reimbursement_status'] == 'unmatched']),
        }

        # Calculate amounts
        if 'expense_amount' in linked_df.columns:
            analysis['total_expense_amount'] = linked_df['expense_amount'].sum()

        if 'reimbursement_amount' in linked_df.columns:
            analysis['total_reimbursement_amount'] = linked_df['reimbursement_amount'].sum()

        if 'net_amount' in linked_df.columns:
            analysis['total_net_amount'] = linked_df['net_amount'].sum()

        # Calculate linking rate
        if analysis['total_expenses'] > 0:
            analysis['linking_rate'] = analysis['linked_pairs'] / analysis['total_expenses']

        # Top counterparties
        if 'reimbursement_counterparty' in linked_df.columns:
            counterparty_counts = linked_df['reimbursement_counterparty'].value_counts().head(10)
            analysis['top_counterparties'] = counterparty_counts.to_dict()

        return analysis

# Convenience functions for easy importing
def link_reimbursements(transactions_df: pd.DataFrame,
                       reimbursements_df: pd.DataFrame) -> pd.DataFrame:
    """
    Convenience function to link reimbursements with expenses.

    Args:
        transactions_df: DataFrame with bank transactions
        reimbursements_df: DataFrame with Venmo reimbursements

    Returns:
        DataFrame with linked expenses and reimbursements
    """
    linker = ReimbursementLinker()
    return linker.link_reimbursements(transactions_df, reimbursements_df)

# Example usage and extensibility notes
"""
Extensibility Notes:

1. Improving matching algorithms:
   - Add machine learning models for better matching
   - Implement fuzzy string matching for merchant names
   - Use transaction categorization for better matching

2. Adding more matching criteria:
   - Location-based matching (if available)
   - Time-of-day patterns
   - Transaction frequency patterns
   - Merchant category matching

3. Manual matching interface:
   - Create a web interface for manual matching
   - Add confidence scores for automatic matches
   - Implement user feedback for improving algorithms

4. Advanced analytics:
   - Track reimbursement trends over time
   - Identify patterns in reimbursement delays
   - Calculate average reimbursement times
   - Generate reimbursement reports

5. Integration with other systems:
   - Connect with expense management tools
   - Integrate with accounting software
   - Add support for other payment apps
   - Implement receipt matching
"""
