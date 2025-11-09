"""
Insurance Marketplace Agent Module

Provides factory methods for creating and configuring Agent instances
"""

from pathlib import Path
from decimal import Decimal
from typing import Optional

from .agent import InsuranceMarketplaceAgent
from synapse_insure.bridge.config_loader import ConfigLoader


def create_marketplace_agent(
    port: Optional[int] = None,
    storage_path: Optional[Path] = None,
    private_key: Optional[str] = None,
    network: str = "sepolia",
    initial_balance: Decimal = Decimal("10000")
) -> InsuranceMarketplaceAgent:
    """
    Factory method: Create fully configured Marketplace Agent
    
    Automatically handles:
    1. Load config.json
    2. Generate descriptor (using DescriptorBuilder)
    3. Create AgentOrchestrator
    4. Register all capability handlers
    5. Initialize insurance business services
    
    Args:
        port: HTTP service port (None=use config default)
        storage_path: Insurance pool storage path (None=use default path)
        private_key: Private key (for X402 payments)
        network: Blockchain network
        initial_balance: Insurance pool initial balance
        
    Returns:
        Fully configured and ready InsuranceMarketplaceAgent instance
    """
    # 1. Load configuration
    config_path = Path(__file__).parent / "config.json"
    agent_config = ConfigLoader.load(config_path)
    
    # 2. Override parameters
    if port is not None:
        agent_config.port = port
    
    # 3. Use decorator-provided bootstrap capability to build runtime
    runtime = InsuranceMarketplaceAgent.bootstrap_runtime(
        agent_config=agent_config,
        descriptor_dir=Path("descriptors"),
        private_key=private_key,
        network=network,
        storage_path=storage_path,
        initial_balance=initial_balance,
    )

    return runtime.agent


__all__ = ['InsuranceMarketplaceAgent', 'create_marketplace_agent']
