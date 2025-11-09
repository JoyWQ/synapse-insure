"""
Descriptor builder - unified Agent descriptor generation logic

Responsibilities:
1. Generate ERC-8004 standard descriptor from AgentConfig
2. Eliminate duplicate logic in decorators.py and test code
3. Provide clear API for orchestration layer and testing
"""

import json
from pathlib import Path
from typing import Dict, Any

from synapse_insure.bridge.config_loader import AgentConfig


class DescriptorBuilder:
    """Agent descriptor builder - unified descriptor generation"""
    
    @staticmethod
    def from_config(
        agent_config: AgentConfig,
        override_port: int = None,
        override_private_key_file: str = None
    ) -> Dict[str, Any]:
        """
        Generate ERC-8004 standard descriptor from AgentConfig
        
        Args:
            agent_config: Agent configuration object
            override_port: Override port (dynamically allocated during testing)
            override_private_key_file: Override private key file path
            
        Returns:
            ERC-8004 standard descriptor dictionary
        """
        port = override_port if override_port is not None else agent_config.port
        private_key_file = override_private_key_file if override_private_key_file is not None else agent_config.private_key_file
        
        return {
            "@context": "https://a2a-protocol.org/context/v1",
            "id": agent_config.agent_id,
            "type": "Agent",
            "identity": {
                "address": agent_config.identity["address"],
                "publicKey": agent_config.identity.get("public_key", ""),
                "verificationMethod": agent_config.identity.get("verification_method", "secp256k1"),
            },
            "capabilities": list(agent_config.capabilities.keys()),
            "endpoints": {
                capability: capability_config.get("endpoint", f"/{capability.replace('://', '/')}")
                for capability, capability_config in agent_config.capabilities.items()
            },
            "metadata": {
                **agent_config.metadata,
                "port": port,
                "agent_id": agent_config.agent_id,
            },
            "private_key_file": private_key_file,
        }
    
    @staticmethod
    def save_to_file(descriptor: Dict[str, Any], file_path: Path) -> Path:
        """
        Save descriptor to file
        
        Args:
            descriptor: descriptor dictionary
            file_path: target file path
            
        Returns:
            saved file path
        """
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with file_path.open("w", encoding="utf-8") as f:
            json.dump(descriptor, f, indent=2, ensure_ascii=False)
        return file_path
    
    @staticmethod
    def build_and_save(
        agent_config: AgentConfig,
        file_path: Path,
        override_port: int = None,
        override_private_key_file: str = None
    ) -> Path:
        """
        Build and save descriptor (one-step completion)
        
        Args:
            agent_config: Agent configuration object
            file_path: target file path
            override_port: override port
            override_private_key_file: override private key file path
            
        Returns:
            saved file path
        """
        descriptor = DescriptorBuilder.from_config(
            agent_config,
            override_port=override_port,
            override_private_key_file=override_private_key_file
        )
        return DescriptorBuilder.save_to_file(descriptor, file_path)

