"""Utility to execute the decentralized insurance flow outside pytest.

This module mirrors the end-to-end scenario used in
``tests/test_insurance_flow.py::test_decentralized_insurance_full_flow`` and
exposes a structured API that returns rich artifacts for downstream
visualisations (e.g. the Streamlit dashboard).

Design Goals
-------------
- Reuse business steps consistent with tests (registration, service discovery, A2A handshake, quoting, purchase, claims, reputation feedback).
- Run agents defensively and ensure all asynchronous resources are recycled even in exceptional cases.
- Return structured results that can be directly displayed by the frontend without re-parsing raw logs.

Author: Joy Wang
"""

from __future__ import annotations

# CRITICAL: Setup sys.path BEFORE any other imports
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

# Now do the rest of imports
import asyncio
import contextlib
import json
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, Optional, Tuple

import aiohttp
from eth_account import Account

from synapse_insure.bridge.config_loader import AgentConfig, ConfigLoader
from synapse_insure.orchestrator.entities.primitives import AgentID
from synapse_insure.orchestrator.runtime import AgentOrchestrator, AgentOrchestratorConfig
from synapse_insure.orchestrator.runtime.descriptor_builder import DescriptorBuilder
from synapse_insure.agents.insurance_marketplace.agent import InsuranceMarketplaceAgent
from synapse_insure.services.insurance.claims.nli_verifier import assess_claim_fraud_risk


NETWORK = "sepolia"

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


@dataclass
class AgentRuntime:
    name: str
    config: AgentConfig
    descriptor_path: Path
    private_key: str
    agent_service: AgentOrchestrator
    runner: asyncio.Task
    url: str
    logic: Optional[Any] = None

    async def stop(self) -> None:
        with contextlib.suppress(Exception):
            await self.agent_service.stop()
        self.runner.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.runner
        if self.descriptor_path.exists():
            with contextlib.suppress(Exception):
                self.descriptor_path.unlink()


@dataclass
class FlowArtifacts:
    policy_id: str
    marketplace_tx: str
    service_tx: str
    service_record: Dict[str, Any]
    handshake: Dict[str, Any]
    quote: Dict[str, Any]
    purchase: Dict[str, Any]
    premium_payment: Dict[str, Any]
    claim: Dict[str, Any]
    claim_payment: Dict[str, Any]
    pool_balance: Dict[str, Any]
    reputation_feedback: Dict[str, Any]
    nli_assessment: Dict[str, Any] = field(default_factory=dict)  # NLI fraud detection
    raw_logs: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "policy_id": self.policy_id,
            "marketplace_tx": self.marketplace_tx,
            "service_tx": self.service_tx,
            "service_record": self.service_record,
            "handshake": self.handshake,
            "quote": self.quote,
            "purchase": self.purchase,
            "premium_payment": self.premium_payment,
            "claim": self.claim,
            "claim_payment": self.claim_payment,
            "pool_balance": self.pool_balance,
            "reputation_feedback": self.reputation_feedback,
            "nli_assessment": self.nli_assessment,
            "raw_logs": self.raw_logs,
        }


def _read_private_key(config_file: Path) -> str:
    """Read private key from the path specified in config file."""
    if not config_file.is_file():
        raise FileNotFoundError(f"Missing config file: {config_file}")
    
    raw_config = json.loads(config_file.read_text(encoding="utf-8"))
    private_key_file = raw_config.get("private_key_file")
    
    if not private_key_file:
        raise ValueError(f"No private_key_file specified in config: {config_file}")
    
    private_key_path = Path(private_key_file)
    if not private_key_path.is_absolute():
        private_key_path = Path.cwd() / private_key_path
    
    if not private_key_path.is_file():
        raise FileNotFoundError(f"Missing private key file: {private_key_path}")
    
    return private_key_path.read_text(encoding="utf-8").strip()


def load_agent_blueprint(config_name: str) -> Tuple[AgentConfig, str]:
    config_file = CONFIG_DIR / f"{config_name}.json"
    if not config_file.is_file():
        raise FileNotFoundError(f"Missing configuration file: {config_file}")

    raw_config = json.loads(config_file.read_text(encoding="utf-8"))
    raw_private_key = _read_private_key(config_file)
    derived_address = Account.from_key(raw_private_key).address

    # Extract private key path for config update
    private_key_file = raw_config.get("private_key_file")
    private_key_path = Path(private_key_file)
    if not private_key_path.is_absolute():
        private_key_path = Path.cwd() / private_key_path
    private_key_path = private_key_path.resolve()

    raw_config["port"] = _get_free_port()
    raw_config.setdefault("identity", {})["address"] = derived_address
    raw_config.setdefault("metadata", {})["private_key_file"] = str(private_key_path)
    raw_config["private_key_file"] = str(private_key_path)

    agent_config = ConfigLoader.load_from_dict(raw_config)
    return agent_config, raw_private_key


