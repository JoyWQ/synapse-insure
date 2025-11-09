# NLI-Based Fraud Detection for Insurance Claims

## Overview

Synapse Insure integrates **Cross-Encoder Natural Language Inference (NLI)** for automated fraud detection in claims processing. This provides semantic consistency verification between claim reasons and supporting evidence without requiring any training data or historical labels.

**Key Advantages:**
- ✅ **Zero-shot**: Pre-trained model, no training required
- ✅ **Lightweight**: ~250MB model, CPU-capable inference
- ✅ **Non-invasive**: Read-only assessment, does not modify core claim flow
- ✅ **Auditable**: All assessments logged and attached to claims for transparency
- ✅ **Graceful degradation**: System works even if model unavailable

---

## How It Works

### The NLI Mechanism

**Natural Language Inference** determines the logical relationship between two texts:

```
Premise:   "Claim reason: Service timeout after 5 retries"
Hypothesis: "Evidence: HTTP 504 error, 5 retry attempts logged"
           ↓
Inference: entailment (0.92) | neutral (0.05) | contradiction (0.03)
           ↓
Fraud Risk = (contradiction + (1 - entailment)) / 2 = 0.06 → LOW RISK
```

### Three Types of Claims

| Type | Indicator | NLI Signal | Action |
|------|-----------|-----------|--------|
| **Legitimate** | Evidence supports claim | High entailment, low contradiction | Approve |
| **Suspicious** | Evidence contradicts claim | Low entailment, high contradiction | Reject |
| **Unclear** | Evidence is ambiguous | Neutral scores across board | Manual review |

---

## Integration Points

### 1. Automatic NLI Check in Claims Processing

```python
from synapse_insure.services.insurance.claims.processor import ClaimAdjudicator

adjudicator = ClaimAdjudicator(insurance_pool)

# NLI check is automatic (enable_nli_check=True by default)
policy = adjudicator.process_claim(
    policy_id="pol-abc123",
    reason="Task failed due to timeout",
    evidence={
        "failure_reason": "HTTP 504 after retries",
        "task_output": "",
        "error_log": "5 retry attempts, exponential backoff applied",
        "timestamp": "2025-01-01T12:00:00Z"
    },
    enable_nli_check=True,  # Enable NLI verification
    nli_rejection_threshold=0.75  # Reject if contradiction > 75%
)
```

### 2. Standalone NLI Assessment

```python
from synapse_insure.services.insurance.claims.nli_verifier import assess_claim_fraud_risk

assessment = assess_claim_fraud_risk(
    claim_reason="Task output is corrupted and unusable",
    evidence={
        "failure_reason": "Data corruption detected",
        "task_output": "{'status': 'error', 'message': 'null'}",
        "error_log": "Checksum mismatch on output stream",
        "timestamp": "2025-01-01T12:05:00Z"
    },
    policy_coverage_terms="Covers output data loss and corruption",
    nli_weight=0.7,  # 70% weight on NLI, 30% on structural checks
    contradiction_threshold=0.8
)

print(f"Fraud Risk: {assessment['fraud_risk_score']:.3f}")
print(f"Verdict: {assessment['verdict']}")
print(f"Recommendation: {assessment['recommendation']}")
```

---

## Fraud Risk Scoring

### Scoring Components

The fraud risk score combines **NLI semantic analysis** and **structural evidence checks**:

```
fraud_risk_score = 0.7 * nli_score + 0.3 * structural_penalty

Where:
  nli_score = (contradiction_score + (1 - entailment_score)) / 2
  structural_penalty = 1 - (1 - 0.2 * num_missing_fields)
```

### Risk Levels

| Score Range | Verdict | Recommendation | Action |
|-------------|---------|----------------|--------|
| 0.0 - 0.3 | **Low Risk** | Approve | Automatic approval |
| 0.3 - 0.7 | **Medium Risk** | Review | Manual review required |
| 0.7 - 1.0 | **High Risk** | Reject | Automatic rejection |

### Example Calculations

**Example 1: Legitimate claim**
```
Claim: "Service timeout after 5 retries"
Evidence: "HTTP 504, 5 retries logged, service unhealthy"

entailment=0.92, contradiction=0.02
nli_score = (0.02 + 0.08) / 2 = 0.05
structural_penalty = 1 - (1 - 0) = 0  (all fields present)
fraud_risk = 0.7 * 0.05 + 0.3 * 0 = 0.035
→ LOW RISK ✅
```

**Example 2: Suspicious claim**
```
Claim: "No output received"
Evidence: "Task completed successfully with valid output"

entailment=0.15, contradiction=0.78
nli_score = (0.78 + 0.85) / 2 = 0.815
structural_penalty = 1 - (1 - 0) = 0
fraud_risk = 0.7 * 0.815 + 0.3 * 0 = 0.571
→ MEDIUM RISK ⚠️
```

