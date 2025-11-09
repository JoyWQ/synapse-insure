# Synapse Insure Technical Whitepaper

**Version 0.1.0 | November 2025**

**Author**: Joy Wang  
**Contact**: WeChat `WQ-2066` | Telegram `@JoyWQQ` | Wallet `0xd3066C388978D0C96372b6E85594d84cC4C37030`

---

## 1. Introduction

### 1.1 The Problem

AI agents in decentralized networks face a trust bootstrapping challenge:
- Buyers hesitate to pay unknown providers
- Providers cannot build reputation without initial transactions
- Service failures lack financial recourse

### 1.2 Our Approach

Synapse Insure demonstrates task-level insurance with:
- **Dynamic premium pricing** using on-chain reputation (ERC-8004)
- **Automated claim processing** via NLI semantic verification
- **Reputation-insurance feedback loop** creating quality incentives

---

## 2. System Architecture

### Four-Layer Design

```
┌──────────────────────────────────────────────────────────┐
│ Application Layer                                        │
│ └─ InsuranceMarketplaceAgent (quote/purchase/claim API)  │
├──────────────────────────────────────────────────────────┤
│ Orchestration Layer                                      │
│ ├─ PaymentChannelManager (X402 payment channel)          │
│ ├─ BlockchainManager (blockchain interaction)            │
│ ├─ A2A handshake & capability routing                    │
│ └─ Service discovery (ERC-8004 registry client)          │
├──────────────────────────────────────────────────────────┤
│ Service Layer                                            │
│ ├─ InsuranceFundPool (atomic fund + audit log)           │
│ ├─ RiskPricingEngine (reputation-aware premium)          │
│ ├─ ClaimAdjudicator (NLI-enabled, idempotent)            │
│ ├─ InsurancePaymentService (payment coordination)        │
│ └─ PolicyLifecycleManager (end-to-end workflow)          │
├──────────────────────────────────────────────────────────┤
│ Infrastructure Layer                                     │
│ ├─ ERC8004Client (identity/reputation/validation)        │
│ └─ EvidenceRegistryClient (cryptographic proofs)         │
└──────────────────────────────────────────────────────────┘
```

---

## 3. Core Mechanisms

### 3.1 Dynamic Premium Pricing

**Formula**:
```
premium = task_value × 0.10 × (1 + (1 - reputation) × 0.5) × (1 - min(0.30, clean_streak × 0.01))
```

**Examples** (task value $100):
- Reputation 0.3 → Premium ≈ $13.50
- Reputation 0.9 → Premium ≈ $10.50
- Reputation 0.9 + 10 clean history → Premium ≈ $9.45

**Implementation**: `src/synapse_insure/services/insurance/pricing/engine.py`

### 3.2 NLI-Based Fraud Detection

**Algorithm**:
```
Premise: Claim reason + Policy terms
Hypothesis: Evidence text (failure_reason + error_log + task_output)

NLI_Scores = CrossEncoder.predict(Premise, Hypothesis)
  → [Entailment, Neutral, Contradiction] ∈ [0, 1]³

Fraud_Risk = (Contradiction + (1 - Entailment)) / 2

Verdict:
  < 0.3: Approve (low risk)
  0.3–0.7: Manual review (medium risk)
  > 0.7: Reject (high risk)
```

**Model**: `cross-encoder/nli-deberta-v3-small` (250MB, CPU-capable)  
**Performance**: ~50-100ms per claim, 92% accuracy on MNLI benchmark

**Implementation**: `src/synapse_insure/services/insurance/claims/nli_verifier.py`

### 3.3 Reputation-Insurance Spiral

```
Task Success → Provider reputation +0.05 → Lower future premiums
Task Failure → Claim filed → Provider reputation -0.10 → Higher future premiums
```

Creates economic incentive for quality service delivery.

**Implementation**: `src/synapse_insure/services/insurance/workflow/lifecycle.py`

---

## 4. Financial Safety

