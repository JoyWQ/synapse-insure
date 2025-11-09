"""
NLI-based Fraud Risk Scoring - Zero-shot Natural Language Inference verification.

This module uses Cross-Encoder NLI model to assess claim consistency:
- Premise: Claim reason + Policy coverage terms
- Hypothesis: Evidence + Task outcome description
- Verdict: entailment (consistent) vs contradiction (suspicious) vs neutral (unclear)

No training required - uses pre-trained cross-encoder/nli-deberta-v3-small
"""

from typing import Dict, Optional, Tuple
import logging
from decimal import Decimal
from difflib import SequenceMatcher

logger = logging.getLogger(__name__)

# Lazy-load to avoid blocking startup
_nli_model = None


def _is_network_unavailable() -> bool:
    """Check if network is unavailable to prevent failed downloads."""
    import os
    # Check if offline mode is explicitly set
    if os.environ.get('HF_HUB_OFFLINE') == '1':
        return True
    
    # Check if NLI is disabled via environment variable
    nli_enabled = os.environ.get('SYNAPSE_NLI_ENABLED', 'true').lower() == 'true'
    if not nli_enabled:
        return True
    
    # Optional: Add network connectivity test here
    # For now, rely on environment variables and fast failure
    return False


def _is_consistent(reason: str, evidence: str) -> bool:
    """
    Lightweight text consistency check to avoid NLI false positives.
    Returns True if reason and evidence are semantically consistent.
    """
    reason = reason.lower().strip()
    evidence = evidence.lower().strip()
    
    if not reason or not evidence:
        return False
    
    # Direct containment check
    if reason in evidence or evidence in reason:
        return True
    
    # Similarity ratio check
    return SequenceMatcher(None, reason, evidence).ratio() >= 0.6


def load_nli_model():
    """
    Lazy load Cross-Encoder NLI model on first use.
    Enhanced with proactive offline mode detection.
    """
    global _nli_model
    if _nli_model is not None:
        return _nli_model
    
    # Pre-check network availability before attempting download
    if _is_network_unavailable():
        logger.warning("[NLI] Network unavailable, enabling offline mode")
        import os
        os.environ['HF_HUB_OFFLINE'] = '1'
        return None
    
    try:
        from sentence_transformers import CrossEncoder
        logger.info("[NLI] Loading cross-encoder/nli-deberta-v3-small...")
        
        # Set timeout and attempt model loading
        import socket
        socket.setdefaulttimeout(10)  # Shorter timeout for faster failure
        
        _nli_model = CrossEncoder("cross-encoder/nli-deberta-v3-small")
        logger.info("[NLI] Model loaded successfully")
        return _nli_model
    except ImportError:
        logger.warning("[NLI] sentence-transformers not installed")
        return None
    except Exception as e:
        logger.warning(f"[NLI] Model loading failed: {e}")
        # Enable offline mode for subsequent attempts
        import os
        os.environ['HF_HUB_OFFLINE'] = '1'
        return None


def compute_nli_consistency_score(
    claim_reason: str,
    evidence_text: str,
    policy_terms: str = ""
) -> Tuple[float, Dict[str, any]]:
    """
    Compute fraud risk score based on NLI (Natural Language Inference).
    
    Logic:
    1. Premise: claim_reason + policy_terms (what should happen)
    2. Hypothesis: evidence_text (what actually happened)
    3. NLI scores: [entailment, neutral, contradiction] from 0-1
    4. Fraud risk = contradiction_score + (1 - entailment_score) / 2
    
    Args:
        claim_reason: Why the claim is being filed (e.g., "Service timeout after 5 retries")
        evidence_text: Actual evidence/error message (e.g., "timeout after 3 retries, response: {error: 500}")
        policy_terms: Coverage terms for context (optional)
    
    Returns:
        (fraud_risk_score: float in [0, 1], debug_info: dict)
        - 0.0-0.3: Low risk (likely legitimate)
        - 0.3-0.7: Medium risk (unclear, needs human review)
        - 0.7-1.0: High risk (likely fraudulent)
    """
    model = load_nli_model()
    
    # Graceful fallback if model unavailable
    if model is None:
        logger.debug("[NLI] Model unavailable, returning neutral score 0.5")
        return 0.5, {"status": "model_unavailable", "default_score": 0.5}
    
    try:
        # Construct premise (what should happen according to policy)
        if policy_terms:
            premise = f"According to policy: {policy_terms}. The claim reason: {claim_reason}"
        else:
            premise = f"Claim reason: {claim_reason}"
        
        # Hypothesis is the actual evidence
        hypothesis = evidence_text
        
        # Run NLI inference
        # Model output: [entailment_score, neutral_score, contradiction_score]
        sentence_pairs = [[premise, hypothesis]]
        scores = model.predict(sentence_pairs, apply_softmax=True)  # Returns probabilities (1, 3)
        
        entailment_score = float(scores[0][0])
        neutral_score = float(scores[0][1])
        contradiction_score = float(scores[0][2])
        
        # Compute fraud risk
        # High contradiction or low entailment = higher fraud risk
        fraud_risk_score = (contradiction_score + (1.0 - entailment_score)) / 2.0
        fraud_risk_score = max(0.0, min(1.0, fraud_risk_score))
        
        debug_info = {
            "status": "success",
            "premise": premise[:100],  # Truncate for logging
            "hypothesis": hypothesis[:100],
            "entailment_score": entailment_score,
            "neutral_score": neutral_score,
            "contradiction_score": contradiction_score,
            "fraud_risk_score": fraud_risk_score
        }
        
        logger.debug(f"[NLI] Consistency check: entailment={entailment_score:.3f}, "
                    f"contradiction={contradiction_score:.3f}, risk={fraud_risk_score:.3f}")
        
        return fraud_risk_score, debug_info
        
    except Exception as e:
        logger.error(f"[NLI] Inference error: {e}, returning neutral score")
        return 0.5, {"status": "inference_error", "error": str(e), "default_score": 0.5}


