"""社会共识计算器"""
from decimal import Decimal
from typing import List

from ..entities import InteractionEvent
from .base import ReputationCalculator


class SocialConsensusCalculator(ReputationCalculator):
    """社会共识计算 - 基于多代理交互模式（增强版）"""

    def __init__(self, max_unique_partners: int = 10):
        self.max_unique_partners = max_unique_partners

    def calculate(self, interactions: List[InteractionEvent]) -> Decimal:
        """计算社会共识分数 - 考虑交互多样性和成功比例"""
        if not interactions:
            return Decimal('0.5')

        unique_partners = len(set(e.from_agent for e in interactions))
        total_interactions = len(interactions)
        
        # 计算成功交互比例
        successful_interactions = [e for e in interactions if e.success]
        success_ratio = len(successful_interactions) / total_interactions if total_interactions > 0 else 0

        # 计算交互多样性（考虑最大合作伙伴数）
        diversity_score = min(unique_partners / self.max_unique_partners, 1.0)
        
        # 计算交互密度（每个合作伙伴的平均交互次数）
        interaction_density = total_interactions / unique_partners if unique_partners > 0 else 0
        density_factor = min(interaction_density / 5, 1.0)  # 每个合作伙伴最多5次交互为理想密度

        # 综合分数：多样性(40%) + 成功比例(40%) + 密度因子(20%)
        composite_score = (
            Decimal(str(diversity_score)) * Decimal('0.4') + 
            Decimal(str(success_ratio)) * Decimal('0.4') + 
            Decimal(str(density_factor)) * Decimal('0.2')
        )

        return composite_score

    def get_dimension_name(self) -> str:
        return "social_consensus"