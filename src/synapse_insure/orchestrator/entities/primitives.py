from typing import NewType, Literal
from dataclasses import dataclass

# 🔐 Type-safe primitives - Catch business logic errors at compile time
AgentID = NewType('AgentID', str)
CapabilityURI = NewType('CapabilityURI', str)
TransactionHash = NewType('TransactionHash', str)
EthereumAddress = NewType('EthereumAddress', str)
Signature = NewType('Signature', bytes)
Nonce = NewType('Nonce', str)


# 🎯 Value objects - Immutable data entities
@dataclass(frozen=True)
class CryptographicIdentity:
    """Agent's cryptographic identity - Mathematical foundation of trust"""
    address: EthereumAddress
    public_key: str
    verification_method: Literal["secp256k1", "ed25519"] = "secp256k1"

    def __post_init__(self):
        """Compile-time validation - Ensure eternal data correctness"""
        if not self.address.startswith('0x'):
            raise ValueError("Ethereum address must start with 0x")