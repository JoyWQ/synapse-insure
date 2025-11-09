# API Reference

Complete API documentation for Synapse Insure components.

**Author**: Joy Wang (`WQ-2066` on WeChat | `@JoyWQQ` on Telegram | Wallet `0xd3066C388978D0C96372b6E85594d84cC4C37030`)

---

## Insurance Fund Pool

### `InsuranceFundPool`

Core insurance fund management with atomic operations and audit trails.

#### Constructor

```python
InsuranceFundPool(
    storage_path: Path | None = None,
    pricing_engine: Optional[RiskPricingEngine] = None,
    initial_balance: Decimal = Decimal("0")
)
```

**Parameters**:
- `storage_path`: JSON persistence path (default: `data/insurance_pool.json`)
- `pricing_engine`: Risk pricing engine instance (default: `RiskPricingEngine()`)
- `initial_balance`: Initial pool capital

#### Methods

##### `buy_policy()`

```python
buy_policy(
    buyer_id: str,
    insured_target_id: str,
    task_reference: str,
    task_value: Decimal,
    target_reputation: float,
    coverage_multiplier: Decimal = Decimal("1.5")
) -> InsurancePolicy
```

Purchase insurance policy with dynamic pricing.

**Parameters**:
- `buyer_id`: Policyholder wallet address
- `insured_target_id`: Service provider identifier
- `task_reference`: Task/capability being insured
- `task_value`: Task monetary value
- `target_reputation`: Provider reputation score [0, 1]
- `coverage_multiplier`: Coverage ratio (default 1.5×)

**Returns**: Created `InsurancePolicy` instance

**Example**:
```python
policy = pool.buy_policy(
    buyer_id="0xBuyer123",
    insured_target_id="service_provider_001",
    task_reference="ai-text-generation",
    task_value=Decimal("100"),
    target_reputation=0.7
)
# Premium dynamically calculated based on reputation
```

##### `process_claim()`

```python
process_claim(
    *,
    policy_id: str,
    claim_reason: str,
    payout_ratio: Decimal = Decimal("1"),
    idempotency_key: str | None = None
) -> Optional[InsurancePolicy]
```

Process claim with atomic fund updates and idempotency.

**Parameters**:
- `policy_id`: Policy identifier
- `claim_reason`: Reason for claim
- `payout_ratio`: Payout fraction [0, 1]
- `idempotency_key`: Optional retry-safe key

**Returns**: Updated policy if approved, `None` if rejected

**Example**:
```python
# Safe retry with idempotency key
policy = pool.process_claim(
    policy_id="pol-abc123",
    claim_reason="Service timeout",
    payout_ratio=Decimal("1"),
    idempotency_key="claim:abc123:20250101"
)

# Duplicate call returns cached result (no double-payout)
policy2 = pool.process_claim(
    policy_id="pol-abc123",
    claim_reason="Service timeout",
    payout_ratio=Decimal("1"),
    idempotency_key="claim:abc123:20250101"  # Same key
)
assert policy2.policy_id == policy.policy_id
```

##### `get_audit_trail()`

```python
get_audit_trail(limit: Optional[int] = None) -> List[Dict[str, Any]]
```

Retrieve audit log entries (latest first).

**Parameters**:
- `limit`: Maximum entries to return (default: all)

**Returns**: List of audit entries

**Example**:
```python
recent_audits = pool.get_audit_trail(limit=10)
for entry in recent_audits:
    print(f"{entry['type']}: ${entry['amount']} at {entry['timestamp']}")
```

---

## Claims Adjudicator

### `ClaimAdjudicator`

Processes claims with NLI fraud detection.

#### Constructor

```python
ClaimAdjudicator(insurance_pool: InsuranceFundPool)
```

#### Methods

##### `process_claim()`

```python
process_claim(
    policy_id: str,
    reason: str,
    evidence: Dict[str, str],
    payout_ratio: Decimal = Decimal("1"),
    enable_nli_check: bool = True,
    nli_rejection_threshold: float = 0.75,
    idempotency_key: Optional[str] = None
) -> Optional[InsurancePolicy]
```

Process claim with NLI fraud verification.

**Parameters**:
- `policy_id`: Policy identifier
- `reason`: Claim reason description
- `evidence`: Evidence dict with required keys:
  - `failure_reason`: Technical failure description
  - `task_output`: Actual task output
  - `error_log`: Error messages/logs
  - `timestamp`: ISO 8601 timestamp
