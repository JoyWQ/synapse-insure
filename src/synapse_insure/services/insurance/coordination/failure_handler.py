"""Service failure notification processing module

Logic encapsulation for Service Agent to notify Marketplace upon failure
"""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any
from dataclasses import dataclass, asdict
from datetime import datetime

import aiohttp

logger = logging.getLogger(__name__)


@dataclass
class ServiceFailureNotification:
    """Service failure notification data structure"""
    service_id: str
    consumer_id: str
    service_capability: str
    error: str
    timestamp: str
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class FailureNotificationHandler:
    """Handles sending of service failure notifications"""

    @staticmethod
    async def notify_marketplace_of_failure(
        notification: ServiceFailureNotification,
        marketplace_endpoint: str,
        notification_endpoint: str = "/on-service-failure",
        timeout: int = 20
    ) -> bool:
        """
        Notify Marketplace of service failure
        
        Args:
            notification: Failure notification
            marketplace_endpoint: Marketplace endpoint
            notification_endpoint: Marketplace's failure handling endpoint
            timeout: Timeout in seconds
            
        Returns:
            bool: Whether notification was successful
        """
        try:
            url = f"{marketplace_endpoint}{notification_endpoint}"
            payload = notification.to_dict()
            
            logger.info(
                f"[FailureHandler] Reporting failure to Marketplace "
                f"(service={notification.service_id}, consumer={notification.consumer_id})"
            )
            
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=timeout)
                ) as resp:
                    if resp.status != 200:
                        logger.error(
                            f"[FailureHandler] Failure notification failed: HTTP {resp.status}"
                        )
                        return False
                    
                    result = await resp.json()
                    
                    if result.get("status") != "processed":
                        logger.error(
                            f"[FailureHandler] Failure notification not processed: {result}"
                        )
                        return False
                    
                    logger.info(
                        f"[FailureHandler] Failure notification sent and processed"
                    )
                    return True
                    
        except Exception as e:
            logger.error(f"[FailureHandler] Notification exception: {e}")
            return False

    @staticmethod
    def create_notification(
        service_id: str,
        consumer_id: str,
        service_capability: str,
        error: str
    ) -> ServiceFailureNotification:
        """Create failure notification"""
        return ServiceFailureNotification(
            service_id=service_id,
            consumer_id=consumer_id,
            service_capability=service_capability,
            error=error,
            timestamp=datetime.now(datetime.timezone.utc).isoformat()
        )

