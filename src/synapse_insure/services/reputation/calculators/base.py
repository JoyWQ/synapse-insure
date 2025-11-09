"""声誉计算器基类"""
from abc import ABC, abstractmethod
from decimal import Decimal
from typing import List

from synapse_insure.services.reputation.entities import InteractionEvent


class ReputationCalculator(ABC):
    """声誉计算器抽象基类"""

    @abstractmethod
    def calculate(self, interactions: List[InteractionEvent]) -> Decimal:
        """计算特定维度的声誉分数"""
        pass

    @abstractmethod
    def get_dimension_name(self) -> str:
        """获取计算维度名称"""
        pass