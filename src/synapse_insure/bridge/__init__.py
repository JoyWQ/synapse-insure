"""Bridge module - Configuration loading and runtime bridging utilities."""

from .config_loader import AgentConfig, ConfigLoader
from .decorators import trustless_service, capability

__all__ = [
    'AgentConfig',
    'ConfigLoader', 
    'trustless_service',
    'capability'
]