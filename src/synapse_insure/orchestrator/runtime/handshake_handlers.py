"""Handshake post-processor - handles handshake logic for specific contexts

Supports custom processing after handshake, such as insurance coordination handshake

Layers:
- HandshakeContextHandler: Processing interface defined by orchestration layer
- Application layer implementation: Provides specific business processing logic
- Orchestration layer coordination: Handshake protocol details handled by HandshakeCoordinator
"""

from __future__ import annotations

import logging
from typing import Dict, Any, Optional, Callable
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class HandshakeContextHandler(ABC):
    """Base class for handshake context handler - interface defined by orchestration layer
    
    Application layer should inherit this class and implement business logic
    Handshake protocol details are handled by the orchestration layer's HandshakeCoordinator
    """
    
    @abstractmethod
    async def handle(self, context_data: Dict[str, Any]) -> bool:
        """Handle handshake context - application layer only needs to focus on business logic
        
        Args:
            context_data: Context data in handshake
            
        Returns:
            bool: Whether processing was successful
        """
        pass


class HandshakeContextRegistry:
    """Handshake context handler registry"""
    
    def __init__(self):
        self._handlers: Dict[str, HandshakeContextHandler] = {}
    
    def register(self, context: str, handler: HandshakeContextHandler) -> None:
        """Register handshake context handler
        
        Args:
            context: Context name (e.g., "insurance_flow", "insurance_coordination")
            handler: Handler instance
        """
        self._handlers[context] = handler
        logger.debug(f"[HandshakeRegistry] Context handler registered: {context}")
    
    async def handle_if_present(
        self,
        context: Optional[str],
        context_data: Optional[Dict[str, Any]]
    ) -> bool:
        """Process context if it exists
        
        Args:
            context: Context in handshake
            context_data: Context data in handshake
            
        Returns:
            bool: Returns processing result if handler exists, otherwise returns True
        """
        if not context or context not in self._handlers:
            return True  # No registered handler considered successful
        
        handler = self._handlers[context]
        try:
            logger.info(f"[HandshakeRegistry] Processing handshake context: {context}")
            result = await handler.handle(context_data or {})
            if result:
                logger.info(f"[HandshakeRegistry] Context processing successful: {context}")
            else:
                logger.warning(f"[HandshakeRegistry] Context processing failed: {context}")
            return result
        except Exception as e:
            logger.error(f"[HandshakeRegistry] Context processing exception: {e}")
            return False
    
    def get_handler(self, context: str) -> Optional[HandshakeContextHandler]:
        """Get handler for specific context"""
        return self._handlers.get(context)

