"""Blockchain interaction module."""

from .erc8004_client import (
    create_erc8004_client, 
    ERC8004Client, 
    SEPOLIA_CONFIG,
    ContractAddresses
)
from .evidence_registry_client import (
    EvidenceRegistryClient,
    DEFAULT_EVIDENCE_REGISTRY_ADDRESS
)

__all__ = [
    "create_erc8004_client",
    "ERC8004Client",
    "SEPOLIA_CONFIG",
    "ContractAddresses",
    "EvidenceRegistryClient",
    "DEFAULT_EVIDENCE_REGISTRY_ADDRESS",
]

