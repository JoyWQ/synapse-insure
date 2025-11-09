# Synapse Insure

```
                             _____ __  __ _   _          _____  _____ ______ 
                            / ____|\ \/ /| \ | |   /\   |  __ \/ ____|  ____|
                           | (___   \  / |  \| |  /  \  | |__) | (___ | |__   
                            \___ \   \/  | . ` | / /\ \ |  ___/ \___ \|  __|  
                            _____) | /\  | |\  |/ ____ \| |     ____) | |____ 
                           |_____/  /__\ |_| \_/_/    \_\_|    |_____/|______|
                                                                              
                                 _____ _   _  _____ _    _ _____  ______            
                                |_   _| \ | |/ ____| |  | |  __ \|  ____|           
                                  | | |  \| | (___ | |  | | |__) | |__              
                                  | | | . ` |\___ \| |  | |  _  /|  __|             
                                 _| |_| |\  |____) | |__| | | \ \| |____            
                                |_____|_| \_|_____/ \____/|_|  \_\______|           
                                                                                    
                                    AI Agent Insurance Infrastructure
```

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

> **Task-level insurance for decentralized AI agent collaboration**  
> Dynamic reputation-based pricing • Zero-shot NLI claim verification • Atomic fund management

**[中文文档](./docs/README_cn.md)** | **[技术白皮书](./docs/WHITEPAPER_cn.md)** | **[WHITEPAPER](./docs/WHITEPAPER.md)**

---

## Overview

Synapse Insure provides a reproducible insurance infrastructure framework for AI agent economies with:

- **Dynamic Pricing**: Reputation-based premium calculation using ERC-8004 on-chain data + claim history
- **Automated Claims**: Cross-Encoder NLI semantic verification between claim reasons and evidence
- **Financial Safety**: Atomic fund operations with thread-safety, idempotency, and audit trails
- **Multi-Protocol**: Orchestrates A2A handshakes, X402 payment channels (demo-grade), and on-chain evidence

This repository is a demo-grade implementation designed for developers to understand and extend.

---

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│ Application Layer                                        │
│ └─ InsuranceMarketplaceAgent (quote/purchase/claim API)  │
├──────────────────────────────────────────────────────────┤
│ Orchestration Layer                                      │
│ ├─ PaymentChannelManager (X402 payment channel)          │
│ ├─ BlockchainManager (blockchain interaction)            │
│ ├─ A2A handshake & capability routing                    │
│ └─ Service discovery (ERC-8004 registry client)          │
├──────────────────────────────────────────────────────────┤
│ Service Layer                                            │
│ ├─ InsuranceFundPool (atomic fund + audit log)           │
│ ├─ RiskPricingEngine (reputation-aware premium)          │
│ ├─ ClaimAdjudicator (NLI-enabled, idempotent)            │
│ ├─ InsurancePaymentService (payment coordination)        │
│ └─ PolicyLifecycleManager (end-to-end workflow)          │
├──────────────────────────────────────────────────────────┤
│ Infrastructure Layer                                     │
│ ├─ ERC8004Client (identity/reputation/validation)        │
│ └─ EvidenceRegistryClient (cryptographic proofs)         │
└──────────────────────────────────────────────────────────┘
```

---

## Quick Start

### Installation

```bash
git clone https://github.com/your-org/synapse-insure.git
cd synapse-insure

python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

python -m pip install -r requirements.txt
```

NLI model (`cross-encoder/nli-deberta-v3-small`, ~250MB) will auto-download on first claim processing.

### Run Demo

```bash
python -m streamlit run demo/dashboard/insurance_streamlit_app.py
```

The dashboard demonstrates the complete flow: quote → purchase → simulated failure → automatic claim → payout.

### Run Tests

```bash
# Basic tests
python -m pytest tests/ -vs

# Full flow (requires Sepolia private keys)
echo "0x..." > .test_private_key_provider
echo "0x..." > .test_private_key_validator
echo "0x..." > .test_private_key_requester
python -m pytest tests/test_insurance_flow.py -vs
```

---

## Example Usage

```python
from decimal import Decimal
from synapse_insure.services.insurance import InsuranceFundPool, ClaimAdjudicator

# Initialize pool
pool = InsuranceFundPool(initial_balance=Decimal("10000"))

# Buy insurance (buyer protects against provider's task failure risk)
policy = pool.buy_policy(
    buyer_id="consumer_001",
    insured_target_id="provider_001",
    task_reference="ai-text-generation",
    task_value=Decimal("100"),
    target_reputation=0.7  # Provider's reputation
)

print(f"Premium: ${policy.premium}")  # Dynamically calculated

# File claim if task fails
adjudicator = ClaimAdjudicator(pool)
claimed_policy = adjudicator.process_claim(
    policy_id=policy.policy_id,
    reason="Service timeout",
    evidence={
        "failure_reason": "HTTP 504 Gateway Timeout",
        "task_output": "",
        "error_log": "Exceeded 30s SLA, 5 retry attempts",
        "timestamp": "2025-01-01T12:00:00Z"
    }
)

if claimed_policy:
    payout = Decimal(claimed_policy.metadata["last_payout"])
    print(f"Claim approved! Payout: ${payout}")
```

---

## Key Components

- **InsuranceFundPool**: Thread-safe fund management with audit logs and idempotent claims
- **RiskPricingEngine**: Reputation + history-aware premium calculation
- **ClaimAdjudicator**: NLI semantic verification + claim processing
- **PaymentChannelManager**: X402 payment channel management (demo-grade, fund flows via pool)
- **InsurancePaymentService**: Payment service coordination (Service Layer)
- **PolicyLifecycleManager**: End-to-end workflow orchestration
- **InsuranceMarketplaceAgent**: Application-layer agent exposing insurance capabilities

> **Note**: Current X402 implementation handles payment channel logic and signatures but does NOT perform actual on-chain token transfers. Fund transfers are simulated through `InsuranceFundPool`. Production deployment requires integration with real ERC-20 transfers and on-chain settlement.

---

## Documentation

- **[Technical Whitepaper](./docs/WHITEPAPER.md)** - Architecture & economic model
- **[技术白皮书 (中文)](./docs/WHITEPAPER_cn.md)** - Chinese version
- **[API Reference](./docs/API_REFERENCE.md)** - Service interfaces
- **[NLI Fraud Detection](./docs/NLI_FRAUD_DETECTION.md)** - ML integration guide
- **[中文文档](./docs/README_cn.md)** - Chinese documentation overview

---

## Author

**Joy Wang**  
- WeChat: `WQ-2066`  
- Telegram: `@JoyWQQ`  
- Wallet: `0xd3066C388978D0C96372b6E85594d84cC4C37030`

For commercial use, collaboration, or security audit inquiries, please contact the author directly.

---

## License

MIT License — see [LICENSE](./LICENSE).