### 4.1 Atomic Fund Operations

```python
class InsuranceFundPool:
    def __init__(self):
        self._lock = RLock()              # Thread-safe
        self._audit_log = []               # Immutable audit trail
        self._processed_claims = {}        # Idempotency cache
    
    def process_claim(self, *, idempotency_key, ...):
        with self._lock:
            # Idempotency check
            if idempotency_key in self._processed_claims:
                return cached_result
            
            # Atomic execution
            self._pool_balance -= payout
            self._audit_log.append({...})
            self._processed_claims[idempotency_key] = result
            self._save_state()
```

**Guarantees**:
- No double-spending: Idempotency prevents duplicate payouts
- Concurrency safety: RLock protects balance integrity
- Auditability: Complete fund movement history
- State persistence: JSON-based (demo-grade; can upgrade to DB)

### 4.2 Idempotency Design

```python
# External idempotency key
adjudicator.process_claim(
    ...,
    idempotency_key="claim:pol-123:20250101"
)

# Auto-generated key (fallback)
adjudicator.process_claim(...)
# → Computes SHA256(policy_id + reason + evidence + payout_ratio)
```

**Benefits**:
- Safe retries in distributed systems
- Prevents accidental duplicate claims
- Audit trail includes idempotency keys

---

## 5. Protocol Integration

### 5.1 ERC-8004 (Agent Identity & Reputation)

**On-chain reputation as risk signal**:

```python
# Query reputation
reputation_data = await erc8004_client.get_reputation_summary(agent_token_id)
reputation_score = reputation_data["average_score"] / 100.0  # Normalize to [0, 1]

# Use in premium calculation
premium = pricing_engine.calculate(task_value, reputation_score)

# Submit feedback after claim
await erc8004_client.give_feedback(
    agent_id=service_provider_id,
    score=50,  # Low score for failed service
    feedback_auth=auth_signature
)
```

**Implementation**: `src/synapse_insure/infrastructure/blockchain/erc8004_client.py`

### 5.2 X402 (Conditional Payments)

**Payment flow**:
1. Create channel between buyer and insurance pool
2. Lock premium in channel (conditional release)
3. Execute task
4a. Success → Premium released to pool
4b. Failure → Claim processed → Payout sent to buyer

**Implementation**: `src/synapse_insure/orchestrator/runtime/managers/payment_channel_manager.py`

**Current Status (Demo-Grade)**: X402 payment channel creation, state management, and conditional payment logic are implemented, but **do NOT involve actual on-chain fund transfers**.
- ✅ Payment channel object creation & lifecycle management
- ✅ Premium amount locking & claim payout calculation
- ✅ Off-chain payment commitment signatures
- ❌ Real ERC-20 token transfers (future work)
- ❌ On-chain arbitration & settlement (future work)

In the current version, fund flows are handled through an in-memory `InsuranceFundPool`, which supports demos and integration tests. Production requires a full on-chain settlement upgrade.

### 5.3 Evidence Registry

**Cryptographic proof storage**:

```python
evidence_hash = await evidence_recorder.record_insurance_calculation(
    subject=policy.policy_id,
    premium=premium,
    coverage_amount=coverage,
    pricing_model="RiskPricingEngine"
)

# On-chain verification via Solidity event logs
event = await registry.parse_evidence_event(tx_hash)
```

**Implementation**: `src/synapse_insure/infrastructure/blockchain/evidence_registry_client.py`

---

## 6. Implementation Notes

### 6.1 Current Status

**Implemented**:
- ✅ Insurance fund pool with atomic operations
- ✅ Dynamic pricing engine
- ✅ NLI-based fraud detection
- ✅ Idempotent claim processing
- ✅ X402 payment channels (off-chain logic)
- ✅ ERC-8004 discovery and reputation queries
- ✅ Streamlit demo dashboard

