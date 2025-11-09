# Synapse Insure 技术白皮书

**版本 0.1.0 | 2025年11月**

**作者**：Joy Wang  
**联系方式**：微信 `WQ-2066` | Telegram `@JoyWQQ` | 钱包 `0xd3066C388978D0C96372b6E85594d84cC4C37030`

---

## 1. 引言

### 1.1 问题背景

去中心化 AI Agent 网络面临信任冷启动挑战：
- 买家不愿为未知服务商付费
- 服务商没有初始交易量无法建立声誉
- 服务失败缺乏财务追索机制

### 1.2 解决思路

Synapse Insure 演示任务级保险机制：
- **动态保费定价**：利用链上声誉（ERC-8004）
- **自动理赔处理**：通过 NLI 语义验证
- **声誉-保险反馈循环**：创造质量激励

---

## 2. 系统架构

### 四层设计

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

## 3. 核心机制

### 3.1 动态保费定价

**公式**：
```
保费 = 任务价值 × 0.10 × (1 + (1 - 声誉) × 0.5) × (1 - min(0.30, 无理赔次数 × 0.01))
```

**示例**（任务价值 $100）：
- 声誉 0.3 → 保费 ≈ $13.50
- 声誉 0.9 → 保费 ≈ $10.50
- 声誉 0.9 + 10次无理赔 → 保费 ≈ $9.45

**实现位置**：`src/synapse_insure/services/insurance/pricing/engine.py`

### 3.2 基于 NLI 的反欺诈检测

**算法**：
```
前提：理赔理由 + 保单条款
假设：证据文本（failure_reason + error_log + task_output）

NLI_分数 = CrossEncoder.predict(前提, 假设)
  → [蕴含, 中立, 矛盾] ∈ [0, 1]³

欺诈风险 = (矛盾 + (1 - 蕴含)) / 2

裁决：
  < 0.3：批准（低风险）
  0.3–0.7：人工审核（中等风险）
  > 0.7：拒绝（高风险）
```

**模型**：`cross-encoder/nli-deberta-v3-small`（250MB，CPU可运行）  
**性能**：~50-100ms/次理赔，MNLI 基准测试 92% 准确率

**实现位置**：`src/synapse_insure/services/insurance/claims/nli_verifier.py`

### 3.3 声誉-保险螺旋

```
任务成功 → 服务商声誉 +0.05 → 降低未来保费
任务失败 → 提交理赔 → 服务商声誉 -0.10 → 提高未来保费
```

创造优质服务的经济激励。

**实现位置**：`src/synapse_insure/services/insurance/workflow/lifecycle.py`

---

## 4. 资金安全

### 4.1 原子化资金操作

```python
class InsuranceFundPool:
    def __init__(self):
        self._lock = RLock()              # 线程安全
        self._audit_log = []               # 不可变审计轨迹
        self._processed_claims = {}        # 幂等性缓存
    
    def process_claim(self, *, idempotency_key, ...):
        with self._lock:
            # 幂等性检查
            if idempotency_key in self._processed_claims:
                return cached_result
            
            # 原子执行
            self._pool_balance -= payout
            self._audit_log.append({...})
            self._processed_claims[idempotency_key] = result
            self._save_state()
```

**保证**：
- 无双花：幂等性防止重复赔付
- 并发安全：RLock 保护余额完整性
- 可审计：完整资金流动历史
- 状态持久化：基于 JSON（演示级；可升级到数据库）

### 4.2 幂等性设计

```python
# 外部幂等键
adjudicator.process_claim(
    ...,
    idempotency_key="claim:pol-123:20250101"
)

# 自动生成键（回退）
adjudicator.process_claim(...)
# → 计算 SHA256(policy_id + reason + evidence + payout_ratio)
```

**好处**：
- 分布式系统中安全重试
- 防止意外重复理赔
- 审计日志包含幂等键

---

## 5. 协议集成

### 5.1 ERC-8004（Agent 身份与声誉）

**链上声誉作为风险信号**：

```python
# 查询声誉
reputation_data = await erc8004_client.get_reputation_summary(agent_token_id)
reputation_score = reputation_data["average_score"] / 100.0  # 归一化到 [0, 1]

# 用于保费计算
premium = pricing_engine.calculate(task_value, reputation_score)

# 理赔后提交反馈
await erc8004_client.give_feedback(
    agent_id=service_provider_id,
    score=50,  # 服务失败给低分
    feedback_auth=auth_signature
)
```

**实现位置**：`src/synapse_insure/infrastructure/blockchain/erc8004_client.py`

### 5.2 X402（条件支付）

**支付流程**：
1. 买家与保险池创建通道
2. 保费锁定在通道中（条件释放）
3. 执行任务
4a. 成功 → 保费释放给资金池
4b. 失败 → 处理理赔 → 赔付发送给买家

**实现位置**：`src/synapse_insure/orchestrator/runtime/managers/payment_channel_manager.py`

**当前状态（演示级）**：X402 支付通道的创建、状态管理和条件支付逻辑已实现，但**不涉及实际链上资金转移**。
- ✅ 支付通道对象创建与生命周期管理
- ✅ 保费金额锁定与理赔赔付计算
- ✅ 离线支付承诺签名机制
- ❌ 真实的 ERC-20 代币转账（未来工作）
- ❌ 链上仲裁与结算（未来工作）