- `payout_ratio`: Fraction of coverage to payout
- `enable_nli_check`: Enable NLI fraud detection
- `nli_rejection_threshold`: Contradiction threshold for auto-reject
- `idempotency_key`: Optional retry-safe key

**Returns**: Approved policy or `None` if rejected

**Example**:
```python
adjudicator = ClaimAdjudicator(pool)

policy = adjudicator.process_claim(
    policy_id="pol-xyz789",
    reason="Service timeout after retries",
    evidence={
        "failure_reason": "HTTP 504 Gateway Timeout",
        "task_output": "",
        "error_log": "5 retry attempts, service health: unhealthy",
        "timestamp": "2025-01-01T12:00:00Z"
    },
    enable_nli_check=True  # NLI verification enabled
)

# Check NLI assessment
if policy and "nli_assessment" in policy.metadata:
    nli = policy.metadata["nli_assessment"]
    print(f"Fraud Risk: {nli['fraud_risk_score']:.3f}")
    print(f"Verdict: {nli['verdict']}")
```

---

## Risk Pricing Engine

### `RiskPricingEngine`

Calculates dynamic premiums based on reputation and history.

#### Methods

##### `calculate()`

```python
calculate(
    task_value: Decimal,
    reputation: float,
    clean_streak: int = 0
) -> Decimal
```

Calculate premium for a task.

**Parameters**:
- `task_value`: Task monetary value
- `reputation`: Provider reputation [0, 1]
- `clean_streak`: Number of no-claim policies for buyer

**Returns**: Premium amount

**Formula**:
```
premium = task_value × 0.10 × (1 + (1 - reputation) × 0.5) × (1 - min(0.30, clean_streak × 0.01))
```

**Example**:
```python
engine = RiskPricingEngine()

# New buyer, low reputation provider
premium1 = engine.calculate(
    task_value=Decimal("100"),
    reputation=0.3,
    clean_streak=0
)  # → $13.50

# Experienced buyer (10 no-claims), high reputation provider
premium2 = engine.calculate(
    task_value=Decimal("100"),
    reputation=0.9,
    clean_streak=10
)  # → $9.45 (30% cheaper!)
```

---

## NLI Fraud Verifier

### Functions

##### `assess_claim_fraud_risk()`

```python
assess_claim_fraud_risk(
    claim_reason: str,
    evidence: Dict[str, str],
    policy_coverage_terms: str = "",
    nli_weight: float = 0.7,
    contradiction_threshold: float = 0.8
) -> Dict[str, Any]
```

Assess claim fraud risk using NLI semantic analysis.

**Parameters**:
- `claim_reason`: Claim description
- `evidence`: Evidence dict (see ClaimAdjudicator)
- `policy_coverage_terms`: Policy coverage description
- `nli_weight`: Weight for NLI score vs structural checks
- `contradiction_threshold`: High contradiction cutoff

**Returns**:
```python
{
    "fraud_risk_score": 0.035,         # [0, 1]
    "verdict": "low_risk",             # low_risk | medium_risk | high_risk
    "recommendation": "approve",       # approve | review | reject
    "should_payout": True,
    "nli_analysis": {
        "entailment_score": 0.92,
        "neutral_score": 0.06,
        "contradiction_score": 0.02
    },
    "structural_issues": []            # List of missing evidence fields
}
```

**Example**:
```python
from synapse_insure.services.insurance.claims.nli_verifier import assess_claim_fraud_risk

assessment = assess_claim_fraud_risk(
    claim_reason="Task output corrupted and unusable",
    evidence={
        "failure_reason": "Data corruption detected",
        "task_output": "{'status': 'error', 'data': null}",
        "error_log": "Checksum mismatch",
        "timestamp": "2025-01-01T13:00:00Z"
    },
    policy_coverage_terms="Covers data loss and corruption"
)

if assessment["recommendation"] == "approve":
    # Process payout
    ...
elif assessment["recommendation"] == "review":
    # Flag for manual review
    ...
else:
    # Reject claim
    ...
```

---

## Insurance Marketplace Agent

### Capabilities

The marketplace agent exposes four main capabilities via A2A protocol:

#### 1. `insurance://marketplace/quote`

Get insurance premium quote.

