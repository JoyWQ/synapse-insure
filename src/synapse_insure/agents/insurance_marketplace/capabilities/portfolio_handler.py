"""Insurance portfolio query handler - Handles insurance://marketplace/portfolio capability

Integrates existing insurance business foundation services:
- Insurance fund pool (InsuranceFundPool)
- Policy lifecycle manager (PolicyLifecycleManager)
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List

from synapse_insure.bridge.decorators import capability


class PortfolioHandler:
    """Insurance portfolio query handler - Integrates existing insurance business foundation services"""
    
    def __init__(self, marketplace_agent):
        """Initialize handler"""
        self.marketplace_agent = marketplace_agent
        self.insurance_pool = None
        self.policy_manager = None
        
        # Lazy initialization of business services
        self._setup_insurance_services()
    
    def _setup_insurance_services(self):
        """Setup insurance business services"""
        if hasattr(self.marketplace_agent, 'insurance_pool'):
            self.insurance_pool = self.marketplace_agent.insurance_pool
        if hasattr(self.marketplace_agent, 'policy_manager'):
            self.policy_manager = self.marketplace_agent.policy_manager
    
    @capability()
    async def handle_portfolio_request(self, parameters: Dict[str, Any], caller: str = None) -> Dict[str, Any]:
        """Handle insurance portfolio query request - Integrates existing policy query functionality"""
        try:
            # Validate required parameters
            if "agent_id" not in parameters:
                return {
                    "success": False,
                    "error": "Missing required parameter: agent_id"
                }
            
            agent_id = parameters["agent_id"]
            
            # Use existing insurance business services to query portfolio
            if self.insurance_pool:
                try:
                    # Query agent's policies
                    policies = self.insurance_pool.get_policies_by_agent(agent_id)
                    
                    # Calculate statistics
                    total_premium_paid = Decimal('0')
                    total_coverage_amount = Decimal('0')
                    active_policies = []
                    claimed_policies = []
                    
                    for policy in policies:
                        premium = Decimal(str(policy.get("premium", "0")))
                        coverage = Decimal(str(policy.get("coverage_amount", "0")))
                        status = policy.get("status", "")
                        
                        total_premium_paid += premium
                        total_coverage_amount += coverage
                        
                        if status == "active":
                            active_policies.append(policy)
                        elif status == "claimed":
                            claimed_policies.append(policy)
                    
                    # Calculate pool health
                    pool_health = self.insurance_pool.get_pool_health()
                    
                    # Build portfolio result
                    result = {
                        "success": True,
                        "agent_id": agent_id,
                        "total_policies": len(policies),
                        "active_policies": len(active_policies),
                        "claimed_policies": len(claimed_policies),
                        "total_premium_paid": str(total_premium_paid),
                        "total_coverage_amount": str(total_coverage_amount),
                        "pool_health": pool_health,
                        "policies": policies,
                        "portfolio_metrics": {
                            "average_premium": str(total_premium_paid / len(policies)) if policies else "0",
                            "coverage_utilization": len(claimed_policies) / len(policies) if policies else 0,
                            "risk_score": 0.5  # Simplified processing, should be based on historical data
                        }
                    }
                    
                    # Add caller information
                    if caller:
                        result["caller"] = caller
                    
                    return result
                    
                except Exception as service_error:
                    return {
                        "success": False,
                        "error": f"Portfolio query service failed: {str(service_error)}"
                    }
            else:
                # Fallback to original logic
                request_data = {
                    "agent_id": parameters["agent_id"]
                }
                
                result = await self.marketplace_agent.handle_portfolio_request(request_data)
                
                if caller:
                    result["caller"] = caller
                
                return result
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Portfolio query processing exception: {str(e)}"
            }
    
    async def validate_portfolio_parameters(self, parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Validate portfolio query parameters"""
        validation_result = {
            "valid": True,
            "errors": [],
            "warnings": []
        }
        
        # Validate agent ID format
        if "agent_id" in parameters:
            agent_id = parameters["agent_id"]
            if not agent_id or len(agent_id.strip()) == 0:
                validation_result["errors"].append("Agent ID cannot be empty")
            elif len(agent_id) > 100:
                validation_result["warnings"].append("Agent ID is too long, format may be incorrect")
        
        validation_result["valid"] = len(validation_result["errors"]) == 0
        
        return validation_result
    
    async def generate_portfolio_insights(self, portfolio_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate portfolio insights analysis"""
        try:
            insights = {
                "risk_assessment": "medium",  # low, medium, high
                "coverage_adequacy": "adequate",  # inadequate, adequate, excessive
                "recommendations": [],
                "trends": {},
                "alerts": []
            }
            
            active_policies = portfolio_data.get("active_policies", [])
            total_premium_paid = Decimal(portfolio_data.get("total_premium_paid", "0"))
            risk_score = portfolio_data.get("risk_score", 0.5)
            
            # Risk assessment
            if risk_score < 0.3:
                insights["risk_assessment"] = "low"
            elif risk_score > 0.7:
                insights["risk_assessment"] = "high"
            else:
                insights["risk_assessment"] = "medium"
            
            # Coverage adequacy analysis
            policy_count = len(active_policies)
            if policy_count == 0:
                insights["coverage_adequacy"] = "inadequate"
                insights["recommendations"].append("Recommend purchasing basic insurance to reduce risk")
            elif policy_count > 5:
                insights["coverage_adequacy"] = "excessive"
                insights["recommendations"].append("Insurance coverage may be excessive, recommend optimizing insurance portfolio")
            else:
                insights["coverage_adequacy"] = "adequate"
            
            # Premium analysis
            if total_premium_paid > Decimal('1000'):
                insights["alerts"].append("Annual premium is high, recommend evaluating insurance cost-effectiveness")
            
            # Policy type analysis
            policy_types = {}
            for policy in active_policies:
                policy_status = policy.get("status", "")
                if policy_status not in policy_types:
                    policy_types[policy_status] = 0
                policy_types[policy_status] += 1
            
            insights["trends"]["policy_status_distribution"] = policy_types
            
            # Generate personalized recommendations
            if insights["risk_assessment"] == "high":
                insights["recommendations"].append("High risk level, recommend increasing insurance coverage or optimizing risk management strategy")
            
            if insights["coverage_adequacy"] == "inadequate":
                insights["recommendations"].append("Inadequate insurance coverage, recommend purchasing standard insurance products")
            
            return insights
            
        except Exception as e:
            return {
                "risk_assessment": "unknown",
                "coverage_adequacy": "unknown",
                "recommendations": [f"Insight analysis failed: {str(e)}"],
                "trends": {},
                "alerts": ["Insight analysis service temporarily unavailable"]
            }
    
    async def calculate_portfolio_metrics(self, portfolio_data: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate portfolio metrics"""
        try:
            metrics = {
                "total_coverage": Decimal('0'),
                "average_premium": Decimal('0'),
                "policy_diversity": 0.0,
                "risk_concentration": 0.0,
                "coverage_utilization": 0.0
            }
            
            active_policies = portfolio_data.get("active_policies", [])
            
            if not active_policies:
                return metrics
            
            # Calculate total coverage amount
            total_coverage = sum(
                Decimal(policy.get("coverage_amount", "0")) 
                for policy in active_policies
            )
            metrics["total_coverage"] = total_coverage
            
            # Calculate average premium
            total_premium = sum(
                Decimal(policy.get("premium", "0")) 
                for policy in active_policies
            )
            metrics["average_premium"] = total_premium / len(active_policies)
            
            # Calculate policy diversity (based on status types)
            status_types = set(policy.get("status", "") for policy in active_policies)
            metrics["policy_diversity"] = len(status_types) / len(active_policies)
            
            # Calculate risk concentration (based on maximum policy proportion)
            if total_coverage > 0:
                max_coverage = max(
                    Decimal(policy.get("coverage_amount", "0")) 
                    for policy in active_policies
                )
                metrics["risk_concentration"] = float(max_coverage / total_coverage)
            
            # Calculate coverage utilization (based on historical claims)
            # Simplified processing here, should be based on actual historical claims data
            metrics["coverage_utilization"] = 0.1  # Default 10%
            
            return metrics
            
        except Exception as e:
            return {
                "total_coverage": Decimal('0'),
                "average_premium": Decimal('0'),
                "policy_diversity": 0.0,
                "risk_concentration": 0.0,
                "coverage_utilization": 0.0,
                "error": f"Metric calculation failed: {str(e)}"
            }
    
    async def generate_portfolio_report(self, portfolio_data: Dict[str, Any], include_insights: bool = True) -> Dict[str, Any]:
        """Generate complete portfolio report"""
        try:
            report = {
                "summary": {
                    "agent_id": portfolio_data.get("agent_id", ""),
                    "total_policies": len(portfolio_data.get("active_policies", [])),
                    "total_premium_paid": portfolio_data.get("total_premium_paid", "0"),
                    "risk_score": portfolio_data.get("risk_score", 0.5)
                },
                "policies": portfolio_data.get("active_policies", []),
                "metrics": await self.calculate_portfolio_metrics(portfolio_data)
            }
            
            if include_insights:
                report["insights"] = await self.generate_portfolio_insights(portfolio_data)
            
            # Add timestamp
            import time
            report["generated_at"] = time.time()
            report["report_id"] = f"report_{int(time.time())}_{portfolio_data.get('agent_id', '')}"
            
            return report
            
        except Exception as e:
            return {
                "error": f"Report generation failed: {str(e)}",
                "summary": {},
                "policies": [],
                "metrics": {}
            }