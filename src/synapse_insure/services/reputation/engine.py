"""Offline reputation calculation engine"""
from decimal import Decimal
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from synapse_insure.orchestrator.entities.primitives import AgentID

from .entities import InteractionEvent, ReputationScore
from .calculators import (
    TechnicalTrustCalculator,
    FinancialReliabilityCalculator,
    SocialConsensusCalculator,
    ActivityLevelCalculator,
    ReputationFuser
)


class OfflineReputationEngine:
    """Offline reputation calculation engine - Based on traditional algorithms"""

    def __init__(
            self,
            decay_factor: float = 0.95,
            min_interactions: int = 3,
            max_history: int = 1000
    ):
        self.min_interactions = min_interactions
        self.max_history = max_history
        self.interaction_history: Dict[AgentID, List[InteractionEvent]] = {}

        # Initialize calculators
        self.calculators = {
            'technical_trust': TechnicalTrustCalculator(decay_factor),
            'financial_reliability': FinancialReliabilityCalculator(),
            'social_consensus': SocialConsensusCalculator(),
            'activity_level': ActivityLevelCalculator()
        }

        self.fuser = ReputationFuser()

    def record_interaction(self, event: InteractionEvent) -> None:
        """Record interaction event - Enhanced version (includes intelligent filtering and validation)"""
        # Validate event validity
        if not self._is_valid_interaction(event):
            return
            
        agent_id = event.to_agent

        if agent_id not in self.interaction_history:
            self.interaction_history[agent_id] = []

        # Intelligent filtering: avoid recording similar events
        if not self._is_duplicate_event(event, self.interaction_history[agent_id]):
            self.interaction_history[agent_id].append(event)
            self._trim_history(agent_id)
            
            # Record reputation update log
            self._log_reputation_update(event)

    def _is_valid_interaction(self, event: InteractionEvent) -> bool:
        """Validate the validity of interaction event"""
        # Check basic fields
        if not event.from_agent or not event.to_agent:
            return False
            
        # Check timestamp reasonableness (cannot be future time)
        if event.timestamp > datetime.now().timestamp():
            return False
            
        # Check event type validity
        if event.event_type not in InteractionEvent.EVENT_TYPES:
            return False
            
        # Check quality score range
        if not 0 <= event.quality_score <= 1:
            return False
            
        return True

    def _is_duplicate_event(self, new_event: InteractionEvent, existing_events: List[InteractionEvent]) -> bool:
        """Check if it's a duplicate event (based on time window and similarity)"""
        time_window = 60  # Events within 60 seconds are considered potentially duplicate
        
        for existing_event in existing_events[-10:]:  # Check the last 10 events
            time_diff = abs(new_event.timestamp - existing_event.timestamp)
            
            # Events with same agent, same type, and similar time are considered duplicates
            if (new_event.from_agent == existing_event.from_agent and
                new_event.event_type == existing_event.event_type and
                time_diff < time_window):
                return True
                
        return False

    def _log_reputation_update(self, event: InteractionEvent) -> None:
        """Record reputation update log"""
        # This can be integrated into the logging system
        print(f"[Reputation] Recorded {event.event_type} event from {event.from_agent} "
              f"to {event.to_agent} (success: {event.success}, quality: {event.quality_score})")

    def calculate_reputation(
            self,
            agent_id: AgentID,
            chain_reputation: Optional[Dict] = None
    ) -> ReputationScore:
        """Calculate agent's multi-dimensional reputation score (combined with on-chain data)"""
        interactions = self.interaction_history.get(agent_id, [])

        # Even if interactions are insufficient, calculate if there is on-chain data
        if len(interactions) < self.min_interactions and not chain_reputation:
            return self._create_default_score(agent_id)

        # Calculate reputation for each dimension
        dimension_scores = self._calculate_dimension_scores(interactions)

        # Fuse scores
        if chain_reputation:
            composite_score = self._fuse_with_chain_reputation(
                dimension_scores, chain_reputation, len(interactions)
            )
        else:
            composite_score = self.fuser.fuse_offline_scores(dimension_scores)

        # Ensure scores are within reasonable range
        composite_score = max(Decimal('0'), min(Decimal('1'), composite_score))

        return ReputationScore(
            technical_trust=dimension_scores['technical_trust'],
            financial_reliability=dimension_scores['financial_reliability'],
            social_consensus=dimension_scores['social_consensus'],
            activity_level=dimension_scores['activity_level'],
            composite_score=composite_score,
            last_calculated=datetime.now().timestamp(),
            agent_id=agent_id
        )

    def _calculate_dimension_scores(self, interactions: List[InteractionEvent]) -> Dict[str, Decimal]:
        """Calculate all dimension scores"""
        scores = {}

        for calc_name, calculator in self.calculators.items():
            scores[calc_name] = calculator.calculate(interactions)

        return scores

    def _fuse_with_chain_reputation(
            self,
            dimension_scores: Dict[str, Decimal],
            chain_reputation: Dict,
            interaction_count: int
    ) -> Decimal:
        """Fuse with on-chain reputation data"""
        # Ensure proper conversion from float to Decimal
        chain_score_value = chain_reputation.get('score', 0.5)
        if isinstance(chain_score_value, float):
            chain_score = Decimal(str(chain_score_value))
        else:
            chain_score = Decimal(str(chain_score_value))
        offline_score = self.fuser.fuse_offline_scores(dimension_scores)

        return self.fuser.fuse_chain_offline(
            chain_score, offline_score, interaction_count
        )

    def _trim_history(self, agent_id: AgentID) -> None:
        """Trim interaction history, keep the most recent N events"""
        if len(self.interaction_history[agent_id]) > self.max_history:
            self.interaction_history[agent_id] = self.interaction_history[agent_id][-self.max_history:]

    def _create_default_score(self, agent_id: AgentID) -> ReputationScore:
        """Create default score - for agents with insufficient interactions"""
        return ReputationScore(
            technical_trust=Decimal('0.5'),
            financial_reliability=Decimal('0.5'),
            social_consensus=Decimal('0.5'),
            activity_level=Decimal('0.5'),
            composite_score=Decimal('0.5'),
            last_calculated=datetime.now().timestamp(),
            agent_id=agent_id
        )

    def get_interaction_count(self, agent_id: AgentID) -> int:
        """Get agent's interaction count"""
        return len(self.interaction_history.get(agent_id, []))

    def clear_history(self, agent_id: AgentID) -> None:
        """Clear interaction history for specified agent"""
        if agent_id in self.interaction_history:
            del self.interaction_history[agent_id]

    def get_agent_ids(self) -> List[AgentID]:
        """Get all agent IDs with interaction history"""
        return list(self.interaction_history.keys())

    def get_recent_interactions(self, agent_id: AgentID, hours: int = 24) -> List[InteractionEvent]:
        """Get agent's recent interaction events"""
        if agent_id not in self.interaction_history:
            return []
            
        cutoff_time = datetime.now().timestamp() - (hours * 3600)
        return [event for event in self.interaction_history[agent_id] 
                if event.timestamp > cutoff_time]

    def get_interaction_statistics(self, agent_id: AgentID) -> Dict[str, any]:
        """Get agent's interaction statistics"""
        if agent_id not in self.interaction_history:
            return {
                'total_interactions': 0,
                'success_rate': 0.0,
                'recent_activity': 0,
                'unique_partners': 0
            }
            
        interactions = self.interaction_history[agent_id]
        recent_interactions = self.get_recent_interactions(agent_id, 24)
        
        total_count = len(interactions)
        success_count = sum(1 for e in interactions if e.success)
        success_rate = success_count / total_count if total_count > 0 else 0.0
        unique_partners = len(set(e.from_agent for e in interactions))
        
        return {
            'total_interactions': total_count,
            'success_rate': float(success_rate),
            'recent_activity': len(recent_interactions),
            'unique_partners': unique_partners,
            'avg_quality_score': float(sum(e.quality_score for e in interactions) / total_count) if total_count > 0 else 0.0
        }

    def get_top_agents_by_dimension(self, dimension: str, top_n: int = 10) -> List[Tuple[AgentID, float]]:
        """Get top agents by specified dimension"""
        if dimension not in ['technical_trust', 'financial_reliability', 'social_consensus', 'activity_level']:
            raise ValueError(f"Invalid dimension: {dimension}")
            
        agent_scores = []
        for agent_id in self.interaction_history:
            reputation = self.calculate_reputation(agent_id)
            score = getattr(reputation, dimension, 0.0)
            agent_scores.append((agent_id, score))
            
        # Sort by score in descending order
        agent_scores.sort(key=lambda x: x[1], reverse=True)
        
        return agent_scores[:top_n]

    def export_reputation_data(self, agent_id: AgentID) -> Dict:
        """Export agent's complete reputation data"""
        reputation = self.calculate_reputation(agent_id)
        stats = self.get_interaction_statistics(agent_id)
        recent_interactions = self.get_recent_interactions(agent_id, 10)
        
        return {
            "agent_id": agent_id,
            "reputation_score": reputation.to_dict(),
            "interaction_stats": stats,
            "recent_interactions": [event.to_dict() for event in recent_interactions]
        }