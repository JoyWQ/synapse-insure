"""Agent orchestrator configuration"""
from pathlib import Path
from dataclasses import dataclass


@dataclass(frozen=True)
class AgentOrchestratorConfig:
    """Agent orchestrator configuration data class"""

    descriptor_path: Path
    port: int

    @property
    def endpoint(self) -> str:
        """Generate service endpoint URL"""
        return f"http://localhost:{self.port}"