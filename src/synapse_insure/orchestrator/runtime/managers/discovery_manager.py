"""
Service discovery manager - multi-dimensional scoring and dynamic service discovery

Design principles:
1. Simple and elegant - single responsibility, minimal complexity
2. Lightweight - no heavy dependencies, pure algorithm implementation
3. Extensible - strategy pattern supports custom scoring
"""

import asyncio
import time
from decimal import Decimal
from typing import List, Dict, Optional, Callable, Any
from functools import lru_cache


class DiscoveryManager:
    """Service discovery manager - selects optimal service based on multi-dimensional scoring"""
    
    def __init__(self):
        self._criteria = {
            "reputation": 0.5,      # Reputation weight
            "response_time": 0.3,   # Response time weight
            "availability": 0.2     # Availability weight
        }
    
    def select_best(
        self, 
        agents: List[Dict], 
        criteria: Optional[Dict[str, float]] = None
    ) -> Optional[Dict]:
        """
        Select optimal service from agent list
        
        Args:
            agents: Agent list
            criteria: Custom scoring criteria (optional)
        
        Returns:
            Optimal agent, returns None if list is empty
        """
        if not agents:
            return None
        
        if len(agents) == 1:
            return agents[0]
        
        # Use custom or default criteria
        weights = criteria or self._criteria
        
        # Calculate weighted scores
        scored = []
        for agent in agents:
            score = self._calculate_score(agent, weights)
            scored.append((agent, score))
        
        # Return agent with highest score
        return max(scored, key=lambda x: x[1])[0]
    
    def _calculate_score(self, agent: Dict, weights: Dict[str, float]) -> float:
        """Calculate comprehensive score for agent"""
        # Ensure reputation_score is converted to float (might be Decimal type)
        reputation_raw = agent.get('reputation_score', 0.5)
        if isinstance(reputation_raw, Decimal):
            reputation = float(reputation_raw)
        else:
            reputation = float(reputation_raw)
        
        # Convert response time to score (smaller is better, normalized to 0-1)
        response_time = agent.get('avg_response_time', 1.0)
        response_score = max(0.0, 1.0 - min(float(response_time) / 5.0, 1.0))  # 5 seconds as upper limit
        
        # Availability (online status)
        availability = 1.0 if agent.get('is_online', True) else 0.0
        
        # Weighted sum
        score = (
            reputation * weights.get("reputation", 0.5) +
            response_score * weights.get("response_time", 0.3) +
            availability * weights.get("availability", 0.2)
        )
        
        return float(score)


class HealthChecker:
    """Service health checker - lightweight real-time availability detection"""
    
    def __init__(self, timeout: float = 1.0):
        self._timeout = timeout
        self._cache = {}  # Simple time window cache
        self._cache_ttl = 30  # 30 second cache
    
    async def check(self, endpoint: str) -> bool:
        """
        Check service health status
        
        Args:
            endpoint: Service endpoint
        
        Returns:
            True if healthy, False otherwise
        """
        # Cache check
        cached = self._get_cached(endpoint)
        if cached is not None:
            return cached
        
        # Actual check
        try:
            import aiohttp
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{endpoint}/health",
                    timeout=aiohttp.ClientTimeout(total=self._timeout)
                ) as response:
                    is_healthy = response.status == 200
                    self._set_cache(endpoint, is_healthy)
                    return is_healthy
        except Exception:
            self._set_cache(endpoint, False)
            return False
    
    async def check_batch(self, endpoints: List[str]) -> List[bool]:
        """Batch health check (concurrent)"""
        tasks = [self.check(ep) for ep in endpoints]
        return await asyncio.gather(*tasks)
    
    def _get_cached(self, endpoint: str) -> Optional[bool]:
        """Get cached health status"""
        if endpoint in self._cache:
            status, timestamp = self._cache[endpoint]
            if time.time() - timestamp < self._cache_ttl:
                return status
        return None
    
    def _set_cache(self, endpoint: str, status: bool):
        """Set cache"""
        self._cache[endpoint] = (status, time.time())


class ServiceRegistry:
    """Service registry - observer pattern implementation for service change notifications"""
    
    def __init__(self):
        self._observers: Dict[str, List[Callable]] = {}
    
    def subscribe(self, capability: str, callback: Callable):
        """
        Subscribe to service change notifications
        
        Args:
            capability: Capability type
            callback: Callback function async def callback(event: Dict)
        """
        if capability not in self._observers:
            self._observers[capability] = []
        self._observers[capability].append(callback)
    
    def unsubscribe(self, capability: str, callback: Callable):
        """Unsubscribe"""
        if capability in self._observers:
            self._observers[capability].remove(callback)
    
    async def notify(self, capability: str, event: Dict[str, Any]):
        """
        Notify subscribers
        
        Args:
            capability: Capability type
            event: Event data {"type": "new_service|service_offline", "agent": {...}}
        """
        if capability in self._observers:
            tasks = [callback(event) for callback in self._observers[capability]]
            await asyncio.gather(*tasks, return_exceptions=True)


# Global singleton (lightweight implementation)
_discovery_manager = DiscoveryManager()
_health_checker = HealthChecker()
_registry = ServiceRegistry()


def get_discovery_manager() -> DiscoveryManager:
    """Get global service discovery manager"""
    return _discovery_manager


def get_health_checker() -> HealthChecker:
    """Get global health checker"""
    return _health_checker


def get_registry() -> ServiceRegistry:
    """Get global service registry"""
    return _registry

