"""X402 micropayment protocol implementation - lightweight off-chain payment channel protocol"""

import asyncio
import json
import time
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Dict, Optional, List, Tuple, Any
from uuid import uuid4

from eth_account.messages import encode_defunct
from web3 import Web3

from ...infrastructure.blockchain.erc8004_client import ERC8004Client


class PaymentStatus(Enum):
    """Payment status enumeration"""
    PENDING = "pending"      # Payment channel being created
    OPEN = "open"           # Payment channel opened
    ACTIVE = "active"       # Payment in progress
    CLOSING = "closing"     # Payment channel closing
    CLOSED = "closed"       # Payment channel closed
    FAILED = "failed"       # Payment failed


@dataclass
class PaymentChannel:
    """Payment channel data structure"""
    channel_id: str
    sender_address: str
    receiver_address: str
    total_amount: Decimal
    timeout_blocks: int
    status: PaymentStatus
    created_at: float
    updated_at: float
    metadata: Dict[str, Any]
    
    # Payment status
    paid_amount: Decimal = Decimal("0")
    last_payment_nonce: int = 0
    closing_signature: Optional[str] = None
    payment_history: Dict[int, Dict[str, Any]] = field(default_factory=dict)


class X402PaymentProtocol:
    """X402 micropayment protocol implementation - off-chain payment channel based on ERC-8004"""
    
    def __init__(self, erc8004_client: ERC8004Client, network: str = "sepolia"):
        """Initialize X402 payment protocol
        
        Args:
            erc8004_client: ERC-8004 client instance
            network: Network name
        """
        self.erc8004_client = erc8004_client
        self.network = network
        self._channels: Dict[str, PaymentChannel] = {}
        
        # X402 protocol configuration
        self.config = {
            "min_channel_amount": Decimal("0.001"),  # Minimum channel amount
            "max_channel_amount": Decimal("10000.0"),   # Maximum channel amount
            "default_timeout": 100,                   # Default timeout blocks
            "gas_limit": 200000,                      # Gas limit
        }
    
    async def create_payment_channel(
        self, 
        receiver_address: str,
        total_amount: Decimal,
        timeout_blocks: Optional[int] = None
    ) -> Tuple[str, PaymentChannel]:
        """Create payment channel
        
        Args:
            receiver_address: Receiver address
            total_amount: Total channel amount
            timeout_blocks: Timeout blocks
            
        Returns:
            (Channel ID, Payment channel object)
        """
        # Validate parameters
        if not self._validate_channel_params(total_amount, timeout_blocks):
            raise ValueError("Channel parameter validation failed")
        
        # Get sender address
        if not hasattr(self.erc8004_client, 'account'):
            raise RuntimeError("Please set ERC-8004 client account first")
        
        sender_address = self.erc8004_client.account.address
        
        # Generate unique channel ID
        channel_id = f"x402_{uuid4().hex[:16]}"
        
        # Create payment channel object
        channel = PaymentChannel(
            channel_id=channel_id,
            sender_address=sender_address,
            receiver_address=receiver_address,
            total_amount=total_amount,
            timeout_blocks=timeout_blocks or self.config["default_timeout"],
            status=PaymentStatus.PENDING,
            created_at=time.time(),
            updated_at=time.time(),
            metadata={
                "network": self.network,
                "protocol_version": "1.0",
                "created_by": "synapse_insure"
            }
        )
        
        # Store channel
        self._channels[channel_id] = channel
        
        # Asynchronously open channel (simulate on-chain operation)
        asyncio.create_task(self._open_channel_async(channel_id))
        
        return channel_id, channel
    
    async def make_payment(
        self, 
        channel_id: str, 
        amount: Decimal,
        payment_nonce: Optional[int] = None
    ) -> Tuple[bool, str]:
        """Make payment within payment channel
        
        Args:
            channel_id: Channel ID
            amount: Payment amount
            payment_nonce: Payment nonce (optional, auto-incremented)
            
        Returns:
            (Payment success status, Payment proof signature)
        """
        # Get payment channel
        channel = self._get_channel(channel_id)
        
        # Validate payment conditions
        if not self._validate_payment_conditions(channel, amount, payment_nonce):
            return False, "Payment condition validation failed"
        
        # Generate payment proof
        payment_proof = await self._generate_payment_proof(channel, amount, payment_nonce)
        
        # Update channel status
        channel.paid_amount += amount
        channel.last_payment_nonce = payment_nonce or channel.last_payment_nonce + 1
        channel.updated_at = time.time()
        
        return True, payment_proof
    
    async def verify_payment(
        self, 
        channel_id: str, 
        payment_proof: str,
        amount: Decimal,
        payment_nonce: int
    ) -> bool:
        """Verify payment proof
        
        Args:
            channel_id: Channel ID
            payment_proof: Payment proof
            amount: Payment amount
            payment_nonce: Payment nonce
            
        Returns:
            Whether the payment proof is valid
        """
        # Get payment channel
        channel = self._get_channel(channel_id)
        
        # Verify payment proof
        return await self._verify_payment_proof(channel, payment_proof, amount, payment_nonce)
    
    async def close_channel(self, channel_id: str, final_amount: Optional[Decimal] = None) -> bool:
        """Close payment channel
        
        Args:
            channel_id: Channel ID
            final_amount: Final payment amount (optional, defaults to paid amount)
            
        Returns:
            Whether channel closure was successful
        """
        # Get payment channel
        channel = self._get_channel(channel_id)
        
        # Validate channel status
        if channel.status not in [PaymentStatus.OPEN, PaymentStatus.ACTIVE]:
            return False
        
        # Set final amount
        final_amount = final_amount or channel.paid_amount
        
        # Generate closing signature
        closing_signature = await self._generate_closing_signature(channel, final_amount)
        
        # Update channel status
        channel.status = PaymentStatus.CLOSING
        channel.closing_signature = closing_signature
        channel.updated_at = time.time()
        
        # Asynchronously execute on-chain close operation
        asyncio.create_task(self._close_channel_async(channel_id, final_amount, closing_signature))
        
        return True
    
    def get_channel_status(self, channel_id: str) -> Optional[PaymentChannel]:
        """Get payment channel status
        
        Args:
            channel_id: Channel ID
            
        Returns:
            Payment channel object, or None if not exists
        """
        return self._channels.get(channel_id)
    
    def list_active_channels(self) -> List[PaymentChannel]:
        """Get all active payment channels
        
        Returns:
            List of active payment channels
        """
        return [
            channel for channel in self._channels.values()
            if channel.status in [PaymentStatus.OPEN, PaymentStatus.ACTIVE]
        ]
    
    # ===== Internal implementation methods =====
    
    def _validate_channel_params(self, total_amount: Decimal, timeout_blocks: Optional[int]) -> bool:
        """Validate channel parameters"""
        if total_amount < self.config["min_channel_amount"]:
            return False
        if total_amount > self.config["max_channel_amount"]:
            return False
        if timeout_blocks and timeout_blocks < 10:
            return False
        return True
    
    def _get_channel(self, channel_id: str) -> PaymentChannel:
        """Get payment channel, raise exception if not exists"""
        if channel_id not in self._channels:
            raise ValueError(f"Payment channel does not exist: {channel_id}")
        return self._channels[channel_id]
    
    def _validate_payment_conditions(
        self, 
        channel: PaymentChannel, 
        amount: Decimal, 
        payment_nonce: Optional[int]
    ) -> bool:
        """Validate payment conditions"""
        # Check channel status
        if channel.status not in [PaymentStatus.OPEN, PaymentStatus.ACTIVE]:
            return False
        
        # Check payment amount
        if amount <= Decimal("0"):
            return False
        
        # Check total amount limit
        if channel.paid_amount + amount > channel.total_amount:
            return False
        
        # Check nonce
        expected_nonce = channel.last_payment_nonce + 1
        if payment_nonce and payment_nonce <= channel.last_payment_nonce:
            return False
        
        return True
    
    async def _open_channel_async(self, channel_id: str):
        """Asynchronously open payment channel (simulate on-chain operation)"""
        await asyncio.sleep(1)  # Simulate network delay
        
        channel = self._get_channel(channel_id)
        channel.status = PaymentStatus.OPEN
        channel.updated_at = time.time()
    
    async def _generate_payment_proof(
        self, 
        channel: PaymentChannel, 
        amount: Decimal, 
        payment_nonce: Optional[int]
    ) -> str:
        """Generate payment proof signature"""
        # Build payment message
        nonce = payment_nonce or (channel.last_payment_nonce + 1)
        payment_data = {
            "channel_id": channel.channel_id,
            "sender": channel.sender_address,
            "receiver": channel.receiver_address,
            "amount": str(amount),
            "nonce": nonce,
            "timestamp": int(time.time())
        }
        
        # Serialize message
        message_json = json.dumps(payment_data, sort_keys=True)
        message_hash = Web3.keccak(text=message_json)

        # Sign with sender's private key
        signed_message = self.erc8004_client.account.sign_message(
            encode_defunct(message_hash)
        )

        message_hash_hex = message_hash.hex()
        signature_hex = signed_message.signature.hex()

        channel.payment_history[nonce] = {
            "data": payment_data,
            "message_json": message_json,
            "message_hash": message_hash_hex,
            "signature": signature_hex,
        }

        return signature_hex
    
    async def _verify_payment_proof(
        self, 
        channel: PaymentChannel, 
        payment_proof: str, 
        amount: Decimal, 
        payment_nonce: int
    ) -> bool:
        """Verify payment proof"""
        try:
            # Build payment message
            payment_entry = channel.payment_history.get(payment_nonce)
            if not payment_entry:
                return False

            message_json = payment_entry["message_json"]
            message_hash = Web3.keccak(text=message_json)

            signer_address = self.erc8004_client.w3.eth.account.recover_message(
                encode_defunct(message_hash),
                signature=bytes.fromhex(payment_proof)
            )

            amount_match = Decimal(payment_entry["data"]["amount"]) == amount

            return (
                signer_address.lower() == channel.sender_address.lower()
                and amount_match
            )
        except Exception:
            return False
    
    async def _generate_closing_signature(self, channel: PaymentChannel, final_amount: Decimal) -> str:
        """Generate channel closing signature"""
        # Build closing message
        close_data = {
            "channel_id": channel.channel_id,
            "sender": channel.sender_address,
            "receiver": channel.receiver_address,
            "final_amount": str(final_amount),
            "timestamp": int(time.time())
        }
        
        # Serialize message
        message_json = json.dumps(close_data, sort_keys=True)
        message_hash = Web3.keccak(text=message_json)
        
        # Sign with sender's private key
        signed_message = self.erc8004_client.account.sign_message(
            encode_defunct(message_hash)
        )
        
        return signed_message.signature.hex()
    
    async def _close_channel_async(self, channel_id: str, final_amount: Decimal, closing_signature: str):
        """Asynchronously close payment channel (simulate on-chain operation)"""
        await asyncio.sleep(2)  # Simulate network delay and on-chain confirmation
        
        channel = self._get_channel(channel_id)
        channel.status = PaymentStatus.CLOSED
        channel.updated_at = time.time()
        
        # Record closing event
        print(f"✅ Payment channel {channel_id} closed, final amount: {final_amount} ETH")


# Convenience function
def create_x402_protocol(private_key: str, network: str = "sepolia") -> X402PaymentProtocol:
    """Create X402 payment protocol instance
    
    Args:
        private_key: Private key
        network: Network name
        
    Returns:
        X402 payment protocol instance
    """
    erc8004_client = ERC8004Client(network=network, private_key=private_key)
    return X402PaymentProtocol(erc8004_client, network)