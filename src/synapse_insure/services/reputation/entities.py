"""Reputation system data entities"""
from dataclasses import dataclass, field
from decimal import Decimal
from datetime import datetime
from typing import Dict

from synapse_insure.orchestrator.entities.primitives import AgentID


@dataclass(frozen=True)
class InteractionEvent:
    """Interaction event - Basic unit for trust calculation (enhanced version)"""

    from_agent: AgentID
    to_agent: AgentID
    event_type: str  # "handshake", "payment", "capability_call", "feedback"
    success: bool
    value: Decimal = Decimal('0')
    quality_score: float = 1.0  # Interaction quality score 0-1
    timestamp: float = field(default_factory=lambda: datetime.now().timestamp())
    metadata: Dict = field(default_factory=dict)
    complexity_level: int = 1  # Interaction complexity (1-5)
    response_time: float = 0.0  # Response time (seconds)
    
    # Event type constants
    EVENT_TYPES = {
        "handshake": "Handshake protocol",
        "payment": "Payment transaction", 
        "capability_call": "Capability call",
        "service_call": "Service call",
        "feedback": "Reputation feedback",
        "discovery": "Service discovery",
        "insurance_claim_filed": "Insurance claim filed",
        "insurance_claim_settled": "Insurance claim settled",
    }

    def __post_init__(self):
        """Validate data integrity and automatically calculate quality score"""
        if not 0 <= self.quality_score <= 1:
            raise ValueError("Quality score must be in the range 0-1")
        if self.value < Decimal('0'):
            raise ValueError("Value cannot be negative")
        if self.complexity_level < 1 or self.complexity_level > 5:
            raise ValueError("Complexity level must be in the range 1-5")
        if self.response_time < 0:
            raise ValueError("Response time cannot be negative")
            
        # Automatically calculate quality score (if not provided)
        if self.quality_score == 1.0 and self.success:
            self._calculate_quality_score()

    def _calculate_quality_score(self):
        """Automatically calculate interaction quality score"""
        # Base quality score
        base_score = 1.0 if self.success else 0.0
        
        # Complexity adjustment (higher complexity requires higher quality)
        complexity_factor = max(0.8, 1.0 - (self.complexity_level - 1) * 0.05)
        
        # Response time adjustment (faster response means higher quality)
        response_factor = 1.0
        if self.response_time > 0:
            ideal_response = 2.0  # Ideal response time 2 seconds
            response_factor = max(0.6, min(1.0, ideal_response / self.response_time))
        
        # Value adjustment (higher value requires higher quality)
        value_factor = 1.0
        if self.value > Decimal('100'):  # High value transaction
            value_factor = 0.95
        elif self.value > Decimal('1000'):  # Very high value transaction
            value_factor = 0.9
            
        # Comprehensive quality score
        calculated_score = base_score * complexity_factor * response_factor * value_factor
        
        # Use internal method to set quality score (because dataclass is frozen)
        object.__setattr__(self, 'quality_score', calculated_score)

    def get_event_category(self) -> str:
        """Get event category description"""
        return self.EVENT_TYPES.get(self.event_type, "Unknown event")

    def is_high_value(self) -> bool:
        """Determine if it's a high value event"""
        return self.value > Decimal('100')

    def is_recent(self, hours: int = 24) -> bool:
        """Determine if it's a recent event"""
        return (datetime.now().timestamp() - self.timestamp) < (hours * 3600)


@dataclass(frozen=True)
class ReputationScore:
    """Reputation score - Multi-dimensional trust assessment"""

    technical_trust: Decimal  # Protocol compliance (0-1)
    financial_reliability: Decimal  # Payment reliability (0-1)
    social_consensus: Decimal  # Network consensus (0-1)
    activity_level: Decimal  # Activity level (0-1)
    composite_score: Decimal  # Composite reputation score
    last_calculated: float
    agent_id: AgentID

    def to_dict(self) -> Dict:
        """Convert to dictionary format"""
        return {
            "agent_id": str(self.agent_id),
            "score": float(self.composite_score),
            "breakdown": {
                "technical_trust": float(self.technical_trust),
                "financial_reliability": float(self.financial_reliability),
                "social_consensus": float(self.social_consensus),
                "activity_level": float(self.activity_level)
            },
            "last_calculated": self.last_calculated
        }