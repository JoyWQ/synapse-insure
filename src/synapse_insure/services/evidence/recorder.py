"""Unified off-chain evidence recorder - Responsible for preparing and submitting evidence data"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

from web3 import Web3

from synapse_insure.infrastructure.blockchain.evidence_registry_client import EvidenceRegistryClient


@dataclass(frozen=True)
class EvidenceRecord:
    """Locally cached evidence records"""

    evidence_type: str
    subject: str
    evidence_hash: str
    payload: Dict[str, Any]
    tx_hash: Optional[str] = None
    metadata_uri: str = ""
    created_at: float = field(default_factory=lambda: datetime.now(tz=timezone.utc).timestamp())


class EvidenceRecorder:
    """Prepare structured evidence snapshots and submit to EvidenceRegistry."""

    def __init__(
        self,
        registry_client: Optional[EvidenceRegistryClient] = None,
        *,
        enabled: bool = True,
        wait_receipt: bool = False,
    ) -> None:
        self.registry_client = registry_client
        self.enabled = enabled and registry_client is not None
        self.wait_receipt = wait_receipt
        self._records: List[EvidenceRecord] = []

    @property
    def records(self) -> List[EvidenceRecord]:
        return list(self._records)

    async def record_payment_receipt(
        self,
        *,
        subject: str,
        channel_id: str,
        amount: Decimal,
        payer: str,
        payee: str,
        payment_proof: Optional[str],
        verification_result: Optional[str],
        evidence_type: str = "x402_payment_receipt",
        metadata_uri: str = "",
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        payload = {
            "channel_id": channel_id,
            "amount": str(amount),
            "payer": payer,
            "payee": payee,
            "payment_proof": payment_proof,
            "verification_result": verification_result,
            "extra": extra or {},
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        }

        return await self._record(evidence_type, subject, payload, metadata_uri)

    async def record_insurance_calculation(
        self,
        *,
        subject: str,
        buyer_id: str,
        insured_target_id: str,
        task_reference: str,
        task_value: Decimal,
        target_reputation: float,
        coverage_multiplier: Decimal,
        premium: Decimal,
        coverage_amount: Decimal,
        pricing_model: str,
        metadata: Optional[Dict[str, Any]] = None,
        metadata_uri: str = "",
    ) -> Dict[str, Any]:
        payload = {
            "buyer_id": buyer_id,
            "insured_target_id": insured_target_id,
            "task_reference": task_reference,
            "task_value": str(task_value),
            "target_reputation": target_reputation,
            "coverage_multiplier": str(coverage_multiplier),
            "premium": str(premium),
            "coverage_amount": str(coverage_amount),
            "pricing_model": pricing_model,
            "metadata": metadata or {},
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        }

        return await self._record("insurance_calculation_snapshot", subject, payload, metadata_uri)

    async def _record(
        self,
        evidence_type: str,
        subject: str,
        payload: Dict[str, Any],
        metadata_uri: str = "",
    ) -> Dict[str, Any]:
        payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        evidence_hash = Web3.keccak(text=payload_json).hex()

        tx_hash: Optional[str] = None
        receipt: Optional[Any] = None

        if self.enabled:
            tx_hash, receipt = await asyncio.to_thread(
                self.registry_client.record_evidence,
                evidence_hash,
                evidence_type,
                subject,
                metadata_uri,
                wait_receipt=self.wait_receipt,
            )

        record = EvidenceRecord(
            evidence_type=evidence_type,
            subject=subject,
            evidence_hash=evidence_hash,
            payload=payload,
            tx_hash=tx_hash,
            metadata_uri=metadata_uri,
        )
        self._records.append(record)

        return {
            "evidence_hash": evidence_hash,
            "tx_hash": tx_hash,
            "receipt": receipt,
            "payload": payload,
        }


__all__ = ["EvidenceRecorder", "EvidenceRecord"]


