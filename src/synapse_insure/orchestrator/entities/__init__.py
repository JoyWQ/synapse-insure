"""Entities module - Contains core entity definitions for A2A protocol"""

from .descriptors import AgentDescriptor
from .primitives import AgentID, CapabilityURI, CryptographicIdentity, Signature

__all__ = [
    'AgentDescriptor',
    'AgentID', 
    'CapabilityURI',
    'CryptographicIdentity',
    'Signature'
]