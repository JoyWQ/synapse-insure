"""
ERC8004 Client - Refactored with unified ABI management

Key improvements:
1. Removed hardcoded ABI definitions - using centralized ABIManager
2. Unified configuration management with SEPOLIA_CONFIG
3. Complete restoration of all legacy functionality
4. Better error handling and validation
5. Cleaner, more maintainable code structure
"""

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from eth_typing import HexStr
from eth_account.messages import encode_defunct
from web3 import Web3
from web3.contract import Contract
from web3.exceptions import ContractLogicError, TransactionNotFound
from web3.types import EventData

# Try to import POA middleware (may not be available in all web3 versions)
try:
    from web3.middleware import geth_poa_middleware
    HAS_POA_MIDDLEWARE = True
except ImportError:
    HAS_POA_MIDDLEWARE = False

from .abi_manager import get_contract_abi

# ===== Sepolia Testnet Configuration =====
# These are production addresses - DO NOT MODIFY
SEPOLIA_CONFIG = {
    "rpc_url": "https://ethereum-sepolia-rpc.publicnode.com",
    "addresses": {
        "identity_registry": "0x8004a6090Cd10A7288092483047B097295Fb8847",
        "reputation_registry": "0x8004B8FD1A363aa02fDC07635C0c5F94f6Af5B7E",
        "validation_registry": "0x8004CB39f29c09145F24Ad9dDe2A108C1A2cdfC5"
    }
}


@dataclass(frozen=True)
class ContractAddresses:
    """ERC-8004 contract addresses collection"""
    identity_registry: str
    reputation_registry: str
    validation_registry: str


