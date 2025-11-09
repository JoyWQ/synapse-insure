"""活跃度计算器"""
from decimal import Decimal
from datetime import datetime, timedelta
from typing import List

from ..entities import InteractionEvent
from .base import ReputationCalculator


class ActivityLevelCalculator(ReputationCalculator):
    """活跃度计算 - 基于近期交互频率（多时间窗口分析）"""

    def __init__(self, window_days: int = 30, max_interactions: int = 20):
        self.window_days = window_days
        self.max_interactions = max_interactions

    def calculate(self, interactions: List[InteractionEvent]) -> Decimal:
        """计算活跃度分数 - 多时间窗口分析"""
        if not interactions:
            return Decimal('0.2')  # 基础活跃度分数

        current_time = datetime.now()
        
        # 多时间窗口分析
        recent_7d = current_time - timedelta(days=7)
        recent_30d = current_time - timedelta(days=30)
        
        count_7d = sum(1 for e in interactions 
                       if datetime.fromtimestamp(e.timestamp) > recent_7d)
        count_30d = sum(1 for e in interactions 
                        if datetime.fromtimestamp(e.timestamp) > recent_30d)
        
        # 计算不同时间窗口的活跃度
        activity_7d = min(count_7d / (self.max_interactions * 7/30), 1.0)  # 7天窗口
        activity_30d = min(count_30d / self.max_interactions, 1.0)  # 30天窗口
        
        # 计算活跃度趋势
        trend_factor = 1.0
        if count_30d > 0:
            trend_factor = count_7d / (count_30d * 7/30)  # 近期活跃度相对于长期活跃度的比例
            trend_factor = min(max(trend_factor, 0.5), 2.0)  # 限制趋势因子范围
        
        # 综合活跃度分数：近期活跃度(60%) + 长期活跃度(30%) + 趋势因子(10%)
        composite_activity = (
            Decimal(str(activity_7d)) * Decimal('0.6') + 
            Decimal(str(activity_30d)) * Decimal('0.3') + 
            Decimal(str(trend_factor)) * Decimal('0.1')
        )
        
        # 确保分数在合理范围内
        return max(Decimal('0.1'), min(Decimal('1.0'), composite_activity))

    def get_dimension_name(self) -> str:
        return "activity_level"