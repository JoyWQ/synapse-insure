"""Lightweight HTTP server simulating a consumer agent.

This module provides a minimal consumer agent server that:
- Accepts A2A handshake requests from marketplace and service agents
- Maintains session information
- Provides callback endpoints for agent-initiated messages
"""

from __future__ import annotations

import asyncio
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

from aiohttp import web

# Setup sys.path for imports
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


logger = logging.getLogger("ConsumerAgent")


@dataclass
class ConsumerSession:
    """Represents a consumer agent session."""
    consumer_id: str
    endpoint: str
    sessions: Dict[str, Any] = field(default_factory=dict)


class ConsumerAgentServer:
    """Lightweight consumer agent HTTP server for A2A interactions."""

    def __init__(self, consumer_id: str, port: int = 9100):
        self.consumer_id = consumer_id
        self.port = port
        self.endpoint = f"http://localhost:{port}"
        self.app = web.Application()
        self.runner: Optional[web.AppRunner] = None
        self.site: Optional[web.TCPSite] = None
        
        # Session storage: mapping provider_agent_id -> session_info
        self.sessions: Dict[str, Dict[str, Any]] = {}
        
        # Setup routes
        self._setup_routes()

    def _setup_routes(self) -> None:
        """Configure HTTP endpoint routes."""
        self.app.router.add_post("/handshake", self._handle_handshake)
        self.app.router.add_post("/callback", self._handle_callback)
        self.app.router.add_get("/health", self._handle_health)

    async def _handle_handshake(self, request: web.Request) -> web.Response:
        """Handle A2A handshake from provider agents.
        
        Supports both simple handshakes and insurance flow handshakes with context.
        
        Expected payload (simple):
            {
                "responder": "marketplace_agent",
                "responder_endpoint": "http://localhost:63374",
                "session_id": "..."
            }
        
        Expected payload (insurance flow):
            {
                "responder": "marketplace_agent",
                "responder_endpoint": "http://localhost:63374",
                "session_id": "...",
                "context": "insurance_flow",
                "context_data": {
                    "service_provider": "service_agent",
                    "service_capability": "service://text/generate"
                }
            }
        """
        try:
            data = await request.json()
            responder = data.get("responder", "unknown")
            responder_endpoint = data.get("responder_endpoint", "")
            session_id = data.get("session_id", "")
            context = data.get("context")  # 🆕
            context_data = data.get("context_data")  # 🆕
            
            # Store session info
            session_info = {
                "responder": responder,
                "responder_endpoint": responder_endpoint,
                "session_id": session_id,
                "status": "connected",
            }
            
            # 🆕 Store context if present
            if context:
                session_info["context"] = context
                session_info["context_data"] = context_data
            
            self.sessions[responder] = session_info
            
            log_msg = f"[Handshake] Connected to {responder} (session: {session_id[:12]}...)"
            if context:
                log_msg += f" | context: {context}"
            logger.info(log_msg)
            
            response_data = {
                "status": "success",
                "consumer_id": self.consumer_id,
                "consumer_endpoint": self.endpoint,
                "session_id": session_id,
            }
            
            # 🆕 Echo context back to confirm receipt
            if context:
                response_data["context_received"] = context
            
            return web.json_response(response_data)
        except Exception as e:
            logger.error(f"[Handshake] Error: {e}")
            return web.json_response({"status": "error", "error": str(e)}, status=400)

    async def _handle_callback(self, request: web.Request) -> web.Response:
        """Handle callbacks from provider agents.
        
        This is where agents can send async messages to the consumer.
        """
        try:
            data = await request.json()
            sender = data.get("sender", "unknown")
            message_type = data.get("type", "unknown")
            payload = data.get("payload", {})
            
            logger.info(f"[Callback] From {sender} | Type: {message_type}")
            
            return web.json_response({
                "status": "received",
                "consumer_id": self.consumer_id,
            })
        except Exception as e:
            logger.error(f"[Callback] Error: {e}")
            return web.json_response({"status": "error", "error": str(e)}, status=400)

    async def _handle_health(self, request: web.Request) -> web.Response:
        """Health check endpoint."""
        return web.json_response({
            "status": "ok",
            "consumer_id": self.consumer_id,
            "endpoint": self.endpoint,
            "connected_agents": list(self.sessions.keys()),
        })

    async def start(self) -> bool:
        """Start the consumer agent HTTP server."""
        try:
            self.runner = web.AppRunner(self.app)
            await self.runner.setup()
            self.site = web.TCPSite(self.runner, "localhost", self.port)
            await self.site.start()
            logger.info(f"[INFO] Consumer service started: {self.endpoint}")
            return True
        except Exception as e:
            logger.error(f"[ERROR] Consumer service startup failed: {e}")
            return False

    async def stop(self) -> None:
        """Stop the consumer agent HTTP server."""
        try:
            if self.site:
                await self.site.stop()
            if self.runner:
                await self.runner.cleanup()
            logger.info("[INFO] Consumer service stopped")
        except Exception as e:
            logger.error(f"[ERROR] Consumer service stop failed: {e}")

    def get_session_info(self, agent_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve session information for a specific agent."""
        return self.sessions.get(agent_id)

    def get_all_sessions(self) -> Dict[str, Dict[str, Any]]:
        """Retrieve all active sessions."""
        return self.sessions.copy()


async def run_consumer_server(consumer_id: str, port: int) -> None:
    """Standalone function to run consumer server (for testing)."""
    server = ConsumerAgentServer(consumer_id, port)
    started = await server.start()
    if started:
        try:
            await asyncio.Event().wait()
        except KeyboardInterrupt:
            pass
    await server.stop()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="[%(levelname)s] %(message)s"
    )
    asyncio.run(run_consumer_server("consumer_agent", 9100))

