"""
A2A protocol layer - Agent-to-Agent communication protocol

Encapsulates existing A2A protocol core logic, provides unified protocol interface
"""
import asyncio
import time
from typing import Dict, Any, Optional, List
from dataclasses import dataclass

from ..entities.descriptors import AgentDescriptor
from ..entities.primitives import AgentID, CapabilityURI
from ..runtime.managers.connection_manager import ConnectionManager
from ..runtime.managers.capability_handler import CapabilityHandler


@dataclass
class A2AConnection:
    """A2A connection status"""
    agent_id: str
    endpoint: str
    session_id: str
    established_at: float
    last_activity: float


@dataclass
class A2ACapabilityCall:
    """A2A capability call request"""
    capability: str
    target_agent: Optional[str]
    parameters: Dict[str, Any]
    caller: Optional[str]
    timestamp: float


@dataclass
class A2AHandshakeRequest:
    """A2A handshake request"""
    initiator: str
    initiator_endpoint: str
    target_agent: Optional[str] = None
    target_endpoint: Optional[str] = None
    context: Optional[str] = None  # 🆕 Handshake context (e.g., "insurance_flow", "insurance_coordination")
    context_data: Optional[Dict[str, Any]] = None  # 🆕 Context-related data


class A2AProtocol:
    """A2A protocol core implementation - encapsulates existing A2A protocol logic, supports handshake context processing"""
    
    def __init__(
        self,
        agent_descriptor: AgentDescriptor,
        endpoint: str,
        connection_manager: ConnectionManager,
        capability_handler: CapabilityHandler,
        handshake_context_registry: Optional[Any] = None,
    ):
        self.agent_descriptor = agent_descriptor
        self.endpoint = endpoint
        self.connection_manager = connection_manager
        self.capability_handler = capability_handler
        self.handshake_context_registry = handshake_context_registry  # 🆕 Handshake context handler registry
    
    def add_connection(self, agent_id: str, endpoint: str) -> str:
        return self.connection_manager.add_connection(agent_id, endpoint)
    
    def remove_connection(self, agent_id: str) -> bool:
        return self.connection_manager.remove_connection(agent_id)
    
    def get_connection(self, agent_id: str) -> Optional[Dict[str, Any]]:
        return self.connection_manager.get_connection(agent_id)
    
    def list_connections(self) -> List[Dict[str, Any]]:
        return self.connection_manager.list_connections()
    
    def has_connection(self, agent_id: str) -> bool:
        return self.connection_manager.has_connection(agent_id)
    
    def process_handshake(self, handshake_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process handshake request - supports context extension (insurance_flow, insurance_coordination, etc.)"""
        print(f"[A2A] received handshake: {handshake_data}")

        # Extract basic handshake information
        initiator_agent = handshake_data.get("initiator") or handshake_data.get("target_agent")
        initiator_endpoint = handshake_data.get("initiator_endpoint") or handshake_data.get("target_endpoint")
        
        # 🆕 Extract context information
        context = handshake_data.get("context")
        context_data = handshake_data.get("context_data")

        # Enhanced error detection
        if not initiator_agent:
            print("[A2A] handshake error: missing initiator/target_agent field")
            print(f"        raw fields: {list(handshake_data.keys())}")
            raise ValueError("Missing agent ID information")

        if not initiator_endpoint:
            print("[A2A] handshake error: missing initiator_endpoint/target_endpoint field")
            print(f"        raw fields: {list(handshake_data.keys())}")
            raise ValueError("Missing agent endpoint information")

        print(f"[A2A] handshake id compare: initiator='{initiator_agent}' ({type(initiator_agent)})")
        print(f"[A2A]                        self='{str(self.agent_descriptor.agent_id)}' ({type(self.agent_descriptor.agent_id)})")

        if initiator_agent == str(self.agent_descriptor.agent_id):
            print(f"[A2A] handshake error: attempted self-handshake (id={initiator_agent})")
            raise ValueError("Cannot handshake with self")

        if initiator_endpoint.endswith('/call'):
            initiator_endpoint = initiator_endpoint[:-5]
            print(f"[A2A] normalize endpoint: {initiator_endpoint}")

        # 🆕 If there is context, display it in the log
        if context:
            print(f"[A2A] handshake context: {context}")
            if context_data:
                print(f"[A2A] context_data: {context_data}")

        print(f"[A2A] adding connection {initiator_agent} -> {initiator_endpoint}")

        session_id = self.connection_manager.add_connection(initiator_agent, initiator_endpoint)
        print(f"[A2A] connection established, session={session_id}")

        connection = self.connection_manager.get_connection(initiator_agent)
        if connection:
            print(f"[A2A] connection verified: {initiator_agent} -> {connection['endpoint']}")
        else:
            print(f"[A2A] warning: connection missing for {initiator_agent}")

        # Build response, retain context information for responder processing
        result = {
            "status": "success",
            "session_id": session_id,
            "responder": str(self.agent_descriptor.agent_id),
            "responder_endpoint": self.endpoint
        }
        
        # 🆕 If handshake contains context, response also returns confirmation (for caller to confirm acceptance)
        if context:
            result["context_received"] = context
        
        print(f"[A2A] handshake response: {result}")
        
        # 🆕 Asynchronously process handshake context (does not block handshake response)
        if context and context_data and self.handshake_context_registry:
            import asyncio
            asyncio.create_task(
                self.handshake_context_registry.handle_if_present(context, context_data)
            )
        
        return result
    
    async def handle_capability_call(
            self,
            capability: str,
            target_agent: Optional[str],
            parameters: Dict[str, Any],
            caller: Optional[str]
    ) -> Dict[str, Any]:
        """Process capability call request - encapsulates agent_orchestrator.handle_capability_call logic"""
        response = await self.capability_handler.handle_call(
            capability, target_agent, parameters, caller
        )
        return self._normalize_capability_response(response)

    def _normalize_capability_response(self, response: Dict[str, Any]) -> Dict[str, Any]:
        """Standardize CapabilityHandler return value, returns business-friendly format"""
        if not isinstance(response, dict):
            return {
                "success": False,
                "error": "Capability handler returned non-dict response",
                "raw": response,
            }

        success = response.get("success", True)
        result = response.get("result")
        if success and isinstance(result, dict):
            return {"success": True, **result}
        return response

    async def handle_message(
            self,
            message: Dict[str, Any],
            sender: Optional[str]
    ) -> Dict[str, Any]:
        """Process A2A message - encapsulates agent_orchestrator.handle_message logic"""
        response = await self.message_handler.handle_message(message, sender)
        return self._normalize_message_response(response)

    def _normalize_message_response(self, response: Dict[str, Any]) -> Dict[str, Any]:
        """Standardize MessageHandler return value, returns business-friendly format"""
        if not isinstance(response, dict):
            return {
                "success": False,
                "error": "Message handler returned non-dict response",
                "raw": response,
            }

        success = response.get("success", True)
        result = response.get("result")
        if success and isinstance(result, dict):
            return {"success": True, **result}
        return response

    async def _forward_call(
            self,
            target_agent: str,
            capability: str,
            parameters: Dict[str, Any],
            caller: Optional[str]
    ) -> Dict[str, Any]:
        return await self.capability_handler.handle_call(
            capability, target_agent, parameters, caller
        )

    async def _handle_local_call(
            self,
            capability: str,
            parameters: Dict[str, Any],
            caller: Optional[str]
    ) -> Dict[str, Any]:
        return await self.capability_handler.handle_call(
            capability, None, parameters, caller
        )
    
    def _validate_capability(self, capability: str) -> bool:
        """Validate if capability is available on this agent"""
        try:
            capability_uri = CapabilityURI(capability)
            return capability_uri in self.agent_descriptor.capabilities
        except (ValueError, TypeError):
            return False
    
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
            "agent_id": str(self.agent_descriptor.agent_id),
            "processed_at": time.time()
        }

    def _create_error_response(self, error_message: str) -> Dict[str, Any]:
        """Create error response"""
        return {
            "success": False,
            "error": error_message,
            "agent_id": str(self.agent_descriptor.agent_id),
            "timestamp": time.time()
        }


class A2AProtocolManager:
    """A2A protocol manager - provides advanced protocol operations"""
    
    def __init__(self, a2a_protocol: A2AProtocol):
        self.protocol = a2a_protocol
    
    async def delegate_capability(
            self,
            capability: str,
            parameters: Dict[str, Any],
            target_agent: Optional[str] = None,
            filters: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Delegate capability call - advanced interface"""
        # If target agent is specified, call directly
        if target_agent:
            return await self.protocol.handle_capability_call(
                capability, target_agent, parameters, None
            )
        
        # Otherwise use service discovery logic (simplified version)
        # In actual implementation, this would integrate service discovery mechanism
        return await self.protocol.handle_capability_call(
            capability, None, parameters, None
        )
    
    def get_connection_stats(self) -> Dict[str, Any]:
        """Get connection statistics"""
        connections = self.protocol.list_connections()
        return {
            "total_connections": len(connections),
            "active_connections": len([c for c in connections 
                                     if time.time() - c["last_activity"] < 3600]),
            "connections": connections
        }