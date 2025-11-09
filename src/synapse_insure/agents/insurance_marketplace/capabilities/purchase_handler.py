"""Insurance purchase handler - Handles insurance://marketplace/purchase capability

Integrates existing insurance business foundation services:
- Insurance fund pool (InsuranceFundPool)
- Payment service (InsurancePaymentService)
- Policy lifecycle manager (PolicyLifecycleManager)
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict

from synapse_insure.bridge.decorators import capability


class PurchaseHandler:
    """Insurance purchase handler - Integrates existing insurance business foundation services"""
    
    def __init__(self, marketplace_agent):
        """Initialize handler"""
        self.marketplace_agent = marketplace_agent
        self.insurance_pool = None
        self.payment_service = None
        self.policy_manager = None
        
        # Lazy initialization of business services
        self._setup_insurance_services()
    
    def _setup_insurance_services(self):
        """Setup insurance business services"""
        if hasattr(self.marketplace_agent, 'insurance_pool'):
            self.insurance_pool = self.marketplace_agent.insurance_pool
        if hasattr(self.marketplace_agent, 'payment_service'):
            self.payment_service = self.marketplace_agent.payment_service
        if hasattr(self.marketplace_agent, 'policy_manager'):
            self.policy_manager = self.marketplace_agent.policy_manager
    
    @capability()
    async def handle_purchase_request(self, parameters: Dict[str, Any], caller: str = None) -> Dict[str, Any]:
        """Handle insurance purchase request - Integrates existing underwriting and payment services"""
        try:
            # Validate required parameters
            required_fields = ["quote_id", "agent_id", "payment_amount", "task_reference", "task_value"]
            for field in required_fields:
                if field not in parameters:
                    return {
                        "success": False,
                        "error": f"Missing required parameter: {field}"
                    }
            
            # Convert data types
            try:
                payment_amount = Decimal(str(parameters["payment_amount"]))
                task_value = Decimal(str(parameters["task_value"]))
                payment_token = parameters.get("payment_token", "ETH")
                task_reference = parameters["task_reference"]
                agent_id = parameters["agent_id"]
            except (ValueError, TypeError) as e:
                return {
                    "success": False,
                    "error": f"Parameter type error: {str(e)}"
                }
            
            # Use existing insurance business services to process purchase
            if self.insurance_pool and self.payment_service:
                try:
                    # Purchase policy
                    purchase_result = self.insurance_pool.buy_policy(
                        agent_id=agent_id,
                        task_reference=task_reference,
                        task_value=task_value,
                        premium=payment_amount
                    )
                    
                    # Process payment
                    payment_success, channel_id, payment_proof = await self.payment_service.pay_premium(
                        policy_id=purchase_result.get("policy_id"),
                        premium_amount=payment_amount,
                        insurer_address=agent_id,
                        description=f"Premium payment - {task_reference}"
                    )
                    
                    if not payment_success:
                        return {
                            "success": False,
                            "error": f"Premium payment failed: {payment_proof}"
                        }
                    
                    # Build purchase result
                    result = {
                        "success": True,
                        "policy_id": purchase_result.get("policy_id"),
                        "transaction_id": channel_id,
                        "premium_paid": str(payment_amount),
                        "coverage_amount": str(purchase_result.get("coverage_amount", Decimal('0'))),
                        "status": "active",
                        "purchase_details": {
                            "insurance_pool": purchase_result.get("details", {}),
                            "payment": {
                                "channel_id": channel_id,
                                "payment_proof": payment_proof,
                                "success": payment_success
                            }
                        }
                    }
                    
                    # Add caller information
                    if caller:
                        result["caller"] = caller
                    
                    return result
                    
                except Exception as service_error:
                    return {
                        "success": False,
                        "error": f"Insurance purchase service processing failed: {str(service_error)}"
                    }
            else:
                # Fallback to original logic
                request_data = {
                    "quote_id": parameters["quote_id"],
                    "agent_id": parameters["agent_id"],
                    "payment_amount": payment_amount,
                    "payment_token": payment_token
                }
                
                result = await self.marketplace_agent.handle_purchase_request(request_data)
                
                if caller:
                    result["caller"] = caller
                
                return result
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Purchase processing exception: {str(e)}"
            }
    
    def validate_purchase_parameters(self, parameters: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
        """Validate purchase parameters"""
        required_fields = ["quote_id", "agent_id", "payment_amount", "task_reference", "task_value"]
        
        for field in required_fields:
            if field not in parameters:
                return False, f"Missing required parameter: {field}"
        
        try:
            payment_amount = Decimal(str(parameters["payment_amount"]))
            task_value = Decimal(str(parameters["task_value"]))
            
            if payment_amount <= 0:
                return False, "Payment amount must be greater than 0"
            
            if task_value <= 0:
                return False, "Task value must be greater than 0"
            
            return True, None
            
        except (ValueError, TypeError) as e:
            return False, f"Parameter type error: {str(e)}"
    
    async def simulate_payment_verification(self, payment_amount: Decimal, payment_token: str) -> Dict[str, Any]:
        """Simulate payment verification (production environment needs to integrate real payment system)"""
        try:
            # Simulate payment verification logic
            # In actual implementation, real payment gateway or smart contract should be called here
            
            verification_result = {
                "success": True,
                "transaction_id": f"tx_{int(__import__('time').time())}",
                "verified_amount": payment_amount,
                "currency": payment_token,
                "timestamp": __import__('time').time(),
                "status": "confirmed"
            }
            
            # Simulate payment failure (for testing)
            if payment_amount <= Decimal('0'):
                verification_result["success"] = False
                verification_result["status"] = "failed"
                verification_result["error"] = "Invalid payment amount"
            
            return verification_result
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Payment verification failed: {str(e)}",
                "status": "error"
            }