"""
Decentralized insurance integration tests (on-chain + off-chain wiring).

This suite focuses on a single, comprehensive integration covering:
  - Agent registration and discovery via ERC-8004
  - A2A handshake and service invocation
  - Insurance lifecycle (quote → purchase → service failure → claim)
  - X402 payment flow integrated with insurance lifecycle
  - Reputation authorization and on-chain feedback submission

Usage:
  - Requires Sepolia private keys placed at project root:
      .test_private_key_provider (marketplace)
      .test_private_key_validator (service)
      .test_private_key_requester (consumer)
  - Tests auto skip when keys or connectivity are unavailable.

Author: Joy Wang
"""

import asyncio
import contextlib
import json
import logging
import socket
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import aiohttp
import pytest
from eth_account import Account

logger = logging.getLogger(__name__)

SRC_ROOT = Path(__file__).resolve().parents[1] / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from synapse_insure.bridge.config_loader import AgentConfig, ConfigLoader  # type: ignore
from synapse_insure.orchestrator.entities.primitives import AgentID  # type: ignore
from synapse_insure.orchestrator.runtime import AgentOrchestrator, AgentOrchestratorConfig  # type: ignore
from synapse_insure.orchestrator.runtime.descriptor_builder import DescriptorBuilder  # type: ignore
from synapse_insure.agents.insurance_marketplace.agent import InsuranceMarketplaceAgent  # type: ignore
from synapse_insure.services.insurance.claims.nli_verifier import assess_claim_fraud_risk  # type: ignore

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
NETWORK = "sepolia"

def get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("", 0))
        s.listen(1)
        return s.getsockname()[1]

def log_flow(step: str, data: Optional[Any] = None) -> None:
    payload = "" if data is None else json.dumps(data, ensure_ascii=False, default=str)
    print(f"[InsuranceFlow] {step}{': ' + payload if payload else ''}")

def load_agent_blueprint(config_name: str) -> Tuple[AgentConfig, str]:
    config_file = CONFIG_DIR / f"{config_name}.json"
    if not config_file.is_file():
        pytest.skip(f"Missing configuration file: {config_file}")

    raw_config = json.loads(config_file.read_text(encoding="utf-8"))
    
    private_key_file_path = Path(raw_config.get("private_key_file", ""))
    if not private_key_file_path.is_absolute():
        private_key_file_path = Path.cwd() / private_key_file_path
    
    key_file = private_key_file_path.resolve()
    if not key_file.is_file():
        pytest.skip(f"Missing private key file: {key_file}")

    raw_private_key = key_file.read_text().strip()
    derived_address = Account.from_key(raw_private_key).address

    raw_config["port"] = get_free_port()
    raw_config.setdefault("identity", {})["address"] = derived_address
    raw_config.setdefault("metadata", {})["private_key_file"] = str(key_file.resolve())
    raw_config["private_key_file"] = str(key_file.resolve())

    agent_config = ConfigLoader.load_from_dict(raw_config)
    return agent_config, raw_private_key


@dataclass
class AgentRuntime:
    name: str
    config: AgentConfig
    descriptor_path: Path
    private_key: str
    agent_orchestrator: AgentOrchestrator
    runner: asyncio.Task
    url: str
    logic: Optional[Any] = None

    async def stop(self) -> None:
        with contextlib.suppress(Exception):
            await self.agent_orchestrator.stop()
        self.runner.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.runner
        if self.descriptor_path.exists():
            with contextlib.suppress(Exception):
                self.descriptor_path.unlink()


# ===== Agent Runtime Setup =====

async def _ensure_agent_health(url: str, agent_orchestrator: AgentOrchestrator, timeout: float = 10.0) -> asyncio.Task:
    """Start the agent service and wait until /health responds."""
    runner = asyncio.create_task(agent_orchestrator.start())
    try:
        if not await wait_for_health(url, timeout=timeout):
            raise RuntimeError(f"Agent startup failed: {url}")
        return runner
    except Exception:
        runner.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await runner
        raise