**Request**:
```json
{
    "capability": "insurance://marketplace/quote",
    "parameters": {
        "buyer_id": "consumer_wallet_0x123",
        "insured_target_id": "service_provider_0x456",
        "task_value": 100.0,
        "target_reputation": 0.7
    },
    "caller": "consumer_agent"
}
```

**Response**:
```json
{
    "success": true,
    "result": {
        "premium": "11.50",
        "coverage_amount": "150.00",
        "task_value": "100.00",
        "target_reputation": 0.7
    }
}
```

#### 2. `insurance://marketplace/purchase`

Purchase insurance policy.

**Request**:
```json
{
    "capability": "insurance://marketplace/purchase",
    "parameters": {
        "buyer_id": "consumer_wallet_0x123",
        "insured_target_id": "service_provider_0x456",
        "task_reference": "ai-text-generation",
        "task_value": 100.0,
        "target_reputation": 0.7
    },
    "caller": "consumer_agent"
}
```

**Response**:
```json
{
    "success": true,
    "result": {
        "policy_id": "pol-a1b2c3d4e5f6",
        "premium": "11.50",
        "coverage_amount": "150.00",
        "payment_result": {
            "payment_success": true,
            "channel_id": "ch-12345",
            "payment_proof": "0x..."
        }
    }
}
```

#### 3. `insurance://marketplace/claim`

File insurance claim.

**Request**:
```json
{
    "capability": "insurance://marketplace/claim",
    "parameters": {
        "policy_id": "pol-a1b2c3d4e5f6",
        "claim_reason": "Service timeout",
        "evidence": {
            "failure_reason": "HTTP 504",
            "task_output": "",
            "error_log": "Timeout after 5 retries",
            "timestamp": "2025-01-01T12:00:00Z"
        },
        "payout_ratio": 1.0,
        "idempotency_key": "claim:unique:123"
    },
    "caller": "consumer_agent"
}
```

**Response**:
```json
{
    "success": true,
    "result": {
        "claim_processed": true,
        "payout_amount": "150.00",
        "payment_result": {
            "payment_success": true,
            "channel_id": "ch-12345",
            "payment_proof": "0x..."
        },
        "nli_assessment": {
            "fraud_risk_score": 0.035,
            "verdict": "low_risk",
            "recommendation": "approve"
        }
    }
}
```

#### 4. `insurance://marketplace/portfolio`

Query buyer's insurance portfolio.

**Request**:
```json
{
    "capability": "insurance://marketplace/portfolio",
    "parameters": {
        "buyer_id": "consumer_wallet_0x123"
    },
    "caller": "consumer_agent"
}
```

**Response**:
```json
{
    "success": true,
    "result": {
        "buyer_id": "consumer_wallet_0x123",
        "total_policies": 15,
        "active_policies": 8,
        "claimed_policies": 7,
        "total_premiums_paid": "172.50",
        "total_payouts_received": "980.00",
        "policies": [
            {
                "policy_id": "pol-...",
                "status": "active",
                "premium": "11.50",
                "coverage_amount": "150.00"
            }
        ]
    }
}
```

---

## Payment Service

### `InsurancePaymentService`

Insurance payment service - Coordinates insurance-related payment operations via PaymentChannelManager and records evidence on-chain.

#### Methods

##### `pay_premium()`

```python
async pay_premium(
    policy_id: str,
    premium_amount: Decimal,
    insurer_address: str,
    description: str = "Premium payment"
) -> Tuple[bool, str, Optional[str]]
```

Process premium payment via X402.

**Returns**: `(success: bool, channel_id: str, payment_proof: str | None)`

##### `process_claim_payment()`

```python
async process_claim_payment(
    claim_id: str,
    claim_amount: Decimal,
    policyholder_address: str,
    description: str = "Claim payment"
) -> Tuple[bool, str, Optional[str]]
```

Process claim payout via X402.

**Returns**: `(success: bool, channel_id: str, payment_proof: str | None)`

##### `get_premium_payment_record()`

```python
get_premium_payment_record(policy_id: str) -> Optional[Dict[str, Any]]
```

Retrieve premium payment record (read-only).

**Returns**:
```python
{
    "channel_id": "ch-12345",
    "amount": 11.50,
    "insurer_address": "0x...",
    "payment_proof": "0x...",
    "timestamp": 1234567890,
    "evidence": {
        "tx_hash": "0x...",
        "evidence_type": "x402_payment_receipt"
    }
}
```

