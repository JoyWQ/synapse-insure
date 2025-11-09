"""Agent descriptor loader"""
import json
from pathlib import Path
from typing import Dict, Any

from ...entities.descriptors import AgentDescriptor, CryptographicIdentity
from ...entities.primitives import AgentID, CapabilityURI, EthereumAddress


class AgentDescriptorLoader:
    """Agent descriptor loader and parser"""

    @staticmethod
    def load(descriptor_path: Path) -> AgentDescriptor:
        """Load agent descriptor from file"""
        if not descriptor_path.exists():
            raise FileNotFoundError(f"Descriptor file does not exist: {descriptor_path}")

        with open(descriptor_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        return AgentDescriptorLoader._parse_descriptor(data)

    @staticmethod
    def _parse_descriptor(data: Dict[str, Any]) -> AgentDescriptor:
        """Parse descriptor data into AgentDescriptor object"""
        return AgentDescriptor(
            agent_id=AgentID(data["id"]),
            identity=CryptographicIdentity(
                address=EthereumAddress(data["identity"]["address"]),
                public_key=data["identity"]["publicKey"],
                verification_method=data["identity"]["verificationMethod"]
            ),
            capabilities={CapabilityURI(uri) for uri in data["capabilities"]},
            endpoints={CapabilityURI(k): v for k, v in data["endpoints"].items()},
            metadata=data.get("metadata", {})
        )