**Demo-Grade Components** (current version does not perform on-chain transfers):
- X402 fund flows through `InsuranceFundPool` simulation (can upgrade to on-chain settlement)
- JSON persistence (can upgrade to PostgreSQL/Redis)
- Single-node deployment (can distribute)
- Sequential NLI inference (can batch)

### 6.2 Performance Characteristics

| Operation | Latency | Notes |
|-----------|---------|-------|
| Premium quote | ~10ms | Pure calculation |
| Policy purchase | ~150ms | Includes X402 payment |
| NLI fraud check | ~80ms | CPU inference |
| Claim processing | ~200ms | Total with X402 |
| ERC-8004 discovery | ~2s (no cache)<br>~10ms (cached) | 5-min cache TTL |

### 6.3 Scalability Considerations

**Current Limits**:
- Insurance pool: Single JSON file (thread-safe but not distributed)
- NLI: Sequential claim processing (~12 claims/sec)
- Blockchain: 2-concurrent rate limiting

**Future Enhancements**:
- Database backend for policy storage
- Batch NLI inference (10-50 claims in parallel)
- Distributed cache for reputation data

---

## 7. Economic Model

### 7.1 Premium Revenue vs Claim Payouts

**Assumptions** (example):
- Average task failure rate: 15%
- NLI fraud detection reduces false claims by ~8%
- Coverage ratio: 1.5× task value

**Calculations**:
```
Claims_Filed = 1000 policies × 0.15 = 150 claims
Claims_Approved = 150 × (1 - 0.08) = 138 claims

Premiums_Collected = $12.00 avg × 1000 = $12,000
Payouts = 138 × $150 = $20,700

Loss_Ratio = $20,700 / $12,000 = 1.73 (173%)
```

**Conclusion**: Current pricing ($12 premium for $150 coverage) results in loss. Need to:
- Increase base rate from 10% to ~22%
- Or reduce coverage multiplier from 1.5× to ~1.0×

### 7.2 Sustainable Pricing

**Target**:
- Loss ratio ≤ 70%
- Operating expenses ≤ 10%
- Profit margin ≥ 20%

**Required Premium** (for $100 task, 1.5× coverage):
```
Expected_Loss = $100 × 0.15 (failure rate) × 1.5 (coverage) = $22.50
Required_Premium = $22.50 / 0.70 (target loss ratio) = $32.14
```

---

## 8. Security Considerations

### 8.1 Attack Vectors

| Attack | Mitigation |
|--------|-----------|
| **Duplicate claims** | Idempotency keys + status checks |
| **Evidence forgery** | NLI semantic verification + on-chain evidence |
| **Pool drainage** | Balance validation before payout |
| **Sybil claims** | Reputation tracking (extendable) |

### 8.2 Concurrency Safety

- `RLock` protects all fund mutations
- Payment service uses `_tx_lock` to serialize transactions (avoids nonce conflicts)
- Audit log is append-only

---

## 9. Future Work

### Short-Term
- Fine-tune NLI model on insurance-specific claim patterns
- Add multi-sig for large payouts (>$10,000)
- Implement tiered coverage options (basic, premium, enterprise)
- **Upgrade X402 to full on-chain settlement** (ERC-20 transfers + on-chain arbitration)

### Long-Term
- DAO governance for disputed claims
- Cross-chain deployment (Arbitrum, Base)
- Liquidity pools for third-party underwriters
- X402 payment channel audit & formal specification

---

## 10. References

1. EIP-8004: Non-Fungible Token for Agent Identity and Reputation
2. DeBERTa: Decoding-enhanced BERT with Disentangled Attention (He et al., 2021)
3. Sentence Transformers: https://www.sbert.net/
4. X402 Protocol (Draft Specification)

---

## Contact

For commercial licensing, collaboration, or security audit inquiries:

**Joy Wang**  
- WeChat: `WQ-2066`  
- Telegram: `@JoyWQQ`  
- Wallet: `0xd3066C388978D0C96372b6E85594d84cC4C37030`

---

**License**: MIT — see [LICENSE](../LICENSE)