class ERC8004Client:
    """ERC8004 protocol client with improved ABI management and full functionality"""
    
    def __init__(
        self, 
        network: str = "sepolia",
        private_key: Optional[str] = None,
    ):
        """Initialize ERC8004 client
        
        Args:
            network: Network name ('sepolia' for testnet)
            private_key: Private key for transaction signing (optional for read-only)
        """
        self.network = network
        self.private_key = private_key
        self.account = None
        
        # Load network configuration
        if network.lower() == "sepolia":
            config = SEPOLIA_CONFIG
        else:
            # Fallback to Sepolia if network not recognized
            config = SEPOLIA_CONFIG
        
        # Initialize Web3 connection
        self.w3 = Web3(Web3.HTTPProvider(config["rpc_url"]))
        
        # Add POA middleware for compatibility if available
        if HAS_POA_MIDDLEWARE:
            self.w3.middleware_onion.inject(geth_poa_middleware, layer=0)
        
        # Set contract addresses from configuration
        self.addresses = ContractAddresses(
            identity_registry=Web3.to_checksum_address(config["addresses"]["identity_registry"]),
            reputation_registry=Web3.to_checksum_address(config["addresses"]["reputation_registry"]),
            validation_registry=Web3.to_checksum_address(config["addresses"]["validation_registry"])
        )
        
        # Contract instances
        self.identity_contract: Optional[Contract] = None
        self.reputation_contract: Optional[Contract] = None
        self.validation_contract: Optional[Contract] = None
        
        # Initialize contracts
        self._initialize_contracts()
        
        # Configure default account when a private key is supplied
        if private_key:
            try:
                self.set_default_account(private_key)
                print(f"✅ Default account set: {self.account.address}")
            except Exception as account_error:   # pragma: no cover - logging only
                print(f"❌ Failed to configure default account: {account_error}")
                raise
    
    def _initialize_contracts(self) -> None:
        """Initialize contract instances with unified ABI management"""
        try:
            # Load ABIs using centralized manager
            identity_abi = get_contract_abi("ERC8004Identity")
            reputation_abi = get_contract_abi("ERC8004Reputation")
            validation_abi = get_contract_abi("ERC8004Validation")
            
            # Create contract instances
            self.identity_contract = self.w3.eth.contract(
                address=self.addresses.identity_registry,
                abi=identity_abi
            )
            
            self.reputation_contract = self.w3.eth.contract(
                address=self.addresses.reputation_registry,
                abi=reputation_abi
            )
            
            self.validation_contract = self.w3.eth.contract(
                address=self.addresses.validation_registry,
                abi=validation_abi
            )
            
            print("✅ ERC8004 contracts initialized successfully")
            
        except FileNotFoundError as e:
            print(f"❌ Failed to initialize contracts: {e}")
            raise
        except Exception as e:
            print(f"❌ Unexpected error initializing contracts: {e}")
            raise
    
    def set_default_account(self, private_key: str) -> str:
        """Set default account for transaction signing
        
        Args:
            private_key: Private key (with or without 0x prefix)
            
        Returns:
            Account address
        """
        # Add 0x prefix if not present
        if not private_key.startswith("0x"):
            private_key = "0x" + private_key
        
        self.account = self.w3.eth.account.from_key(private_key)
        self.private_key = private_key
        self.w3.eth.default_account = self.account.address
        
        return self.account.address
    
    def get_account_private_key(self) -> Optional[str]:
        """Get current account's private key (for signing)"""
        if self.account:
            return self.account.key.hex()
        return None
    
    def _send_transaction(
        self, 
        contract_function: Any,
        *args: Any,
        wait_receipt: bool = False,
        **kwargs: Any
    ) -> Any:
        """Generic transaction sending method
        
        Args:
            contract_function: Contract function
            *args: Function arguments
            wait_receipt: Whether to wait for transaction confirmation
            **kwargs: Additional transaction parameters
            
        Returns:
            Transaction hash or (tx_hash, receipt) tuple if wait_receipt=True
        """
        try:
            if not self.account:
                return f"error_Please call set_default_account() first to set up account"
            
            # Get basic transaction parameters
            nonce = self.w3.eth.get_transaction_count(self.account.address)
            gas_price = self.w3.eth.gas_price
            
            # Build base transaction
            base_transaction = {
                'from': self.account.address,
                'nonce': nonce,
                'gasPrice': gas_price,
                'chainId': self.w3.eth.chain_id
            }
            
            # Merge additional parameters
            base_transaction.update(kwargs)
            
            # Estimate gas
            try:
                gas_estimate = contract_function(*args).estimate_gas({
                    'from': self.account.address
                })
                base_transaction['gas'] = int(gas_estimate * 1.2)
                print(f"⛽ Estimated Gas: {gas_estimate}")
            except Exception as e:
                print(f"⚠️  Gas estimation failed, using default value: {e}")
                base_transaction['gas'] = 200000  # Default gas limit
            
            # Build transaction
            transaction = contract_function(*args).build_transaction(base_transaction)
            
            print("🔐 Signing transaction...")
            
            # Sign and send
            signed_txn = self.w3.eth.account.sign_transaction(transaction, self.account.key)
            tx_hash = self.w3.eth.send_raw_transaction(signed_txn.raw_transaction)
            
            tx_hash_hex = tx_hash.hex()
            print(f"✅ Transaction sent, hash: {tx_hash_hex}")
            
            # If waiting for confirmation is needed
            if wait_receipt:
                print("⏳ Waiting for transaction confirmation...")
                receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
                print(f"✅ Transaction confirmed! Block: {receipt.blockNumber}, Status: {receipt.status}")
                return tx_hash_hex, receipt
            else:
                return tx_hash_hex
        
        except Exception as e:
            print(f"❌ Transaction sending failed: {e}")
            return f"error_{str(e)}"
    
    async def wait_for_transaction_receipt(self, tx_hash: str, timeout: int = 120) -> Optional[Any]:
        """Wait for transaction confirmation"""
        try:
            return self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=timeout)
        except Exception as e:
            print(f"Waiting for transaction confirmation failed: {e}")
            return None
    
    # ===== Identity Registration Methods =====
    
    def register_agent(self, token_uri: str = "", wait_receipt: bool = True) -> HexStr:
        """Register agent
        
        Args:
            token_uri: Token URI
            wait_receipt: Whether to wait for transaction confirmation
            
        Returns:
            Transaction hash
        """
        try:
            if not self.identity_contract:
                return "error_Identity contract not initialized"
            
            print(f"🔗 Starting agent registration, account: {self.w3.eth.default_account}")
            print(f"📄 Token URI: {token_uri[:100]}...")
            
            # Check current account's agent count
            try:
                account_agent_count = self.get_account_agent_count(self.account.address)
                print(f"📊 Current account agent count: {account_agent_count}")
            except Exception as count_error:
                print(f"[WARN] Unable to query agent count: {count_error}")
            
            # Send registration transaction
            result = self._send_transaction(
                self.identity_contract.functions.register,
                token_uri,
                wait_receipt=wait_receipt
            )
            
            if isinstance(result, tuple):
                tx_hash, receipt = result
            else:
                tx_hash = result
            
            # If transaction is successful, get new agent ID by querying registration events
            if not tx_hash.startswith("error_") and wait_receipt:
                events = self.get_registration_events(from_block=receipt.blockNumber)
                
                if events:
                    latest_event = events[-1]
                    agent_id = latest_event.args.agentId
                    print(f"🎉 Registration successful! Agent ID: {agent_id}")
                else:
                    print("⚠️  Unable to get new agent ID, please manually query registration events")
                    agent_id = None
            
            return tx_hash
        
        except Exception as e:
            print(f"❌ Agent registration failed: {e}")
            import traceback
            traceback.print_exc()
            return f"error_{str(e)}"
    
    def get_agent_owner(self, agent_id: int) -> str:
        """Get agent owner address"""
        if not self.identity_contract:
            raise ValueError("Identity contract not initialized")
        return self.identity_contract.functions.ownerOf(agent_id).call()
    
    def get_account_agent_count(self, address: str) -> int:
        """Get number of agents owned by address"""
        if not self.identity_contract:
            raise ValueError("Identity contract not initialized")
        return self.identity_contract.functions.balanceOf(address).call()
    
    def get_registration_events(self, from_block: int = 0, to_block: str = "latest") -> List[EventData]:
        """Get registration events"""
        try:
            if not self.identity_contract:
                raise ValueError("Identity contract not initialized")
            
            current_block = self.w3.eth.block_number
            print(f"📊 Current block number: {current_block}")
            
            # Limit query range to avoid exceeding RPC limits
            if to_block == "latest":
                actual_to_block = current_block
            else:
                actual_to_block = int(to_block)
            
            # Ensure query range doesn't exceed 50000 blocks
            if actual_to_block - from_block > 50000:
                adjusted_from_block = actual_to_block - 50000
                print(f"🔍 Querying registration events: from_block={adjusted_from_block}, to_block={actual_to_block} (adjusted range)")
            else:
                adjusted_from_block = from_block
                print(f"🔍 Querying registration events: from_block={adjusted_from_block}, to_block={actual_to_block}")
            
            # Use correct web3.py parameters
            events = self.identity_contract.events.Registered.get_logs(
                from_block=adjusted_from_block, 
                to_block=actual_to_block
            )
            print(f"✅ Found {len(events)} registration events")
            
            # Print event details for debugging
            for i, event in enumerate(events):
                print(f"   Event {i+1}: agentId={event.args.agentId}, owner={event.args.owner}")
            
            return events
        
        except Exception as e:
            print(f"❌ Failed to query registration events: {e}")
            import traceback
            traceback.print_exc()
            return []
    
    def get_token_uri(self, agent_id: int) -> str:
        """Get agent's Token URI"""
        if not self.identity_contract:
            raise ValueError("Identity contract not initialized")
        return self.identity_contract.functions.tokenURI(agent_id).call()
    
    # ===== Reputation Registry Methods =====
    
    def get_reputation_summary(self, agent_id: int) -> Tuple[int, int]:
        """Get agent reputation summary (feedback count, average score)"""
        if not self.reputation_contract:
            raise ValueError("Reputation contract not initialized")
        
        result = self.reputation_contract.functions.getSummary(
            agent_id, [], b'\x00'*32, b'\x00'*32
        ).call()
        return result  # (count, averageScore)
    
    def get_last_feedback_index(self, agent_id: int, client_address: str) -> int:
        """Get last feedback index"""
        if not self.reputation_contract:
            raise ValueError("Reputation contract not initialized")
        return self.reputation_contract.functions.getLastIndex(agent_id, client_address).call()
    
    def give_feedback(
        self,
        agent_id: int,
        score: int,
        feedback_uri: str = "",
        feedback_auth: bytes = None,
        wait_receipt: bool = False
    ) -> HexStr:
        """Provide reputation feedback for agent
        
        Args:
            agent_id: Agent ID
            score: Score (0-100)
            feedback_uri: Feedback URI
            feedback_auth: Feedback authorization data provided by service provider (289 bytes)
            wait_receipt: Whether to wait for transaction confirmation
            
        Returns:
            Transaction hash
        """
        try:
            if not self.account:
                return "error_Please call set_default_account() first to set up client account"
            
            if not self.reputation_contract:
                raise ValueError("Reputation contract not initialized")
            
            # Validate authorization data
            if not feedback_auth:
                return "error_Missing feedback authorization data"
            
            if len(feedback_auth) != 289:
                return f"error_Authorization data length error: {len(feedback_auth)} bytes (should be 289 bytes)"
            
            # Prepare bytes32 parameters (32-byte zero values)
            empty_bytes32 = b'\x00' * 32
            feedback_hash = self.w3.keccak(text=feedback_uri) if feedback_uri else b'\x00' * 32
            
            print(f"🎯 Submitting reputation feedback: Agent {agent_id}, Score {score}")
            
            # Send transaction
            result = self._send_transaction(
                self.reputation_contract.functions.giveFeedback,
                agent_id,
                score,
                empty_bytes32,  # tag1
                empty_bytes32,  # tag2
                feedback_uri,
                feedback_hash,
                feedback_auth,
                wait_receipt=wait_receipt
            )
            
            if isinstance(result, tuple):
                return result[0]  # Return tx_hash
            return result
        
        except Exception as e:
            print(f"❌ Reputation feedback failed: {e}")
            import traceback
            traceback.print_exc()
            return f"error_{str(e)}"
    
    def create_feedback_auth_signature(
        self,
        agent_id: int,
        client_address: str,
        index_limit: int
    ) -> Dict[str, Any]:
        """Create feedback authorization data - service provider generates authorization credentials
        
        Args:
            agent_id: Agent ID
            client_address: Client address
            index_limit: Feedback index limit
            
        Returns:
            Dictionary with authorization data
        """
        try:
            # Set expiration time (1 hour later)
            expiry = int(time.time()) + 3600
            
            # Create FeedbackAuth structure data
            feedback_auth_data = {
                "agent_id": agent_id,
                "client_address": client_address,
                "index_limit": index_limit,
                "expiry": expiry,
                "chain_id": self.w3.eth.chain_id,
                "identity_registry": self.addresses.identity_registry,
                "signer_address": self.account.address
            }
            
            # ABI encode FeedbackAuth structure (first 224 bytes)
            from eth_abi import encode
            auth_bytes = encode(
                ['uint256', 'address', 'uint64', 'uint256', 'uint256', 'address', 'address'],
                [
                    feedback_auth_data["agent_id"],
                    feedback_auth_data["client_address"],
                    feedback_auth_data["index_limit"],
                    feedback_auth_data["expiry"],
                    feedback_auth_data["chain_id"],
                    feedback_auth_data["identity_registry"],
                    feedback_auth_data["signer_address"]
                ]
            )
            
            # Construct message hash for signing
            raw_hash = self.w3.keccak(auth_bytes)
            message = encode_defunct(primitive=raw_hash)
            
            # Sign with current account private key
            signed_message = self.w3.eth.account.sign_message(message, private_key=self.account.key)
            
            # Combine structure data and signature (total 289 bytes: 224 bytes structure + 65 bytes signature)
            feedback_auth = auth_bytes + signed_message.signature
            
            # Return complete authorization data to client
            return {
                "feedback_auth": feedback_auth.hex(),
                "feedback_auth_bytes": feedback_auth,
                "message_hash": raw_hash.hex(),
                "auth_data": feedback_auth_data
            }
        
        except Exception as e:
            print(f"Failed to create feedback authorization: {e}")
            import traceback
            traceback.print_exc()
            return {}
    
    # ===== Validation Registry Methods =====
    
    def get_agent_validations(self, agent_id: int) -> List[str]:
        """Get agent validation records"""
        if not self.validation_contract:
            raise ValueError("Validation contract not initialized")
        return self.validation_contract.functions.getAgentValidations(agent_id).call()
    
    def get_validation_summary(self, agent_id: int) -> Tuple[int, int]:
        """Get agent validation summary (validation count, average response score)"""
        if not self.validation_contract:
            raise ValueError("Validation contract not initialized")
        
        result = self.validation_contract.functions.getSummary(agent_id, [], b'\x00'*32).call()
        return result  # (count, avgResponse)
    
    def submit_validation_request(
        self, 
        validator: str, 
        agent_id: int, 
        request_uri: str,
        wait_receipt: bool = False
    ) -> HexStr:
        """Submit validation request"""
        if not self.validation_contract:
            raise ValueError("Validation contract not initialized")
        
        request_hash = Web3.keccak(text=request_uri)
        
        result = self._send_transaction(
            self.validation_contract.functions.validationRequest,
            validator, agent_id, request_uri, request_hash,
            wait_receipt=wait_receipt
        )
        
        if isinstance(result, tuple):
            return result[0]  # Return tx_hash
        return result
    
    # ===== Utility Methods =====
    
    def is_connected(self) -> bool:
        """Check blockchain connection status"""
        return self.w3.is_connected()
    
    def get_latest_block(self) -> int:
        """Get latest block number"""
        return self.w3.eth.block_number
    
    def get_account_balance(self) -> int:
        """Get current account balance (wei)"""
        if self.account:
            return self.w3.eth.get_balance(self.account.address)
        return 0


def create_erc8004_client(
    network: str = "sepolia", 
    private_key: Optional[str] = None
) -> ERC8004Client:
    """Create ERC-8004 client instance
    
    Args:
        network: Network name ('sepolia' for testnet)
        private_key: Private key for transaction signing (optional)
        
    Returns:
        Initialized ERC8004Client instance
    """
    return ERC8004Client(network, private_key)


__all__ = ["ERC8004Client", "create_erc8004_client", "SEPOLIA_CONFIG", "ContractAddresses"]