##### `get_claim_payment_record()`

```python
get_claim_payment_record(claim_id: str) -> Optional[Dict[str, Any]]
```

Retrieve claim payment record (read-only).

---

## ERC-8004 Blockchain Manager

### `BlockchainManager`

Manages all blockchain interactions.

#### Methods

##### `register_agent()`

```python
async register_agent(
    descriptor: AgentDescriptor,
    endpoint: str
) -> Tuple[bool, Optional[str]]
```

Register agent on ERC-8004 registry.

**Returns**: `(success: bool, tx_hash: str | None)`

##### `discover_agents()`

```python
async discover_agents(
    capability: Optional[str] = None,
    min_reputation: float = 0.0,
    force_refresh: bool = False
) -> List[Dict]
```

Discover agents by capability with caching.

**Parameters**:
- `capability`: Capability URI (e.g., `"service://ai/text-generation"`)
- `min_reputation`: Minimum reputation threshold
- `force_refresh`: Bypass cache

**Returns**: List of agent records

##### `get_chain_reputation()`

```python
async get_chain_reputation(agent_token_id: int) -> Optional[Dict]
```

Query on-chain reputation for an agent.

**Returns**:
```python
{
    "agent_token_id": 123,
    "source": "chain",
    "score": Decimal("0.75"),
    "feedback_count": 25,
    "average_score": 75,
    "chain_data": {...}
}
```

---

## Policy Lifecycle Manager

### `PolicyLifecycleManager`

Orchestrates complete insurance lifecycle.

#### Methods

##### `execute_insured_task()`

```python
async execute_insured_task(
    context: InsuranceContext
) -> InsuranceResult
```

Execute task with automatic insurance purchase, execution, and claim processing.

**Parameters**:
- `context`: InsuranceContext with:
  - `buyer_id`: Consumer identifier
  - `insured_target_id`: Service provider identifier
  - `task_value`: Task monetary value
  - `target_reputation`: Provider reputation
  - `task_executor`: Async callable that executes task
  - `task_reference`: Task/capability identifier

**Returns**: `InsuranceResult` with:
```python
{
    "success": bool,
    "task_result": Any,
    "policy": InsurancePolicy,
    "premium_paid": Decimal,
    "coverage_amount": Decimal,
    "claim_processed": bool,
    "payout_amount": Decimal,
    "target_reputation_change": float,
    "error_message": Optional[str],
    "evidence_snapshots": Dict
}
```

**Example**:
```python
from synapse_insure.services.insurance.workflow.lifecycle import (
    PolicyLifecycleManager,
    InsuranceContext
)

manager = PolicyLifecycleManager(insurance_pool)

# Define task
async def risky_task():
    result = await call_external_service()
    if not result.success:
        raise Exception("Service failed")
    return result.data

# Execute with insurance
context = InsuranceContext(
    buyer_id="consumer_001",
    insured_target_id="provider_001",
    task_value=Decimal("100"),
    target_reputation=0.7,
    task_executor=risky_task,
    task_reference="external-api-call"
)

result = await manager.execute_insured_task(context)

if result.success:
    print(f"Task successful! Premium paid: ${result.premium_paid}")
else:
    print(f"Task failed! Claim payout: ${result.payout_amount}")
```

---

## Data Models

### `InsurancePolicy`

**Fields**:
```python
@dataclass
class InsurancePolicy:
    policy_id: str
    buyer_id: str              # Policyholder
    insured_target_id: str     # Service provider
    task_reference: str
    premium: Decimal
    coverage_amount: Decimal
    status: PolicyStatus       # ACTIVE | CLAIMED | EXPIRED | CANCELLED
    created_at: float
    updated_at: float
    metadata: Dict[str, str]
```

**Methods**:
- `mark_claimed(payout_amount, claim_reason, idempotency_key=None)`: Mark as claimed
- `expire()`: Mark as expired
- `cancel(reason=None)`: Cancel policy
- `to_dict()`: Serialize to JSON
- `from_dict(data)`: Deserialize from JSON

### `InsuranceContext`

