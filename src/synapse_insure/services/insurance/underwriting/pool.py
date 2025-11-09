"""Insurance Fund Pool Management - Focused on core responsibilities and consumer protection"""
from __future__ import annotations

import json
from pathlib import Path
from threading import RLock
from datetime import datetime
from decimal import Decimal
from typing import Dict, Optional, Any, List
from uuid import uuid4

from .policy import InsurancePolicy, PolicyStatus
from ..pricing.engine import RiskPricingEngine


class InsuranceFundPool:
    """Insurance Fund Pool - Manages funds, policies, and consumer rights protection"""

    def __init__(
        self,
        storage_path: Path | None = None,
        pricing_engine: Optional[RiskPricingEngine] = None,
        initial_balance: Decimal = Decimal("0")
    ) -> None:
        self.storage_path = storage_path or Path("data/insurance_pool.json")
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self.pricing_engine = pricing_engine or RiskPricingEngine()
        self._policies: Dict[str, InsurancePolicy] = {}
        self._pool_balance = initial_balance
        self._lock = RLock()
        self._audit_log: List[Dict[str, Any]] = []
        self._processed_claims: Dict[str, Dict[str, Any]] = {}
        self._max_audit_entries = 500
        self._load_state()

    @property
    def balance(self) -> Decimal:
        return self._pool_balance

    def buy_policy(
        self,
        buyer_id: str,
        insured_target_id: str,
        task_reference: str,
        task_value: Decimal,
        target_reputation: float,
        coverage_multiplier: Decimal = Decimal("1.5"),
        # Backward compatibility
        agent_id: str = None,
    ) -> InsurancePolicy:
        """Purchase insurance - Consumer buys insurance for service provider's risk
        
        Parameter description:
        - buyer_id: Policyholder (consumer), pays the premium
        - insured_target_id: Insured object (service provider), source of risk
        - target_reputation: Reputation of the insured object (service provider), used for risk assessment
        
        Price = Base rate × Risk multiplier (based on service provider reputation) × Historical discount (based on consumer record)
        """
        # Backward compatibility handling
        if buyer_id is None and agent_id is not None:
            buyer_id = agent_id
        if insured_target_id is None and agent_id is not None:
            insured_target_id = agent_id

        # Get consumer purchase history (for historical discount)
        buyer_history = self.get_buyer_claim_history(buyer_id)
        
        # Calculate premium: based on service provider risk + consumer historical discount
        premium = self.pricing_engine.calculate(
            task_value,
            target_reputation,
            clean_streak=buyer_history["clean_streak"]  # Consumer's no-claim record
        )
        coverage_amount = (task_value * coverage_multiplier).quantize(Decimal("0.01"))

        policy = InsurancePolicy(
            policy_id=f"pol-{uuid4().hex[:12]}",
            buyer_id=buyer_id,
            insured_target_id=insured_target_id,
            task_reference=task_reference,
            premium=premium,
            coverage_amount=coverage_amount,
        )

        with self._lock:
            self._policies[policy.policy_id] = policy
            self._pool_balance += premium
            self._append_audit_entry(
                {
                    "type": "premium_collection",
                    "policy_id": policy.policy_id,
                    "buyer_id": buyer_id,
                    "insured_target_id": insured_target_id,
                    "amount": str(premium),
                    "balance_after": str(self._pool_balance),
                }
            )
            self._save_state()
        return policy

    def has_active_policy(
        self,
        buyer_id: str = None,
        insured_target_id: str = None,
        # Backward compatibility
        agent_id: str = None,
    ) -> bool:
        """Check if there is an active policy
        
        Supports two query modes:
        1. Consumer perspective: buyer_id - Active policies I purchased
        2. Service provider perspective: insured_target_id - Active policies targeting me
        """
        # Backward compatibility
        query_id = buyer_id or insured_target_id or agent_id
        use_buyer = buyer_id is not None or (buyer_id is None and insured_target_id is None and agent_id is not None)

        for policy in self._policies.values():
            if policy.status != PolicyStatus.ACTIVE:
                continue
            
            if use_buyer and policy.buyer_id == query_id:
                return True
            elif not use_buyer and policy.insured_target_id == query_id:
                return True
        
        return False

    def get_policy_by_buyer(self, buyer_id: str) -> Optional[InsurancePolicy]:
        """Get active policy for consumer (consumer perspective)"""
        for policy in self._policies.values():
            if policy.buyer_id == buyer_id and policy.status == PolicyStatus.ACTIVE:
                return policy
        return None

    def get_policies_for_target(self, insured_target_id: str) -> list[InsurancePolicy]:
        """Get active policies for service provider (service provider perspective)"""
        return [
            policy for policy in self._policies.values()
            if policy.insured_target_id == insured_target_id and policy.status == PolicyStatus.ACTIVE
        ]

    def get_buyer_claim_history(self, buyer_id: str) -> Dict[str, int | float]:
        """Get consumer's claim history - Used for historical discount calculation
        
        Key logic: The better the consumer's no-claim record, the cheaper future premiums
        """
        total = 0
        claimed = 0

        for policy in self._policies.values():
            if policy.buyer_id == buyer_id:
                total += 1
                if policy.status == PolicyStatus.CLAIMED:
                    claimed += 1

        clean_streak = total - claimed

        return {
            "total_policies": total,
            "claimed_policies": claimed,
            "clean_streak": clean_streak,
            "claim_rate": claimed / total if total > 0 else 0.0,
        }

    def get_target_claim_history(self, insured_target_id: str) -> Dict[str, int | float]:
        """Get service provider's claim history - Used for risk assessment
        
        Key logic: Higher claim rate for service provider should result in lower reputation and higher premiums
        """
        total = 0
        claimed = 0

        for policy in self._policies.values():
            if policy.insured_target_id == insured_target_id:
                total += 1
                if policy.status == PolicyStatus.CLAIMED:
                    claimed += 1

        return {
            "total_policies": total,
            "claimed_policies": claimed,
            "claim_rate": claimed / total if total > 0 else 0.0,
        }

    def process_claim(
        self,
        *,
        policy_id: str,
        claim_reason: str = "",
        payout_ratio: Decimal = Decimal("1"),
        idempotency_key: str | None = None,
    ) -> Optional[InsurancePolicy]:
        """Process claim payout with atomic balance update and idempotency support."""

        with self._lock:
            if idempotency_key and idempotency_key in self._processed_claims:
                stored = self._processed_claims[idempotency_key]
                return self._policies.get(stored["policy_id"])

            policy = self._policies.get(policy_id)
            if not policy:
                return None

            if policy.status == PolicyStatus.CLAIMED:
                stored_key = policy.metadata.get("claim_idempotency_key")
                if stored_key and idempotency_key and stored_key == idempotency_key:
                    return policy
                return policy

            payout_amount = (policy.coverage_amount * payout_ratio).quantize(Decimal("0.01"))
            if payout_amount > self._pool_balance:
                return None

            policy.mark_claimed(payout_amount, claim_reason, idempotency_key=idempotency_key)
            self._pool_balance -= payout_amount
            self._append_audit_entry(
                {
                    "type": "claim_payout",
                    "policy_id": policy_id,
                    "buyer_id": policy.buyer_id,
                    "insured_target_id": policy.insured_target_id,
                    "amount": str(payout_amount),
                    "balance_after": str(self._pool_balance),
                    "reason": claim_reason,
                    "idempotency_key": idempotency_key,
                }
            )

            if idempotency_key:
                self._processed_claims[idempotency_key] = {
                    "policy_id": policy_id,
                    "amount": str(payout_amount),
                    "timestamp": datetime.utcnow().isoformat(),
                }

            self._save_state()
            return policy

    def file_claim(
        self,
        policy_id: str,
        claim_reason: str = "",
        payout_ratio: Decimal = Decimal("1")
    ) -> Optional[InsurancePolicy]:
        """Backward compatible claim filing helper."""
        idempotency_key = f"legacy:{policy_id}:{claim_reason}:{payout_ratio}"
        return self.process_claim(
            policy_id=policy_id,
            claim_reason=claim_reason,
            payout_ratio=payout_ratio,
            idempotency_key=idempotency_key,
        )

    def get_policy(self, policy_id: str) -> Optional[InsurancePolicy]:
        return self._policies.get(policy_id)

    def get_audit_trail(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Return recent audit entries (latest first)."""
        with self._lock:
            entries = self._audit_log[-limit:] if limit else self._audit_log[:]
            return [entry.copy() for entry in entries]

    def _append_audit_entry(self, entry: Dict[str, Any]) -> None:
        entry = entry.copy()
        entry.setdefault("timestamp", datetime.utcnow().isoformat())
        self._audit_log.append(entry)
        if len(self._audit_log) > self._max_audit_entries:
            self._audit_log = self._audit_log[-self._max_audit_entries:]

    def _load_state(self) -> None:
        if not self.storage_path.exists():
            return

        with open(self.storage_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self._pool_balance = Decimal(data.get("balance", "0"))
        policies = data.get("policies", [])
        for policy_dict in policies:
            policy = InsurancePolicy.from_dict(policy_dict)
            self._policies[policy.policy_id] = policy
        audit_entries = data.get("audit_log", [])
        if audit_entries:
            self._audit_log = audit_entries[-self._max_audit_entries:]
        processed_claims = data.get("processed_claims", {})
        if processed_claims:
            self._processed_claims = processed_claims

    def _save_state(self) -> None:
        payload = {
            "balance": str(self._pool_balance),
            "policies": [policy.to_dict() for policy in self._policies.values()],
            "audit_log": self._audit_log[-self._max_audit_entries:],
            "processed_claims": self._processed_claims,
        }

        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)