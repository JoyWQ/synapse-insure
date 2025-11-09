"""Insurance payment service - Integrates X402 payment into insurance payment process"""

import asyncio
from decimal import Decimal
from typing import Dict, List, Optional, Tuple, Any
from uuid import uuid4

from synapse_insure.orchestrator.runtime.managers.payment_channel_manager import PaymentChannelManager
from synapse_insure.orchestrator.protocols.x402_protocol import PaymentStatus
from synapse_insure.services.evidence import EvidenceRecorder


class InsurancePaymentService:
    """Insurance payment service - Handles insurance-related payment operations"""
    
    def __init__(self,
                 payment_channel_manager: PaymentChannelManager,
                 evidence_recorder: EvidenceRecorder):
        """Initialize insurance payment service
        
        Args:
            payment_channel_manager: Payment channel manager instance
            evidence_recorder: Evidence recorder
        """
        self.payment_channel_manager = payment_channel_manager
        self.evidence_recorder = evidence_recorder
        self._policy_payments: Dict[str, Dict] = {}  # Policy payment records
        self._claim_payments: Dict[str, Dict] = {}   # Claim payment records
        self._premium_payments: Dict[str, Dict] = {} # Premium payment records
        
        # Transaction management: Ensure transactions from same account execute sequentially to avoid nonce conflicts
        self._tx_lock = asyncio.Lock()  # Transaction mutex lock
        self._last_tx_hash: Optional[str] = None  # Previous transaction hash
    
    async def pay_premium(
        self, 
        policy_id: str,
        premium_amount: Decimal,
        insurer_address: str,
        description: str = "Premium payment"
    ) -> Tuple[bool, str, Optional[str]]:
        """Pay premium (production-grade: serialized transactions to avoid nonce conflicts)
        
        Args:
            policy_id: Policy ID
            premium_amount: Premium amount
            insurer_address: Insurer address
            description: Payment description
            
        Returns:
            (Payment success, channel ID, payment proof)
        """
        async with self._tx_lock:
            # Wait for previous transaction confirmation (financial production practice)
            await self._wait_for_pending_tx()
            
            # Create or get payment channel
            channel_id = await self._get_or_create_channel(insurer_address, premium_amount)
            if not channel_id:
                return False, "", "Failed to create payment channel"
            
            # Execute premium payment
            success, payment_proof, verification_result = await self.payment_channel_manager.make_secure_payment(
                channel_id, premium_amount, verify_immediately=True
            )
            
            if success:
                # Record payment information
                evidence_summary = await self._record_payment_evidence(
                    subject=policy_id,
                    channel_id=channel_id,
                    amount=premium_amount,
                    payment_proof=payment_proof,
                    verification_result=verification_result,
                    evidence_type="x402_payment_receipt",
                    context={
                        "description": description,
                        "payment_kind": "premium",
                    },
                )
                
                # Get transaction hash from evidence_summary for subsequent confirmation waiting
                if evidence_summary and isinstance(evidence_summary, dict):
                    self._last_tx_hash = evidence_summary.get("tx_hash")

                self._premium_payments[policy_id] = {
                    "channel_id": channel_id,
                    "amount": float(premium_amount),
                    "insurer_address": insurer_address,
                    "payment_proof": payment_proof,
                    "verification_result": verification_result,
                    "description": description,
                    "timestamp": asyncio.get_event_loop().time(),
                    "evidence": evidence_summary,
                }
                
                return True, channel_id, payment_proof
            
            return False, channel_id, "Premium payment failed"
    
    async def process_claim_payment(
        self,
        claim_id: str,
        claim_amount: Decimal,
        policyholder_address: str,
        description: str = "Claim payment"
    ) -> Tuple[bool, str, Optional[str]]:
        """Process claim payment (production-grade: serialized transactions to avoid nonce conflicts)
        
        Args:
            claim_id: Claim ID
            claim_amount: Claim amount
            policyholder_address: Policyholder address
            description: Payment description
            
        Returns:
            (Payment success, channel ID, payment proof)
        """
        async with self._tx_lock:
            # Wait for previous transaction confirmation (financial production practice)
            await self._wait_for_pending_tx()
            
            # Create or get payment channel
            channel_id = await self._get_or_create_channel(policyholder_address, claim_amount)
            if not channel_id:
                return False, "", "Failed to create payment channel"
            
            # Execute claim payment
            success, payment_proof, verification_result = await self.payment_channel_manager.make_secure_payment(
                channel_id, claim_amount, verify_immediately=True
            )
            
            if success:
                # Record payment information
                evidence_summary = await self._record_payment_evidence(
                    subject=claim_id,
                    channel_id=channel_id,
                    amount=claim_amount,
                    payment_proof=payment_proof,
                    verification_result=verification_result,
                    evidence_type="x402_claim_payout",
                    context={
                        "description": description,
                        "payment_kind": "claim",
                    },
                )
                
                # Get transaction hash from evidence_summary for subsequent confirmation waiting
                if evidence_summary and isinstance(evidence_summary, dict):
                    self._last_tx_hash = evidence_summary.get("tx_hash")

                self._claim_payments[claim_id] = {
                    "channel_id": channel_id,
                    "amount": float(claim_amount),
                    "policyholder_address": policyholder_address,
                    "payment_proof": payment_proof,
                    "verification_result": verification_result,
                    "description": description,
                    "timestamp": asyncio.get_event_loop().time(),
                    "evidence": evidence_summary,
                }
                
                return True, channel_id, payment_proof
            
            return False, channel_id, "Claim payment failed"
    
    async def batch_premium_payments(self,
                                   payments: List[Tuple[str, Decimal, str, str]]) -> List[Tuple[bool, str, str, str]]:
        """Batch process premium payments
        
        Args:
            payments: Payment list, each element is (policy ID, amount, insurer address, description)
            
        Returns:
            Payment result list, each element is (success, policy ID, channel ID, payment proof)
        """
        results = []
        
        for policy_id, amount, insurer_address, description in payments:
            success, channel_id, payment_proof = await self.pay_premium(
                policy_id, amount, insurer_address, description
            )
            
            results.append((success, policy_id, channel_id, payment_proof))
        
        return results
    
    async def verify_payment_status(
        self,
        payment_type: str,
        identifier: str
    ) -> Tuple[bool, Optional[Dict]]:
        """Verify payment status
        
        Args:
            payment_type: Payment type ('premium', 'claim', 'policy')
            identifier: Identifier (policy ID or claim ID)
            
        Returns:
            (Verification success, payment details)
        """
        payment_record = None
        
        if payment_type == "premium":
            payment_record = self._premium_payments.get(identifier)
        elif payment_type == "claim":
            payment_record = self._claim_payments.get(identifier)
        elif payment_type == "policy":
            payment_record = self._policy_payments.get(identifier)
        
        if not payment_record:
            return False, None
        
        # Verify channel balance
        channel_id = payment_record["channel_id"]
        success, balance = await self.payment_channel_manager.verify_channel_balance(channel_id)
        
        if success:
            payment_record["current_balance"] = float(balance)
            return True, payment_record
        
        return False, payment_record
    
    def get_payment_summary(self, payment_type: str) -> List[Dict]:
        """Get payment summary information
        
        Args:
            payment_type: Payment type ('premium', 'claim', 'policy')
            
        Returns:
            Payment summary list
        """
        if payment_type == "premium":
            return list(self._premium_payments.values())
        elif payment_type == "claim":
            return list(self._claim_payments.values())
        elif payment_type == "policy":
            return list(self._policy_payments.values())
        else:
            return []

    def get_premium_payment_record(self, policy_id: str) -> Optional[Dict[str, Any]]:
        """Return premium payment record for a policy (read-only copy)."""
        record = self._premium_payments.get(policy_id)
        return record.copy() if record else None

    def get_claim_payment_record(self, claim_id: str) -> Optional[Dict[str, Any]]:
        """Return claim payment record for a claim (read-only copy)."""
        record = self._claim_payments.get(claim_id)
        return record.copy() if record else None
    
    async def close_payment_channel(
        self,
        channel_id: str,
        final_amount: Optional[Decimal] = None
    ) -> bool:
        """Close payment channel
        
        Args:
            channel_id: Channel ID
            final_amount: Final amount (optional)
            
        Returns:
            Whether closure was successful
        """
        return await self.payment_channel_manager.withdraw_from_channel(channel_id, final_amount)
    
    # ===== Internal Implementation Methods =====
    
    async def _wait_for_pending_tx(self, timeout: int = 60) -> None:
        """Wait for previous transaction to be confirmed by block (production-grade implementation)
        
        This is financial production practice: ensure previous transaction is confirmed before sending new one,
        avoid nonce conflicts from same account causing "replacement transaction underpriced" error.
        
        Args:
            timeout: Timeout in seconds
        """
        if not self._last_tx_hash:
            return  # No previous transaction, continue directly
        
        tx_hash = self._last_tx_hash
        print(f"⏳ Waiting for previous transaction confirmation: {tx_hash[:10]}...")
        
        try:
            # Get web3 instance
            erc8004_client = self.payment_channel_manager.x402_protocol.erc8004_client
            web3 = erc8004_client.w3
            
            # Poll for transaction confirmation
            for attempt in range(timeout // 2):
                try:
                    receipt = web3.eth.get_transaction_receipt(tx_hash)
                    if receipt and receipt.get('blockNumber') is not None:
                        print(f"✅ Previous transaction confirmed: {tx_hash[:10]}... (block: {receipt['blockNumber']})")
                        self._last_tx_hash = None  # Clear to allow next transaction
                        return
                except Exception as check_error:
                    # Transaction might still be pending, continue polling
                    pass
                
                await asyncio.sleep(2)
            
            # Timeout but continue execution (non-blocking)
            print(f"⚠️  Transaction confirmation timeout ({timeout}s), continuing execution")
            self._last_tx_hash = None  # Clear to avoid waiting next time
            
        except Exception as e:
            print(f"❌ Transaction confirmation check failed: {e}")
            # Clear to continue, but log the issue
            self._last_tx_hash = None
    
    async def _get_or_create_channel(
        self,
        receiver_address: str,
        amount: Decimal
    ) -> Optional[str]:
        """Get or create payment channel
        
        Args:
            receiver_address: Receiver address
            amount: Payment amount
            
        Returns:
            Channel ID, returns None if failed
        """
        # Check existing channels
        channels = self.payment_channel_manager.list_all_channels()
        
        for channel in channels:
            status = str(channel.get("status", "")).lower()
            receiver = channel.get("receiver") or channel.get("receiver_address")
            try:
                available_balance = float(channel.get("available_balance", 0))
            except (TypeError, ValueError):
                available_balance = 0.0
            if receiver == receiver_address and status in {"open", "active"} and available_balance >= float(amount):
                return channel["channel_id"]
        
        # Create new channel (amount is 2x payment amount for buffer)
        channel_amount = amount * Decimal("2")
        
        try:
            channel_id, _ = await self.payment_channel_manager.deposit_to_channel(
                receiver_address, channel_amount
            )
            return channel_id
        except Exception as e:
            print(f"Failed to create payment channel: {e}")
            return None

    async def _record_payment_evidence(
        self,
        *,
        subject: str,
        channel_id: str,
        amount: Decimal,
        payment_proof: Optional[str],
        verification_result: Optional[str],
        evidence_type: str,
        context: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        if not self.evidence_recorder:
            return None

        try:
            channel = self.payment_channel_manager.x402_protocol.get_channel_status(channel_id)
            payer = getattr(channel, "sender_address", "")
            payee = getattr(channel, "receiver_address", "")

            return await self.evidence_recorder.record_payment_receipt(
                subject=subject,
                channel_id=channel_id,
                amount=amount,
                payer=payer,
                payee=payee,
                payment_proof=payment_proof,
                verification_result=verification_result,
                evidence_type=evidence_type,
                extra=context,
            )
        except Exception as evidence_error:  # pragma: no cover - logging only
            print(f"[WARN] Evidence recording failed: {evidence_error}")
            return None


# Convenience function
def create_insurance_payment_service(
    private_key: str,
    network: str = "sepolia",
    evidence_recorder: Optional[EvidenceRecorder] = None,
) -> InsurancePaymentService:
    """Create insurance payment service instance
    
    Args:
        private_key: Private key
        network: Network name
        
    Returns:
        Insurance payment service instance
    """
    from synapse_insure.orchestrator.runtime.managers.payment_channel_manager import create_payment_channel_manager
    
    payment_manager = create_payment_channel_manager(private_key, network)
    return InsurancePaymentService(payment_manager, evidence_recorder=evidence_recorder)