def _get_free_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("", 0))
        s.listen(1)
        return s.getsockname()[1]


async def wait_for_health(url: str, timeout: float = 10.0) -> bool:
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


async def start_marketplace_runtime(tmp_path: Path, port: Optional[int] = None) -> AgentRuntime:
    from synapse_insure.orchestrator.runtime.handshake_handlers import HandshakeContextRegistry
    from synapse_insure.orchestrator.runtime.handshake_coordinator import HandshakeCoordinator
    
    config, private_key = load_agent_blueprint("marketplace_agent")
    if port is not None:
        config.port = port

    runtime_bundle = InsuranceMarketplaceAgent.bootstrap_runtime(
        agent_config=config,
        descriptor_dir=tmp_path,
        private_key=private_key,
        network=NETWORK,
        storage_path=tmp_path / "marketplace_pool.json",
        initial_balance=Decimal("50000"),
    )

    # Set agent endpoint and agent_id (for handshake handlers)
    runtime_bundle.agent.endpoint = f"http://localhost:{config.port}"
    runtime_bundle.agent.agent_id = str(config.agent_id)

    # Orchestration layer: Handshake coordinator (responsible for handshake protocol details)
    handshake_coordinator = HandshakeCoordinator(timeout=20)
    
    # Orchestration layer: Handshake context handler registry
    handshake_registry = HandshakeContextRegistry()
    
    # Application layer: Register handshake handlers (passing coordinator from orchestration layer)
    async def discover_service_endpoint(service_provider_id: str) -> Optional[str]:
        agents = await runtime_bundle.agent_service.blockchain.discover_agents(force_refresh=True)
        for agent in agents:
            agent_id = str(agent.get("agent_id") or agent.get("token_id"))
            if agent_id == str(service_provider_id):
                return agent.get("endpoint")
        return None

    runtime_bundle.agent.setup_handshake_handlers(
        handshake_context_registry=handshake_registry,
        handshake_coordinator=handshake_coordinator,
        service_discovery_fn=discover_service_endpoint,  # Prefer on-chain endpoint discovery
    )
    
    # Orchestration layer: Set handshake context handler registry for A2A protocol
    runtime_bundle.agent_service.a2a_protocol.handshake_context_registry = handshake_registry
    
    # Register failure notification endpoint
    async def on_service_failure_handler(request):
        """HTTP endpoint for handling service failure notifications"""
        from aiohttp import web
        try:
            data = await request.json()
            result = await runtime_bundle.agent.handle_service_failure_notification(data)
            return web.json_response(result)
        except Exception as e:
            return web.json_response({"error": str(e)}, status=500)
    
    runtime_bundle.agent_service.app.router.add_post(
        "/on-service-failure",
        on_service_failure_handler
    )

    runner = asyncio.create_task(runtime_bundle.agent_service.start())
    url = f"http://localhost:{config.port}"
    if not await wait_for_health(url):
        runner.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await runner
        raise RuntimeError("Marketplace Agent startup failed")

    return AgentRuntime(
        name="marketplace",
        config=runtime_bundle.config,
        descriptor_path=runtime_bundle.descriptor_path,
        private_key=private_key,
        agent_service=runtime_bundle.agent_service,
        runner=runner,
        url=url,
        logic=runtime_bundle.agent,
    )