def assess_claim_fraud_risk(
    claim_reason: str,
    evidence: Dict[str, str],
    policy_coverage_terms: str = "",
    nli_weight: float = 0.7,
    contradiction_threshold: float = 0.7
) -> Dict[str, any]:
    """
    Holistic fraud risk assessment combining NLI + structural checks.
    
    Args:
        claim_reason: Why the claim is filed
        evidence: Dict with keys like "failure_reason", "task_output", "error_log", "timestamp"
        policy_coverage_terms: Coverage terms from policy
        nli_weight: How much to weight NLI score vs structural score (0-1)
        contradiction_threshold: If NLI contradiction > this, flag high risk
    
    Returns:
        {
            "fraud_risk_score": float [0, 1],
            "verdict": "low_risk" | "medium_risk" | "high_risk",
            "recommendation": "approve" | "review" | "reject",
            "nli_analysis": dict,
            "structural_issues": list of strings,
            "should_payout": bool (True if low risk and structurally sound)
        }
    """
    
    # Extract evidence text for NLI
    evidence_text_parts = []
    structural_issues = []
    
    failure_reason = evidence.get("failure_reason", "")
    task_output = evidence.get("task_output", "")
    error_log = evidence.get("error_log", "")
    
    evidence_text = " ".join([failure_reason, task_output, error_log]).strip()
    
    if not evidence_text:
        structural_issues.append("No evidence details provided")
    
    # Structural checks (fast, rule-based)
    if "failure_reason" not in evidence:
        structural_issues.append("Missing failure_reason field")
    if "task_output" not in evidence:
        structural_issues.append("Missing task_output field")
    if "timestamp" not in evidence:
        structural_issues.append("Missing timestamp field")
    
    # Run NLI consistency check
    nli_score, nli_debug = compute_nli_consistency_score(
        claim_reason=claim_reason,
        evidence_text=evidence_text,
        policy_terms=policy_coverage_terms
    )
    
    # Extract and validate contradiction_score and entailment_score
    contradiction_score = nli_debug.get("contradiction_score", 0.0)
    if not isinstance(contradiction_score, (int, float, Decimal)):
        contradiction_score = 0.0
    entailment_score = nli_debug.get("entailment_score", 0.0)
    if not isinstance(entailment_score, (int, float, Decimal)):
        entailment_score = 0.0
    
    # Apply heuristic adjustment for text consistency to avoid NLI false positives
    if _is_consistent(claim_reason, evidence_text):
        # If texts are consistent, adjust scores to reflect this
        contradiction_score = min(contradiction_score, 0.2)
        entailment_score = max(entailment_score, 0.8)
        nli_debug["status"] = "heuristic_adjusted"
        nli_debug["contradiction_score"] = contradiction_score
        nli_debug["entailment_score"] = entailment_score
        logger.debug(f"[NLI] Heuristic adjustment applied: contradiction={contradiction_score:.3f}, entailment={entailment_score:.3f}")
    
    # Structural score: penalize for missing evidence
    structural_score = max(0.0, 1.0 - len(structural_issues) * 0.2)
    
    # Combine scores
    fraud_risk_score = nli_weight * nli_score + (1.0 - nli_weight) * (1.0 - structural_score)
    fraud_risk_score = max(0.0, min(1.0, fraud_risk_score))
    
    # Determine verdict and recommendation
    if contradiction_score > contradiction_threshold:
        # High contradiction = highly suspicious
        verdict = "high_risk"
        recommendation = "reject"
        should_payout = False
    elif fraud_risk_score < 0.3:
        verdict = "low_risk"
        recommendation = "approve"
        should_payout = True
    elif fraud_risk_score < 0.7:
        verdict = "medium_risk"
        recommendation = "review"
        should_payout = False
    else:
        verdict = "high_risk"
        recommendation = "reject"
        should_payout = False
    
    return {
        "fraud_risk_score": fraud_risk_score,
        "verdict": verdict,
        "recommendation": recommendation,
        "should_payout": should_payout,
        "nli_analysis": nli_debug,
        "structural_issues": structural_issues,
        "nli_score": nli_score,
        "structural_score": structural_score,
        "combined_risk": fraud_risk_score,
        "contradiction_score": float(contradiction_score),
        "entailment_score": float(entailment_score)
    }

