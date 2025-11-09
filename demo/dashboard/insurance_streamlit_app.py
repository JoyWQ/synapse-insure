"""Streamlit dashboard for Synapse Insure decentralized insurance flow."""

from __future__ import annotations

# CRITICAL: Setup sys.path BEFORE any other imports
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = PROJECT_ROOT / "src"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

# Now do the rest of imports
import asyncio
import contextlib
import json
import shutil
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

import requests
import streamlit as st
from web3 import Web3

from demo.insurance_flow_runner import start_marketplace_runtime, start_service_runtime
from demo.consumer_agent_server import ConsumerAgentServer
from synapse_insure.services.insurance.claims.nli_verifier import assess_claim_fraud_risk


ROOT_DIR = PROJECT_ROOT
EVIDENCE_ARTIFACT = ROOT_DIR / "contracts" / "out" / "EvidenceRegistry.sol" / "EvidenceRegistry.json"
LOGO_PATH = ROOT_DIR / "assets" / "logo.txt"

DEFAULT_CONSUMER_PORT = 9100
DEFAULT_MARKETPLACE_PORT = 63374
DEFAULT_SERVICE_PORT = 63377
DEFAULT_EVIDENCE_CONTRACT = "0x3c9793EF6055b2426C961f7107d03568827507cE"
DEFAULT_RPC_URL = "https://ethereum-sepolia-rpc.publicnode.com"


@dataclass
class FlowState:
    handshake: Dict[str, Any] | None = None
    quote: Dict[str, Any] | None = None
    purchase: Dict[str, Any] | None = None
    policy_id: Optional[str] = None
    failure_result: Dict[str, Any] | None = None
    claim: Dict[str, Any] | None = None
    nli_assessment: Dict[str, Any] | None = None


class AgentAutoRunner:
    """Background helper that boots marketplace & service agents inside Streamlit."""

    def __init__(self, marketplace_port: int, service_port: int):
        self.marketplace_port = marketplace_port
        self.service_port = service_port
        self.marketplace_url: Optional[str] = None
        self.service_url: Optional[str] = None
        self._ready = threading.Event()
        self._stop_requested = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._temp_dir: Optional[Path] = None
        self._marketplace = None
        self._service = None
        self.error: Optional[str] = None

    @property
    def running(self) -> bool:
        return self._ready.is_set() and self.error is None and not self._stop_requested.is_set()

    def start(self, timeout: float = 15.0) -> bool:
        if self._thread and self._thread.is_alive():
            return self.running

        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        ready = self._ready.wait(timeout=timeout)
        return ready and self.error is None

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_requested.set()
        if self._loop:
            asyncio.run_coroutine_threadsafe(asyncio.sleep(0), self._loop)
        if self._thread:
            self._thread.join(timeout=timeout)
        self._thread = None
        self._loop = None

    def _worker(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._run())
        finally:
            pending = asyncio.all_tasks(self._loop)
            for task in pending:
                task.cancel()
            with contextlib.suppress(Exception):
                self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self._loop.close()

    async def _run(self) -> None:
        from demo.insurance_flow_runner import AgentRuntime  # lazy import to avoid circular

        try:
            self._temp_dir = Path(tempfile.mkdtemp(prefix="synapse_streamlit_agents_"))
            self._marketplace = await start_marketplace_runtime(self._temp_dir, port=self.marketplace_port)
            self._service = await start_service_runtime(self._temp_dir, port=self.service_port)
            self.marketplace_url = self._marketplace.url
            self.service_url = self._service.url
            self._ready.set()

            while not self._stop_requested.is_set():
                await asyncio.sleep(0.5)
        except Exception as exc:  # pragma: no cover - defensive logging only
            self.error = str(exc)
            self._ready.set()
        finally:
            await self._shutdown()
            if self._temp_dir and self._temp_dir.exists():
                shutil.rmtree(self._temp_dir, ignore_errors=True)

    async def _shutdown(self) -> None:
        if self._service:
            with contextlib.suppress(Exception):
                await self._service.stop()
        if self._marketplace:
            with contextlib.suppress(Exception):
                await self._marketplace.stop()

