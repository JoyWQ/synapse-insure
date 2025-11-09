"""Handshake coordinator - orchestration layer component

Responsible for handling handshake protocol details, such as coordination handshake between Marketplace and Service Agent
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Dict, Any, Optional, List, Callable
import asyncio

import aiohttp

if TYPE_CHECKING:
    from .agent_orchestrator import AgentOrchestrator

logger = logging.getLogger(__name__)


class ServiceDiscoveryProvider:
    """Service discovery provider - provided by orchestration layer"""
    
    async def discover_service_endpoint(
        self,
        service_id: str
    ) -> Optional[str]:
        """Discover service endpoint"""
        raise NotImplementedError
    
    async def list_services(self) -> List[Dict[str, Any]]:
        """List all known services"""
        raise NotImplementedError


class HandshakeCoordinator:
    """Handshake coordinator of orchestration layer - responsible for handshake protocol details"""
    
    def __init__(
        self,
        service_discovery: Optional[ServiceDiscoveryProvider] = None,
        timeout: int = 20
    ):
        self.service_discovery = service_discovery
        self.timeout = timeout
    
    async def initiate_insurance_coordination_handshake(
        self,
        service_provider_id: str,
        service_provider_endpoint: str,
        marketplace_agent_id: str,
        marketplace_endpoint: str,
        consumer_id: str,
        service_capability: str,
    ) -> bool:
        """
        Initiate insurance coordination handshake - Marketplace to Service handshake
        
        Orchestration layer responsible for handshake protocol implementation details
        """
        try:
            handshake_payload = {
                "initiator": marketplace_agent_id,
                "initiator_endpoint": marketplace_endpoint,
                "context": "insurance_coordination",
                "context_data": {
                    "consumer_id": consumer_id,
                    "service_capability": service_capability,
                    "failure_notification_endpoint": f"{marketplace_endpoint}/on-service-failure",
                }
            }
            
            async with aiohttp.ClientSession() as session:
                handshake_url = f"{service_provider_endpoint}/handshake"
                
                logger.info(
                    f"[HandshakeCoordinator] Initiating insurance coordination handshake to {service_provider_id} "
                    f"(consumer={consumer_id})"
                )
                
                async with session.post(
                    handshake_url,
                    json=handshake_payload,
                    timeout=aiohttp.ClientTimeout(total=self.timeout)
                ) as resp:
                    if resp.status != 200:
                        logger.error(
                            f"[HandshakeCoordinator] Handshake failed: HTTP {resp.status}"
                        )
                        return False
                    
                    result = await resp.json()
                    
                    if result.get("status") != "success":
                        logger.error(
                            f"[HandshakeCoordinator] Handshake failed: {result}"
                        )
                        return False
                    
                    if result.get("context_received") != "insurance_coordination":
                        logger.warning(
                            f"[HandshakeCoordinator] Service did not confirm insurance coordination context"
                        )
                        return False
                    
                    logger.info(
                        f"[HandshakeCoordinator] Insurance coordination handshake successful "
                        f"(session={result.get('session_id', 'unknown')[:12]}...)"
                    )
                    return True
                    
        except Exception as e:
            logger.error(f"[HandshakeCoordinator] Handshake exception: {e}")
            return False

