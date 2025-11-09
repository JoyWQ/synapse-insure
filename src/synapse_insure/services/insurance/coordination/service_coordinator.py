"""Service Agent coordination module in insurance process

Only responsible for coordinating data structures and business validation, handshake logic is handled by the orchestration layer
"""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ServiceCoordinationInfo:
    """Service Agent coordination information - Pure business data structure"""
    service_provider: str          # Service provider ID
    service_capability: str        # Capability to invoke
    consumer_id: str               # Consumer ID
    marketplace_agent_id: str      # Marketplace Agent ID
    
    def validate(self) -> bool:
        """Validate the completeness of coordination information"""
        return all([
            self.service_provider,
            self.service_capability,
            self.consumer_id,
            self.marketplace_agent_id,
        ])

