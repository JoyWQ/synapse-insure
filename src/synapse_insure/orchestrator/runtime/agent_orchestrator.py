"""Agent service main class"""
import asyncio
from pathlib import Path
from typing import Dict, Any, Optional

from aiohttp import web

from synapse_insure.orchestrator.entities.descriptors import AgentDescriptor
from synapse_insure.orchestrator.entities.primitives import AgentID
from synapse_insure.orchestrator.protocols.a2a_protocol import A2AProtocol, A2AProtocolManager
from synapse_insure.services.reputation.engine import InteractionEvent, OfflineReputationEngine

from .orchestrator_config import AgentOrchestratorConfig
from .managers.descriptor_loader import AgentDescriptorLoader
from .managers.http_request_handler import HTTPRequestHandler


from .managers.connection_manager import ConnectionManager
from .managers.capability_handler import CapabilityHandler
from .managers.blockchain_manager import BlockchainManager


class AgentOrchestrator:
    """Agent orchestrator main class - coordinates all manager components"""

    def __init__(self, config: AgentOrchestratorConfig):
        self.config = config
        self.descriptor = self._load_descriptor(config.descriptor_path)
        self.endpoint = config.endpoint

        # Load agent configuration from descriptor file and pass to BlockchainManager
        descriptor_data = self._load_descriptor_data(config.descriptor_path)
        blockchain_config = {
            'private_key_file': descriptor_data.get('private_key_file', '')
        }

        # Pass agent_id and configuration when initializing manager
        self.blockchain = BlockchainManager(agent_id=str(self.descriptor.agent_id), config=blockchain_config)
        self.connections = ConnectionManager()
        self.capabilities = CapabilityHandler(self.descriptor, self.connections)
        self.reputation_engine = OfflineReputationEngine()
        
        # Initialize A2A protocol manager
        self.a2a_protocol = A2AProtocol(
            agent_descriptor=self.descriptor,
            endpoint=self.endpoint,
            connection_manager=self.connections,
            capability_handler=self.capabilities,
        )
        self.a2a_manager = A2AProtocolManager(self.a2a_protocol)

        # Set up web application
        self.app = web.Application()
        self.request_handler = HTTPRequestHandler(self)
        self._setup_routes()

    async def start(self) -> None:
        """Start agent service"""
        print(f"[INFO] Starting agent: {self.descriptor.agent_id}")
        print(f"[INFO] Port: {self.config.port}")
        print(f"[INFO] Endpoint: {self.endpoint}")
        print(f"[INFO] Blockchain: {'Connected' if self.blockchain.has_private_key else 'Read-only mode'}")
        print(f"[INFO] Capabilities: {len(self.descriptor.capabilities)}")

        # Start HTTP server
        runner = web.AppRunner(self.app)
        await runner.setup()

        site = web.TCPSite(runner, '0.0.0.0', self.config.port)
        await site.start()

        print(f"[INFO] Agent service started on port {self.config.port}")
        
        # Keep service running - use event to prevent function from returning immediately
        self._running_event = asyncio.Event()
        await self._running_event.wait()

    def _load_descriptor(self, descriptor_path: Path) -> AgentDescriptor:
        """Load agent descriptor"""
        return AgentDescriptorLoader.load(descriptor_path)

    def _load_descriptor_data(self, descriptor_path: Path) -> dict:
        """Load raw data from descriptor file"""
        import json
        with open(descriptor_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def _setup_routes(self) -> None:
        """Set up HTTP routes"""
        routes = [
            ('GET', '/health', self.request_handler.health_check),
            ('GET', '/info', self.request_handler.agent_info),
            ('GET', '/capabilities', self.request_handler.list_capabilities),
            ('GET', '/endpoints', self.request_handler.list_endpoints),
            ('GET', '/discover', self.request_handler.discover_agents),
            ('GET', '/connections', self.request_handler.list_connections),
            ('GET', '/reputation/{agent_id}', self.request_handler.get_reputation),
            ('POST', '/handshake', self.request_handler.handshake),
            ('POST', '/call', self.request_handler.capability_call),
            ('POST', '/feedback/auth', self.request_handler.generate_feedback_auth),
        ]

        for method, path, handler in routes:
            self.app.router.add_route(method, path, handler)

    def process_handshake(self, handshake_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process handshake request - using A2A protocol"""
        print(f"[A2A] handshake request: {handshake_data}")

        try:
            result = self.a2a_protocol.process_handshake(handshake_data)
            print(f"[A2A] handshake success: {result}")
            return result
        except Exception as e:
            print(f"[A2A] handshake failed: {e}")
            raise

    async def handle_capability_call(
            self,
            capability: str,
            target_agent: Optional[str],
            parameters: Dict[str, Any],
            caller: Optional[str]
    ) -> Dict[str, Any]:
        """Process capability call request - using A2A protocol"""
        import time
        start_time = time.time()
        success = False

        try:
            # Use A2A protocol to process capability call
            result = await self.a2a_protocol.handle_capability_call(
                capability, target_agent, parameters, caller
            )

            success = result.get("success", True)
            response_time = time.time() - start_time

            # Record real interaction data to reputation system
            if caller:
                await self.record_interaction(
                    from_agent=caller,
                    to_agent=str(self.descriptor.agent_id),
                    event_type="capability_call",
                    success=success,
                    quality_score=1.0 if success else 0.0,
                    response_time=response_time,
                    metadata={
                        "capability": capability,
                        "parameters": parameters,
                        "result_size": len(str(result)) if result else 0,
                        "error": str(result.get("error", "")) if not success else None
                    }
                )

            return result

        except Exception as e:
            # Record failed interaction
            response_time = time.time() - start_time
            if caller:
                await self.record_interaction(
                    from_agent=caller,
                    to_agent=str(self.descriptor.agent_id),
                    event_type="capability_call",
                    success=False,
                    quality_score=0.0,
                    response_time=response_time,
                    metadata={
                        "capability": capability,
                        "parameters": parameters,
                        "error": str(e)
                    }
                )
            raise

    async def get_agent_reputation(self, agent_id: str) -> Dict[str, Any]:
        """Get agent reputation - combine on-chain and off-chain data"""
        # Get on-chain reputation
        chain_reputation = await self.blockchain.get_chain_reputation(agent_id)

        # Calculate off-chain reputation (combining on-chain data)
        reputation = self.reputation_engine.calculate_reputation(
            AgentID(agent_id), chain_reputation
        )

        response_data = {
            "agent_id": agent_id,
            "score": float(reputation.composite_score),
            "breakdown": {
                "technical_trust": float(reputation.technical_trust),
                "financial_reliability": float(reputation.financial_reliability),
                "social_consensus": float(reputation.social_consensus),
                "activity_level": float(reputation.activity_level)
            },
            "sources": {
                "chain": chain_reputation is not None,
                "offline": True
            }
        }

        if chain_reputation:
            response_data["chain_data"] = chain_reputation.get("chain_data", {})

        return response_data

    async def record_interaction(
            self,
            from_agent: str,
            to_agent: str,
            event_type: str,
            success: bool,
            quality_score: float = 1.0,
            response_time: float = 0.0,
            metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Record interaction event to reputation system"""
        try:
            event = InteractionEvent(
                from_agent=AgentID(from_agent),
                to_agent=AgentID(to_agent),
                event_type=event_type,
                success=success,
                quality_score=quality_score,
                response_time=response_time,
                metadata=metadata or {}
            )
            self.reputation_engine.record_interaction(event)
        except Exception as e:
            print(f"[WARN] Failed to record interaction event: {e}")

    async def generate_feedback_auth(
        self, 
        requester_id: str, 
        target_agent_id: str, 
        index_limit: int
    ) -> Optional[Dict[str, Any]]:
        """Generate feedback authorization data - service provider generates authorization data containing signature"""
        try:
            import time
            
            # Validate requester ID is valid
            if not requester_id:
                print("⚠️  Requester ID is empty")
                return None
            
            # Validate target agent ID is valid
            if not target_agent_id:
                print("⚠️  Target agent ID is empty")
                return None
            
            # Validate current agent has private key (service provider needs private key for signing)
            if not self.blockchain.has_private_key:
                print("⚠️  Current agent has no private key, cannot generate signature")
                return None
            
            # Call blockchain client to generate authorization data containing signature
            auth_data = self.blockchain.client.create_feedback_auth_signature(
                agent_id=int(target_agent_id),
                client_address=requester_id,
                index_limit=int(index_limit)  # Ensure it's integer type
            )
            
            if not auth_data or "feedback_auth_bytes" not in auth_data:
                print("❌ Failed to generate feedback authorization signature")
                return None
            
            # Convert bytes type to serializable format
            if "feedback_auth_bytes" in auth_data and isinstance(auth_data["feedback_auth_bytes"], bytes):
                auth_data["feedback_auth_bytes"] = auth_data["feedback_auth_bytes"].hex()
            
            # Add additional metadata
            auth_data.update({
                "requester_id": requester_id,
                "target_agent_id": target_agent_id,
                "index_limit": index_limit,
                "timestamp": int(time.time()),
                "generated_by": str(self.descriptor.agent_id)
            })
            
            print(f"✅ Successfully generated feedback authorization data for {target_agent_id} (contains signature)")
            return auth_data
                
        except Exception as e:
            print(f"❌ Exception generating feedback authorization: {e}")
            import traceback
            traceback.print_exc()
            return None

    async def stop(self) -> None:
        """Stop agent service"""
        print("🛑 Stopping agent service...")
        # Clean up resources
        await self.connections.close_all()
        # Set event to stop service
        if hasattr(self, '_running_event'):
            self._running_event.set()
        print("✅ Agent service stopped")