当前版本中，资金流转通过内存中的 `InsuranceFundPool` 完成，支持演示和集成测试。生产环境需升级为完整的链上结算。

### 5.3 证据注册表

**密码学证明存储**：

```python
evidence_hash = await evidence_recorder.record_insurance_calculation(
    subject=policy.policy_id,
    premium=premium,
    coverage_amount=coverage,
    pricing_model="RiskPricingEngine"
)

# 通过 Solidity 事件日志进行链上验证
event = await registry.parse_evidence_event(tx_hash)
```

**实现位置**：`src/synapse_insure/infrastructure/blockchain/evidence_registry_client.py`

---

## 6. 实现说明

### 6.1 当前状态

**已实现**：
- ✅ 原子化操作的保险资金池
- ✅ 动态定价引擎
- ✅ 基于 NLI 的反欺诈检测
- ✅ 幂等理赔处理
- ✅ X402 支付通道（链下逻辑）
- ✅ ERC-8004 发现与声誉查询
- ✅ Streamlit 演示仪表盘

**演示级组件**（当前版本不进行链上实际转账）：
- X402 资金流转通过 `InsuranceFundPool` 模拟（可升级到链上结算）
- JSON 持久化（可升级到 PostgreSQL/Redis）
- 单节点部署（可分布式化）
- 顺序 NLI 推理（可批量化）

### 6.2 性能特征

| 操作 | 延迟 | 备注 |
|-----------|---------|-------|
| 保费报价 | ~10ms | 纯计算 |
| 购买保单 | ~150ms | 包含 X402 支付 |
| NLI 欺诈检查 | ~80ms | CPU 推理 |
| 理赔处理 | ~200ms | 含 X402 总计 |
| ERC-8004 发现 | ~2s（无缓存）<br>~10ms（缓存） | 5分钟 TTL |

### 6.3 可扩展性考虑

**当前限制**：
- 保险池：单个 JSON 文件（线程安全但非分布式）
- NLI：顺序理赔处理（~12 理赔/秒）
- 区块链：2 并发限流

**未来增强**：
- 数据库后端用于保单存储
- 批量 NLI 推理（10-50 理赔并行）
- 声誉数据分布式缓存

---

## 7. 经济模型

### 7.1 保费收入与理赔支出

**假设**（示例）：
- 平均任务失败率：15%
- NLI 反欺诈减少误赔约 8%
- 保额倍数：1.5× 任务价值

**计算**：
```
提交理赔 = 1000 保单 × 0.15 = 150 次理赔
批准理赔 = 150 × (1 - 0.08) = 138 次理赔

保费收入 = $12.00 平均 × 1000 = $12,000
赔付支出 = 138 × $150 = $20,700

损失率 = $20,700 / $12,000 = 1.73（173%）
```

**结论**：当前定价（$12 保费对应 $150 保额）会导致亏损。需要：
- 提高基础费率从 10% 到 ~22%
- 或降低保额倍数从 1.5× 到 ~1.0×

### 7.2 可持续定价

**目标**：
- 损失率 ≤ 70%
- 运营费用 ≤ 10%
- 利润率 ≥ 20%

**所需保费**（$100 任务，1.5× 保额）：
```
预期损失 = $100 × 0.15（失败率）× 1.5（保额）= $22.50
所需保费 = $22.50 / 0.70（目标损失率）= $32.14
```

---

## 8. 安全考虑

### 8.1 攻击向量

| 攻击 | 缓解措施 |
|--------|-----------|
| **重复理赔** | 幂等键 + 状态检查 |
| **证据伪造** | NLI 语义验证 + 链上证据 |
| **资金池耗尽** | 赔付前余额验证 |
| **女巫理赔** | 声誉跟踪（可扩展） |

### 8.2 并发安全

- `RLock` 保护所有资金变动
- 支付服务使用 `_tx_lock` 序列化交易（避免 nonce 冲突）
- 审计日志仅追加

---

## 9. 未来工作

### 短期
- 在保险特定理赔模式上微调 NLI 模型
- 大额赔付增加多签（>$10,000）
- 实现分层保额选项（基础、进阶、企业）
- **升级 X402 为完整链上结算**（ERC-20 代币转账 + 链上仲裁）

### 长期
- 争议理赔的 DAO 治理
- 跨链部署（Arbitrum、Base）
- 第三方承保人流动性池
- X402 支付通道审计与正式规范化

---

## 10. 参考文献

1. EIP-8004：Agent 身份和声誉的非同质化代币
2. DeBERTa：具有解耦注意力的解码增强 BERT（He 等，2021）
3. Sentence Transformers：https://www.sbert.net/
4. X402 协议（草案规范）

---

## 联系方式

如需商业授权、合作或安全审计咨询：

**Joy Wang**  
- 微信：`WQ-2066`  
- Telegram：`@JoyWQQ`  
- 钱包地址：`0xd3066C388978D0C96372b6E85594d84cC4C37030`

---

**许可证**：MIT — 详见 [LICENSE](../LICENSE)