def _http_post(url: str, payload: Dict[str, Any], timeout: int = 120) -> Dict[str, Any]:
    response = requests.post(url, json=payload, timeout=timeout)
    response.raise_for_status()
    if not response.content:
        return {}
    try:
        return response.json()
    except requests.JSONDecodeError:
        return {"raw": response.text}


def handshake_agent(base_url: str, initiator: str, initiator_endpoint: str) -> Dict[str, Any]:
    return _http_post(
        f"{base_url}/handshake",
        {"initiator": initiator, "initiator_endpoint": initiator_endpoint},
    )


def call_capability(base_url: str, capability: str, parameters: Dict[str, Any], caller: str) -> Dict[str, Any]:
    payload = {"capability": capability, "parameters": parameters, "caller": caller}
    return _http_post(f"{base_url}/call", payload)


def call_service(base_url: str, capability: str, parameters: Dict[str, Any], caller: str) -> Dict[str, Any]:
    payload = {"capability": capability, "parameters": parameters, "caller": caller}
    return _http_post(f"{base_url}/call", payload)


@st.cache_data(show_spinner=False)
def load_evidence_abi() -> Dict[str, Any]:
    if not EVIDENCE_ARTIFACT.exists():
        raise FileNotFoundError(f"EvidenceRegistry artifact missing: {EVIDENCE_ARTIFACT}")
    artifact = json.loads(EVIDENCE_ARTIFACT.read_text(encoding="utf-8"))
    return artifact["abi"]


@st.cache_resource(show_spinner=False)
def get_evidence_contract(rpc_url: str, contract_address: str):
    abi = load_evidence_abi()
    w3 = Web3(Web3.HTTPProvider(rpc_url))
    if not w3.is_connected():
        raise RuntimeError("Failed to connect to the specified RPC node")
    return w3, w3.eth.contract(address=Web3.to_checksum_address(contract_address), abi=abi)


def render_role_cards(
    marketplace_url: str,
    service_url: str,
    initiator: str,
    marketplace_state: str,
    service_state: str,
):
    st.caption("🌐 Ecosystem Participants")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Insurance Provider", marketplace_state, marketplace_url)
    with col2:
        st.metric("Service Provider", service_state, service_url)
    with col3:
        st.metric("Service Consumer", "✓ You", "Local Streamlit")


def render_json(label: str, payload: Dict[str, Any]):
    st.json({label: payload}, expanded=False)


def main():
    st.set_page_config(page_title="Synapse Insure Dashboard", layout="wide")

    # Initialize session state
    if "flow_state" not in st.session_state:
        st.session_state.flow_state = FlowState()
    if "wallet_connected" not in st.session_state:
        st.session_state.wallet_connected = False
    if "consumer_wallet" not in st.session_state:
        st.session_state.consumer_wallet = ""
    if "agents_configured" not in st.session_state:
        st.session_state.agents_configured = False
    if "agents_running" not in st.session_state:
        st.session_state.agents_running = False
    if "agent_controller" not in st.session_state:
        st.session_state.agent_controller = None
    if "consumer_server" not in st.session_state:
        st.session_state.consumer_server = None
    
    flow_state: FlowState = st.session_state.flow_state

    # === Page Flow ===
    if not st.session_state.wallet_connected:
        _render_welcome_page()
    elif not st.session_state.agents_running:
        _render_agent_setup_page()
    else:
        _render_insurance_flow_page()


# ============================================================================
# PAGE RENDERERS
# ============================================================================

