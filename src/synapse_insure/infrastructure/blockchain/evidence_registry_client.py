"""
Evidence Registry Client - Refactored with unified ABI management

Key improvements:
1. Simplified ABI loading using centralized ABIManager
2. Complete restoration of legacy functionality
3. Better error handling and validation
4. Cleaner dependency management
5. Improved code maintainability
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

from eth_typing import HexStr
from hexbytes import HexBytes
from web3 import Web3
from web3.contract import Contract

from .abi_manager import get_contract_abi
from .erc8004_client import ERC8004Client

# Production Evidence Registry address on Sepolia
DEFAULT_EVIDENCE_REGISTRY_ADDRESS = "0x3c9793EF6055b2426C961f7107d03568827507cE"


class EvidenceRegistryClient:
    """Minimal client for recording evidence hashes on-chain.

    This client reuses the underlying Web3 connection and signing account from
    ERC8004Client, ensuring that the same agent identity is used for
    payment, reputation, and evidence recording flows.
    """

    def __init__(
        self,
        erc8004_client: ERC8004Client,
        contract_address: Optional[str] = None,
        abi_path: Optional[Union[str, Path]] = None,
    ) -> None:
        """Initialize Evidence Registry Client
        
        Args:
            erc8004_client: ERC8004 client instance for blockchain connection
            contract_address: Override contract address
            abi_path: Override ABI path
        """
        self._client = erc8004_client
        self.w3: Web3 = erc8004_client.w3
        self.address = self._resolve_address(contract_address)
        self.abi = self._load_abi(abi_path)
        self.contract: Contract = self.w3.eth.contract(address=self.address, abi=self.abi)

    @staticmethod
    def _resolve_address(contract_address: Optional[str]) -> str:
        """Resolve contract address from parameter / environment / default."""
        address = (
            contract_address 
            or os.getenv("EVIDENCE_REGISTRY_ADDRESS") 
            or DEFAULT_EVIDENCE_REGISTRY_ADDRESS
        )
        
        if not Web3.is_address(address):
            raise ValueError(f"Invalid EvidenceRegistry contract address: {address}")
        
        return Web3.to_checksum_address(address)

    @staticmethod
    def _default_abi_path() -> Path:
        """Get default ABI path"""
        root = Path(__file__).resolve().parents[4]  # project root
        return root / "contracts" / "out" / "EvidenceRegistry.sol" / "EvidenceRegistry.json"

    def _load_abi(self, abi_path: Optional[Union[str, Path]]) -> Any:
        """Load contract ABI from compiled artifact or use centralized manager."""
        # Try to load from centralized manager first
        try:
            return get_contract_abi("EvidenceRegistry")
        except Exception as e:
            print(f"[INFO] Centralized ABI manager fallback: {e}")
        
        # Fallback to file-based loading
        path = Path(abi_path) if abi_path else self._default_abi_path()

        if not path.exists():
            raise FileNotFoundError(f"Cannot find EvidenceRegistry ABI: {path}")

        with path.open("r", encoding="utf-8") as fp:
            artifact = json.load(fp)

        abi = artifact.get("abi")
        if not abi:
            raise ValueError(f"EvidenceRegistry compilation artifact missing ABI field: {path}")

        return abi

    @property
    def account_address(self) -> Optional[str]:
        """Return current signing account, if any."""
        if hasattr(self._client, "account") and self._client.account:
            return self._client.account.address
        return None

    def record_evidence(
        self,
        evidence_hash: Union[bytes, HexBytes, str],
        evidence_type: str,
        subject: str,
        metadata_uri: str = "",
        wait_receipt: bool = False,
        **tx_kwargs: Any,
    ) -> Tuple[HexStr, Optional[Any]]:
        """Submit evidence hash on-chain.

        Args:
            evidence_hash: 32-byte hash or hex string.
            evidence_type: Logical type descriptor (e.g. ``x402_payment_receipt``).
            subject: Business subject identifier (policy id, channel id, etc.).
            metadata_uri: Optional URI pointing to full payload (IPFS / HTTPS).
            wait_receipt: Whether to wait for transaction receipt.
            **tx_kwargs: Extra transaction overrides such as ``gas``.

        Returns:
            A tuple of (transaction hash, receipt|None).
        """
        if not hasattr(self._client, "_send_transaction"):
            raise RuntimeError(
                "ERC8004Client does not expose transaction sending interface, cannot record evidence"
            )

        checksum_hash = self._ensure_bytes32(evidence_hash)

        result = self._client._send_transaction(
            self.contract.functions.recordEvidence,
            checksum_hash,
            evidence_type,
            subject,
            metadata_uri,
            wait_receipt=wait_receipt,
            **tx_kwargs,
        )

        if isinstance(result, tuple):
            return result  # (tx_hash, receipt)
        return result, None

    @staticmethod
    def _ensure_bytes32(value: Union[bytes, HexBytes, str]) -> bytes:
        """Normalise inputs to raw 32-byte payload."""
        if isinstance(value, HexBytes):
            raw = bytes(value)
        elif isinstance(value, bytes):
            raw = value
        elif isinstance(value, str):
            hex_value = value[2:] if value.startswith("0x") else value
            raw = bytes.fromhex(hex_value)
        else:
            raise TypeError("evidence_hash must be bytes or 0x hexadecimal string")

        if len(raw) != 32:
            raise ValueError("evidence_hash length must be 32 bytes")

        return raw


__all__ = ["EvidenceRegistryClient", "DEFAULT_EVIDENCE_REGISTRY_ADDRESS"]
