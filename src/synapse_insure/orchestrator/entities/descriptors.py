from dataclasses import dataclass, field
from typing import Dict, List, Set
import json
from .primitives import AgentID, CapabilityURI, CryptographicIdentity, Signature


@dataclass(frozen=True)
class AgentDescriptor:
    """A2A agent descriptor - immutable digital identity declaration"""

    # 🆔 Core identity
    agent_id: AgentID
    identity: CryptographicIdentity

    # 🎯 Capability declarations - what the agent can do
    capabilities: Set[CapabilityURI] = field(default_factory=set)

    # 🌐 Communication endpoints - how to contact the agent
    endpoints: Dict[CapabilityURI, str] = field(default_factory=dict)

    # 📝 Metadata - agent's personality characteristics
    metadata: Dict[str, str] = field(default_factory=dict)

    def to_json_descriptor(self) -> str:
        """Generate A2A standard JSON descriptor - agent's digital business card"""
        descriptor = {
            "@context": "https://a2a-protocol.org/context/v1",
            "id": self.agent_id,
            "type": "Agent",
            "identity": {
                "address": self.identity.address,
                "publicKey": self.identity.public_key,
                "verificationMethod": self.identity.verification_method
            },
            "capabilities": list(self.capabilities),
            "endpoints": self.endpoints,
            "metadata": self.metadata
        }
        return json.dumps(descriptor, indent=2, ensure_ascii=False)

    @classmethod
    def from_json_descriptor(cls, json_str: str) -> 'AgentDescriptor':
        """Parse from A2A standard descriptor - starting point for building trust"""
        data = json.loads(json_str)

        return cls(
            agent_id=AgentID(data["id"]),
            identity=CryptographicIdentity(
                address=data["identity"]["address"],
                public_key=data["identity"]["publicKey"],
                verification_method=data["identity"]["verificationMethod"]
            ),
            capabilities=set(CapabilityURI(uri) for uri in data["capabilities"]),
            endpoints={CapabilityURI(k): v for k, v in data["endpoints"].items()},
            metadata=data.get("metadata", {})
        )

    def verify_ownership(self, signature: Signature, message: bytes) -> bool:
        """Verify agent's ownership of identity - mathematical proof of trust"""
        return self.identity.verify_signature(message, signature)

    def verify_signature(self, message: bytes, signature: Signature) -> bool:
        """Verify message signature - simplified implementation"""
        # Production environment would use actual cryptographic library for signature verification
        # Here we simulate the verification process, always returning True for demonstration
        print(f"   🔐 Simulating signature verification for message: {message.hex()[:16]}...")
        return True  # Simulate verification success