async def start_service_runtime(tmp_path: Path, port: Optional[int] = None) -> AgentRuntime:
    from synapse_insure.services.insurance.coordination import FailureNotificationHandler, ServiceFailureNotification
    
    config, private_key = load_agent_blueprint("service_agent")
    if port is not None:
        config.port = port

    descriptor_path = DescriptorBuilder.build_and_save(
        config,
        tmp_path / f"{config.agent_id}_descriptor.json",
        override_port=config.port,
    )

    agent_service = AgentOrchestrator(AgentOrchestratorConfig(descriptor_path, config.port))

    # 🆕 Store marketplace endpoint context (will be set during handshake)
    service_context = {"marketplace_endpoint": None}

    async def failing_service(_params: Dict[str, Any], caller: Optional[str] = None) -> Dict[str, Any]:
        """Simulate a failing service that notifies Marketplace on failure"""
        error = "Service timeout"
        
        # 🆕 If marketplace endpoint is available, send failure notification
        if service_context.get("marketplace_endpoint"):
            notification = ServiceFailureNotification(
                service_id=str(config.agent_id),
                consumer_id=caller or "unknown",
                service_capability="service://text/generate",
                error=error,
                timestamp=datetime.now(timezone.utc).isoformat()
            )
            
            # Send asynchronously, don't block service response
            asyncio.create_task(
                FailureNotificationHandler.notify_marketplace_of_failure(
                    notification,
                    service_context["marketplace_endpoint"]
                )
            )
        
        return {"success": False, "error": error}

    agent_service.capabilities.register_local_handler("service://text/generate", failing_service)
    
    # 🆕 Create handshake handler to save marketplace endpoint
    from synapse_insure.orchestrator.runtime.handshake_handlers import HandshakeContextHandler, HandshakeContextRegistry
    
    class ServiceInsuranceCoordinationHandler(HandshakeContextHandler):
        """Handle insurance coordination handshake - Service side"""
        async def handle(self, context_data: Dict[str, Any]) -> bool:
            # Get Marketplace endpoint from handshake
            marketplace_endpoint = context_data.get("marketplace_endpoint", "").rstrip("/")
            if marketplace_endpoint:
                service_context["marketplace_endpoint"] = marketplace_endpoint
                print(f"[ServiceAgent] Received Marketplace endpoint: {marketplace_endpoint}")
                return True
            return False
    
    # 🆕 Override handshake processing to capture marketplace endpoint from coordination handshake
    original_handshake = agent_service.a2a_protocol.process_handshake
    
    def capture_marketplace_endpoint(handshake_data):
        result = original_handshake(handshake_data)
        
        context_info = handshake_data.get("context_data") or {}
        failure_endpoint = context_info.get("failure_notification_endpoint")
        
        # Priority 1: Use failure_notification_endpoint from context data
        if failure_endpoint:
            service_context["marketplace_endpoint"] = failure_endpoint.rsplit("/on-service-failure", 1)[0]
            print(f"[ServiceAgent] Captured marketplace endpoint from failure_notification_endpoint: {service_context['marketplace_endpoint']}")
        # Priority 2: Use initiator_endpoint (should be marketplace endpoint in coordination handshake)
        elif handshake_data.get("initiator_endpoint"):
            service_context["marketplace_endpoint"] = handshake_data["initiator_endpoint"]
            print(f"[ServiceAgent] Captured marketplace endpoint from initiator_endpoint: {service_context['marketplace_endpoint']}")
        else:
            print("[ServiceAgent] No marketplace endpoint found in handshake data")
        
        return result
    
    agent_service.a2a_protocol.process_handshake = capture_marketplace_endpoint
    
    # Set up handshake handlers
    handshake_registry = HandshakeContextRegistry()
    handler = ServiceInsuranceCoordinationHandler()
    handshake_registry.register("insurance_coordination", handler)
    agent_service.a2a_protocol.handshake_context_registry = handshake_registry

    runner = asyncio.create_task(agent_service.start())
    url = f"http://localhost:{config.port}"
    if not await wait_for_health(url):
        runner.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await runner
        raise RuntimeError("Service Agent startup failed")

    return AgentRuntime(
        name="service",
        config=config,
        descriptor_path=descriptor_path,
        private_key=private_key,
        agent_service=agent_service,
        runner=runner,
        url=url,
    )


async def register_agent_on_chain(runtime: AgentRuntime) -> Tuple[bool, Optional[str]]:
    blockchain = runtime.agent_service.blockchain
    if not blockchain.has_private_key:
        raise RuntimeError("Current Agent has no private key loaded, cannot register")
    return await blockchain.register_agent(runtime.agent_service.descriptor, runtime.agent_service.endpoint)


