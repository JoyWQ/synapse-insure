"""Application layer configuration loading tool."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional


@dataclass
class AgentConfig:
    """Agent startup configuration - Refactored clean version."""

    agent_id: str
    port: int
    identity: Dict[str, str]
    capabilities: Dict[str, Dict[str, Any]]
    metadata: Dict[str, Any]
    private_key_file: str = ""
    # Refactoring note: delegations field has been removed, delegation functionality is implemented through market protocol

    @property
    def endpoint(self) -> str:
        return f"http://localhost:{self.port}"

    def get_capability_config(self, capability: str) -> Dict[str, Any]:
        """Get capability configuration"""
        return self.capabilities.get(capability, {})


class ConfigLoader:
    """Load AgentConfig from JSON file or memory dictionary."""

    @staticmethod
    def load(config_file: str | Path) -> AgentConfig:
        """Load agent configuration from file - Refactored clean version."""
        config_path = Path(config_file)
        if not config_path.exists():
            raise FileNotFoundError(f"Configuration file does not exist: {config_path}")

        with config_path.open("r", encoding="utf-8") as fp:
            data = json.load(fp)

        return ConfigLoader._create_agent_config(data)

    @staticmethod
    def load_from_dict(config_dict: Dict[str, Any]) -> AgentConfig:
        """Load agent configuration from memory dictionary, avoiding file IO."""
        return ConfigLoader._create_agent_config(config_dict)

    @staticmethod
    def _create_agent_config(data: Dict[str, Any]) -> AgentConfig:
        """Create AgentConfig instance from configuration data."""
        return AgentConfig(
            agent_id=data["agent_id"],
            port=data["port"],
            identity=data["identity"],
            capabilities=data["capabilities"],
            metadata=data.get("metadata", {}),
            private_key_file=data.get("private_key_file", ""),
            # Refactoring note: delegations field has been removed, delegation functionality is implemented through market protocol
        )

    @staticmethod
    def validate(config: AgentConfig) -> bool:
        required_fields = ("agent_id", "port", "identity", "capabilities")
        for field in required_fields:
            if not getattr(config, field):
                return False

        identity_required = ("address",)
        for key in identity_required:
            if key not in config.identity:
                return False

        return bool(config.capabilities)