def _render_welcome_page() -> None:
    """Welcome page: Elegant wallet connection interface"""
    
    # === HERO SECTION ===
    if LOGO_PATH.exists():
        try:
            logo_text = LOGO_PATH.read_text(encoding="utf-8")
            col_logo1, col_logo2, col_logo3 = st.columns([1, 4, 1])
            with col_logo2:
                st.code(logo_text, language="text")
        except Exception:
            pass
    
    # Elegant divider with subtle styling
    st.markdown("<hr style='border: 0; height: 1px; background: linear-gradient(to right, transparent, #e0e0e0, transparent); margin: 40px 0;'>", unsafe_allow_html=True)
    
    # === MAIN CONTENT SECTION ===
    col_left, col_center, col_right = st.columns([1, 2, 1])
    
    with col_center:
        # Main headline
        st.markdown(
            """
            <h2 style='text-align: center; color: #1a1a1a; font-weight: 600; 
                       letter-spacing: -0.5px; margin-bottom: 8px;'>
                Welcome to Synapse Insure
            </h2>
            """, 
            unsafe_allow_html=True
        )
        
        # Subheadline with softer styling
        st.markdown(
            """
            <p style='text-align: center; color: #666666; font-size: 15px; 
                      line-height: 1.6; margin-bottom: 32px; font-weight: 300;'>
                Decentralized insurance orchestration powered by ERC-8004 and X402 protocols
            </p>
            """, 
            unsafe_allow_html=True
        )
        
        # Elegant spacing
        st.markdown("")
        
        # Wallet address input
        wallet_address = st.text_input(
            label="Ethereum Wallet Address",
            placeholder="0x0000000000000000000000000000000000000000",
            help="Enter your Ethereum wallet address (42 characters starting with 0x)"
        )
        
        # Elegant spacing
        st.markdown("")
        st.markdown("")
        
        # Connect button with refined styling
        button_col1, button_col2, button_col3 = st.columns([0.15, 0.7, 0.15])
        with button_col2:
            connect_clicked = st.button(
                "🔗 Connect Wallet",
                type="primary",
                use_container_width=True,
                help="Authenticate with your Ethereum wallet"
            )
        
        if connect_clicked:
            if not wallet_address:
                st.error("⚠️ Please enter your wallet address", icon="⚠️")
            elif not wallet_address.startswith("0x") or len(wallet_address) != 42:
                st.error("⚠️ Invalid wallet address format (must be 42 characters starting with 0x)", icon="⚠️")
            else:
                st.session_state.wallet_connected = True
                st.session_state.consumer_wallet = wallet_address
                st.success(f"✅ Connected: {wallet_address[:10]}...{wallet_address[-8:]}")
                st.balloons()
                st.rerun()
        
        # Elegant spacing before footer
        st.markdown("")
        st.markdown("")
        
        # Footer info with subtle styling
        st.markdown(
            """
            <p style='text-align: center; color: #999999; font-size: 13px; 
                      line-height: 1.6; font-weight: 300;'>
                Your wallet serves as your identity in the insurance ecosystem.<br>
                No private keys are stored or transmitted.
            </p>
            """, 
            unsafe_allow_html=True
        )


