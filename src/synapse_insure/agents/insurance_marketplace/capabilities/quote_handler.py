"""Insurance Quote Handler - Handles insurance://marketplace/quote capability

Integrates existing insurance business foundation services:
- Risk Assessor (RiskAssessor)
- Pricing Engine (PricingEngine)
- Policy Lifecycle Manager (PolicyLifecycleManager)"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any, Dict

from synapse_insure.bridge.decorators import capability

logger = logging.getLogger(__name__)


class QuoteHandler:
    """Insurance Quote Handler - Integrates existing insurance business foundation services"""
    
    def __init__(self, marketplace_agent):
        """Initialize handler"""
        self.marketplace_agent = marketplace_agent
        self.pricing_engine = None
        self.policy_manager = None
        
        # Lazy initialization of business services
        self._setup_insurance_services()
    
    def _setup_insurance_services(self):
        """Setup insurance business services"""
        try:
            # Use existing pricing engine
            from synapse_insure.services.pricing.risk_pricing_engine import RiskPricingEngine
            self.pricing_engine = RiskPricingEngine()
            
            # Use existing policy manager
            from synapse_insure.services.policy.policy_lifecycle_manager import PolicyLifecycleManager
            self.policy_manager = PolicyLifecycleManager()
            
            logger.info("Insurance business services initialized successfully")
        except ImportError as e:
            logger.warning(f"Unable to import insurance business services: {e}")
        except Exception as e:
            logger.error(f"Insurance business services initialization failed: {e}")
    
    @capability()
    async def handle_quote_request(self, parameters: Dict[str, Any], caller: str = None) -> Dict[str, Any]:
        """Handle insurance quote request - Integrates existing pricing engine"""
        try:
            # Validate required parameters
            required_fields = ["agent_id", "capability", "task_value", "reputation"]
            for field in required_fields:
                if field not in parameters:
                    return {
                        "success": False,
                        "error": f"Missing required parameter: {field}"
                    }
            
            # Convert data types
            try:
                task_value = Decimal(str(parameters["task_value"]))
                reputation = float(parameters["reputation"])
                duration_hours = int(parameters.get("duration_hours", 24))
                coverage_type = parameters.get("coverage_type", "standard")
                coverage_multiplier = float(parameters.get("coverage_multiplier", 1.0))
            except (ValueError, TypeError) as e:
                return {
                    "success": False,
                    "error": f"Parameter type error: {str(e)}"
                }
            
            # Use existing pricing engine to calculate premium
            if self.pricing_engine:
                try:
                    # Call pricing engine to calculate premium
                    pricing_result = self.pricing_engine.calculate(
                        task_value=task_value,
                        reputation=reputation,
                        duration_hours=duration_hours,
                        coverage_type=coverage_type
                    )
                    
                    # Calculate coverage amount
                    coverage_amount = task_value * Decimal(str(coverage_multiplier))
                    
                    # Build quote result
                    result = {
                        "success": True,
                        "quote_id": f"quote_{int(__import__('time').time())}",
                        "premium": str(pricing_result.get("premium", Decimal('0'))),
                        "coverage_amount": str(coverage_amount),
                        "duration_hours": duration_hours,
                        "coverage_type": coverage_type,
                        "risk_score": pricing_result.get("risk_score", 0.5),
                        "pricing_details": pricing_result.get("details", {})
                    }
                    
                    # Add caller information
                    if caller:
                        result["caller"] = caller
                    
                    return result
                    
                except Exception as pricing_error:
                    return {
                        "success": False,
                        "error": f"Pricing engine calculation failed: {str(pricing_error)}"
                    }
            else:
                # Fallback to original logic
                request_data = {
                    "agent_id": parameters["agent_id"],
                    "capability": parameters["capability"],
                    "task_value": task_value,
                    "reputation": reputation,
                    "duration_hours": duration_hours,
                    "coverage_type": coverage_type
                }
                
                result = await self.marketplace_agent.handle_quote_request(request_data)
                
                if caller:
                    result["caller"] = caller
                
                return result
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Quote processing exception: {str(e)}"
            }
    
    async def validate_quote_parameters(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Validate quote parameters"""
        validation_result = {
            "valid": True,
            "errors": [],
            "warnings": []
        }
        
        # Validate task value
        if "task_value" in parameters:
            try:
                task_value = Decimal(str(parameters["task_value"]))
                if task_value <= 0:
                    validation_result["errors"].append("Task value must be greater than 0")
                elif task_value > Decimal("1000000"):  # Maximum 1 million
                    validation_result["warnings"].append("Task value is too high, may require special approval")
            except (ValueError, TypeError):
                validation_result["errors"].append("Task value format error")
        
        # Validate reputation score
        if "reputation" in parameters:
            try:
                reputation = float(parameters["reputation"])
                if reputation < 0 or reputation > 1:
                    validation_result["errors"].append("Reputation score must be between 0-1")
            except (ValueError, TypeError):
                validation_result["errors"].append("Reputation score format error")
        
        # Validate duration
        if "duration_hours" in parameters:
            try:
                duration = int(parameters["duration_hours"])
                if duration <= 0:
                    validation_result["errors"].append("Duration must be greater than 0 hours")
                elif duration > 720:  # 30 days
                    validation_result["warnings"].append("Insurance period is too long, recommend purchasing in stages")
            except (ValueError, TypeError):
                validation_result["errors"].append("Duration format error")
        
        # Validate coverage type
        if "coverage_type" in parameters:
            coverage_type = parameters["coverage_type"]
            valid_types = ["standard", "premium", "enterprise"]
            if coverage_type not in valid_types:
                validation_result["warnings"].append(f"Unknown coverage type, will use standard type. Valid types: {valid_types}")
        
        validation_result["valid"] = len(validation_result["errors"]) == 0
        
        return validation_result