"""Insurance Marketplace Agent - Implements insurance market functionality based on TrustlessService architecture

Design principles:
1. Application layer service, using orchestration layer for service discovery and invocation
2. Integrates existing discovery_manager mechanism
3. Integrates existing insurance business foundation services (underwriting, pricing, claims, payment, workflow)
4. Provides insurance business specific service interfaces"""

import asyncio
from typing import Dict, Any, Optional, List
from decimal import Decimal
from pathlib import Path

from synapse_insure.bridge.decorators import trustless_service
from synapse_insure.orchestrator.runtime.agent_orchestrator import AgentOrchestrator

# Integrate existing insurance business foundation services
from synapse_insure.services.insurance.underwriting.pool import InsuranceFundPool
from synapse_insure.services.insurance.pricing.engine import RiskPricingEngine
from synapse_insure.services.insurance.claims.processor import ClaimAdjudicator
from synapse_insure.services.insurance.payment.insurance_payment_service import (
    InsurancePaymentService,
    create_insurance_payment_service,
)
from synapse_insure.services.insurance.workflow.lifecycle import PolicyLifecycleManager
from synapse_insure.services.reputation.engine import OfflineReputationEngine
from synapse_insure.infrastructure.blockchain.evidence_registry_client import EvidenceRegistryClient
from synapse_insure.services.evidence import EvidenceRecorder

from .capabilities.quote_handler import QuoteHandler
from .capabilities.purchase_handler import PurchaseHandler
from .capabilities.claim_handler import ClaimHandler
from .capabilities.portfolio_handler import PortfolioHandler
from .service_registry import get_insurance_service_registry, InsuranceService


