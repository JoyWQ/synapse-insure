"""Reputation fuser implementation"""
from decimal import Decimal
from typing import Dict


class ReputationFuser:
    """Reputation score fuser - Optimized weight allocation"""

    def __init__(self, weights: Dict[str, Decimal] = None):
        self.weights = weights or {
            'technical_trust': Decimal('0.35'),      # Technical trust weight increased
            'financial_reliability': Decimal('0.25'),  # Financial reliability weight adjusted
            'social_consensus': Decimal('0.25'),     # Social consensus weight increased
            'activity_level': Decimal('0.15')        # Activity level weight decreased
        }

    def fuse_offline_scores(self, scores: Dict[str, Decimal]) -> Decimal:
        """Fuse offline reputation scores"""
        composite_score = Decimal('0')

        for dimension, score in scores.items():
            weight = self.weights.get(dimension, Decimal('0'))
            composite_score += score * weight

        return composite_score

    def fuse_chain_offline(self, chain_score: Decimal, offline_score: Decimal,
                           interaction_count: int, interaction_stage: str = "post_service") -> Decimal:
        """
        Fuse on-chain and off-chain reputation scores (multi-stage optimized version)
        
        Args:
            interaction_stage: Interaction stage
                - "discovery": Service discovery stage
                - "selection": Service selection stage  
                - "execution": Service execution stage
                - "post_service": Post-service stage
        """
        # Stage-specific base weights
        stage_weights = {
            "discovery": {"chain": Decimal('0.8'), "offline": Decimal('0.2')},
            "selection": {"chain": Decimal('0.6'), "offline": Decimal('0.4')},
            "execution": {"chain": Decimal('0.4'), "offline": Decimal('0.6')},
            "post_service": {"chain": Decimal('0.3'), "offline": Decimal('0.7')}
        }
        
        # Get base weights
        base_weights = stage_weights.get(interaction_stage, {"chain": Decimal('0.5'), "offline": Decimal('0.5')})
        chain_weight = base_weights["chain"]
        offline_weight = base_weights["offline"]
        
        # Dynamic adjustment based on interaction count
        if interaction_count <= 3:
            # Early stage: Conservative handling even in post-service stage
            if interaction_stage == "post_service":
                chain_weight = max(chain_weight, Decimal('0.5'))
                offline_weight = min(offline_weight, Decimal('0.5'))
        elif interaction_count <= 10:
            # Transition stage: Smooth adjustment
            transition_factor = Decimal(str((interaction_count - 3) / 7))
            if interaction_stage in ["execution", "post_service"]:
                # Execution and post-service stages accelerate toward off-chain
                chain_weight = chain_weight - transition_factor * Decimal('0.2')
                offline_weight = offline_weight + transition_factor * Decimal('0.2')
        else:
            # Mature stage: Fully trust off-chain data (except discovery stage)
            if interaction_stage != "discovery":
                chain_weight = Decimal('0.2')
                offline_weight = Decimal('0.8')
        
        # Apply time decay factor (on-chain data decays slower, off-chain data decays faster)
        time_decay_factor = self._calculate_time_decay(interaction_stage)
        chain_weight = chain_weight * time_decay_factor["chain"]
        offline_weight = offline_weight * time_decay_factor["offline"]
        
        # Normalize weights
        total_weight = chain_weight + offline_weight
        if total_weight > Decimal('0'):
            chain_weight = chain_weight / total_weight
            offline_weight = offline_weight / total_weight
        
        return chain_score * chain_weight + offline_score * offline_weight
    
    def _calculate_time_decay(self, interaction_stage: str) -> Dict[str, Decimal]:
        """Calculate time decay factor"""
        # On-chain reputation decays slower, off-chain reputation decays faster
        decay_factors = {
            "discovery": {"chain": Decimal('0.98'), "offline": Decimal('0.95')},
            "selection": {"chain": Decimal('0.96'), "offline": Decimal('0.90')},
            "execution": {"chain": Decimal('0.94'), "offline": Decimal('0.85')},
            "post_service": {"chain": Decimal('0.92'), "offline": Decimal('0.80')}
        }
        return decay_factors.get(interaction_stage, {"chain": Decimal('1.0'), "offline": Decimal('1.0')})