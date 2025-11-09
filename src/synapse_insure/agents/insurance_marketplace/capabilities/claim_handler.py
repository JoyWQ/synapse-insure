"""Insurance Claim Handler - Handles insurance://marketplace/claim capability

Integrates existing insurance business foundation services:
- Claim Adjudicator (ClaimAdjudicator)
- Payment Service (InsurancePaymentService)
- Policy Lifecycle Manager (PolicyLifecycleManager)
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict

from synapse_insure.bridge.decorators import capability


class ClaimHandler:
    """Insurance Claim Handler - Integrates existing insurance business foundation services"""
    
    def __init__(self, marketplace_agent):
        """Initialize handler"""
        self.marketplace_agent = marketplace_agent
        self.claim_adjudicator = None
        self.payment_service = None
        self.policy_manager = None
        
        # Lazy initialization of business services
        self._setup_insurance_services()
    
    def _setup_insurance_services(self):
        """Setup insurance business services"""
        if hasattr(self.marketplace_agent, 'claim_adjudicator'):
            self.claim_adjudicator = self.marketplace_agent.claim_adjudicator
        if hasattr(self.marketplace_agent, 'payment_service'):
            self.payment_service = self.marketplace_agent.payment_service
        if hasattr(self.marketplace_agent, 'policy_manager'):
            self.policy_manager = self.marketplace_agent.policy_manager
    
    @capability()
    async def handle_claim_request(self, parameters: Dict[str, Any], caller: str = None) -> Dict[str, Any]:
        """Handle insurance claim request - Integrates existing claim adjudicator and payment services"""
        try:
            # Validate required parameters
            required_fields = ["policy_id", "agent_id", "claim_amount", "claim_reason"]
            for field in required_fields:
                if field not in parameters:
                    return {
                        "success": False,
                        "error": f"Missing required parameter: {field}"
                    }
            
            # Convert data types
            try:
                claim_amount = Decimal(str(parameters["claim_amount"]))
                evidence = parameters.get("evidence", {})
                payout_ratio = float(parameters.get("payout_ratio", 1.0))
                agent_id = parameters["agent_id"]
                policy_id = parameters["policy_id"]
                claim_reason = parameters["claim_reason"]
            except (ValueError, TypeError) as e:
                return {
                    "success": False,
                    "error": f"Parameter type error: {str(e)}"
                }
            
            # Use existing claim business services to process claim
            if self.claim_adjudicator and self.payment_service:
                try:
                    # Process claim
                    claim_result = self.claim_adjudicator.process_claim(
                        policy_id=policy_id,
                        agent_id=agent_id,
                        claim_amount=claim_amount,
                        reason=claim_reason,
                        evidence=evidence,
                        payout_ratio=payout_ratio
                    )
                    
                    # Process claim payment
                    if claim_result.get("approved", False):
                        payout_amount = claim_result.get("payout_amount", claim_amount)
                        payment_result = self.payment_service.process_claim_payment(
                            agent_id=agent_id,
                            amount=payout_amount,
                            policy_id=policy_id,
                            claim_id=claim_result.get("claim_id")
                        )
                    else:
                        payment_result = {"success": False, "reason": "Claim not approved"}
                    
                    # Build claim result
                    result = {
                        "success": claim_result.get("approved", False),
                        "claim_id": claim_result.get("claim_id"),
                        "policy_id": policy_id,
                        "approved": claim_result.get("approved", False),
                        "payout_amount": str(claim_result.get("payout_amount", Decimal('0'))),
                        "reason": claim_result.get("reason", ""),
                        "evidence_review": claim_result.get("evidence_review", {}),
                        "payment_details": payment_result.get("details", {})
                    }
                    
                    # Add caller information
                    if caller:
                        result["caller"] = caller
                    
                    return result
                    
                except Exception as service_error:
                    return {
                        "success": False,
                        "error": f"Claim processing service failed: {str(service_error)}"
                    }
            else:
                # Fallback to original logic
                request_data = {
                    "policy_id": parameters["policy_id"],
                    "agent_id": parameters["agent_id"],
                    "claim_amount": claim_amount,
                    "claim_reason": parameters["claim_reason"],
                    "evidence": evidence
                }
                
                result = await self.marketplace_agent.handle_claim_request(request_data)
                
                if caller:
                    result["caller"] = caller
                
                return result
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Claim processing exception: {str(e)}"
            }
    
    async def validate_claim_parameters(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Validate claim parameters"""
        validation_result = {
            "valid": True,
            "errors": [],
            "warnings": []
        }
        
        # Validate claim amount
        if "claim_amount" in parameters:
            try:
                claim_amount = Decimal(str(parameters["claim_amount"]))
                if claim_amount <= 0:
                    validation_result["errors"].append("Claim amount must be greater than 0")
                elif claim_amount > Decimal("50000"):  # Maximum 50,000
                    validation_result["warnings"].append("Large claim amount, may require additional review")
            except (ValueError, TypeError):
                validation_result["errors"].append("Claim amount format error")
        
        # Validate claim reason
        if "claim_reason" in parameters:
            claim_reason = parameters["claim_reason"]
            if len(claim_reason) < 10:
                validation_result["warnings"].append("Claim reason description too short, suggest providing more details")
            elif len(claim_reason) > 1000:
                validation_result["warnings"].append("Claim reason description too long, suggest simplifying to 1000 characters or less")
        
        # Validate evidence
        if "evidence" in parameters:
            evidence = parameters["evidence"]
            if not isinstance(evidence, dict):
                validation_result["errors"].append("Evidence must be in dictionary format")
            elif not evidence:
                validation_result["warnings"].append("No evidence provided, claim approval may be affected")
        
        # Validate policy ID format
        if "policy_id" in parameters:
            policy_id = parameters["policy_id"]
            if not policy_id.startswith("policy_"):
                validation_result["warnings"].append("Policy ID format may be incorrect")
        
        validation_result["valid"] = len(validation_result["errors"]) == 0
        
        return validation_result
    
    async def analyze_evidence(self, evidence: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze claim evidence"""
        try:
            analysis_result = {
                "evidence_quality": "medium",  # low, medium, high
                "trust_score": 0.7,  # 0-1
                "risk_factors": [],
                "recommendations": []
            }
            
            # Analyze evidence types
            evidence_types = evidence.keys()
            
            # Check key evidence
            if "transaction_hash" in evidence:
                analysis_result["evidence_quality"] = "high"
                analysis_result["trust_score"] = 0.9
                analysis_result["recommendations"].append("Transaction hash provided, high evidence credibility")
            
            if "error_logs" in evidence:
                analysis_result["evidence_quality"] = "medium"
                analysis_result["trust_score"] = 0.6
                analysis_result["recommendations"].append("Error logs provided, requires further verification")
            
            if "screenshots" in evidence:
                analysis_result["evidence_quality"] = "medium"
                analysis_result["trust_score"] = 0.5
                analysis_result["recommendations"].append("Screenshot evidence, suggest combining with other evidence")
            
            # Check evidence completeness
            if len(evidence_types) == 0:
                analysis_result["evidence_quality"] = "low"
                analysis_result["trust_score"] = 0.3
                analysis_result["risk_factors"].append("Lack of substantial evidence")
            
            # Check timestamp
            if "timestamp" in evidence:
                import time
                current_time = time.time()
                evidence_time = evidence.get("timestamp", 0)
                time_diff = current_time - evidence_time
                
                if time_diff > 3600:  # More than 1 hour
                    analysis_result["risk_factors"].append("Evidence timestamp is old")
                elif time_diff < 60:  # Less than 1 minute
                    analysis_result["recommendations"].append("Good evidence timeliness")
            
            return analysis_result
            
        except Exception as e:
            return {
                "evidence_quality": "low",
                "trust_score": 0.1,
                "risk_factors": [f"Evidence analysis failed: {str(e)}"],
                "recommendations": ["Suggest resubmitting evidence"]
            }
    
    async def calculate_claim_approval_probability(self, claim_amount: Decimal, evidence_quality: str, trust_score: float) -> float:
        """Calculate claim approval probability"""
        try:
            base_probability = 0.5  # Base probability
            
            # Adjust based on evidence quality
            quality_multipliers = {
                "low": 0.3,
                "medium": 0.7,
                "high": 1.0
            }
            
            # Adjust based on trust score
            trust_multiplier = trust_score
            
            # Adjust based on claim amount (larger amounts have stricter approval)
            amount_factor = 1.0
            if claim_amount > Decimal('1000'):
                amount_factor = 0.8
            if claim_amount > Decimal('10000'):
                amount_factor = 0.6
            if claim_amount > Decimal('50000'):
                amount_factor = 0.4
            
            # Calculate final probability
            probability = base_probability * quality_multipliers.get(evidence_quality, 0.5) * trust_multiplier * amount_factor
            
            # Ensure probability is within reasonable range
            probability = max(0.1, min(0.95, probability))
            
            return probability
            
        except Exception as e:
            return 0.1  # Default low probability