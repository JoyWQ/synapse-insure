"""Technical Trust Calculator"""
import math
from decimal import Decimal
from datetime import datetime
from typing import List

from ..entities import InteractionEvent
from .base import ReputationCalculator


class TechnicalTrustCalculator(ReputationCalculator):
    """Technical Trust Calculation - Based on protocol compliance (time-decay weighted average)"""

    def __init__(self, decay_factor: float = 0.95):
        self.decay_factor = decay_factor

    def calculate(self, interactions: List[InteractionEvent]) -> Decimal:
        """Calculate technical trust score"""
        handshake_events = [e for e in interactions if e.event_type == "handshake"]
        if not handshake_events:
            return Decimal('0.5')

        total_weight = Decimal('0')
        weighted_sum = Decimal('0')
        current_time = datetime.now().timestamp()

        for event in handshake_events:
            time_diff = current_time - event.timestamp
            weight = Decimal(str(math.exp(-self.decay_factor * time_diff / 86400)))  # Decay by day

            success_value = Decimal('1.0') if event.success else Decimal('0.0')
            weighted_sum += success_value * weight
            total_weight += weight

        return weighted_sum / total_weight if total_weight > 0 else Decimal('0.5')

    def get_dimension_name(self) -> str:
        return "technical_trust"