@trustless_service("src/synapse_insure/agents/insurance_marketplace/config.json")
class InsuranceMarketplaceAgent:
    """Insurance Marketplace Agent - Handles insurance market related business
    
    Core responsibilities:
    1. Provide insurance quotes for consumers targeting service providers
    2. Process consumer insurance purchases
    3. Handle consumer claim requests
    4. Provide policy management and query functionality
    """
    
    def __init__(
        self,
        private_key: Optional[str] = None,
        network: str = "sepolia",
        storage_path: Optional[Path] = None,
        initial_balance: Decimal = Decimal("10000"),
    ):
        """Initialize Insurance Marketplace Agent
        
        Args:
            private_key: Private key (for payment service)
            network: Network name
            storage_path: Insurance fund pool persistence path (can be overridden during testing)
            initial_balance: Insurance fund pool initial balance
        """
        self.quote_handler = QuoteHandler(self)
        self.purchase_handler = PurchaseHandler(self)
        self.claim_handler = ClaimHandler(self)
        self.portfolio_handler = PortfolioHandler(self)
        
        # Integrate service registry
        self.service_registry = get_insurance_service_registry()
        
        # Initialize insurance business foundation services
        self._setup_insurance_services(
            private_key,
            network,
            storage_path=storage_path,
            initial_balance=initial_balance,
        )
        
        # Initialize service endpoints
        self._setup_endpoints()
        
        # Service discovery cache
        self._service_cache: Dict[str, List[InsuranceService]] = {}
        self._cache_ttl = 300  # 5 minutes cache
        self._last_discovery_time: Dict[str, float] = {}
        
        # 🆕 Insurance flow related
        self._consumer_service_map: Dict[str, Dict[str, str]] = {}  # Consumer to service mapping
        self.endpoint: Optional[str] = None  # Will be set during bootstrap
        self.agent_id: Optional[str] = None  # Will be set during bootstrap
    
    def _setup_insurance_services(
        self,
        private_key: str = None,
        network: str = "sepolia",
        storage_path: Optional[Path] = None,
        initial_balance: Decimal = Decimal("10000"),
    ):
        """Initialize insurance business foundation services"""
        pool_path = storage_path if storage_path else Path("data/insurance_marketplace_pool.json")
        if not isinstance(pool_path, Path):
            pool_path = Path(pool_path)

        # 1. Pricing engine
        self.pricing_engine = RiskPricingEngine()

        # 2. Insurance fund pool
        self.insurance_pool = InsuranceFundPool(
            storage_path=pool_path,
            pricing_engine=self.pricing_engine,
            initial_balance=initial_balance
        )

        # 3. Claim adjudicator
        self.claim_adjudicator = ClaimAdjudicator(self.insurance_pool)

        # 4. Payment service (if private key provided)
        self.payment_service = None
        self.evidence_recorder = None
        if private_key:
            self.payment_service = create_insurance_payment_service(private_key, network)
            try:
                erc8004_client = self.payment_service.payment_manager.x402_protocol.erc8004_client
                evidence_client = EvidenceRegistryClient(erc8004_client)
                self.evidence_recorder = EvidenceRecorder(evidence_client)
                self.payment_service.evidence_recorder = self.evidence_recorder
            except Exception as evidence_error:  # pragma: no cover - logging only
                print(f"[WARN] EvidenceRecorder initialization failed: {evidence_error}")

        # 5. Reputation and policy lifecycle manager
        self.reputation_engine = OfflineReputationEngine()
        self.policy_lifecycle_manager = PolicyLifecycleManager(
            self.insurance_pool,
            reputation_engine=self.reputation_engine,
            payment_service=self.payment_service,
            evidence_recorder=self.evidence_recorder,
        )
        self.policy_manager = self.policy_lifecycle_manager

        # 6. Refresh capability handler references
        if hasattr(self, "quote_handler"):
            self.quote_handler._setup_insurance_services()
        if hasattr(self, "purchase_handler"):
            self.purchase_handler._setup_insurance_services()
        if hasattr(self, "claim_handler"):
            self.claim_handler._setup_insurance_services()
        if hasattr(self, "portfolio_handler"):
            self.portfolio_handler._setup_insurance_services()
    
    def _setup_endpoints(self):
        """Setup service endpoints"""
        # Quote service endpoint
        self.quote_endpoint = "/marketplace/quote"
        # Purchase service endpoint
        self.purchase_endpoint = "/marketplace/purchase"
        # Claim service endpoint
        self.claim_endpoint = "/marketplace/claim"
        # Portfolio query endpoint
        self.portfolio_endpoint = "/marketplace/portfolio"
    
    async def handle_quote_request(self, request_data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle insurance quote request - Integrates existing pricing engine
        
        Parameters:
        - insured_target_id: Insured target (service provider) ID
        - task_value: Task/service value
        - target_reputation: Insured target's reputation
        - coverage_multiplier: Coverage multiplier
        
        Returns: Quote information
        """
        try:
            # Extract quote parameters
            insured_target_id = request_data.get('insured_target_id')
            task_value = Decimal(str(request_data.get('task_value', 0)))
            target_reputation = float(request_data.get('target_reputation', 0.5))
            coverage_multiplier = Decimal(str(request_data.get('coverage_multiplier', 1.5)))
            buyer_id = request_data.get('buyer_id')  # Optional, for historical discount query
            
            if not insured_target_id:
                return {"success": False, "error": "Missing insured_target_id parameter"}
            
            # Use existing pricing engine to calculate premium
            buyer_history = self.insurance_pool.get_buyer_claim_history(buyer_id) if buyer_id else {"clean_streak": 0}
            
            premium = self.pricing_engine.calculate(
                task_value,
                target_reputation,
                clean_streak=buyer_history.get("clean_streak", 0)
            )
            
            # Calculate coverage amount
            coverage_amount = (task_value * coverage_multiplier).quantize(Decimal("0.01"))
            
            return {
                "success": True,
                "quote_id": f"quote_{int(asyncio.get_event_loop().time())}_{insured_target_id}",
                "premium": float(premium),
                "coverage_amount": float(coverage_amount),
                "insured_target_id": insured_target_id,
                "task_value": float(task_value),
                "target_reputation": target_reputation,
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Quote calculation failed: {str(e)}"
            }
    
    async def handle_purchase_request(self, request_data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle insurance purchase request - Integrates existing underwriting and payment services
        
        Parameters:
        - buyer_id: Policyholder (consumer)
        - insured_target_id: Insured target (service provider)
        - task_reference: Service capability or task type
        - task_value: Task value
        - target_reputation: Insured target's reputation
        - coverage_multiplier: Coverage multiplier
        
        Returns: Purchase result and policy information
        """
        try:
            # Extract purchase parameters
            buyer_id = request_data.get('buyer_id')
            insured_target_id = request_data.get('insured_target_id')
            task_reference = request_data.get('task_reference', 'unknown')
            task_value = Decimal(str(request_data.get('task_value', 0)))
            target_reputation = float(request_data.get('target_reputation', 0.5))
            coverage_multiplier = Decimal(str(request_data.get('coverage_multiplier', 1.5)))
            
            if not buyer_id or not insured_target_id:
                return {"success": False, "error": "Missing buyer_id or insured_target_id parameter"}
            
            # Use existing underwriting service to purchase policy
            policy = self.insurance_pool.buy_policy(
                buyer_id=buyer_id,
                insured_target_id=insured_target_id,
                task_reference=task_reference,
                task_value=task_value,
                target_reputation=target_reputation,
                coverage_multiplier=coverage_multiplier
            )
            
            # If payment service exists, process payment
            payment_result = None
            if self.payment_service:
                payment_success, channel_id, payment_proof = await self.payment_service.pay_premium(
                    policy.policy_id,
                    policy.premium,
                    buyer_id,
                    f"Policy purchase - {policy.policy_id}"
                )
                payment_result = {
                    "payment_success": payment_success,
                    "channel_id": channel_id,
                    "payment_proof": payment_proof,
                }
                if payment_success:
                    evidence = getattr(self.payment_service, "_premium_payments", {}).get(policy.policy_id, {}).get("evidence")
                    if evidence:
                        payment_result["evidence"] = evidence
            
            return {
                "success": True,
                "policy_id": policy.policy_id,
                "premium": float(policy.premium),
                "coverage_amount": float(policy.coverage_amount),
                "status": policy.status.value,
                "payment_result": payment_result,
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Policy purchase failed: {str(e)}"
            }
    
    async def handle_claim_request(self, request_data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle insurance claim request - Integrates existing claim adjudicator
        
        Parameters:
        - policy_id: Policy ID
        - claim_reason: Claim reason
        - evidence: Claim evidence
        - payout_ratio: Payout ratio (default 100%)
        
        Returns: Claim result
        """
        try:
            # Extract claim parameters
            policy_id = request_data.get('policy_id')
            claim_reason = request_data.get('claim_reason', 'Unknown reason')
            evidence = request_data.get('evidence', {})
            payout_ratio = Decimal(str(request_data.get('payout_ratio', 1.0)))
            
            if not policy_id:
                return {"success": False, "error": "Missing policy_id parameter"}
            
            # Use existing claim adjudicator to process claim
            idempotency_key = request_data.get("idempotency_key")
            claimed_policy = self.claim_adjudicator.process_claim(
                policy_id,
                claim_reason,
                evidence,
                payout_ratio,
                idempotency_key=idempotency_key,
            )
            
            if not claimed_policy:
                return {
                    "success": False,
                    "error": "Claim processing failed, policy does not exist or status is invalid"
                }

            # If payment service exists, process claim payment
            payment_result = None
            if self.payment_service and claimed_policy.status.value == "claimed":
                payout_amount = Decimal(claimed_policy.metadata.get("last_payout", "0"))
                if payout_amount > 0:
                    payment_success, channel_id, payment_proof = await self.payment_service.process_claim_payment(
                        policy_id,
                        payout_amount,
                        claimed_policy.buyer_id,  # Pay to buyer (consumer)
                        f"Claim payment - {policy_id}"
                    )
                    payment_result = {
                        "payment_success": payment_success,
                        "channel_id": channel_id,
                        "payment_proof": payment_proof,
                        "payout_amount": float(payout_amount)
                    }
                    if payment_success:
                        record = self.payment_service.get_claim_payment_record(policy_id)
                        if record and record.get("evidence"):
                            payment_result["evidence"] = record["evidence"]

            # Record reputation penalty event
            try:
                from synapse_insure.services.reputation.entities import InteractionEvent
                from synapse_insure.orchestrator.entities.primitives import AgentID

                marketplace_id = getattr(getattr(self, "agent_service", None), "descriptor", None)
                marketplace_id = str(getattr(marketplace_id, "agent_id", "insurance_marketplace_agent"))

                event = InteractionEvent(
                    from_agent=AgentID(marketplace_id),
                    to_agent=AgentID(claimed_policy.insured_target_id),
                    event_type="insurance_claim_filed",
                    success=False,
                    quality_score=0.0,  
                    response_time=0.0,
                    metadata={"policy_id": policy_id, "claim_reason": claim_reason, "penalty_enhanced": True},
                )
                self.reputation_engine.record_interaction(event)
            except Exception as reputation_error:  # pragma: no cover - logging only
                print(f"[WARN] Reputation penalty recording failed: {reputation_error}")
                import traceback
                traceback.print_exc()

            return {
                "success": True,
                "policy_id": claimed_policy.policy_id,
                "status": claimed_policy.status.value,
                "payout_amount": float(claimed_policy.metadata.get("last_payout", "0")),
                "claim_reason": claimed_policy.metadata.get("claim_reason"),
                "payment_result": payment_result
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Claim processing failed: {str(e)}"
            }
    
    async def handle_portfolio_request(self, request_data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle insurance portfolio query request - Integrates existing policy query functionality
        
        Parameters:
        - query_type: Query type ("buyer" or "target")
        - agent_id: Agent ID (buyer_id or insured_target_id)
        
        Returns: Portfolio information
        """
        try:
            # Extract query parameters
            query_type = request_data.get('query_type', 'buyer')  # Default consumer perspective
            agent_id = request_data.get('agent_id')
            
            if not agent_id:
                return {"success": False, "error": "Missing agent_id parameter"}
            
            # Query policies
            if query_type == "buyer":
                policies = [p for p in self.insurance_pool._policies.values() if p.buyer_id == agent_id]
            else:  # target
                policies = self.insurance_pool.get_policies_for_target(agent_id)
            
            # Calculate statistics
            total_premium = sum(p.premium for p in policies)
            total_coverage = sum(p.coverage_amount for p in policies)
            active_policies = sum(1 for p in policies if p.status.value == "active")
            claimed_policies = sum(1 for p in policies if p.status.value == "claimed")
            
            policy_list = [
                {
                    "policy_id": p.policy_id,
                    "premium": float(p.premium),
                    "coverage_amount": float(p.coverage_amount),
                    "status": p.status.value,
                    "created_at": p.created_at
                }
                for p in policies
            ]
            
            return {
                "success": True,
                "query_type": query_type,
                "agent_id": agent_id,
                "portfolio_summary": {
                    "total_policies": len(policies),
                    "active_policies": active_policies,
                    "claimed_policies": claimed_policies,
                    "total_premium": float(total_premium),
                    "total_coverage": float(total_coverage),
                    "average_premium": float(total_premium / len(policies)) if policies else 0
                },
                "policies": policy_list,
                "pool_balance": float(self.insurance_pool.balance)
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": f"Portfolio query failed: {str(e)}"
            }
    
    def setup_handshake_handlers(
        self,
        handshake_context_registry,
        handshake_coordinator=None,
        service_discovery_fn=None,
    ) -> None:
        """Setup handshake context handlers (for demo/insurance_flow_runner or orchestration layer)
        
        Args:
            handshake_context_registry: Handshake context handler registry (provided by orchestration layer)
            handshake_coordinator: Handshake coordinator (provided by orchestration layer, used to initiate Service handshake)
            service_discovery_fn: Service discovery function (provided by orchestration layer or application layer)
        """
        from .handshake_handlers import InsuranceFlowHandshakeHandler
        
        handler = InsuranceFlowHandshakeHandler(
            marketplace_agent=self,
            handshake_coordinator=handshake_coordinator,
            service_discovery_fn=service_discovery_fn,
        )
        handshake_context_registry.register("insurance_flow", handler)
        print(f"[InsuranceMarketplaceAgent] Handshake handler registered")
    
    async def handle_service_failure_notification(self, failure_data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle failure notification from Service Agent
        
        Service notifies Marketplace upon failure, Marketplace automatically processes claims
        
        Args:
            failure_data: Failure notification data
                - service_id: Service provider ID
                - consumer_id: Consumer ID
                - service_capability: Service capability
                - error: Error message
                - timestamp: Timestamp
        
        Returns:
            Processing result
        """
        try:
            consumer_id = failure_data.get("consumer_id")
            service_capability = failure_data.get("service_capability")
            error = failure_data.get("error")
            
            print(f"[InsuranceMarketplaceAgent] Received service failure notification (consumer={consumer_id}, error={error})")
            
            # Query consumer's active policies by directly traversing insurance_pool._policies
            active_policies = []
            for policy in self.insurance_pool._policies.values():
                if policy.buyer_id == consumer_id and policy.status.value == "active":
                    active_policies.append(policy)
            
            if not active_policies:
                print(f"[InsuranceMarketplaceAgent] Consumer has no active policies (consumer={consumer_id})")
                return {"status": "processed", "message": "No active policies"}
            
            # Automatically process claims
            claim_count = 0
            for policy in active_policies:
                # Automatically execute claim
                claim_result = await self.handle_claim_request({
                    "policy_id": policy.policy_id,
                    "claim_reason": f"Service failure: {error}",
                    "evidence": {
                        "failure_reason": error,
                        "task_output": error,
                        "timestamp": failure_data.get("timestamp", ""),
                    },
                    "payout_ratio": 1.0,
                    "auto_triggered": True,
                })
                
                if claim_result.get("success"):
                    claim_count += 1
                    print(f"[InsuranceMarketplaceAgent] Automatic claim successful (policy={policy.policy_id})")
                    
                    try:
                        from synapse_insure.services.reputation.entities import InteractionEvent
                        from synapse_insure.orchestrator.entities.primitives import AgentID
                        
                        marketplace_id = str(getattr(getattr(self, "agent_service", None), "descriptor", None).agent_id)
                        
                        # Reward user (consumer)
                        user_reward = InteractionEvent(
                            from_agent=AgentID(marketplace_id),
                            to_agent=AgentID(consumer_id),
                            event_type="auto_claim_success",
                            success=True,
                            quality_score=0.8,
                            metadata={"policy_id": policy.policy_id, "reward_type": "user_compensation"}
                        )
                        self.reputation_engine.record_interaction(user_reward)
                        
                        # Reward service provider (system efficiency despite failure)
                        service_reward = InteractionEvent(
                            from_agent=AgentID(marketplace_id),
                            to_agent=AgentID(policy.insured_target_id),
                            event_type="auto_claim_processed",
                            success=True,
                            quality_score=0.02,
                            metadata={"policy_id": policy.policy_id, "reward_type": "system_efficiency"}
                        )
                        self.reputation_engine.record_interaction(service_reward)
                        
                        print(f"[REWARD] Auto-claim rewards recorded for policy {policy.policy_id}")
                    except Exception as e:
                        print(f"[WARN] Reward recording failed: {e}")
                    
            return {
                "status": "processed",
                "message": f"Automatically processed {claim_count} claims"
            }
            
        except Exception as e:
            print(f"[InsuranceMarketplaceAgent] Failure notification processing exception: {e}")
            import traceback
            traceback.print_exc()
            return {
                "status": "processed",
                "message": f"Processing exception: {str(e)}"
            }
    
    async def health_check(self) -> Dict[str, Any]:
        """Health check endpoint"""
        return {
            "status": "healthy",
            "service": "insurance_marketplace",
            "pool_balance": float(self.insurance_pool.balance),
            "total_policies": len(self.insurance_pool._policies),
        }