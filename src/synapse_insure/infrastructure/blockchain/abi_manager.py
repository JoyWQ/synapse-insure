"""
Unified ABI Manager - Centralized ABI management for all blockchain contracts

Design Principles:
1. Single source of truth for all ABI definitions
2. Support for both compiled ABI files and fallback definitions
3. Caching mechanism for performance optimization
4. Graceful fallback handling
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


class ABIManager:
    """Centralized ABI manager for all blockchain contracts"""
    
    def __init__(self, project_root: Optional[Path] = None):
        """Initialize ABI manager
        
        Args:
            project_root: Project root directory (defaults to auto-detection)
        """
        self.project_root = project_root or self._detect_project_root()
        self.contracts_dir = self.project_root / "contracts"
        self.abi_cache: Dict[str, List[Dict]] = {}
    
    @staticmethod
    def _detect_project_root() -> Path:
        """Detect project root directory"""
        current_file = Path(__file__).resolve()
        # Navigate up to find project root (contains pyproject.toml)
        for parent in [current_file] + list(current_file.parents):
            if (parent / "pyproject.toml").exists():
                return parent
        # Fallback to current file's parent
        return current_file.parents[3]  # src/synapse_insure/infrastructure/blockchain
    
    def get_compiled_abi_path(self, contract_name: str) -> Path:
        """Get path to compiled ABI file
        
        Args:
            contract_name: Contract name (without .sol extension)
            
        Returns:
            Path to compiled ABI JSON file
        """
        return self.contracts_dir / "out" / f"{contract_name}.sol" / f"{contract_name}.json"
    
    def load_abi_from_file(self, contract_name: str) -> Optional[List[Dict]]:
        """Load ABI from compiled contract file
        
        Args:
            contract_name: Contract name
            
        Returns:
            ABI definition or None if file not found
        """
        abi_path = self.get_compiled_abi_path(contract_name)
        
        if not abi_path.exists():
            return None
        
        try:
            with abi_path.open("r", encoding="utf-8") as f:
                artifact = json.load(f)
            
            abi = artifact.get("abi")
            if not abi:
                raise ValueError(f"ABI field missing in {abi_path}")
            
            return abi
            
        except (json.JSONDecodeError, ValueError, IOError) as e:
            print(f"⚠️ Failed to load ABI from {abi_path}: {e}")
            return None
    
    @lru_cache(maxsize=10)
    def get_abi(self, contract_name: str, use_fallback: bool = True) -> List[Dict]:
        """Get ABI for contract with caching and fallback support
        
        Args:
            contract_name: Contract name
            use_fallback: Whether to use fallback ABI if file not found
            
        Returns:
            ABI definition
            
        Raises:
            FileNotFoundError: If ABI file not found and no fallback available
        """
        # Check memory cache first
        if contract_name in self.abi_cache:
            print(f"📦 Using cached ABI for {contract_name}")
            return self.abi_cache[contract_name]
        
        # Try to load from compiled file
        try:
            abi = self.load_abi_from_file(contract_name)
            
            if abi is not None:
                # Validate ABI structure
                self._validate_abi_structure(abi, contract_name)
                
                # Cache the ABI
                self.abi_cache[contract_name] = abi
                print(f"✅ Loaded ABI for {contract_name} from compiled file")
                return abi
                
        except Exception as e:
            print(f"⚠️ Failed to load ABI from file for {contract_name}: {e}")
        
        # Use fallback if available and requested
        if use_fallback:
            try:
                fallback_abi = self._get_fallback_abi(contract_name)
                if fallback_abi:
                    # Validate fallback ABI
                    self._validate_abi_structure(fallback_abi, contract_name)
                    
                    print(f"⚠️ Using fallback ABI for {contract_name} (compiled file not found)")
                    self.abi_cache[contract_name] = fallback_abi
                    return fallback_abi
                    
            except Exception as e:
                print(f"⚠️ Fallback ABI failed for {contract_name}: {e}")
        
        raise FileNotFoundError(
            f"ABI for {contract_name} not found. "
            f"Please run 'forge build' to compile contracts or provide fallback ABI."
        )
    
    def _validate_abi_structure(self, abi: List[Dict], contract_name: str) -> None:
        """Validate ABI structure for basic correctness
        
        Args:
            abi: ABI to validate
            contract_name: Contract name for error messages
            
        Raises:
            ValueError: If ABI structure is invalid
        """
        if not isinstance(abi, list):
            raise ValueError(f"ABI for {contract_name} must be a list")
        
        if len(abi) == 0:
            raise ValueError(f"ABI for {contract_name} is empty")
        
        # Check that each item has required fields
        for i, item in enumerate(abi):
            if not isinstance(item, dict):
                raise ValueError(f"ABI item {i} for {contract_name} must be a dictionary")
            
            # Check for required fields
            if "type" not in item:
                raise ValueError(f"ABI item {i} for {contract_name} missing 'type' field")
            
            # Validate function items
            if item["type"] == "function":
                if "name" not in item:
                    raise ValueError(f"Function ABI item {i} for {contract_name} missing 'name' field")
                if "inputs" not in item:
                    raise ValueError(f"Function ABI item {i} for {contract_name} missing 'inputs' field")
    
    def _get_fallback_abi(self, contract_name: str) -> Optional[List[Dict]]:
        """Get fallback ABI definition for known contracts"""
        fallbacks = {
            "EvidenceRegistry": self._get_evidence_registry_fallback_abi,
            "ERC8004Identity": self._get_erc8004_identity_fallback_abi,
            "ERC8004Reputation": self._get_erc8004_reputation_fallback_abi,
            "ERC8004Validation": self._get_erc8004_validation_fallback_abi,
        }
        
        fallback_func = fallbacks.get(contract_name)
        return fallback_func() if fallback_func else None
    
    def _get_evidence_registry_fallback_abi(self) -> List[Dict]:
        """Fallback ABI for EvidenceRegistry contract"""
        return [
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "bytes32", "name": "evidenceHash", "type": "bytes32"},
                    {"indexed": False, "internalType": "string", "name": "evidenceType", "type": "string"},
                    {"indexed": False, "internalType": "string", "name": "subject", "type": "string"},
                    {"indexed": False, "internalType": "string", "name": "metadataUri", "type": "string"},
                    {"indexed": True, "internalType": "address", "name": "reporter", "type": "address"},
                    {"indexed": False, "internalType": "uint256", "name": "timestamp", "type": "uint256"}
                ],
                "name": "EvidenceRecorded",
                "type": "event"
            },
            {
                "inputs": [
                    {"internalType": "bytes32", "name": "evidenceHash", "type": "bytes32"},
                    {"internalType": "string", "name": "evidenceType", "type": "string"},
                    {"internalType": "string", "name": "subject", "type": "string"},
                    {"internalType": "string", "name": "metadataUri", "type": "string"}
                ],
                "name": "recordEvidence",
                "outputs": [],
                "stateMutability": "nonpayable",
                "type": "function"
            }
        ]
    
    def _get_erc8004_identity_fallback_abi(self) -> List[Dict]:
        """Minimal fallback ABI for ERC8004 Identity Registry"""
        return [
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"indexed": False, "internalType": "string", "name": "tokenURI", "type": "string"},
                    {"indexed": True, "internalType": "address", "name": "owner", "type": "address"}
                ],
                "name": "Registered",
                "type": "event"
            },
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"indexed": True, "internalType": "string", "name": "indexedKey", "type": "string"},
                    {"indexed": False, "internalType": "string", "name": "key", "type": "string"},
                    {"indexed": False, "internalType": "bytes", "name": "value", "type": "bytes"}
                ],
                "name": "MetadataSet",
                "type": "event"
            },
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"indexed": False, "internalType": "string", "name": "newUri", "type": "string"},
                    {"indexed": True, "internalType": "address", "name": "updatedBy", "type": "address"}
                ],
                "name": "UriUpdated",
                "type": "event"
            },
            {
                "inputs": [{"internalType": "string", "name": "tokenUri", "type": "string"}],
                "name": "register",
                "outputs": [{"internalType": "uint256", "name": "agentId", "type": "uint256"}],
                "stateMutability": "nonpayable",
                "type": "function"
            },
            {
                "inputs": [{"internalType": "uint256", "name": "tokenId", "type": "uint256"}],
                "name": "ownerOf",
                "outputs": [{"internalType": "address", "name": "", "type": "address"}],
                "stateMutability": "view",
                "type": "function"
            },
            {
                "inputs": [{"internalType": "address", "name": "owner", "type": "address"}],
                "name": "balanceOf",
                "outputs": [{"internalType": "uint256", "name": "", "type": "uint256"}],
                "stateMutability": "view",
                "type": "function"
            },
            {
                "inputs": [{"internalType": "uint256", "name": "tokenId", "type": "uint256"}],
                "name": "tokenURI",
                "outputs": [{"internalType": "string", "name": "", "type": "string"}],
                "stateMutability": "view",
                "type": "function"
            }
        ]
    
    def _get_erc8004_reputation_fallback_abi(self) -> List[Dict]:
        """Minimal fallback ABI for ERC8004 Reputation Registry"""
        return [
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"indexed": True, "internalType": "address", "name": "clientAddress", "type": "address"},
                    {"indexed": False, "internalType": "uint8", "name": "score", "type": "uint8"},
                    {"indexed": True, "internalType": "bytes32", "name": "tag1", "type": "bytes32"},
                    {"indexed": False, "internalType": "bytes32", "name": "tag2", "type": "bytes32"},
                    {"indexed": False, "internalType": "string", "name": "feedbackUri", "type": "string"},
                    {"indexed": False, "internalType": "bytes32", "name": "feedbackHash", "type": "bytes32"}
                ],
                "name": "NewFeedback",
                "type": "event"
            },
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"indexed": True, "internalType": "address", "name": "clientAddress", "type": "address"},
                    {"indexed": True, "internalType": "uint64", "name": "feedbackIndex", "type": "uint64"}
                ],
                "name": "FeedbackRevoked",
                "type": "event"
            },
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"indexed": True, "internalType": "address", "name": "clientAddress", "type": "address"},
                    {"indexed": False, "internalType": "uint64", "name": "feedbackIndex", "type": "uint64"},
                    {"indexed": True, "internalType": "address", "name": "responder", "type": "address"},
                    {"indexed": False, "internalType": "string", "name": "responseUri", "type": "string"},
                    {"indexed": False, "internalType": "bytes32", "name": "responseHash", "type": "bytes32"}
                ],
                "name": "ResponseAppended",
                "type": "event"
            },
            {
                "inputs": [
                    {"internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"internalType": "uint8", "name": "score", "type": "uint8"},
                    {"internalType": "bytes32", "name": "tag1", "type": "bytes32"},
                    {"internalType": "bytes32", "name": "tag2", "type": "bytes32"},
                    {"internalType": "string", "name": "feedbackUri", "type": "string"},
                    {"internalType": "bytes32", "name": "feedbackHash", "type": "bytes32"},
                    {"internalType": "bytes", "name": "feedbackAuth", "type": "bytes"}
                ],
                "name": "giveFeedback",
                "outputs": [],
                "stateMutability": "nonpayable",
                "type": "function"
            },
            {
                "inputs": [
                    {"internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"internalType": "address[]", "name": "clientAddresses", "type": "address[]"},
                    {"internalType": "bytes32", "name": "tag1", "type": "bytes32"},
                    {"internalType": "bytes32", "name": "tag2", "type": "bytes32"}
                ],
                "name": "getSummary",
                "outputs": [
                    {"internalType": "uint64", "name": "count", "type": "uint64"},
                    {"internalType": "uint8", "name": "averageScore", "type": "uint8"}
                ],
                "stateMutability": "view",
                "type": "function"
            },
            {
                "inputs": [
                    {"internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"internalType": "address", "name": "clientAddress", "type": "address"}
                ],
                "name": "getLastIndex",
                "outputs": [{"internalType": "uint64", "name": "", "type": "uint64"}],
                "stateMutability": "view",
                "type": "function"
            }
        ]
    
    def _get_erc8004_validation_fallback_abi(self) -> List[Dict]:
        """Minimal fallback ABI for ERC8004 Validation Registry"""
        return [
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "address", "name": "validatorAddress", "type": "address"},
                    {"indexed": True, "internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"indexed": False, "internalType": "string", "name": "requestUri", "type": "string"},
                    {"indexed": True, "internalType": "bytes32", "name": "requestHash", "type": "bytes32"}
                ],
                "name": "ValidationRequest",
                "type": "event"
            },
            {
                "anonymous": False,
                "inputs": [
                    {"indexed": True, "internalType": "address", "name": "validatorAddress", "type": "address"},
                    {"indexed": True, "internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"indexed": True, "internalType": "bytes32", "name": "requestHash", "type": "bytes32"},
                    {"indexed": False, "internalType": "uint8", "name": "response", "type": "uint8"},
                    {"indexed": False, "internalType": "string", "name": "responseUri", "type": "string"},
                    {"indexed": False, "internalType": "bytes32", "name": "responseHash", "type": "bytes32"},
                    {"indexed": False, "internalType": "bytes32", "name": "tag", "type": "bytes32"}
                ],
                "name": "ValidationResponse",
                "type": "event"
            },
            {
                "inputs": [
                    {"internalType": "address", "name": "validatorAddress", "type": "address"},
                    {"internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"internalType": "string", "name": "requestUri", "type": "string"},
                    {"internalType": "bytes32", "name": "requestHash", "type": "bytes32"}
                ],
                "name": "validationRequest",
                "outputs": [],
                "stateMutability": "nonpayable",
                "type": "function"
            },
            {
                "inputs": [
                    {"internalType": "bytes32", "name": "requestHash", "type": "bytes32"},
                    {"internalType": "uint8", "name": "response", "type": "uint8"},
                    {"internalType": "string", "name": "responseUri", "type": "string"},
                    {"internalType": "bytes32", "name": "responseHash", "type": "bytes32"},
                    {"internalType": "bytes32", "name": "tag", "type": "bytes32"}
                ],
                "name": "validationResponse",
                "outputs": [],
                "stateMutability": "nonpayable",
                "type": "function"
            },
            {
                "inputs": [
                    {"internalType": "uint256", "name": "agentId", "type": "uint256"},
                    {"internalType": "address[]", "name": "validatorAddresses", "type": "address[]"},
                    {"internalType": "bytes32", "name": "tag", "type": "bytes32"}
                ],
                "name": "getSummary",
                "outputs": [
                    {"internalType": "uint64", "name": "count", "type": "uint64"},
                    {"internalType": "uint8", "name": "avgResponse", "type": "uint8"}
                ],
                "stateMutability": "view",
                "type": "function"
            },
            {
                "inputs": [{"internalType": "uint256", "name": "agentId", "type": "uint256"}],
                "name": "getAgentValidations",
                "outputs": [{"internalType": "bytes32[]", "name": "", "type": "bytes32[]"}],
                "stateMutability": "view",
                "type": "function"
            }
        ]
    
    def clear_cache(self) -> None:
        """Clear ABI cache"""
        self.abi_cache.clear()
        self.get_abi.cache_clear()


# Global singleton instance
_abi_manager = ABIManager()


def get_abi_manager() -> ABIManager:
    """Get global ABI manager instance"""
    return _abi_manager


def get_contract_abi(contract_name: str, use_fallback: bool = True) -> List[Dict]:
    """Convenience function to get contract ABI"""
    return _abi_manager.get_abi(contract_name, use_fallback)


__all__ = ["ABIManager", "get_abi_manager", "get_contract_abi"]