async def start_marketplace_runtime(tmp_path: Path) -> AgentRuntime:
    """Bootstrap the marketplace agent with handshake orchestration and failure hook."""
    from aiohttp import web
    from synapse_insure.orchestrator.runtime.handshake_coordinator import HandshakeCoordinator
    from synapse_insure.orchestrator.runtime.handshake_handlers import HandshakeContextRegistry

    config, private_key = load_agent_blueprint("marketplace_agent")
    bundle = InsuranceMarketplaceAgent.bootstrap_runtime(
        agent_config=config,
        descriptor_dir=tmp_path,
        private_key=private_key,
        network=NETWORK,
        storage_path=tmp_path / "marketplace_pool.json",
        initial_balance=Decimal("50000"),
    )

    bundle.agent.endpoint = f"http://localhost:{config.port}"
    bundle.agent.agent_id = str(config.agent_id)

    coordinator = HandshakeCoordinator(timeout=20)
    registry = HandshakeContextRegistry()
    async def discover_service_endpoint(service_provider_id: str) -> Optional[str]:
        agents = await bundle.agent_service.blockchain.discover_agents(force_refresh=True)
        for agent in agents:
            agent_id = str(agent.get("agent_id") or agent.get("token_id"))
            if agent_id == str(service_provider_id):
                return agent.get("endpoint")
        return None

    bundle.agent.setup_handshake_handlers(
        handshake_context_registry=registry,
        handshake_coordinator=coordinator,
        service_discovery_fn=discover_service_endpoint,
    )
    bundle.agent_service.a2a_protocol.handshake_context_registry = registry

    async def on_service_failure(request):
        try:
            payload = await request.json()
            result = await bundle.agent.handle_service_failure_notification(payload)
            return web.json_response(result)
        except Exception as exc:  # pragma: no cover - defensive path
            return web.json_response({"error": str(exc)}, status=500)

    bundle.agent_service.app.router.add_post("/on-service-failure", on_service_failure)

    url = f"http://localhost:{config.port}"
    runner = await _ensure_agent_health(url, bundle.agent_service)

    return AgentRuntime(
        name="marketplace",
        config=bundle.config,
        descriptor_path=bundle.descriptor_path,
        private_key=private_key,
        agent_orchestrator=bundle.agent_service,
        runner=runner,
        url=url,
        logic=bundle.agent,
    )

