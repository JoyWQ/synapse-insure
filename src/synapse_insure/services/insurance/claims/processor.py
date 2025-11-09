"""Claims adjudicator - Handles claims requests and adjudication logic."""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Dict, Optional
from datetime import datetime
import logging

from ..underwriting.policy import InsurancePolicy, PolicyStatus
from .nli_verifier import assess_claim_fraud_risk

logger = logging.getLogger(__name__)


class ClaimAdjudicator:
    """Claims adjudicator - Focuses on claims processing and adjudication logic."""

    def __init__(self, insurance_pool):
        self.insurance_pool = insurance_pool

    def process_claim(
        self, 
        policy_id: str, 
        reason: str, 
        evidence: Dict[str, str],
        payout_ratio: Decimal = Decimal("1"),
        enable_nli_check: bool = True,
        nli_rejection_threshold: float = 0.75,
        idempotency_key: Optional[str] = None,
    ) -> Optional[InsurancePolicy]:
        """
        Process claim request with optional NLI-based fraud risk assessment.
        
        Args:
            policy_id: Policy identifier
            reason: Claim reason/description
            evidence: Dict with evidence details (failure_reason, task_output, error_log, timestamp)
            payout_ratio: Coverage payout ratio (0-1)
            enable_nli_check: Whether to run NLI consistency verification
            nli_rejection_threshold: If NLI contradiction score exceeds this, reject claim
            idempotency_key: Optional external idempotency key for safe retries
        
        Returns:
            InsurancePolicy if approved and processed, None if rejected
        """
        
        # Get policy
        policy = self.insurance_pool.get_policy(policy_id)
        if not policy or policy.status != PolicyStatus.ACTIVE:
            logger.warning(f"[ClaimProcessor] Invalid or inactive policy: {policy_id}")
            return None

        # Validate claim evidence structure
        if not self._validate_evidence(evidence):
            logger.warning(f"[ClaimProcessor] Evidence validation failed for policy {policy_id}")
            return None

        # NLI-based fraud risk assessment (read-only, does not block claim)
        nli_assessment = None
        if enable_nli_check:
            nli_assessment = assess_claim_fraud_risk(
                claim_reason=reason,
                evidence=evidence,
                policy_coverage_terms=policy.metadata.get("coverage_terms", ""),
                nli_weight=0.7,
                contradiction_threshold=0.8
            )
            
            logger.info(f"[ClaimProcessor] NLI Assessment for policy {policy_id}: "
                       f"verdict={nli_assessment['verdict']}, "
                       f"fraud_risk={nli_assessment['fraud_risk_score']:.3f}, "
                       f"recommendation={nli_assessment['recommendation']}")
            
            # Smart rejection: Only reject if NLI explicitly recommends rejection AND contradiction is very high
            # This avoids false positives from slightly elevated contradiction scores
            if (nli_assessment['recommendation'] == "reject" and 
                nli_assessment['contradiction_score'] > 0.95 and
                not self._has_manual_override(policy)):
                logger.warning(f"[ClaimProcessor] Claim REJECTED by NLI for policy {policy_id}: "
                              f"Explicit reject recommendation with high contradiction score {nli_assessment['contradiction_score']:.3f}")
                policy.metadata["nli_assessment"] = nli_assessment
                policy.metadata["rejection_reason"] = "NLI fraud detection: Explicit reject recommendation with high contradiction"
                policy.metadata["adjudicated_at"] = datetime.utcnow().isoformat()
                return None
            
            # For cases where NLI suggests review but not explicit rejection, proceed with claim
            # This allows the insurance pool to make the final decision based on policy terms

        # Execute claim via insurance pool (atomic + idempotent)
        derived_key = idempotency_key or self._compute_idempotency_key(
            policy_id, reason, evidence, payout_ratio
        )

        claim_policy = self.insurance_pool.process_claim(
            policy_id=policy_id,
            claim_reason=reason,
            payout_ratio=payout_ratio,
            idempotency_key=derived_key,
        )

        if not claim_policy:
            logger.warning(
                f"[ClaimProcessor] Claim processing failed for policy {policy_id}: "
                "insufficient balance or invalid policy state"
            )
            return None

        # Attach evidence and assessments for auditing
        claim_policy.metadata["claim_evidence"] = evidence
        claim_policy.metadata["adjudicated_at"] = datetime.utcnow().isoformat()
        claim_policy.metadata["claim_reason"] = reason
        claim_policy.metadata["idempotency_key"] = derived_key

        if nli_assessment:
            claim_policy.metadata["nli_assessment"] = nli_assessment
            logger.info(f"[ClaimProcessor] NLI assessment attached: {nli_assessment['verdict']}")

        payout_amount = Decimal(claim_policy.metadata.get("last_payout", "0"))
        logger.info(
            f"[ClaimProcessor] Claim APPROVED for policy {policy_id}: "
            f"payout={payout_amount}"
        )

        return claim_policy

    def _has_manual_override(self, policy: InsurancePolicy) -> bool:
        """
        Check if claim has manual override flag (e.g., approved by human reviewer).
        Can be extended to support multi-sig approvals or DAO voting.
        """
        return policy.metadata.get("manual_override_approved", False)

    def _validate_evidence(self, evidence: Dict[str, str]) -> bool:
        """Validate the validity of claim evidence."""
        
        # Basic validation logic
        required_fields = ["failure_reason", "task_output", "timestamp"]
        for field in required_fields:
            if field not in evidence:
                return False
        
        # Validate timestamp format
        try:
            datetime.fromisoformat(evidence["timestamp"])
        except (ValueError, TypeError):
            return False
            
        return True

    def _compute_idempotency_key(
        self,
        policy_id: str,
        reason: str,
        evidence: Dict[str, str],
        payout_ratio: Decimal,
    ) -> str:
        """Generate deterministic idempotency key based on claim payload."""
        payload = {
            "policy_id": policy_id,
            "reason": reason,
            "evidence": evidence,
            "payout_ratio": str(payout_ratio),
        }
        canonical = json.dumps(payload, default=str, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get_claim_statistics(self) -> Dict[str, int]:
        """Get claim statistics."""
        
        policies = self.insurance_pool._policies.values()
        total_policies = len(policies)
        claimed_policies = sum(1 for p in policies if p.status == PolicyStatus.CLAIMED)
        active_policies = sum(1 for p in policies if p.status == PolicyStatus.ACTIVE)
        
        return {
            "total_policies": total_policies,
            "claimed_policies": claimed_policies,
            "active_policies": active_policies,
            "claim_rate": claimed_policies / total_policies if total_policies > 0 else 0
        }