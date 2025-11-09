"""Marketplace Agent Handshake Context Handlers

Handle business logic and handshake coordination after insurance flow handshake
Handshake protocol details are handled by the orchestration layer's HandshakeCoordinator
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Dict, Any, Optional, Callable

from synapse_insure.orchestrator.runtime.handshake_handlers import HandshakeContextHandler
from synapse_insure.services.insurance.coordination import ServiceCoordinationInfo

if TYPE_CHECKING:
    from .agent import InsuranceMarketplaceAgent
    from synapse_insure.orchestrator.runtime.handshake_coordinator import HandshakeCoordinator

logger = logging.getLogger(__name__)


class InsuranceFlowHandshakeHandler(HandshakeContextHandler):
    """Handle Insurance Flow Handshake - Business Logic + Handshake Coordination
    
    Responsibilities:
    1. Extract business information from handshake
    2. Initiate Service coordination handshake through orchestration layer interface
    3. Record consumer-service mappings
    """
    
    def __init__(
        self,
        marketplace_agent: InsuranceMarketplaceAgent,
        handshake_coordinator: Optional[HandshakeCoordinator] = None,
        service_discovery_fn: Optional[Callable] = None,
    ):
        self.marketplace_agent = marketplace_agent
        self.handshake_coordinator = handshake_coordinator
        self.service_discovery_fn = service_discovery_fn
    
    async def handle(self, context_data: Dict[str, Any]) -> bool:
        """
        Handle Consumer's insurance flow handshake
        
        1. Validate handshake data
        2. Initiate Service handshake through handshake coordinator
        3. Record business status
        """
        try:
            consumer_id = context_data.get("consumer_id")
            service_provider = context_data.get("service_provider")
            service_capability = context_data.get("service_capability")
            
            if not all([consumer_id, service_provider, service_capability]):
                logger.error(
                    f"[InsuranceFlowHandler] Handshake data incomplete: {context_data}"
                )
                return False
            
            logger.info(
                f"[InsuranceFlowHandler] Processing insurance flow handshake "
                f"(consumer={consumer_id}, service={service_provider})"
            )
            
            # If handshake coordinator exists, initiate Service handshake
            if self.handshake_coordinator:
                # Get Service endpoint through service discovery
                service_endpoint = None
                if self.service_discovery_fn:
                    service_record = await self.service_discovery_fn(service_provider)
                    if service_record and "endpoint" in service_record:
                        service_endpoint = service_record["endpoint"]
                    elif service_record:
                        # Fallback: try to extract endpoint from service record
                        service_endpoint = service_record.get("endpoint")
                
                if not service_endpoint:
                    # Final fallback: use local endpoint mapping
                    service_endpoint = f"http://localhost:63377"
                    logger.warning(
                        f"[InsuranceFlowHandler] Using fallback endpoint: {service_provider} -> {service_endpoint}"
                    )
                
                # Initiate handshake coordination
                coordination_success = await self.handshake_coordinator.initiate_insurance_coordination_handshake(
                    service_provider_id=service_provider,
                    service_provider_endpoint=service_endpoint,
                    marketplace_agent_id=str(self.marketplace_agent.agent_id),
                    marketplace_endpoint=self.marketplace_agent.endpoint,
                    consumer_id=consumer_id,
                    service_capability=service_capability,
                )
                
                if not coordination_success:
                    logger.error(
                        f"[InsuranceFlowHandler] Service coordination handshake failed"
                    )
                    return False
            
            # Save consumer-service mapping for subsequent failure handling
            if not hasattr(self.marketplace_agent, "_consumer_service_map"):
                self.marketplace_agent._consumer_service_map = {}
            
            self.marketplace_agent._consumer_service_map[consumer_id] = {
                "service_provider": service_provider,
                "service_capability": service_capability,
            }
            
            logger.info(
                f"[InsuranceFlowHandler] Insurance flow handshake processing completed "
                f"(consumer={consumer_id}, service={service_provider})"
            )
            
            return True
            
        except Exception as e:
            logger.error(f"[InsuranceFlowHandler] Processing exception: {e}", exc_info=True)
            return False

