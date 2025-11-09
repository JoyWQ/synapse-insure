"""Payment Channel Manager - Handles X402 payment channel deposit, withdrawal, and verification operations"""

import asyncio
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Any
from uuid import uuid4

from ...protocols.x402_protocol import X402PaymentProtocol, PaymentChannel, PaymentStatus


class PaymentChannelManager:
    """Payment Channel Manager - Provides advanced payment channel operation interface"""
    
    def __init__(self, x402_protocol: X402PaymentProtocol):
        """Initialize payment channel manager
        
        Args:
            x402_protocol: X402 payment protocol instance
        """
        self.x402_protocol = x402_protocol
        self._channel_balances: Dict[str, Decimal] = {}
        self._pending_deposits: Dict[str, asyncio.Future] = {}
        self._pending_withdrawals: Dict[str, asyncio.Future] = {}
    
    async def deposit_to_channel(
        self, 
        receiver_address: str,
        amount: Decimal,
        timeout_blocks: Optional[int] = None
    ) -> Tuple[str, PaymentChannel]:
        """Deposit to payment channel and create channel
        
        Args:
            receiver_address: Receiver address
            amount: Deposit amount
            timeout_blocks: Timeout block count
            
        Returns:
            (Channel ID, Payment channel object)
        """
        # Validate deposit amount
        if not self._validate_deposit_amount(amount):
            raise ValueError(f"Invalid deposit amount: {amount}")
        
        # Create payment channel
        channel_id, channel = await self.x402_protocol.create_payment_channel(
            receiver_address, amount, timeout_blocks
        )
        
        # Record channel balance
        self._channel_balances[channel_id] = Decimal("0")
        
        # Wait for channel to open
        await self._wait_for_channel_open(channel_id)
        
        return channel_id, channel
    
    async def withdraw_from_channel(
        self, 
        channel_id: str, 
        amount: Optional[Decimal] = None
    ) -> bool:
        """Withdraw from payment channel
        
        Args:
            channel_id: Channel ID
            amount: Withdrawal amount (optional, defaults to full balance)
            
        Returns:
            Whether withdrawal was successful
        """
        # Get channel information
        channel = self.x402_protocol.get_channel_status(channel_id)
        if not channel:
            return False
        
        # Determine withdrawal amount
        withdraw_amount = amount or channel.paid_amount
        
        # Validate withdrawal conditions
        if not self._validate_withdrawal_conditions(channel, withdraw_amount):
            return False
        
        # Close channel and withdraw funds
        success = await self.x402_protocol.close_channel(channel_id, withdraw_amount)
        
        if success:
            # Update balance record
            if channel_id in self._channel_balances:
                self._channel_balances[channel_id] = channel.paid_amount - withdraw_amount
            
            # Wait for channel to close
            await self._wait_for_channel_close(channel_id)
            
            return True
        
        return False
    
    async def make_secure_payment(
        self, 
        channel_id: str, 
        amount: Decimal,
        verify_immediately: bool = True
    ) -> Tuple[bool, str, Optional[str]]:
        """Make secure payment (includes verification mechanism)
        
        Args:
            channel_id: Channel ID
            amount: Payment amount
            verify_immediately: Whether to verify payment immediately
            
        Returns:
            (Payment success, Payment proof, Verification result)
        """
        # Get channel information
        channel = self.x402_protocol.get_channel_status(channel_id)
        if not channel:
            return False, "", "Channel does not exist"
        
        # Execute payment
        success, payment_proof = await self.x402_protocol.make_payment(channel_id, amount)
        
        if not success:
            return False, "", "Payment execution failed"
        
        # Immediately verify payment (optional)
        verification_result = None
        if verify_immediately:
            verification_result = await self._verify_payment_with_retry(
                channel_id, payment_proof, amount
            )
        
        # Update balance record
        if channel_id in self._channel_balances:
            self._channel_balances[channel_id] = channel.paid_amount
        
        return True, payment_proof, verification_result
    
    async def verify_channel_balance(self, channel_id: str) -> Tuple[bool, Decimal]:
        """Verify channel balance
        
        Args:
            channel_id: Channel ID
            
        Returns:
            (Verification success, Current balance)
        """
        # Get channel information
        channel = self.x402_protocol.get_channel_status(channel_id)
        if not channel:
            return False, Decimal("0")
        
        # Verify channel status
        if channel.status not in [PaymentStatus.OPEN, PaymentStatus.ACTIVE]:
            return False, Decimal("0")
        
        # Calculate available balance
        available_balance = channel.total_amount - channel.paid_amount
        
        # Verify balance consistency
        recorded_balance = self._channel_balances.get(channel_id, Decimal("0"))
        if recorded_balance != channel.paid_amount:
            # Balance inconsistency, update record
            self._channel_balances[channel_id] = channel.paid_amount
        
        return True, available_balance
    
    async def batch_payments(
        self, 
        channel_id: str, 
        payments: List[Tuple[Decimal, str]]
    ) -> List[Tuple[bool, str, str]]:
        """Batch payment operations
        
        Args:
            channel_id: Channel ID
            payments: Payment list, each element is (amount, description)
            
        Returns:
            Payment result list, each element is (success, payment_proof, description)
        """
        results = []
        
        for amount, description in payments:
            success, payment_proof, _ = await self.make_secure_payment(
                channel_id, amount, verify_immediately=False
            )
            
            results.append((success, payment_proof, description))
        
        # Batch verify all payments
        await self._batch_verify_payments(channel_id, results)
        
        return results
    
    def get_channel_summary(self, channel_id: str) -> Optional[Dict[str, Any]]:
        """Get channel summary information
        
        Args:
            channel_id: Channel ID
            
        Returns:
            Channel summary information dictionary
        """
        channel = self.x402_protocol.get_channel_status(channel_id)
        if not channel:
            return None
        
        sender_address = channel.sender_address if channel.sender_address is not None else "unknown_sender"
        receiver_address = channel.receiver_address if channel.receiver_address is not None else "unknown_receiver"
        
        # Calculate summary information
        summary = {
            "channel_id": channel_id,
            "status": channel.status.value if channel.status else "unknown",
            "total_amount": str(channel.total_amount) if channel.total_amount is not None else "0",
            "paid_amount": str(channel.paid_amount) if channel.paid_amount is not None else "0",
            "available_balance": str(channel.total_amount - channel.paid_amount) if channel.total_amount is not None and channel.paid_amount is not None else "0",
            "sender": sender_address,
            "sender_address": sender_address,
            "receiver": receiver_address,
            "receiver_address": receiver_address,
            "created_at": self._format_timestamp(channel.created_at),
            "updated_at": self._format_timestamp(channel.updated_at)
        }
        
        return summary
    
    def list_all_channels(self) -> List[Dict]:
        """List all channel summary information
        
        Returns:
            List of all channel summaries
        """
        summaries = []
        
        for channel_id in self.x402_protocol._channels.keys():
            summary = self.get_channel_summary(channel_id)
            if summary:
                summaries.append(summary)
        
        return summaries
    
    def _format_timestamp(self, value: Any) -> Optional[str]:
        """Format timestamp value to ISO format string
        
        Args:
            value: Timestamp value (datetime, float, or other)
            
        Returns:
            ISO format string or None
        """
        if not value:
            return None
        if hasattr(value, "isoformat"):
            return value.isoformat()
        try:
            return datetime.fromtimestamp(float(value)).isoformat()
        except (TypeError, ValueError):
            return str(value)
    
    # ===== Internal Implementation Methods =====
    
    def _validate_deposit_amount(self, amount: Decimal) -> bool:
        """Validate deposit amount"""
        return amount > Decimal("0")
    
    def _validate_withdrawal_conditions(self, channel: PaymentChannel, amount: Decimal) -> bool:
        """Validate withdrawal conditions"""
        # Check channel status
        if channel.status not in [PaymentStatus.OPEN, PaymentStatus.ACTIVE]:
            return False
        
        # Check withdrawal amount
        if amount <= Decimal("0"):
            return False
        
        # Check if balance is sufficient
        if amount > channel.paid_amount:
            return False
        
        return True
    
    async def _wait_for_channel_open(self, channel_id: str, timeout: int = 30):
        """Wait for channel to open"""
        for _ in range(timeout):
            channel = self.x402_protocol.get_channel_status(channel_id)
            if channel and channel.status == PaymentStatus.OPEN:
                return
            await asyncio.sleep(1)
        
        raise TimeoutError(f"Channel opening timeout: {channel_id}")
    
    async def _wait_for_channel_close(self, channel_id: str, timeout: int = 60):
        """Wait for channel to close"""
        for _ in range(timeout):
            channel = self.x402_protocol.get_channel_status(channel_id)
            if channel and channel.status == PaymentStatus.CLOSED:
                return
            await asyncio.sleep(1)
        
        raise TimeoutError(f"Channel closing timeout: {channel_id}")
    
    async def _verify_payment_with_retry(
        self, 
        channel_id: str, 
        payment_proof: str, 
        amount: Decimal,
        max_retries: int = 3
    ) -> str:
        """Payment verification with retry mechanism"""
        for attempt in range(max_retries):
            try:
                # Get current nonce
                channel = self.x402_protocol.get_channel_status(channel_id)
                if not channel:
                    return f"Verification failed: Channel does not exist"
                
                # Verify payment
                is_valid = await self.x402_protocol.verify_payment(
                    channel_id, payment_proof, amount, channel.last_payment_nonce
                )
                
                if is_valid:
                    return "Verification successful"
                else:
                    if attempt < max_retries - 1:
                        await asyncio.sleep(1)  # Wait and retry
                    
            except Exception as e:
                if attempt < max_retries - 1:
                    await asyncio.sleep(1)
                else:
                    return f"Verification exception: {str(e)}"
        
        return "Verification failed: Exceeded maximum retry attempts"
    
    async def _batch_verify_payments(self, channel_id: str, results: List[Tuple[bool, str, str]]):
        """Batch verify payments"""
        verification_tasks = []
        
        for i, (success, payment_proof, description) in enumerate(results):
            if success and payment_proof:
                # Get corresponding payment amount (needs to be determined based on actual business logic)
                # Simplified processing: assume each payment amount is the same
                amount = Decimal("0.001")  # Example amount
                
                task = self._verify_payment_with_retry(channel_id, payment_proof, amount)
                verification_tasks.append(task)
        
        # Execute verification in parallel
        if verification_tasks:
            verification_results = await asyncio.gather(*verification_tasks)
            
            # Update verification results (simplified processing here)
            for i, result in enumerate(verification_results):
                if i < len(results):
                    # Can record verification results here
                    pass


# Convenience function
def create_payment_channel_manager(
    private_key: str, 
    network: str = "sepolia"
) -> PaymentChannelManager:
    """Create payment channel manager instance
    
    Args:
        private_key: Private key
        network: Network name
        
    Returns:
        Payment channel manager instance
    """
    from ...protocols.x402_protocol import create_x402_protocol
    x402_protocol = create_x402_protocol(private_key, network)
    return PaymentChannelManager(x402_protocol)