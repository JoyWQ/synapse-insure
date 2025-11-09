"""Capability call processor - handles local and remote capability calls"""
import asyncio
import time
from typing import Dict, Optional, Any, List

import aiohttp

from ...entities.descriptors import AgentDescriptor
from ...entities.primitives import CapabilityURI
from .connection_manager import ConnectionManager
from .http_client import HTTPClient


class CapabilityHandler:
    """Handles capability calls, supports local execution and remote forwarding"""

    def __init__(
            self,
            descriptor: AgentDescriptor,
            connection_manager: ConnectionManager,
            http_client: Optional[HTTPClient] = None
    ):
        self.descriptor = descriptor
        self.connection_manager = connection_manager
        self.http_client = http_client or HTTPClient()
        self._local_handlers: Dict[str, callable] = {}

    async def handle_call(
            self,
            capability: str,
            target_agent: Optional[str],
            parameters: Dict[str, Any],
            caller: Optional[str]
    ) -> Dict[str, Any]:
        """Handle capability call request"""
        # Input validation
        if not capability:
            return self._create_error_response("Capability parameter is required")

        # Decide whether to forward or handle locally
        if target_agent and target_agent != str(self.descriptor.agent_id):
            return await self._forward_call(target_agent, capability, parameters, caller)
        else:
            return await self._handle_local_call(capability, parameters, caller)

    async def _forward_call(
            self,
            target_agent: str,
            capability: str,
            parameters: Dict[str, Any],
            caller: Optional[str]
    ) -> Dict[str, Any]:
        """Forward call to other agents"""
        # Check connection status
        connection = self.connection_manager.get_connection(target_agent)
        if not connection:
            return self._create_error_response(
                f"No active connection with {target_agent}. Handshake required."
            )

        try:
            # Prepare request data
            request_data = {
                "capability": capability,
                "parameters": parameters,
                "caller": caller or str(self.descriptor.agent_id),
                "target_agent": target_agent
            }

            # Send call request
            response = await self.http_client.post(
                f"{connection['endpoint']}/call",
                json=request_data,
                timeout=30.0
            )

            # Update connection activity status
            self.connection_manager.update_connection_activity(target_agent)

            return response

        except asyncio.TimeoutError:
            return self._create_error_response(f"Call to {target_agent} timed out")
        except aiohttp.ClientError as e:
            return self._create_error_response(f"HTTP client error: {str(e)}")
        except Exception as e:
            return self._create_error_response(f"Forwarded call failed: {str(e)}")

    async def _handle_local_call(
            self,
            capability: str,
            parameters: Dict[str, Any],
            caller: Optional[str]
    ) -> Dict[str, Any]:
        """Handle local capability call"""
        # Validate if capability is available
        if not self._validate_capability(capability):
            return self._create_error_response(
                f"Capability {capability} not available on this agent"
            )

        try:
            # Find local handler
            handler = self._local_handlers.get(capability)
            if handler:
                # Use registered handler
                result = await handler(parameters, caller)
            else:
                # Use default handler
                result = await self._default_capability_handler(capability, parameters, caller)

            return self._create_success_response(capability, result, caller)

        except Exception as e:
            return self._create_error_response(f"Local capability execution failed: {str(e)}")

    def _validate_capability(self, capability: str) -> bool:
        """Validate if capability is available on this agent"""
        try:
            capability_uri = CapabilityURI(capability)
            return capability_uri in self.descriptor.capabilities
        except (ValueError, TypeError):
            return False

    async def _default_capability_handler(
            self,
            capability: str,
            parameters: Dict[str, Any],
            caller: Optional[str]
    ) -> Any:
        """Default capability handler"""
        # Simulate processing delay
        await asyncio.sleep(0.1)

        return {
            "message": f"Capability {capability} processed by {self.descriptor.agent_id}",
            "input_parameters": parameters,
            "caller": caller,
            "timestamp": time.time()
        }

    def register_local_handler(self, capability: str, handler: callable) -> None:
        """Register local capability handler"""
        if self._validate_capability(capability):
            self._local_handlers[capability] = handler
        else:
            raise ValueError(f"Capability {capability} not declared in agent descriptor")

    def unregister_local_handler(self, capability: str) -> bool:
        """Unregister local capability handler"""
        if capability in self._local_handlers:
            del self._local_handlers[capability]
            return True
        return False

    def get_registered_handlers(self) -> List[str]:
        """Get list of registered local handlers"""
        return list(self._local_handlers.keys())

    def _create_success_response(
            self,
            capability: str,
            result: Any,
            caller: Optional[str]
    ) -> Dict[str, Any]:
        """Create success response"""
        return {
            "success": True,
            "capability": capability,
            "result": result,
            "caller": caller,
            "agent_id": str(self.descriptor.agent_id),
            "processed_at": time.time()
        }

    def _create_error_response(self, error_message: str) -> Dict[str, Any]:
        """Create error response"""
        return {
            "success": False,
            "error": error_message,
            "agent_id": str(self.descriptor.agent_id),
            "timestamp": time.time()
        }