async def discover_with_retry(blockchain, capability: str, attempts: int = 5) -> Optional[Dict[str, Any]]:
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
) -> Tuple[Any, Dict[str, Any]]:
    """Wait until marketplace finishes automatic claim settlement."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        policy = policy_manager.get_policy_status(policy_id)
        payment_record = payment_service.get_claim_payment_record(policy_id) if payment_service else None
        if policy and policy.status.value == "claimed" and payment_record:
            return policy, payment_record
        await asyncio.sleep(interval)
    raise RuntimeError(f"Automatic claim not settled within {timeout:.1f}s for policy_id={policy_id}")


async def _execute_full_flow(
    *,
    marketplace_port: Optional[int] = None,
    service_port: Optional[int] = None,
) -> FlowArtifacts:
    temp_dir = Path(tempfile.mkdtemp(prefix="insurance_flow_"))
    marketplace_runtime = await start_marketplace_runtime(temp_dir, port=marketplace_port)
    service_runtime = await start_service_runtime(temp_dir, port=service_port)

    marketplace_logic: InsuranceMarketplaceAgent = marketplace_runtime.logic
    payment_service = marketplace_logic.payment_service
    if payment_service is None:
        raise RuntimeError("Marketplace payment service not enabled")
    reputation_engine = marketplace_logic.reputation_engine
    initial_balance = marketplace_logic.insurance_pool.balance

    try:
        success_m, tx_m = await register_agent_on_chain(marketplace_runtime)
        success_s, tx_s = await register_agent_on_chain(service_runtime)
        if not (success_m and success_s):
            raise RuntimeError(f"Registration failed: marketplace={tx_m}, service={tx_s}")

        service_record = await discover_with_retry(
            marketplace_runtime.agent_service.blockchain,
            capability="service://text/generate",
        )
        if not service_record:
            raise RuntimeError("Service Agent not found on chain")

        handshake_logs: Dict[str, Any] = {}
        claim_result: Optional[Dict[str, Any]] = None
        claim_payment_record: Optional[Dict[str, Any]] = None

        async with aiohttp.ClientSession() as session:
            # Consumer handshake with marketplace - triggers insurance flow coordination
            marketplace_handshake_payload = {
                "initiator": "consumer_agent",
                "initiator_endpoint": "http://localhost:9100",
                "context": "insurance_flow",
                "context_data": {
                    "consumer_id": "consumer_agent",
                    "service_provider": service_runtime.config.agent_id,
                    "service_capability": "service://text/generate",
                },
            }
            async with session.post(
                f"{marketplace_runtime.url}/handshake",
                json=marketplace_handshake_payload,
            ) as resp:
                resp.raise_for_status()
                handshake_logs[marketplace_runtime.url] = await resp.json()

            # Marketplace coordination handshake with service - provide failure callback endpoint
            service_handshake_payload = {
                "initiator": marketplace_runtime.config.agent_id,
                "initiator_endpoint": marketplace_runtime.url,
                "context": "insurance_coordination",
                "context_data": {
                    "consumer_id": "consumer_agent",
                    "service_capability": "service://text/generate",
                    "failure_notification_endpoint": f"{marketplace_runtime.url}/on-service-failure",
                },
            }
            async with session.post(
                f"{service_runtime.url}/handshake",
                json=service_handshake_payload,
            ) as resp:
                resp.raise_for_status()
                handshake_logs[service_runtime.url] = await resp.json()

            buyer_id = "consumer_agent"
            task_value = Decimal("150")
            target_reputation = 0.4
            service_id = service_runtime.config.agent_id

            async with session.post(
                f"{marketplace_runtime.url}/call",
                json={
                    "capability": "insurance://marketplace/quote",
                    "parameters": {
                        "insured_target_id": service_id,
                        "task_value": float(task_value),
                        "target_reputation": target_reputation,
                        "buyer_id": buyer_id,
                    },
                    "caller": buyer_id,
                },
            ) as resp:
                resp.raise_for_status()
                quote_response = await resp.json()
                quote_result = quote_response.get("result") or quote_response

            async with session.post(
                f"{marketplace_runtime.url}/call",
                json={
                    "capability": "insurance://marketplace/purchase",
                    "parameters": {
                        "buyer_id": buyer_id,
                        "insured_target_id": service_id,
                        "task_reference": "service://text/generate",
                        "task_value": float(task_value),
                        "target_reputation": target_reputation,
                    },
                    "caller": buyer_id,
                },
            ) as resp:
                resp.raise_for_status()
                purchase_response = await resp.json()
                purchase_result = purchase_response.get("result") or purchase_response

            policy_id = purchase_result["policy_id"]
            premium_record = payment_service.get_premium_payment_record(policy_id)
            if not premium_record:
                raise RuntimeError("Premium payment not recorded")

            async with session.post(
                f"{service_runtime.url}/call",
                json={
                    "capability": "service://text/generate",
                    "parameters": {"prompt": "stress"},
                    "caller": buyer_id,
                },
            ) as resp:
                resp.raise_for_status()
                await resp.json()

            claim_policy_state, claim_payment_record = await wait_for_claim_settlement(
                marketplace_logic.policy_manager,
                payment_service,
                policy_id,
            )
            claim_result = {
                "success": True,
                "policy_id": policy_id,
                "status": claim_policy_state.status.value,
                "claim_reason": claim_policy_state.metadata.get("claim_reason"),
                "payout_amount": claim_payment_record.get("amount"),
                "payment_result": claim_payment_record,
            }

        if not claim_payment_record:
            raise RuntimeError("Claim payment not recorded")
        claim_record = claim_payment_record

        expected_balance = initial_balance + Decimal(str(premium_record["amount"])) - Decimal(
            str(claim_record["amount"])
        )

        history = reputation_engine.interaction_history.get(AgentID(service_runtime.config.agent_id))
        if not history:
            raise RuntimeError("Reputation history not found")

        from synapse_insure.infrastructure.blockchain.erc8004_client import create_erc8004_client

        consumer_key = _read_private_key(CONFIG_DIR / "consumer_agent.json")
        service_key = _read_private_key(CONFIG_DIR / "service_agent.json")

        consumer_client = create_erc8004_client(NETWORK, consumer_key)
        service_client = create_erc8004_client(NETWORK, service_key)

        token_id = service_record.get("token_id")
        if token_id is None:
            raise RuntimeError("Unable to parse service token id")

        auth = service_client.create_feedback_auth_signature(
            agent_id=int(token_id),
            client_address=consumer_client.account.address,
            index_limit=5,
        )
        if not auth:
            raise RuntimeError("Authorization generation failed")

        tx_hash = consumer_client.give_feedback(
            agent_id=int(token_id),
            score=88,
            feedback_uri="",
            feedback_auth=auth["feedback_auth_bytes"],
            wait_receipt=True,
        )
        if isinstance(tx_hash, str) and tx_hash.startswith("error_"):
            raise RuntimeError(f"Reputation feedback failed: {tx_hash}")

        insurance_summary = await marketplace_logic.policy_manager.execute_insured_task(
            marketplace_logic.policy_manager.InsuranceContext(  # type: ignore[attr-defined]
                buyer_id="summary_only",  # dummy inputs for completeness
                insured_target_id="summary_only",
                task_reference="summary",
                task_value=Decimal("0"),
                target_reputation=0.0,
            )
        )

        # NLI Fraud Detection Assessment
        claim_evidence = {
            "failure_reason": "Service timeout",
            "task_output": "Service timeout",
            "error_log": "Service unavailable - timeout",
            "timestamp": datetime.utcnow().isoformat(),
        }
        nli_assessment = assess_claim_fraud_risk(
            claim_reason="Service timeout",
            evidence=claim_evidence
        )

        return FlowArtifacts(
            policy_id=policy_id,
            marketplace_tx=tx_m,
            service_tx=tx_s,
            service_record=service_record,
            handshake=handshake_logs,
            quote=quote_result,
            purchase=purchase_result,
            premium_payment=premium_record,
            claim=claim_result,
            claim_payment=claim_record,
            pool_balance={
                "initial": float(initial_balance),
                "expected": float(expected_balance),
                "current": float(marketplace_logic.insurance_pool.balance),
            },
            reputation_feedback={"tx_hash": tx_hash},
            nli_assessment={
                "fraud_risk_score": nli_assessment["fraud_risk_score"],
                "verdict": nli_assessment["verdict"],
                "recommendation": nli_assessment["recommendation"],
                "entailment_score": nli_assessment["nli_analysis"]["entailment_score"],
                "contradiction_score": nli_assessment["nli_analysis"]["contradiction_score"],
            },
            raw_logs={
                "policy_id": policy_id,
                "reputation_history": [event.event_type for event in history],
            },
        )

    finally:
        await service_runtime.stop()
        await marketplace_runtime.stop()
        with contextlib.suppress(Exception):
            temp_dir.unlink()


def keys_available(*config_names: str) -> bool:
    """Check if all required config files and private keys are available."""
    for config_name in config_names:
        config_file = CONFIG_DIR / f"{config_name}.json"
        if not config_file.is_file():
            return False
        try:
            raw_config = json.loads(config_file.read_text(encoding="utf-8"))
            private_key_file = raw_config.get("private_key_file", "")
            if not private_key_file:
                return False
            
            private_key_path = Path(private_key_file)
            if not private_key_path.is_absolute():
                private_key_path = Path.cwd() / private_key_path
            if not private_key_path.is_file():
                return False
        except Exception:
            return False
    return True


def run_full_flow(
    *,
    marketplace_port: Optional[int] = None,
    service_port: Optional[int] = None,
) -> FlowArtifacts:
    """Run the asynchronous flow and return artifacts."""

    if not keys_available("marketplace_agent", "service_agent", "consumer_agent"):
        raise RuntimeError("Missing private key files, cannot run full flow")

    return asyncio.run(
        _execute_full_flow(
            marketplace_port=marketplace_port,
            service_port=service_port,
        )
    )


__all__ = [
    "FlowArtifacts",
    "run_full_flow",
    "keys_available",
]


def _pretty_print(data: Dict[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    summary = run_full_flow()
    print(_pretty_print(summary.to_dict()))