def _render_agent_setup_page() -> None:
    """Agent Configuration Page: Start three agent services"""
    st.markdown("---")
    
    col1, col2 = st.columns([3, 1])
    with col1:
        st.subheader(f"✓ Wallet Connected")
        st.text(st.session_state.consumer_wallet)
    with col2:
        if st.button("🔄 Switch Wallet"):
            st.session_state.wallet_connected = False
            st.rerun()
    
    st.markdown("---")
    st.subheader("⚙️ Agent Service Configuration")
    st.write("Configure and start three agent services")
    
    # Consumer agent configuration
    st.markdown("#### 1️⃣ Consumer Service (Simulator)")
    col1, col2 = st.columns([1, 1])
    with col1:
        consumer_port = st.number_input(
            "Consumer Service Port",
            min_value=1024, max_value=65535,
            value=DEFAULT_CONSUMER_PORT,
            key="consumer_port_input",
            help="Local consumer HTTP service listening port"
        )
    with col2:
        consumer_auto = st.checkbox("Auto Start", value=True, key="consumer_auto")
    
    st.caption(f"📍 Consumer ID: {st.session_state.consumer_wallet[:10]}... | Endpoint: http://localhost:{consumer_port}")
    
    # Marketplace agent configuration
    st.markdown("#### 2️⃣ Insurance Provider")
    col1, col2 = st.columns([1, 1])
    with col1:
        marketplace_port = st.number_input(
            "Insurance Provider Port",
            min_value=1024, max_value=65535,
            value=DEFAULT_MARKETPLACE_PORT,
            key="marketplace_port_input"
        )
    with col2:
        marketplace_auto = st.checkbox("Auto Start", value=True, key="marketplace_auto")
    
    st.caption(f"📍 Endpoint: http://localhost:{marketplace_port}")
    
    # Service agent configuration
    st.markdown("#### 3️⃣ Service Provider")
    col1, col2 = st.columns([1, 1])
    with col1:
        service_port = st.number_input(
            "Service Provider Port",
            min_value=1024, max_value=65535,
            value=DEFAULT_SERVICE_PORT,
            key="service_port_input"
        )
    with col2:
        service_auto = st.checkbox("Auto Start", value=True, key="service_auto")
    
    st.caption(f"📍 Endpoint: http://localhost:{service_port}")
    
    # Optional RPC configuration
    with st.expander("🔗 On-chain Evidence (Optional)"):
        rpc_url = st.text_input(
            "Sepolia RPC URL",
            value=DEFAULT_RPC_URL,
            key="rpc_url_input"
        )
        evidence_contract = st.text_input(
            "EvidenceRegistry Address",
            value=DEFAULT_EVIDENCE_CONTRACT,
            key="evidence_contract_input"
        )
        st.caption("Used for on-chain recording of payment and insurance calculation cryptographic proofs")
    
    st.markdown("---")
    
    # Start button
    if st.button("🚀 Start All Agents", type="primary", use_container_width=True):
        _start_all_agents(consumer_port, marketplace_port, service_port, rpc_url, evidence_contract)


def _start_all_agents(
    consumer_port: int,
    marketplace_port: int,
    service_port: int,
    rpc_url: str,
    evidence_contract: str
) -> None:
    """Start all three agents in background threads."""
    
    with st.spinner("🚀 Starting agent services..."):
        st.session_state.consumer_port = consumer_port
        st.session_state.marketplace_port = marketplace_port
        st.session_state.service_port = service_port
        st.session_state.rpc_url = rpc_url
        st.session_state.evidence_contract = evidence_contract
        
        # Start consumer server
        try:
            consumer_server = ConsumerAgentServer(
                consumer_id=st.session_state.consumer_wallet,
                port=consumer_port
            )
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            started = loop.run_until_complete(consumer_server.start())
            if not started:
                st.error("❌ Consumer service startup failed")
                return
            st.session_state.consumer_server = consumer_server
        except Exception as e:
            st.error(f"❌ Consumer service startup exception: {e}")
            return
        
        # Start marketplace and service agents
        try:
            marketplace_port_val = int(marketplace_port)
            service_port_val = int(service_port)
            
            controller = AgentAutoRunner(marketplace_port_val, service_port_val)
            started = controller.start()
            if not started:
                st.error(f"❌ Agent startup failed: {controller.error}")
                return
            st.session_state.agent_controller = controller
        except Exception as e:
            st.error(f"❌ Agent startup exception: {e}")
            return
    
    st.session_state.agents_running = True
    st.success("✅ All agents started successfully")
    st.rerun()