async def start_service_runtime(tmp_path: Path) -> AgentRuntime:
    """Bootstrap the service agent that deliberately fails and notifies marketplace."""
    from synapse_insure.services.insurance.coordination import (
        FailureNotificationHandler,
        ServiceFailureNotification,
    )

    config, private_key = load_agent_blueprint("service_agent")
    descriptor_path = DescriptorBuilder.build_and_save(
        config,
        tmp_path / f"{config.agent_id}_descriptor.json",
        override_port=config.port,
    )

    agent_orchestrator = AgentOrchestrator(AgentOrchestratorConfig(descriptor_path, config.port))
    context: Dict[str, Optional[str]] = {"marketplace_endpoint": None}

    async def failing_service(_params: Dict[str, Any], caller: Optional[str] = None) -> Dict[str, Any]:
        endpoint = context.get("marketplace_endpoint")
        if endpoint:
            notification = ServiceFailureNotification(
                service_id=str(config.agent_id),
                consumer_id=caller or "unknown",
                service_capability="service://text/generate",
                error="Service timeout",
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
            asyncio.create_task(
                FailureNotificationHandler.notify_marketplace_of_failure(notification, endpoint)
            )
        raise RuntimeError("Service timeout")

    agent_orchestrator.capabilities.register_local_handler(
        capability="service://text/generate",
        handler=failing_service
    )

    original_handshake = agent_orchestrator.a2a_protocol.process_handshake

    def capture_marketplace_endpoint(handshake_data):
        result = original_handshake(handshake_data)

        context_info = handshake_data.get("context_data") or {}
        failure_endpoint = context_info.get("failure_notification_endpoint")
        
        # Priority 1: Use failure_notification_endpoint from context data
        if failure_endpoint:
            context["marketplace_endpoint"] = failure_endpoint.rsplit("/on-service-failure", 1)[0]
            logger.info(f"[ServiceAgent] Captured marketplace endpoint from failure_notification_endpoint: {context['marketplace_endpoint']}")
        # Priority 2: Use initiator_endpoint (should be marketplace endpoint in coordination handshake)
        elif handshake_data.get("initiator_endpoint"):
            context["marketplace_endpoint"] = handshake_data["initiator_endpoint"]
            logger.info(f"[ServiceAgent] Captured marketplace endpoint from initiator_endpoint: {context['marketplace_endpoint']}")
        else:
            logger.warning("[ServiceAgent] No marketplace endpoint found in handshake data")

        return result

    agent_orchestrator.a2a_protocol.process_handshake = capture_marketplace_endpoint

    url = f"http://localhost:{config.port}"
    runner = await _ensure_agent_health(url, agent_orchestrator)

    return AgentRuntime(
        name="service",
        config=config,
        descriptor_path=descriptor_path,
        private_key=private_key,
        agent_orchestrator=agent_orchestrator,
        runner=runner,
        url=url,
    )

# ===== Test Helpers =====

async def wait_for_health(url: str, timeout: float = 10.0) -> bool:
    """Check agent service health endpoint."""
    start = asyncio.get_event_loop().time()
    while asyncio.get_event_loop().time() - start < timeout:
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{url}/health", timeout=aiohttp.ClientTimeout(total=1)) as resp:
                    if resp.status == 200:
                        return True
        except Exception:
            await asyncio.sleep(0.1)
    return False

async def register_agent_on_chain(runtime: AgentRuntime) -> Tuple[bool, Optional[str]]:
    """Register agent on blockchain."""
    blockchain = runtime.agent_orchestrator.blockchain
    if not blockchain.has_private_key:
        pytest.skip("Current Agent has no private key loaded, cannot register")
    return await blockchain.register_agent(runtime.agent_orchestrator.descriptor, runtime.agent_orchestrator.endpoint)

async def discover_with_retry(blockchain, capability: str, attempts: int = 5) -> Optional[Dict[str, Any]]:
    """Discover agent by capability with retries."""
    for _ in range(attempts):
        agents = await blockchain.discover_agents(capability=capability, min_reputation=0.0)
        if agents:
            return agents[0]
        await asyncio.sleep(2)
    return None


async def wait_for_claim_settlement(
    policy_manager,
    payment_service,
    policy_id: str,
    timeout: float = 20.0,
    interval: float = 0.2,
):
    """Wait until automatic claim settlement completes (policy claimed + payment recorded)."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        policy = policy_manager.get_policy_status(policy_id)
        payment_record = payment_service.get_claim_payment_record(policy_id) if payment_service else None
        if policy and policy.status.value == "claimed" and payment_record:
            return policy, payment_record
        await asyncio.sleep(interval)
    pytest.fail(f"Automatic claim not settled within {timeout:.1f}s for policy_id={policy_id}")

def unwrap_result(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize success payloads to a single dict structure."""
    if payload.get("success") and isinstance(payload.get("result"), dict):
        return payload["result"]
    return payload

async def post_json(
    session: aiohttp.ClientSession,
    url: str,
    payload: Dict[str, Any],
    expected_status: int = 200,
) -> Dict[str, Any]:
    async with session.post(url, json=payload) as response:
        assert response.status == expected_status, await response.text()
        return await response.json()

async def call_capability(
    session: aiohttp.ClientSession,
    base_url: str,
    capability: str,
    parameters: Dict[str, Any],
    caller: str,
) -> Dict[str, Any]:
    payload = {
        "capability": capability,
        "parameters": parameters,
        "caller": caller,
    }
    result = await post_json(session, f"{base_url}/call", payload)
    assert result.get("success"), result
    return unwrap_result(result)

async def perform_handshake(
    session: aiohttp.ClientSession,
    base_url: str,
    initiator: str,
    initiator_endpoint: str,
    context: Optional[str] = None,
    context_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Perform A2A handshake with optional context for insurance flow coordination.
    
    Args:
        session: HTTP client session
        base_url: Target agent URL
        initiator: Initiator agent ID
        initiator_endpoint: Initiator callback endpoint
        context: Optional context type (e.g., "insurance_flow")
        context_data: Optional context-specific data
        
    Returns:
        Handshake response
    """
    payload = {"initiator": initiator, "initiator_endpoint": initiator_endpoint}
    
    # Add context data if provided to trigger insurance flow coordination
    if context:
        payload["context"] = context
    if context_data:
        payload["context_data"] = context_data
    
    result = await post_json(session, f"{base_url}/handshake", payload)
    assert result.get("status") == "success", result
    return result

# ===== Test Fixtures =====

@pytest.fixture
async def marketplace_agent(tmp_path):
    """Fixture: Marketplace agent runtime."""
    runtime = await start_marketplace_runtime(tmp_path)
    try:
        yield {
            "runtime": runtime,
            "logic": runtime.logic,
            "agent_orchestrator": runtime.agent_orchestrator,
            "url": runtime.url,
            "config": runtime.config,
            "private_key": runtime.private_key,
        }
    finally:
        await runtime.stop()

@pytest.fixture
async def service_agent(tmp_path):
    """Fixture: Service agent runtime."""
    runtime = await start_service_runtime(tmp_path)
    try:
        yield {
            "runtime": runtime,
            "agent_orchestrator": runtime.agent_orchestrator,
            "url": runtime.url,
            "config": runtime.config,
            "private_key": runtime.private_key,
        }
    finally:
        await runtime.stop()

@pytest.fixture
async def agents_ready(marketplace_agent, service_agent):
    """Fixture: Both agents ready."""
    return {
        "marketplace": marketplace_agent,
        "service": service_agent,
    }

# ===== Test Implementation =====

@pytest.mark.asyncio
async def test_decentralized_insurance_full_flow(agents_ready):
    """Complete on-chain + off-chain DeFi insurance flow."""
    marketplace = agents_ready["marketplace"]
    service = agents_ready["service"]
    marketplace_logic: InsuranceMarketplaceAgent = marketplace["logic"]
    payment_service = marketplace_logic.payment_service
    assert payment_service is not None, "Marketplace payment service not enabled"
    reputation_engine = marketplace_logic.reputation_engine
    initial_balance = marketplace_logic.insurance_pool.balance

    buyer_id = "consumer_agent"
    initiator_endpoint = "http://localhost:9100"
    task_value = Decimal("150")
    target_reputation = 0.4
    service_id = service["config"].agent_id

    success_m, tx_m = await register_agent_on_chain(marketplace["runtime"])
    success_s, tx_s = await register_agent_on_chain(service["runtime"])
    if not (success_m and success_s):
        pytest.xfail(f"Registration failed: marketplace={tx_m}, service={tx_s}")
    log_flow("On-chain registration completed", {"marketplace_tx": tx_m, "service_tx": tx_s})

    service_record = await discover_with_retry(
        marketplace["runtime"].agent_orchestrator.blockchain,
        capability="service://text/generate",
    )
    if not service_record:
        pytest.xfail("Service Agent not found on-chain")
    log_flow("Service discovery successful", service_record)

    claim_payment_record = None
    claim_policy_state = None

    async with aiohttp.ClientSession() as session:
        # Consumer handshake with marketplace: triggers insurance flow coordination
        await perform_handshake(
            session,
            marketplace["url"],
            buyer_id,
            initiator_endpoint,
            context="insurance_flow",
            context_data={
                "consumer_id": buyer_id,
                "service_provider": service_id,
                "service_capability": "service://text/generate",
            },
        )

        # Marketplace coordination handshake with service: provide failure callback endpoint
        await perform_handshake(
            session,
            service["url"],
            marketplace["config"].agent_id,
            marketplace["url"],
            context="insurance_coordination",
            context_data={
                "consumer_id": buyer_id,
                "service_capability": "service://text/generate",
                "failure_notification_endpoint": f"{marketplace['url']}/on-service-failure",
            },
        )
        log_flow(
            "A2A handshake completed",
            {"marketplace_url": marketplace["url"], "service_url": service["url"]},
        )

        quote = await call_capability(
            session,
            marketplace["url"],
            "insurance://marketplace/quote",
            {
                "insured_target_id": service_id,
                "task_value": float(task_value),
                "target_reputation": target_reputation,
                "buyer_id": buyer_id,
            },
            caller=buyer_id,
        )
        log_flow(
            "Insurance quote obtained",
            {
                "premium": quote.get("premium"),
                "coverage_amount": quote.get("coverage_amount"),
                "insured_target_id": service_id,
                "task_value": float(task_value),
                "target_reputation": target_reputation,
            },
        )

        purchase = await call_capability(
            session,
            marketplace["url"],
            "insurance://marketplace/purchase",
            {
                "buyer_id": buyer_id,
                "insured_target_id": service_id,
                "task_reference": "service://text/generate",
                "task_value": float(task_value),
                "target_reputation": target_reputation,
            },
            caller=buyer_id,
        )
        policy_id = purchase.get("policy_id")
        assert policy_id, purchase
        log_flow(
            "Insurance purchase completed",
            {
                "policy_id": policy_id,
                "premium": purchase.get("premium"),
                "coverage_amount": purchase.get("coverage_amount"),
                "payment": purchase.get("payment_result"),
            },
        )

        premium_record = payment_service.get_premium_payment_record(policy_id)
        assert premium_record is not None
        premium_amount = Decimal(str(premium_record["amount"]))
        log_flow(
            "Premium payment completed",
            {
                "policy_id": policy_id,
                "channel_id": premium_record.get("channel_id"),
                "amount": premium_record.get("amount"),
                "evidence": premium_record.get("evidence"),
            },
        )

        failure_response = await post_json(
            session,
            f"{service['url']}/call",
            {
                "capability": "service://text/generate",
                "parameters": {"prompt": "stress"},
                "caller": buyer_id,
            },
            expected_status=400,
        )
        assert not failure_response.get("success"), failure_response
        log_flow("Insured service failure", {"policy_id": policy_id, "reason": "Service timeout"})

        claim_evidence = {
            "failure_reason": "Service timeout",
            "task_output": "Service timeout",
            "error_log": "Service unavailable",
            "timestamp": datetime.utcnow().isoformat(),
        }
        nli_assessment = assess_claim_fraud_risk(
            claim_reason="Service timeout",
            evidence=claim_evidence,
        )
        log_flow(
            "[NLI Fraud Detection] Claim Analysis",
            {
                "fraud_risk_score": f"{nli_assessment['fraud_risk_score']:.3f}",
                "verdict": nli_assessment['verdict'],
                "recommendation": nli_assessment['recommendation'],
                "entailment_score": f"{nli_assessment['nli_analysis']['entailment_score']:.3f}",
                "contradiction_score": f"{nli_assessment['nli_analysis']['contradiction_score']:.3f}",
            },
        )

        claim_policy_state, claim_payment_record = await wait_for_claim_settlement(
            marketplace_logic.policy_manager,
            payment_service,
            policy_id,
        )
        auto_claim_summary = {
            "policy_id": policy_id,
            "status": claim_policy_state.status.value,
            "claim_reason": claim_policy_state.metadata.get("claim_reason"),
            "payout_amount": claim_payment_record.get("amount"),
            "payment": {
                "channel_id": claim_payment_record.get("channel_id"),
                "evidence": claim_payment_record.get("evidence"),
            },
        }
        log_flow("Automatic claim settlement", auto_claim_summary)

    assert claim_payment_record is not None
    payout_amount = Decimal(str(claim_payment_record["amount"]))
    log_flow(
        "Claim payment completed",
        {
            "policy_id": policy_id,
            "channel_id": claim_payment_record.get("channel_id"),
            "amount": claim_payment_record.get("amount"),
            "evidence": claim_payment_record.get("evidence"),
        },
    )

    expected_balance = initial_balance + premium_amount - payout_amount
    assert marketplace_logic.insurance_pool.balance == expected_balance
    log_flow(
        "Insurance pool settlement",
        {
            "initial_balance": float(initial_balance),
            "expected_balance": float(expected_balance),
            "premium": float(premium_amount),
            "payout": float(payout_amount),
        },
    )

    history = reputation_engine.interaction_history.get(AgentID(service_id))
    assert history, f"Reputation history not found for service_id={service_id}"
    assert history[-1].event_type == "insurance_claim_filed", history[-1].event_type
    log_flow(
        "Reputation event records",
        {
            "service_agent": service_id,
            "events": [event.event_type for event in history],
        },
    )

    consumer_client = marketplace["runtime"].agent_orchestrator.blockchain.client
    service_client = service["runtime"].agent_orchestrator.blockchain.client

    token_id = service_record.get("token_id")
    if token_id is None:
        pytest.xfail("Unable to parse token_id from on-chain discovery record")

    auth = service_client.create_feedback_auth_signature(
        agent_id=int(token_id),
        client_address=consumer_client.account.address,
        index_limit=5,
    )
    if not auth:
        pytest.xfail("Authorization generation failed")

    tx_hash = consumer_client.give_feedback(
        agent_id=int(token_id),
        score=88,
        feedback_uri="",
        feedback_auth=auth["feedback_auth_bytes"],
        wait_receipt=True,
    )
    if tx_hash.startswith("error_"):
        pytest.xfail(f"Reputation feedback failed: {tx_hash}")
    log_flow("On-chain reputation feedback submitted", {"tx_hash": tx_hash})


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
