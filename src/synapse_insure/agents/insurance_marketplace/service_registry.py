"""
Insurance Market Service Registry - Application Layer Service Registration Interface

Design Principles:
1. Application layer services perform service discovery and invocation through the orchestration layer
2. Integrate existing discovery_manager mechanism
3. Provide insurance business specific service registration interface
"""

import asyncio
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from decimal import Decimal

from synapse_insure.orchestrator.runtime.managers.discovery_manager import (
    get_discovery_manager, get_health_checker, get_registry
)


@dataclass
class InsuranceService:
    """Insurance service description"""
    agent_id: str
    capability: str  # e.g.: insurance://quote, insurance://purchase
    endpoint: str
    reputation_score: Decimal
    avg_response_time: float
    is_online: bool
    pricing_model: Dict[str, Any]
    insurance_coverage: Dict[str, Any]  # Insurance coverage information


class InsuranceServiceRegistry:
    """Insurance service registry - Application layer service registration interface"""
    
    def __init__(self):
        self.discovery_manager = get_discovery_manager()
        self.health_checker = get_health_checker()
        self.registry = get_registry()
        
        # Insurance service specific scoring criteria
        self.insurance_criteria = {
            "reputation": 0.6,      # Emphasize reputation more (insurance business requires trust)
            "response_time": 0.2,   # Response time weight reduced
            "availability": 0.2     # Availability weight
        }
    
    async def discover_insurance_services(
        self, 
        capability: str,
        filters: Optional[Dict[str, Any]] = None
    ) -> List[InsuranceService]:
        """
        Discover insurance services - Based on existing discovery_manager
        
        Args:
            capability: Insurance capability type (e.g.: insurance://quote)
            filters: Filter conditions
            
        Returns:
            Insurance service list
        """
        try:
            # Use existing service discovery mechanism
            discovered_agents = await self._discover_agents(capability)
            
            # Convert to insurance service format
            services = []
            for agent in discovered_agents:
                service = await self._create_insurance_service(agent, capability)
                if service and self._filter_insurance_service(service, filters):
                    services.append(service)
            
            # Use insurance specific scoring criteria to select optimal service
            if services:
                best_service = self.discovery_manager.select_best(
                    [s.__dict__ for s in services], 
                    self.insurance_criteria
                )
                # Mark optimal service
                for service in services:
                    service.is_best = (service.agent_id == best_service['agent_id'])
            
            return services
            
        except Exception as e:
            print(f"[InsuranceServiceRegistry] Service discovery failed: {e}")
            return []
    
    async def select_optimal_insurance_service(
        self, 
        capability: str,
        task_value: Optional[Decimal] = None,
        coverage_requirements: Optional[Dict[str, Any]] = None
    ) -> Optional[InsuranceService]:
        """
        Select optimal insurance service - Consider insurance business specific factors
        
        Args:
            capability: Insurance capability type
            task_value: Task value (used for insurance risk assessment)
            coverage_requirements: Insurance coverage requirements
            
        Returns:
            Optimal insurance service
        """
        # Basic filter conditions
        filters = {
            "min_reputation": 0.7,  # Insurance business requires high reputation
            "max_response_time": 5.0  # Respond within 5 seconds
        }
        
        # Adjust filter conditions based on task value
        if task_value and task_value > Decimal('1000'):
            filters["min_reputation"] = 0.8  # High value tasks require higher reputation
        
        services = await self.discover_insurance_services(capability, filters)
        
        if not services:
            return None
        
        # Use insurance specific scoring criteria
        best_agent = self.discovery_manager.select_best(
            [s.__dict__ for s in services], 
            self.insurance_criteria
        )
        
        # Find corresponding service object
        for service in services:
            if service.agent_id == best_agent['agent_id']:
                return service
        
        return services[0]  # Default return the first one
    
    async def register_insurance_service(
        self,
        agent_id: str,
        capability: str,
        endpoint: str,
        pricing_model: Dict[str, Any],
        insurance_coverage: Dict[str, Any]
    ) -> bool:
        """
        Register insurance service - Through existing registration mechanism
        
        Args:
            agent_id: Agent ID
            capability: Capability type
            endpoint: Service endpoint
            pricing_model: Pricing model
            insurance_coverage: Insurance coverage information
            
        Returns:
            Whether registration was successful
        """
        try:
            # Here should call existing service registration mechanism
            # Currently return success, actual implementation needs blockchain registration integration
            print(f"[InsuranceServiceRegistry] Register insurance service: {agent_id} - {capability}")
            return True
            
        except Exception as e:
            print(f"[InsuranceServiceRegistry] Service registration failed: {e}")
            return False
    
    async def subscribe_to_insurance_services(
        self,
        capability: str,
        callback: callable
    ) -> None:
        """
        Subscribe to insurance service change notifications
        
        Args:
            capability: Capability type
            callback: Callback function
        """
        self.registry.subscribe(capability, callback)
    
    async def _discover_agents(self, capability: str) -> List[Dict[str, Any]]:
        """Discover agents - Integrate existing discovery mechanism"""
        # Here should call existing service discovery mechanism
        # Currently return mock data, actual implementation needs blockchain discovery integration
        return [
            {
                "agent_id": "insurance_agent_001",
                "capability": capability,
                "endpoint": "http://localhost:8001",
                "reputation_score": Decimal('0.85'),
                "avg_response_time": 1.2,
                "is_online": True,
                "pricing_model": {"price": 10.0, "currency": "USD"},
                "insurance_coverage": {"max_amount": 10000, "currency": "USD"}
            },
            {
                "agent_id": "insurance_agent_002", 
                "capability": capability,
                "endpoint": "http://localhost:8002",
                "reputation_score": Decimal('0.92'),
                "avg_response_time": 0.8,
                "is_online": True,
                "pricing_model": {"price": 15.0, "currency": "USD"},
                "insurance_coverage": {"max_amount": 50000, "currency": "USD"}
            }
        ]
    
    async def _create_insurance_service(
        self, 
        agent: Dict[str, Any], 
        capability: str
    ) -> Optional[InsuranceService]:
        """Create insurance service object"""
        try:
            # Health check
            is_healthy = await self.health_checker.check(agent["endpoint"])
            
            return InsuranceService(
                agent_id=agent["agent_id"],
                capability=capability,
                endpoint=agent["endpoint"],
                reputation_score=agent.get("reputation_score", Decimal('0.5')),
                avg_response_time=agent.get("avg_response_time", 1.0),
                is_online=is_healthy,
                pricing_model=agent.get("pricing_model", {}),
                insurance_coverage=agent.get("insurance_coverage", {})
            )
        except Exception as e:
            print(f"[InsuranceServiceRegistry] Service creation failed: {e}")
            return None
    
    def _filter_insurance_service(
        self, 
        service: InsuranceService, 
        filters: Optional[Dict[str, Any]]
    ) -> bool:
        """Filter insurance services"""
        if not filters:
            return True
        
        # Reputation filtering
        if "min_reputation" in filters:
            if service.reputation_score < Decimal(str(filters["min_reputation"])):
                return False
        
        # Response time filtering
        if "max_response_time" in filters:
            if service.avg_response_time > filters["max_response_time"]:
                return False
        
        # Online status filtering
        if "require_online" in filters and filters["require_online"]:
            if not service.is_online:
                return False
        
        # Insurance coverage filtering
        if "min_coverage" in filters:
            min_coverage = Decimal(str(filters["min_coverage"]))
            service_coverage = Decimal(str(service.insurance_coverage.get("max_amount", 0)))
            if service_coverage < min_coverage:
                return False
        
        return True


# Global insurance service registry instance
_insurance_service_registry = InsuranceServiceRegistry()


def get_insurance_service_registry() -> InsuranceServiceRegistry:
    """Get global insurance service registry"""
    return _insurance_service_registry