def _render_insurance_flow_page() -> None:
    """Insurance flow page: 6 steps"""
    
    # Header with wallet and agent status
    col1, col2, col3 = st.columns([2, 2, 1])
    with col1:
        st.markdown(f"**Wallet**: {st.session_state.consumer_wallet[:16]}...")
    with col2:
        controller = st.session_state.get("agent_controller")
        if controller and controller.running:
            st.markdown("**Agent Status**: ✅ All Ready")
        else:
            st.markdown("**Agent Status**: ⚠️ Abnormal")
    with col3:
        if st.button("🔄 Reconfigure"):
            st.session_state.agents_running = False
            st.rerun()
    
    st.markdown("---")
    
    # Get configuration from session state
    consumer_wallet = st.session_state.consumer_wallet
    marketplace_url = f"http://localhost:{st.session_state.marketplace_port}"
    service_url = f"http://localhost:{st.session_state.service_port}"
    consumer_endpoint = f"http://localhost:{st.session_state.consumer_port}"
    rpc_url = st.session_state.get("rpc_url", DEFAULT_RPC_URL)
    evidence_contract = st.session_state.get("evidence_contract", DEFAULT_EVIDENCE_CONTRACT)
    
    # Role cards
    render_role_cards(marketplace_url, service_url, consumer_wallet, "✓ Online", "✓ Online")
    
    # Rest of the flow (Step 1-6)
    _render_insurance_steps(
        flow_state=st.session_state.flow_state,
        marketplace_url=marketplace_url,
        service_url=service_url,
        consumer_wallet=consumer_wallet,
        consumer_endpoint=consumer_endpoint,
        rpc_url=rpc_url,
        evidence_contract=evidence_contract
    )


