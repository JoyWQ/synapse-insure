"""Insurance policy data model - Semantic separation between policyholder (buyer) and insured object (insured_target)"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Dict, Optional


class PolicyStatus(str, Enum):
    """Policy status enumeration."""

    ACTIVE = "active"
    CLAIMED = "claimed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


@dataclass
class InsurancePolicy:
    """Insurance policy data structure - Core semantics: buyer purchases insurance to protect themselves from insured_target's performance risk"""

    policy_id: str
    buyer_id: str  # Policyholder (consumer, premium payer)
    insured_target_id: str  # Insured object (service provider, risk source)
    task_reference: str  # Service capability or task type
    premium: Decimal  # Premium (paid by buyer)
    coverage_amount: Decimal  # Coverage amount (benefits buyer)
    
    # Status and timestamps
    status: PolicyStatus = PolicyStatus.ACTIVE
    created_at: float = field(default_factory=lambda: datetime.utcnow().timestamp())
    updated_at: float = field(default_factory=lambda: datetime.utcnow().timestamp())
    
    # Metadata and extension fields
    metadata: Dict[str, str] = field(default_factory=dict)
    
    # Backward compatibility: agent_id mapping
    @property
    def agent_id(self) -> str:
        """Backward compatibility property, recommended to use buyer_id or insured_target_id"""
        return self.metadata.get("_legacy_agent_id", self.buyer_id)

    def mark_claimed(
        self,
        payout_amount: Decimal,
        claim_reason: str = "",
        *,
        idempotency_key: str | None = None,
    ) -> None:
        """Mark policy as claimed - Important: Payout to buyer, reputation penalty for insured_target"""
        self.status = PolicyStatus.CLAIMED
        self.updated_at = datetime.utcnow().timestamp()
        self.metadata["last_payout"] = str(payout_amount)
        self.metadata["claim_reason"] = claim_reason
        self.metadata["claimed_at"] = str(datetime.utcnow().isoformat())
        if idempotency_key:
            self.metadata["claim_idempotency_key"] = idempotency_key

    def expire(self) -> None:
        """Mark policy as expired"""
        self.status = PolicyStatus.EXPIRED
        self.updated_at = datetime.utcnow().timestamp()

    def cancel(self, reason: Optional[str] = None) -> None:
        """Cancel policy"""
        self.status = PolicyStatus.CANCELLED
        self.updated_at = datetime.utcnow().timestamp()
        if reason:
            self.metadata["cancel_reason"] = reason

    def to_dict(self) -> Dict[str, str]:
        """Serialize to JSON-friendly format"""
        return {
            "policy_id": self.policy_id,
            "buyer_id": self.buyer_id,
            "insured_target_id": self.insured_target_id,
            "task_reference": self.task_reference,
            "premium": str(self.premium),
            "coverage_amount": str(self.coverage_amount),
            "status": self.status.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, str]) -> "InsurancePolicy":
        """Construct policy from dictionary - Supports backward compatible agent_id"""
        # Handle backward compatibility: if only agent_id exists, map to buyer_id
        buyer_id = data.get("buyer_id") or data.get("agent_id")
        insured_target_id = data.get("insured_target_id") or data.get("agent_id")
        
        metadata = data.get("metadata", {})
        if "agent_id" in data and "_legacy_agent_id" not in metadata:
            metadata["_legacy_agent_id"] = data["agent_id"]
            metadata["_migrated"] = "true"

        return cls(
            policy_id=data["policy_id"],
            buyer_id=buyer_id,
            insured_target_id=insured_target_id,
            task_reference=data.get("task_reference", "unknown"),
            premium=Decimal(data["premium"]),
            coverage_amount=Decimal(data["coverage_amount"]),
            status=PolicyStatus(data.get("status", PolicyStatus.ACTIVE.value)),
            created_at=data.get("created_at", datetime.utcnow().timestamp()),
            updated_at=data.get("updated_at", datetime.utcnow().timestamp()),
            metadata=metadata,
        )