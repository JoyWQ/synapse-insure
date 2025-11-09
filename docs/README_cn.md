# Synapse Insure（中文说明）

```
   _____ __  __ _   _          _____  _____ ______ 
  / ____|\ \/ /| \ | |   /\   |  __ \/ ____|  ____|
 | (___   \  / |  \| |  /  \  | |__) | (___ | |__   
  \___ \   \/  | . ` | / /\ \ |  ___/ \___ \|  __|  
  ____) |  /\  | |\  |/ ____ \| |     ____) | |____ 
 |_____/  /__\ |_| \_/_/    \_\_|    |_____/|______|
                                                     
 _____ _   _  _____ _    _ _____  ______            
|_   _| \ | |/ ____| |  | |  __ \|  ____|           
  | | |  \| | (___ | |  | | |__) | |__              
  | | | . ` |\___ \| |  | |  _  /|  __|             
 _| |_| |\  |____) | |__| | | \ \| |____            
|_____|_| \_|_____/ \____/|_|  \_\______|           
                                                     
      AI Agent Insurance Infrastructure
```

> **用于去中心化 AI Agent 协作的任务级保险骨架**  
> reputation 驱动的动态保费 · NLI 零样本理赔核验 · 原子化资金管理

**[English Version](../README.md)** | **[技术白皮书](./WHITEPAPER_cn.md)** | **[代码阅读指南](./CODE_GUIDE_cn.md)**

---

## 项目简介

Synapse Insure 是一个面向开发者的示例项目，演示如何将"保险 + 声誉"引入 AI Agent 经济。核心能力：

- **动态定价**：利用 ERC-8004 链上声誉与无理赔历史调整风险溢价
- **自动理赔**：使用 Cross-Encoder NLI 检测理赔理由与证据之间的语义一致性
- **资金安全**：理赔操作具备加锁、幂等特性，并记录审计日志
- **协议编排**：封装 A2A 握手、X402 支付通道（演示级）、链上证据登记

当前版本定位为"演示级、可复现"的基架，便于阅读、学习以及在此基础上二次开发。

> **当前特殊说明**：X402 支付通道的创建、状态管理和条件支付逻辑已实现，但**不涉及真实链上资金转移**。所有资金流转均通过内存中的 `InsuranceFundPool` 完成，用于演示和集成测试。生产环境需升级为完整的链上结算（ERC-20 转账 + 链上仲裁）。

---

## 架构快照

```
┌──────────────────────────────────────────────────────────┐
│ 应用层                                                   │
│ └─ InsuranceMarketplaceAgent (报价/购买/理赔 API)         │
├──────────────────────────────────────────────────────────┤
│ 编排层                                                   │
│ ├─ PaymentChannelManager（X402 支付通道）                 │
│ ├─ BlockchainManager（区块链交互编排）                   │
│ ├─ A2A 握手与能力路由                                    │
│ └─ 服务发现（ERC-8004 注册表客户端）                     │
├──────────────────────────────────────────────────────────┤
│ 服务层                                                   │
│ ├─ InsuranceFundPool（原子资金 + 审计日志）               │
│ ├─ RiskPricingEngine（声誉感知保费）                      │
│ ├─ ClaimAdjudicator（NLI 支持、幂等化）                   │
│ ├─ InsurancePaymentService（支付服务协调）                │
│ └─ PolicyLifecycleManager（端到端工作流）                 │
├──────────────────────────────────────────────────────────┤
│ 基础设施层                                               │
│ ├─ ERC8004Client（身份/声誉/验证）                        │
│ └─ EvidenceRegistryClient（密码学证明）                   │
└──────────────────────────────────────────────────────────┘
```

---

## 快速起步

### 环境要求

- Python 3.11+
- Git
- （可选）Sepolia 测试网账户（运行完整链路时需要）

### 安装

```bash
git clone https://github.com/your-org/synapse-insure.git
cd synapse-insure

python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

首次触发理赔流程时，会自动下载 `cross-encoder/nli-deberta-v3-small` 模型（约 250MB）。

### 本地演示

```bash
streamlit run demo/dashboard/insurance_streamlit_app.py
```

仪表盘会启动保险市场 Agent 和服务提供方 Agent，演示完整流程：
- 获取保费报价
- 支付保费购买保险
- 模拟任务失败
- 自动理赔并查看支付凭证和 NLI 风险评分

### 端到端测试（可选）

连接 Sepolia 测试网：

```bash
echo "0x<provider-private-key>"  > .test_private_key_provider
echo "0x<service-private-key>"    > .test_private_key_validator
echo "0x<consumer-private-key>"   > .test_private_key_requester

pytest tests/test_insurance_flow.py -v
```

---

## 核心模块

| 模块 | 功能说明 | 文件路径 |
|------|----------|----------|
| InsuranceFundPool | 资金池管理、保单状态、原子操作、审计日志（当前模拟金流） | `src/synapse_insure/services/insurance/underwriting/pool.py` |
| RiskPricingEngine | 动态保费计算（声誉 + 历史折扣） | `src/synapse_insure/services/insurance/pricing/engine.py` |
| ClaimAdjudicator | NLI 语义检测 + 理赔裁决 + 幂等处理 | `src/synapse_insure/services/insurance/claims/processor.py` |
| InsurancePaymentService | 支付服务协调与证据记录（X402 模拟支付） | `src/synapse_insure/services/insurance/payment/insurance_payment_service.py` |
| PolicyLifecycleManager | 端到端流程编排（报价→购买→执行→理赔） | `src/synapse_insure/services/insurance/workflow/lifecycle.py` |
| InsuranceMarketplaceAgent | 应用层 Agent（对外提供保险能力） | `src/synapse_insure/agents/insurance_marketplace/agent.py` |

**推荐阅读顺序**：先看《[代码阅读指南](./CODE_GUIDE_cn.md)》了解代码结构和关键设计决策。

---

## 使用示例

```python
from decimal import Decimal
from synapse_insure.services.insurance import InsuranceFundPool, ClaimAdjudicator

# 初始化资金池
pool = InsuranceFundPool(initial_balance=Decimal("10000"))

# 买家为服务端任务失败风险购买保障
policy = pool.buy_policy(
    buyer_id="consumer_001",
    insured_target_id="provider_001",
    task_reference="ai-text-generation",
    task_value=Decimal("100"),
    target_reputation=0.7
)

# 如果任务失败，发起理赔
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
    print(f"理赔批准！赔付金额：${payout}")
```

---

## 文档索引

- **[Technical Whitepaper](./WHITEPAPER.md)** - 架构与经济模型（英文）
- **[技术白皮书](./WHITEPAPER_cn.md)** - 架构与经济模型（中文）
- **[API Reference](./docs/API_REFERENCE.md)** - 服务接口文档
- **[NLI Fraud Detection](./docs/NLI_FRAUD_DETECTION.md)** - NLI 集成指南
- **[代码阅读指南](./CODE_GUIDE_cn.md)** - 代码走查路径（中文）

---

## 作者与联系方式

**Joy Wang**  
- 微信：`WQ-2066`  
- Telegram：`@JoyWQQ`  
- 钱包地址：`0xd3066C388978D0C96372b6E85594d84cC4C37030`

如需商用、合作或安全审计，请直接联系作者。

---

## 许可证

MIT License — 详见 [LICENSE](../LICENSE)。