**Fields**:
```python
@dataclass
class InsuranceContext:
    buyer_id: str
    insured_target_id: str
    task_value: Decimal
    target_reputation: float
    task_executor: Optional[Callable] = None
    task_reference: str = "unknown"
    coverage_multiplier: Decimal = Decimal("1.5")
```

### `InsuranceResult`

**Fields**:
```python
@dataclass
class InsuranceResult:
    success: bool
    task_result: Optional[Any] = None
    policy: Optional[InsurancePolicy] = None
    premium_paid: Decimal = Decimal("0")
    coverage_amount: Decimal = Decimal("0")
    claim_processed: bool = False
    payout_amount: Decimal = Decimal("0")
    target_reputation_change: float = 0.0
    error_message: Optional[str] = None
    evidence_snapshots: Dict[str, Any] = field(default_factory=dict)
```

---

## Error Handling

### Common Exceptions

- `ValueError`: Invalid parameters (e.g., negative amounts, invalid evidence)
- `RuntimeError`: Operational failures (e.g., insufficient balance, network errors)
- `FileNotFoundError`: Missing configuration or private key files

### Example Error Handling

```python
from decimal import Decimal

try:
    policy = pool.buy_policy(
        buyer_id="buyer_1",
        insured_target_id="provider_1",
        task_reference="test",
        task_value=Decimal("100"),
        target_reputation=0.7
    )
except ValueError as e:
    print(f"Invalid parameters: {e}")
except RuntimeError as e:
    print(f"Purchase failed: {e}")

try:
    claimed = adjudicator.process_claim(
        policy_id=policy.policy_id,
        reason="Failure",
        evidence={...}
    )
except ValueError as e:
    print(f"Invalid claim: {e}")
```

---

## Configuration

### Environment Variables

```bash
# Blockchain
SYNAPSE_NETWORK=sepolia              # Network name
SYNAPSE_RPC_URL=https://...          # Custom RPC endpoint

# Storage
SYNAPSE_DATA_DIR=./data              # Data persistence directory

# NLI
SYNAPSE_NLI_ENABLED=true             # Enable/disable NLI checks
SYNAPSE_NLI_THRESHOLD=0.75           # Fraud rejection threshold

# Payments
SYNAPSE_PAYMENT_ENABLED=true         # Enable X402 payments
```

### Agent Configuration (JSON)

```json
{
    "agent_id": "insurance_marketplace",
    "port": 8000,
    "endpoint": "http://localhost:8000",
    "identity": {
        "address": "0x...",
        "verification_method": "secp256k1"
    },
    "capabilities": {
        "insurance://marketplace/quote": {},
        "insurance://marketplace/purchase": {},
        "insurance://marketplace/claim": {},
        "insurance://marketplace/portfolio": {}
    },
    "metadata": {
        "name": "Insurance Marketplace",
        "version": "0.1.0"
    },
    "private_key_file": ".private_key"
}
```

---

## Rate Limits

| Endpoint | Rate Limit | Window |
|----------|-----------|--------|
| `/call` (any capability) | 100 req | 1 minute |
| NLI fraud check | 12 req | 1 second |
| Blockchain queries | 2 concurrent | - |
| Payment channel creation | 10 req | 1 minute |

---

## Troubleshooting

### NLI Model Issues

**Problem**: Model download fails  
**Solution**: Ensure 500MB free disk space in `~/.cache/huggingface`

**Problem**: Slow inference (>1 second)  
**Solution**: Use GPU or reduce claim batch size

### Payment Failures

**Problem**: X402 payment stuck  
**Solution**: Check channel balance with `verify_payment_status()`

**Problem**: Nonce conflicts  
**Solution**: Payments are serialized via `_tx_lock`, ensure single instance

### Blockchain Connection

**Problem**: RPC rate limiting (429 errors)  
**Solution**: Reduce concurrency or use private RPC endpoint

---

## Further Reading

- [Technical Whitepaper](./WHITEPAPER.md) - Deep dive into architecture
- [NLI Fraud Detection](./NLI_FRAUD_DETECTION.md) - ML integration guide
- [Code Guide](./CODE_GUIDE.md) - Step-by-step code walkthrough

---

**Author**: Joy Wang  
- WeChat: `WQ-2066`  
- Telegram: `@JoyWQQ`  
- Wallet: `0xd3066C388978D0C96372b6E85594d84cC4C37030`

**Last Updated**: November 2025  
**Version**: 0.1.0