---

## Configuration

### Enable/Disable NLI Verification

```python
# In ClaimAdjudicator.process_claim()

# Enable NLI checks (default)
process_claim(..., enable_nli_check=True)

# Disable NLI checks for testing/debugging
process_claim(..., enable_nli_check=False)
```

### Tuning Thresholds

```python
# Strict mode (conservative, fewer false positives)
process_claim(
    ...,
    enable_nli_check=True,
    nli_rejection_threshold=0.85  # Only reject if very suspicious
)

# Aggressive mode (protective, fewer false negatives)
process_claim(
    ...,
    enable_nli_check=True,
    nli_rejection_threshold=0.60  # Reject on moderate suspicion
)
```

### Adjust NLI Weight

```python
# More weight on semantic analysis
assess_claim_fraud_risk(
    ...,
    nli_weight=0.8,  # 80% NLI, 20% structural
    contradiction_threshold=0.75
)

# More weight on structural checks
assess_claim_fraud_risk(
    ...,
    nli_weight=0.5,  # 50/50 split
    contradiction_threshold=0.80
)
```

---

## Audit Trail

All NLI assessments are automatically attached to claim metadata:

```python
policy = adjudicator.process_claim(...)

# Access NLI assessment in claim metadata
if "nli_assessment" in policy.metadata:
    nli = policy.metadata["nli_assessment"]
    print(f"Fraud Risk Score: {nli['fraud_risk_score']}")
    print(f"Entailment: {nli['nli_analysis']['entailment_score']}")
    print(f"Contradiction: {nli['nli_analysis']['contradiction_score']}")
    print(f"Verdict: {nli['verdict']}")
    print(f"Recommendation: {nli['recommendation']}")
```

---

## Model Details

### Model Specification

```
Name: cross-encoder/nli-deberta-v3-small
Framework: Hugging Face Transformers
Type: Cross-Encoder NLI Classification
Size: ~250 MB
Memory: ~1-2 GB during inference
Inference Time: ~50-100ms per claim (CPU)
Accuracy: 92% on MNLI benchmark
```

### Installation

```bash
pip install sentence-transformers torch
```

### First Run

Model is automatically downloaded on first use (~250MB):

```python
from synapse_insure.services.insurance.claims.nli_verifier import load_nli_model

# Downloads model on first call, then cached
model = load_nli_model()
```

---

## Production Considerations

### Performance

- **Latency**: ~50-100ms per claim (acceptable for async processing)
- **Throughput**: ~10-20 claims/second on single CPU core
- **Memory**: Constant ~1-2GB overhead

### Reliability

```python
# NLI assessment is read-only and non-blocking
# System gracefully degrades if model unavailable

try:
    nli_assessment = assess_claim_fraud_risk(...)
except ModelUnavailableError:
    # Continue without NLI verification
    nli_assessment = None
    logger.warning("NLI model unavailable, proceeding without fraud check")
```

### Observability

All decisions are logged with detailed context:

```
[ClaimProcessor] NLI Assessment for policy pol-abc123: 
  verdict=low_risk, 
  fraud_risk=0.035, 
  recommendation=approve

[ClaimProcessor] Claim APPROVED for policy pol-abc123: 
  payout=$150.00
```

---

## Examples

### Run Demo

```bash
python demo/nli_fraud_detection_demo.py
```

Output shows three scenarios:
1. **Legitimate claim**: Consistent evidence → APPROVED
2. **Suspicious claim**: Contradictory evidence → REJECTED
3. **Unclear claim**: Ambiguous evidence → REVIEW

---

## Future Enhancements

1. **Multi-evidence fusion**: Combine NLI with other signals (OCR, video analysis)
2. **Fine-tuning**: Adapt model on insurance-specific fraud patterns
3. **Explainability**: Generate human-readable explanations for rejections
4. **DAO voting**: Let community vote on disputed medium-risk claims
5. **Real-time monitoring**: Dashboard tracking fraud detection metrics

---

## Troubleshooting

### Model Download Fails

```
Error: "No space left on device"
Solution: Ensure 500MB free disk space in ~/.cache/huggingface
```

### Slow Inference

```
Issue: Claims processing takes >1 second
Solution: Run in batches or use GPU acceleration
```

### High False Positives

```
Issue: Too many legitimate claims rejected
Solution: Lower nli_rejection_threshold from 0.75 to 0.80+
```

---

## References

- [Cross-Encoders for NLI](https://www.sbert.net/docs/pretrained_cross-encoders/nli-models.html)
- [DeBERTa Model](https://arxiv.org/abs/2006.03654)
- [Sentence Transformers](https://www.sbert.net/)


