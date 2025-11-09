"""Risk pricing engine - Supports dynamic pricing with multiple strategies."""
from __future__ import annotations

from decimal import Decimal
from typing import Protocol, Dict, Any
from abc import ABC, abstractmethod


class PremiumStrategy(Protocol):
    """Premium strategy protocol - Supports plugin-style strategy extension."""

    def calculate(self, task_value: Decimal, reputation: float, **kwargs) -> Decimal:  # pragma: no cover - Protocol definition
        ...


class BasePremiumStrategy(ABC):
    """Premium strategy base class - Provides common functionality."""

    @abstractmethod
    def calculate(self, task_value: Decimal, reputation: float, **kwargs) -> Decimal:
        """Calculate premium - Subclasses must implement."""
        pass


class SimpleMultiplierStrategy(BasePremiumStrategy):
    """Simple multiplier strategy - Basic algorithm + historical discount."""

    def __init__(self, base_rate: Decimal = Decimal("0.10")):
        self.base_rate = base_rate

    def calculate(self, task_value: Decimal, reputation: float, **kwargs) -> Decimal:
        """Calculate premium: Task value × Base rate × (2 - Reputation) × Historical discount.
        
        Historical discount rules (DeFi risk control innovation):
        - 10 no-claim records: -10%
        - 50 no-claim records: -20%
        - 100 no-claim records: -30%
        """
        
        # Reputation adjustment
        normalized_reputation = Decimal(str(reputation))
        normalized_reputation = max(Decimal("0.0"), min(Decimal("1.5"), normalized_reputation))
        reputation_multiplier = Decimal("2") - normalized_reputation
        
        # Historical discount (reward quality Agent)
        clean_streak = kwargs.get('clean_streak', 0)
        history_discount = self._calculate_history_discount(clean_streak)
        
        # Comprehensive pricing
        premium = task_value * self.base_rate * reputation_multiplier * (Decimal("1") - history_discount)
        return premium.quantize(Decimal("0.01"))
    
    def _calculate_history_discount(self, clean_streak: int) -> Decimal:
        """Calculate historical discount coefficient."""
        if clean_streak >= 100:
            return Decimal("0.30")  # -30%
        elif clean_streak >= 50:
            return Decimal("0.20")  # -20%
        elif clean_streak >= 10:
            return Decimal("0.10")  # -10%
        return Decimal("0.0")  # No discount


class RiskTieredStrategy(BasePremiumStrategy):
    """Risk tiered strategy - Premium pricing based on reputation grading."""

    def __init__(self, base_rate: Decimal = Decimal("0.10")):
        self.base_rate = base_rate
        self.risk_tiers = {
            "high_risk": (0.0, 0.3, Decimal("2.0")),    # High risk: 2x premium
            "medium_risk": (0.3, 0.7, Decimal("1.2")),  # Medium risk: 1.2x premium
            "low_risk": (0.7, 1.0, Decimal("0.8")),     # Low risk: 0.8x premium
            "premium": (1.0, 1.5, Decimal("0.6"))        # Premium: 0.6x premium
        }

    def calculate(self, task_value: Decimal, reputation: float, **kwargs) -> Decimal:
        """Premium calculation based on risk grading."""
        
        for tier_name, (min_rep, max_rep, multiplier) in self.risk_tiers.items():
            if min_rep <= reputation < max_rep:
                premium = task_value * self.base_rate * multiplier
                return premium.quantize(Decimal("0.01"))
        
        # Default to medium risk
        premium = task_value * self.base_rate * Decimal("1.2")
        return premium.quantize(Decimal("0.01"))


class DynamicPricingStrategy(BasePremiumStrategy):
    """Dynamic pricing strategy - Considers historical performance and external factors."""

    def __init__(self, base_rate: Decimal = Decimal("0.10")):
        self.base_rate = base_rate

    def calculate(self, task_value: Decimal, reputation: float, **kwargs) -> Decimal:
        """Dynamic premium calculation: Considers historical success rate, task complexity, etc."""
        
        # Base premium
        base_premium = task_value * self.base_rate
        
        # Reputation adjustment
        rep_multiplier = Decimal("1.5") - Decimal(str(reputation)) * Decimal("0.5")
        
        # Historical success rate adjustment (if available)
        success_rate = kwargs.get('success_rate', 1.0)
        history_multiplier = Decimal("2.0") - Decimal(str(success_rate))
        
        # Task complexity adjustment
        complexity = kwargs.get('complexity', 1.0)
        complexity_multiplier = Decimal(str(complexity))
        
        premium = base_premium * rep_multiplier * history_multiplier * complexity_multiplier
        return premium.quantize(Decimal("0.01"))


class RiskPricingEngine:
    """Risk pricing engine - Supports dynamic switching between multiple strategies."""

    def __init__(self, strategy: BasePremiumStrategy = None):
        self.strategy = strategy or SimpleMultiplierStrategy()

    def calculate(self, task_value: Decimal, reputation: float, **kwargs) -> Decimal:
        """Calculate premium using current strategy."""
        return self.strategy.calculate(task_value, reputation, **kwargs)

    def set_strategy(self, strategy: BasePremiumStrategy):
        """Switch premium strategy."""
        self.strategy = strategy

    def get_available_strategies(self) -> Dict[str, BasePremiumStrategy]:
        """Get available premium strategies."""
        return {
            "simple": SimpleMultiplierStrategy(),
            "risk_tiered": RiskTieredStrategy(), 
            "dynamic": DynamicPricingStrategy()
        }