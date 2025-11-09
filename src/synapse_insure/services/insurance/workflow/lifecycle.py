"""Policy lifecycle manager - Core orchestration engine for DeFi insurance"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Dict, Optional, Any, Callable
import inspect

from ..underwriting.policy import InsurancePolicy, PolicyStatus
from synapse_insure.services.evidence import EvidenceRecorder


@dataclass
class InsuranceContext:
    """Insurance execution context - Defines clear roles and processes"""
    
    # Core role information
    buyer_id: str  # Policyholder (consumer)
    insured_target_id: str  # Insured target (service provider)
    task_reference: str  # Service capability or task type
    
    # Business parameters
    task_value: Decimal  # Task/service value
    target_reputation: float  # Insured target's reputation (for risk assessment)
    coverage_multiplier: Decimal = Decimal("1.5")
    
    # Executor
    task_executor: Optional[Callable] = None


@dataclass
class InsuranceResult:
    """Insurance execution result - Complete business snapshot"""
    
    success: bool  # Whether the task was successful
    task_result: Optional[Any] = None
    policy: Optional[InsurancePolicy] = None
    premium_paid: Decimal = Decimal("0")
    coverage_amount: Decimal = Decimal("0")
    claim_processed: bool = False
    payout_amount: Decimal = Decimal("0")
    buyer_reputation_change: float = 0.0  # Consumer reputation change (usually 0)
    target_reputation_change: float = 0.0  # Insured target reputation change
    error_message: Optional[str] = None
    evidence_snapshots: Dict[str, Any] = field(default_factory=dict)


class PolicyLifecycleManager:
    """Policy lifecycle manager - Coordinates the complete ecosystem of insurance and reputation"""

    def __init__(
        self,
        insurance_pool,
        reputation_engine=None,
        payment_service=None,
        evidence_recorder: Optional[EvidenceRecorder] = None,
    ):
        if reputation_engine is None:
            from synapse_insure.services.reputation.engine import OfflineReputationEngine
            reputation_engine = OfflineReputationEngine()
        self.insurance_pool = insurance_pool
        self.reputation_engine = reputation_engine
        self.payment_service = payment_service
        self.evidence_recorder = evidence_recorder

    async def execute_insured_task(self, context: InsuranceContext) -> InsuranceResult:
        """Execute insured task - Asynchronous version
        
        Complete process:
        1. Consumer purchases insurance
        2. Real premium payment (if payment_service is available)
        3. Execute task
        4. Success: Reward service provider reputation
        5. Failure: Automatic claim + Penalize service provider reputation
        """
        
        # Step 1: Consumer purchases insurance
        policy = self.insurance_pool.buy_policy(
            buyer_id=context.buyer_id,
            insured_target_id=context.insured_target_id,
            task_reference=context.task_reference,
            task_value=context.task_value,
            target_reputation=context.target_reputation,
            coverage_multiplier=context.coverage_multiplier
        )

        premium = policy.premium
        coverage = policy.coverage_amount
        evidence_snapshots: Dict[str, Any] = {}

        calculation_evidence = await self._record_insurance_calculation_snapshot(policy, context)
        if calculation_evidence:
            evidence_snapshots["calculation"] = calculation_evidence
        
        # Step 1.5: Pay premium (P1 upgrade to real X402)
        if self.payment_service:
            try:
                success, channel_id, proof = await self.payment_service.pay_premium(
                    policy.policy_id,
                    premium,
                    context.buyer_id,
                    description=f"Premium: {context.task_reference}"
                )
                if not success:
                    return InsuranceResult(
                        success=False,
                        error_message=f"Premium payment failed: {proof}",
                        policy=policy,
                        premium_paid=premium,
                        coverage_amount=coverage,
                        evidence_snapshots=evidence_snapshots,
                    )
                premium_evidence = self._pickup_payment_evidence("premium", policy.policy_id)
                if premium_evidence:
                    evidence_snapshots["premium_payment"] = premium_evidence
            except Exception as e:
                # Payment failure doesn't stop the process, log and continue
                print(f"[WARN] Premium payment exception: {e}")
        
        # Step 2: Execute task
        try:
            if context.task_executor:
                if inspect.iscoroutinefunction(context.task_executor):
                    task_result = await context.task_executor()
                else:
                    task_result = context.task_executor()
            else:
                task_result = None
                
            success = self._validate_task_result(task_result)
            error_msg = None
            
        except Exception as e:
            task_result = None
            success = False
            error_msg = str(e)
        
        # Step 3: Update reputation and process claims based on results
        target_rep_change = Decimal("0")
        claim_processed = False
        payout_amount = Decimal("0")
        
        if success:
            # Task successful: Reward insured party
            target_rep_change = self._reward_insured_target(context.insured_target_id)
        else:
            # Task failed: Automatic claim + Penalize insured party
            claim_processed = True
            payout_amount = coverage
            
            # Process claim with deterministic idempotency key
            claim_key = f"workflow:{policy.policy_id}:{context.task_reference}"
            claimed_policy = self.insurance_pool.process_claim(
                policy_id=policy.policy_id,
                claim_reason=error_msg or "Task execution failed",
                payout_ratio=Decimal("1"),
                idempotency_key=claim_key,
            )
            if claimed_policy:
                policy = claimed_policy
                payout_amount = Decimal(policy.metadata.get("last_payout", str(coverage)))
            
            # Step 3.5: Claim payment (P1 upgrade to real X402)
            if self.payment_service and claimed_policy:
                try:
                    payout_success, channel_id, proof = await self.payment_service.process_claim_payment(
                        policy.policy_id,
                        payout_amount,
                        context.buyer_id,
                        description=f"Claim: {error_msg}"
                    )
                    if not payout_success:
                        print(f"[WARN] Claim payment failed: {proof}")
                    else:
                        claim_evidence = self._pickup_payment_evidence("claim", policy.policy_id)
                        if claim_evidence:
                            evidence_snapshots["claim_payment"] = claim_evidence
                except Exception as e:
                    print(f"[WARN] Claim payment exception: {e}")
            
            # Penalize insured party reputation
            target_rep_change = self._penalize_insured_target(context.insured_target_id)
        
        # Step 4: Return complete result
        return InsuranceResult(
            success=success,
            task_result=task_result,
            policy=policy,
            premium_paid=premium,
            coverage_amount=coverage,
            claim_processed=claim_processed,
            payout_amount=payout_amount,
            target_reputation_change=float(target_rep_change),
            error_message=error_msg,
            evidence_snapshots=evidence_snapshots,
        )

    def _validate_task_result(self, result: Any) -> bool:
        """Validate task execution result"""
        if result is None:
            return False
        if isinstance(result, dict):
            return result.get("success", True)
        return True

    def _reward_insured_target(self, target_id: str) -> float:
        """Reward insured target reputation - Service successfully executed, receives positive feedback"""
        try:
            from synapse_insure.services.reputation.entities import InteractionEvent
            
            event = InteractionEvent(
                from_agent="insurance_system",
                to_agent=target_id,
                event_type="insurance_claim_success",  # Successful delivery under insurance protection
                success=True,
                quality_score=1.0,
                response_time=0.0,
                timestamp=datetime.now().timestamp()
            )
            self.reputation_engine.record_interaction(event)
            return 0.05
            
        except Exception as e:
            print(f"[ERROR] Reputation reward failed: {e}")
            return 0.05

    def _penalize_insured_target(self, target_id: str) -> float:
        """Penalize insured target reputation - DeFi core: Claim means service failure
        
        Key logic:
        - Claim successful → Insured party reputation -0.1
        - Insured party's future premiums will automatically increase
        """
        try:
            from synapse_insure.services.reputation.entities import InteractionEvent
            
            event = InteractionEvent(
                from_agent="insurance_system",
                to_agent=target_id,
                event_type="insurance_claim_filed",  # Insurance claim event
                success=False,  # Failure mark
                quality_score=0.0,  # Service quality is 0
                response_time=0.0,
                timestamp=datetime.now().timestamp()
            )
            self.reputation_engine.record_interaction(event)
            return -0.1
            
        except Exception as e:
            print(f"[ERROR] Reputation penalty failed: {e}")
            return -0.1

    async def _record_insurance_calculation_snapshot(self, policy: InsurancePolicy, context: InsuranceContext):
        if not self.evidence_recorder:
            return None

        try:
            pricing_model = self.insurance_pool.pricing_engine.__class__.__name__
            return await self.evidence_recorder.record_insurance_calculation(
                subject=policy.policy_id,
                buyer_id=context.buyer_id,
                insured_target_id=context.insured_target_id,
                task_reference=context.task_reference,
                task_value=context.task_value,
                target_reputation=context.target_reputation,
                coverage_multiplier=context.coverage_multiplier,
                premium=policy.premium,
                coverage_amount=policy.coverage_amount,
                pricing_model=pricing_model,
                metadata=policy.metadata,
            )
        except Exception as evidence_error:  # pragma: no cover - logging only
            print(f"[WARN] Insurance calculation evidence recording failed: {evidence_error}")
            return None

    def _pickup_payment_evidence(self, payment_type: str, identifier: str):
        if not self.payment_service:
            return None

        if payment_type == "premium":
            record = self.payment_service.get_premium_payment_record(identifier)
        elif payment_type == "claim":
            record = self.payment_service.get_claim_payment_record(identifier)
        else:
            record = None

        if not record:
            return None

        return record.get("evidence")

    # === Query Interface ===

    def get_policy_status(self, policy_id: str) -> Optional[InsurancePolicy]:
        """Get policy status"""
        return self.insurance_pool.get_policy(policy_id)

    def has_active_policy_for_buyer(self, buyer_id: str) -> bool:
        """Check if consumer has active policy"""
        return self.insurance_pool.has_active_policy(buyer_id=buyer_id)

    def has_active_policy_for_target(self, target_id: str) -> bool:
        """Check if service provider has active policy (from other consumers)"""
        return self.insurance_pool.has_active_policy(insured_target_id=target_id)
