"""Financial reliability calculator"""
from decimal import Decimal
from typing import List

from ..entities import InteractionEvent
from .base import ReputationCalculator


class FinancialReliabilityCalculator(ReputationCalculator):
    """Financial reliability calculation - Based on payment success rate (Bayesian smoothing)"""

    def calculate(self, interactions: List[InteractionEvent]) -> Decimal:
        """Calculate financial reliability score"""
        # Filter financial-related events
        financial_events = [
            event for event in interactions
            if event.event_type in ['payment', 'refund', 'claim']
        ]
        
        if not financial_events:
            return Decimal('0.5')  # Default score
            
        # Calculate success rate and total value
        success_count = sum(1 for event in financial_events if event.success)
        total_value = sum(event.value for event in financial_events if event.value > 0)
        
        # Bayesian smoothing to avoid small sample issues
        alpha = 2  # Prior success count
        beta = 2   # Prior failure count
        
        success_rate = (success_count + alpha) / (len(financial_events) + alpha + beta)
        
        # Value weight adjustment (higher value transactions are more reliable)
        value_factor = min(total_value / 1000, 1.0)  # Assuming 1000 as high-value threshold
        
        final_score = success_rate * (0.7 + 0.3 * value_factor)
        
        return Decimal(str(final_score))

    def get_dimension_name(self) -> str:
        return "financial_reliability"