def _render_insurance_steps(
    flow_state: FlowState,
    marketplace_url: str,
    service_url: str,
    consumer_wallet: str,
    consumer_endpoint: str,
    rpc_url: str,
    evidence_contract: str
) -> None:
    """Simplified insurance flow: One-click purchase → execution → automatic claim"""
    
    # Quote form
    st.markdown("### 1️⃣ Insurance Quote")
    with st.form("quote_form"):
        task_value = st.number_input("Task Value", min_value=0.0, value=150.0, step=10.0)
        reputation = st.slider("Service Provider Reputation", 0.0, 1.0, 0.4, 0.05)
        submitted = st.form_submit_button("💰 Get Quote")
        if submitted:
            try:
                response = call_capability(
                    marketplace_url,
                    "insurance://marketplace/quote",
                    {
                        "insured_target_id": "service_agent",
                        "task_value": task_value,
                        "target_reputation": reputation,
                        "buyer_id": consumer_wallet,
                    },
                    consumer_wallet,
                )
                quote_result = response.get("result") or response
                if not quote_result.get("success"):
                    raise RuntimeError(quote_result.get("error", "Quote failed"))
                flow_state.quote = quote_result
                st.success("✓ Premium: {:.2f} ETH | Coverage: {:.2f} ETH".format(
                    quote_result.get("premium", 0),
                    quote_result.get("coverage_amount", 0)
                ))
            except Exception as exc:  # pylint: disable=broad-except
                st.error(f"✗ Quote failed: {exc}")
    
    # One-click execution: Purchase → Execution → Automatic Claim
    st.markdown("### 2️⃣ Execute Full Flow")
    if flow_state.quote is None:
        st.info("💡 Please get a quote first")
    else:
        if st.button("▶️ Execute Service (will simulate failure and auto claim)", type="primary"):
            # Step 1: Purchase Insurance
            with st.spinner("📋 Purchasing insurance..."):
                try:
                    response = call_capability(
                        marketplace_url,
                        "insurance://marketplace/purchase",
                        {
                            "buyer_id": consumer_wallet,
                            "insured_target_id": "service_agent",
                            "task_reference": "service://text/generate",
                            "task_value": float(flow_state.quote["task_value"]),
                            "target_reputation": flow_state.quote["target_reputation"],
                        },
                        consumer_wallet,
                    )
                    purchase_result = response.get("result") or response
                    if not purchase_result.get("success"):
                        raise RuntimeError(purchase_result.get("error", "Purchase failed"))
                    flow_state.purchase = purchase_result
                    flow_state.policy_id = purchase_result.get("policy_id")
                    st.success("✓ Insurance policy purchased")
                except Exception as exc:  # pylint: disable=broad-except
                    st.error(f"✗ Purchase failed: {exc}")
                    return
            
            # Step 2: Execute Service (expected to fail)
            with st.spinner("🔄 Service executing..."):
                try:
                    response = call_service(
                        service_url,
                        "service://text/generate",
                        {"prompt": "stress"},
                        consumer_wallet,
                    )
                    flow_state.failure_result = response
                    if not response.get("success"):
                        st.warning("⚠️ Service execution failed")
                except Exception as exc:  # pylint: disable=broad-except
                    st.warning(f"⚠️ Service exception: {exc}")
                    flow_state.failure_result = {"error": str(exc)}
            
            # Step 3: Automatic Claim (backend processing, wait for completion)
            with st.spinner("💳 Processing claim..."):
                try:
                    response = call_capability(
                        marketplace_url,
                        "insurance://marketplace/claim",
                        {
                            "policy_id": flow_state.policy_id,
                            "claim_reason": "Service timeout",
                            "evidence": {
                                "failure_reason": "Service timeout",
                                "task_output": (flow_state.failure_result or {}).get("error", "Service timeout"),
                                "timestamp": datetime.utcnow().isoformat(),
                            },
                            "payout_ratio": 1.0,
                        },
                        consumer_wallet,
                    )
                    claim_result = response.get("result") or response
                    flow_state.claim = claim_result
                    
                    # Extract NLI assessment from backend or compute fallback
                    nli_data = (
                        claim_result.get("nli_assessment")
                        or (claim_result.get("policy_metadata") or {}).get("nli_assessment")
                        or (claim_result.get("policy") or {}).get("metadata", {}).get("nli_assessment")
                    )
                    
                    if not nli_data:
                        evidence_payload = {
                            "failure_reason": "Service timeout",
                            "task_output": (flow_state.failure_result or {}).get("error", "Service timeout"),
                            "timestamp": datetime.utcnow().isoformat(),
                        }
                        try:
                            fallback = assess_claim_fraud_risk(
                                claim_reason="Service timeout",
                                evidence=evidence_payload,
                            )
                            nli_data = {
                                "fraud_risk_score": fallback["fraud_risk_score"],
                                "verdict": fallback["verdict"],
                                "recommendation": fallback["recommendation"],
                                "entailment_score": fallback["nli_analysis"]["entailment_score"],
                                "contradiction_score": fallback["nli_analysis"]["contradiction_score"],
                            }
                        except Exception:
                            nli_data = None
                    
                    flow_state.nli_assessment = nli_data
                    
                    # Claim success - display celebration
                    success_container = st.container()
                    with success_container:
                        col1, col2, col3 = st.columns([1, 2, 1])
                        with col2:
                            st.markdown(
                                """
                                <div style='background: #d4edda; border: 2px solid #28a745; border-radius: 8px; 
                                           padding: 24px; text-align: center; margin: 20px 0;'>
                                    <h3 style='color: #28a745; margin: 0 0 12px 0;'>🎉 Claim Completed!</h3>
                                    <p style='color: #155724; margin: 0; font-size: 16px; font-weight: 500;'>
                                        ✅ Payout sent to your account
                                    </p>
                                </div>
                                """, 
                                unsafe_allow_html=True
                            )
                        st.balloons()
                    
                    with st.expander("📊 View Claim Details"):
                         col1, col2 = st.columns(2)
                         with col1:
                             st.metric("Claim Amount", f"{claim_result.get('payout_amount', 0):.2f} ETH")
                         with col2:
                             st.metric("Status", "✓ Completed")
                         st.json(claim_result)
                    
                    # NLI Fraud Detection Results
                    if flow_state.failure_result:
                        with st.expander("🔍 NLI Fraud Detection Analysis", expanded=True):
                            st.markdown("**Claim Consistency Verification using Natural Language Inference**")
                            
                            if nli_data:
                                col1, col2, col3 = st.columns(3)
                                with col1:
                                    fraud_score = nli_data.get("fraud_risk_score", 0)
                                    color = "🟢" if fraud_score < 0.3 else "🟡" if fraud_score < 0.7 else "🔴"
                                    st.metric("Fraud Risk Score", f"{fraud_score:.1%}", delta=color)
                                with col2:
                                    verdict = nli_data.get("verdict", "unknown").upper()
                                    st.metric("Verdict", verdict)
                                with col3:
                                    recommendation = nli_data.get("recommendation", "unknown").upper()
                                    st.metric("Recommendation", recommendation)
                                
                                # Detailed NLI metrics
                                st.markdown("**NLI Analysis:**")
                                nli_col1, nli_col2 = st.columns(2)
                                with nli_col1:
                                    st.write(f"**Entailment Score:** {nli_data.get('entailment_score', 0):.3f}")
                                    st.write("*(Evidence supports claim)*")
                                with nli_col2:
                                    st.write(f"**Contradiction Score:** {nli_data.get('contradiction_score', 0):.3f}")
                                    st.write("*(Evidence contradicts claim)*")
                                
                                # Interpretation
                                if fraud_score < 0.3:
                                    st.success("✅ **Low Risk** - Evidence strongly supports claim reason")
                                elif fraud_score < 0.7:
                                    st.warning("⚠️ **Medium Risk** - Evidence is ambiguous, manual review recommended")
                                else:
                                    st.error("❌ **High Risk** - Evidence contradicts claim reason")
                            else:
                                st.info("NLI assessment not available for this claim")
                    
                except Exception as exc:  # pylint: disable=broad-except
                    st.error(f"✗ Claim processing failed: {exc}")
    
    # On-chain evidence information
    st.markdown("---")
    st.markdown("### 📜 On-chain Evidence")
    st.info("💡 Cryptographic proofs for X402 payments and insurance calculations are automatically recorded on the EvidenceRegistry contract")
    
    evidences = []
    if flow_state.purchase and flow_state.purchase.get("payment_result"):
        evidences.append(("Premium Payment", flow_state.purchase["payment_result"]))
    if flow_state.claim and flow_state.claim.get("payment_result"):
        evidences.append(("Claim Payment", flow_state.claim["payment_result"]))
    
    if evidences:
        for label, result in evidences:
            with st.expander(f"📦 {label} Details", expanded=False):
                render_json(label, result)
        
        # Filter for valid tx hashes
        tx_choices = [
            (label, result.get("evidence", {}).get("tx_hash", ""))
            for label, result in evidences
            if result.get("evidence", {}).get("tx_hash") and not str(result["evidence"]["tx_hash"]).startswith("error_")
        ]
        
        if tx_choices:
            st.markdown("---")
            st.subheader("🔗 Verify On-chain Evidence")
            selected_label, selected_tx = st.selectbox(
                "Select Transaction Hash", tx_choices, format_func=lambda item: f"{item[0]} · {item[1][:12]}..."
            )
            if st.button("🔍 Parse EvidenceRecorded Event"):
                try:
                    web3, contract = get_evidence_contract(rpc_url, evidence_contract)
                    receipt = web3.eth.get_transaction_receipt(selected_tx)
                    events = contract.events.EvidenceRecorded().process_receipt(receipt)
                    if not events:
                        st.warning("⚠️ No EvidenceRecorded event found in this transaction")
                    for event in events:
                        st.success("✓ On-chain proof verified")
                        render_json(f"On-chain Evidence - {selected_label}", dict(event["args"]))
                except Exception as exc:  # pylint: disable=broad-except
                    st.error(f"✗ On-chain query failed: {exc}")
    else:
        st.info("💡 Proofs will appear here after payment completion")
    
    st.markdown("---")
    st.caption(
        "This panel directly calls HTTP interfaces exposed by Marketplace/Service Agents, "
        "connecting ERC-8004 registration discovery, A2A handshake, insurance lifecycle, X402 payments, and EvidenceRegistry evidence recording."
    )


if __name__ == "__main__":
    main()
