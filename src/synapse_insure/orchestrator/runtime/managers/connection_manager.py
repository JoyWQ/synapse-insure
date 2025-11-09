"""Connection manager - manages connection status between agents"""
import time
from typing import Dict, List, Optional
from web3 import Web3


class ConnectionManager:
    """Manages connection status and sessions between agents"""

    def __init__(self):
        self.connections: Dict[str, Dict] = {}  # agent_id -> connection_info

    def add_connection(self, agent_id: str, endpoint: str, protocol_data: Optional[Dict] = None) -> str:
        """Add new connection and return session ID"""
        session_id = Web3.keccak(
            text=f"{agent_id}_{endpoint}_{time.time()}"
        ).hex()[:16]  # Use shorter session ID

        self.connections[agent_id] = {
            "endpoint": endpoint,
            "session_id": session_id,
            "established_at": time.time(),
            "last_activity": time.time(),
            "protocol_data": protocol_data or {},
            "protocol_version": "a2a_v1"
        }

        return session_id

    def remove_connection(self, agent_id: str) -> bool:
        """Remove connection, return whether removal was successful"""
        if agent_id in self.connections:
            del self.connections[agent_id]
            return True
        return False

    def get_connection(self, agent_id: str) -> Optional[Dict]:
        """Get connection information, update last activity time"""
        connection = self.connections.get(agent_id)
        if connection:
            connection["last_activity"] = time.time()
        return connection

    def update_connection_activity(self, agent_id: str) -> bool:
        """Update connection activity time"""
        if agent_id in self.connections:
            self.connections[agent_id]["last_activity"] = time.time()
            return True
        return False

    def list_connections(self) -> List[Dict]:
        """List all active connections"""
        return [
            {
                "agent_id": agent_id,
                "endpoint": info["endpoint"],
                "session_id": info["session_id"],
                "established_at": info["established_at"],
                "last_activity": info["last_activity"]
            }
            for agent_id, info in self.connections.items()
        ]

    def has_connection(self, agent_id: str) -> bool:
        """Check if active connection exists"""
        return agent_id in self.connections

    def get_connection_count(self) -> int:
        """Get number of active connections"""
        return len(self.connections)

    def cleanup_inactive_connections(self, max_inactive_time: float = 3600) -> List[str]:
        """Clean up inactive connections, return list of cleaned agent IDs"""
        current_time = time.time()
        inactive_agents = []

        for agent_id, info in list(self.connections.items()):
            if current_time - info["last_activity"] > max_inactive_time:
                inactive_agents.append(agent_id)
                del self.connections[agent_id]

        return inactive_agents

    async def close_all(self):
        """Close all connections"""
        self.connections.clear()