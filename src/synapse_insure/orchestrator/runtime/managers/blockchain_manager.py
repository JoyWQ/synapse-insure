import asyncio
import json
import os
import time
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

from web3.types import EventData

from ...entities.descriptors import AgentDescriptor
from synapse_insure.infrastructure.blockchain.erc8004_client import create_erc8004_client


class BlockchainManager:
    """Blockchain manager - handles all interactions with the blockchain"""
    
    # Global RPC request rate limiter - prevents 429 rate limiting
    # Only allow 2 RPC requests simultaneously, others wait in queue
    _rpc_semaphore = None
    
    def __init__(self, network: str = "sepolia", agent_id: str = None, config: dict = None):
        """Initialize blockchain manager"""
        self.client = create_erc8004_client(network)
        self.agent_id = agent_id
        self.config = config or {}
        self.has_private_key = False
        self.registered_on_chain = False
        self._agent_cache: Dict[int, Dict] = {}
        self._cache_ttl = 300  # 5 minute cache
        self._last_cache_update = 0
        self._last_queried_block = 0
        
        # Initialize global RPC rate limiter (if not already initialized)
        if BlockchainManager._rpc_semaphore is None:
            BlockchainManager._rpc_semaphore = asyncio.Semaphore(2)
        
        # Load private key
        self._load_private_key()
        
        # Load blockchain progress
        self._load_last_block()
        
        # Load local agents to memory on startup
        self._load_agents_from_disk()

    def _load_private_key(self) -> None:
        """Read private key from the private key file specified in configuration"""
        # Check if private key file path is set in configuration
        if self.config and 'private_key_file' in self.config:
            private_key_file = Path(self.config['private_key_file'])
            if not str(private_key_file):
                print(f"[WARN] Private key file not configured for {self.agent_id}, using read-only mode")
                return

            # Use relative path directly, relative to current working directory
            if private_key_file.exists() and private_key_file.is_file():
                print(f"[INFO] Found private key file: {private_key_file}")
                return self._load_key_from_file(private_key_file, "private key file")
            else:
                print(f"[WARN] Private key file specified in configuration does not exist: {private_key_file}")

        print(f"[WARN] Private key file not found for {self.agent_id}, using read-only mode")

    def _save_last_block(self, block_num: int) -> None:
        """Persist last queried block number"""
        try:
            cache_file = os.path.join(os.path.dirname(__file__), '.block_cache.json')
            with open(cache_file, 'w') as f:
                json.dump({
                    'last_block': block_num,
                    'timestamp': int(time.time()),
                    'agent_id': self.agent_id
                }, f)
            print(f"[INFO] Saved queried block number: {block_num}")
        except Exception as e:
            print(f"[WARN] Failed to save block cache: {e}")

    def _load_last_block(self) -> int:
        """Load last queried block number"""
        try:
            cache_file = os.path.join(os.path.dirname(__file__), '.block_cache.json')
            if os.path.exists(cache_file):
                with open(cache_file) as f:
                    data = json.load(f)
                    # Permanently valid, no expiration check
                    if 'last_block' in data:
                        last_block = data.get('last_block', 0)
                        self._last_queried_block = last_block
                        print(f"[INFO] Loaded queried block number: {last_block}")
                        return last_block
                    else:
                        print(f"[WARN] Block cache format invalid, missing last_block field")
        except Exception as e:
            print(f"[WARN] Failed to load block cache: {e}")
        return 0

    def _load_agents_from_disk(self) -> None:
        """Load agents from local file to memory cache"""
        try:
            cache_file = os.path.join(os.path.dirname(__file__), '.agents_cache.json')
            if os.path.exists(cache_file):
                with open(cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # Validate cache validity (token_id as key)
                    for token_id_str, agent_data in data.get('agents', {}).items():
                        try:
                            token_id = int(token_id_str)
                            self._agent_cache[token_id] = agent_data
                        except (ValueError, KeyError):
                            continue
                if self._agent_cache:
                    print(f"[INFO] Loaded {len(self._agent_cache)} agents from local to memory")
        except Exception as e:
            print(f"[WARN] Failed to load local agents: {e}")

    def _save_agents_to_disk(self) -> None:
        """Persist agents in memory to local storage"""
        try:
            cache_file = os.path.join(os.path.dirname(__file__), '.agents_cache.json')
            # Convert to serializable format (token_id as string key)
            agents_dict = {
                str(token_id): agent 
                for token_id, agent in self._agent_cache.items()
            }
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'agents': agents_dict,
                    'timestamp': int(time.time()),
                    'count': len(agents_dict)
                }, f, ensure_ascii=False, indent=2)
            print(f"[INFO] Saved {len(agents_dict)} agents to local storage")
        except Exception as e:
            print(f"[WARN] Failed to save agents: {e}")


    def _load_key_from_file(self, key_file: Path, source: str) -> bool:
        """Load private key from file"""
        try:
            with open(key_file, 'r') as f:
                private_key = f.read().strip()

                # If private key doesn't have 0x prefix, add it automatically
                if private_key and len(private_key) == 64 and private_key.isalnum():
                    private_key = "0x" + private_key

                if private_key and private_key.startswith('0x') and len(private_key) == 66:
                    self.client.set_default_account(private_key)
                    self.has_private_key = True
                    account = self.client.w3.eth.default_account
                    print(f"[INFO] Loaded private key from {source}, account: {account}")
                    return True
                else:
                    print(f"[ERROR] {source} private key format invalid: expected 66 characters (0x+64), got {len(private_key)} characters")
                    return False
        except Exception as e:
            print(f"[ERROR] Failed to load private key file from {source} {key_file}: {e}")
            return False

    async def register_agent(self, descriptor: AgentDescriptor, endpoint: str) -> Tuple[bool, Optional[str]]:
        """Register agent on the blockchain"""
        if not self.has_private_key:
            return False, "No valid private key, cannot perform on-chain registration"

        try:
            # Prepare metadata
            metadata = self._prepare_agent_metadata(descriptor, endpoint)
            metadata_json = json.dumps(metadata, sort_keys=True, separators=(',', ':'))

            # Execute on-chain registration
            print(f"[INFO] Starting agent registration: {descriptor.agent_id}")
            
            # Use global RPC rate limiter to avoid rate limiting
            async with BlockchainManager._rpc_semaphore:
                loop = asyncio.get_event_loop()
                tx_hash = await loop.run_in_executor(
                    None,
                    self.client.register_agent,
                    metadata_json
                )
            
            print(f"[INFO] Transaction submitted: {tx_hash}")

            # Wait for transaction confirmation and check status (using rate limiter again)
            async with BlockchainManager._rpc_semaphore:
                loop = asyncio.get_event_loop()
                receipt = await loop.run_in_executor(
                    None,
                    self.client.w3.eth.get_transaction_receipt,
                    tx_hash
                )
            
            if receipt is None:
                return False, "Transaction not confirmed"
            
            if receipt.status == 0:
                return False, "Transaction failed"

            self.registered_on_chain = True
            return True, tx_hash

        except Exception as e:
            print(f"[ERROR] On-chain registration failed: {e}")
            return False, str(e)

    def _prepare_agent_metadata(self, descriptor: AgentDescriptor, endpoint: str) -> Dict[str, Any]:
        """Prepare agent metadata"""
        return {
            "agent_id": str(descriptor.agent_id),
            "identity": {
                "address": str(descriptor.identity.address),
                "public_key": descriptor.identity.public_key,
                "verification_method": descriptor.identity.verification_method,
            },
            "capabilities": [str(cap) for cap in descriptor.capabilities],
            "service_endpoint": endpoint,
            "endpoints": {str(k): v for k, v in descriptor.endpoints.items()},
            "metadata": descriptor.metadata,  # Keep complete metadata including port
            "version": "1.0",
            "timestamp": int(time.time()),
        }

    def _is_agent_valid(self, agent: Dict) -> tuple:
        """Validate agent data quality - industrial standard filter"""
        # Rule 1: Must have endpoint (primary identifier)
        endpoint = agent.get("endpoint")
        if not endpoint or not endpoint.startswith("http"):
            return False, f"Invalid endpoint: {endpoint}"
        
        # Rule 2: Must have agent_id somewhere
        agent_id = None
        metadata = agent.get("metadata", {})
        
        # Check top-level agent_id
        agent_id = agent.get("agent_id")
        if not agent_id:
            # Check metadata agent_id
            agent_id = metadata.get("agent_id")
        if not agent_id:
            # Check nested metadata agent_id
            nested_metadata = metadata.get("metadata", {})
            agent_id = nested_metadata.get("agent_id")
        
        if not agent_id:
            return False, "Missing agent_id"
        
        # Rule 3: Port is optional (new format has it, old chain data may not)
        # But if it exists, it must be valid
        port = None
        # Try to get from nested metadata
        port = metadata.get("metadata", {}).get("port")
        if port is None:
            # Try to get from top-level metadata
            port = metadata.get("port")
        if port is None:
            # Try to get from top-level
            port = agent.get("port")
        
        if port is not None:
            try:
                port_num = int(port)
                if port_num < 1024 or port_num > 65535:
                    return False, f"Invalid port number: {port_num}"
            except (ValueError, TypeError):
                return False, f"Port is not an integer: {port}"
        
        return True, "Valid"

    async def discover_agents(self, capability: Optional[str] = None, min_reputation: float = 0.0, force_refresh: bool = False) -> List[Dict]:
        """
        Service discovery based on on-chain data
        
        New: Smart caching (5-minute time window) to avoid frequent chain queries
        """
        # Simple time window cache
        cache_key = f"{capability}_{min_reputation}"
        current_time = time.time()
        
        if not force_refresh and hasattr(self, '_discover_cache'):
            cached_result, cached_time = self._discover_cache.get(cache_key, (None, 0))
            if cached_result and (current_time - cached_time) < 300:  # 5 minutes
                print(f"[INFO] Using cached result ({len(cached_result)} agents)")
                return cached_result
        
        try:
            # Ensure cache is up to date
            await self._refresh_cache_if_needed(force_refresh)

            # Get all agents
            all_agents = list(self._agent_cache.values())

            # Capability filtering
            if capability:
                filtered_agents = [
                    agent for agent in all_agents
                    if self._agent_has_capability(agent, capability)
                ]
            else:
                filtered_agents = all_agents

            # Parallel reputation data retrieval
            agents_with_reputation = await self._enrich_agents_reputation(filtered_agents)

            # Reputation filtering and sorting
            qualified_agents = [
                agent for agent in agents_with_reputation
                if agent.get("reputation_score", 0) >= min_reputation
            ]
            qualified_agents.sort(key=lambda x: x.get("reputation_score", 0), reverse=True)

            print(f"[INFO] Discovered {len(qualified_agents)} qualified agents")
            
            # Data quality validation - filter dirty data
            valid_agents = []
            for agent in qualified_agents:
                is_valid, reason = self._is_agent_valid(agent)
                if is_valid:
                    valid_agents.append(agent)
                else:
                    print(f"[WARN] Filtered invalid agent {agent.get('token_id')}: {reason}")
            
            # Sort by latest registration (block number descending)
            valid_agents.sort(key=lambda x: x.get("registration_block", 0), reverse=True)
            
            print(f"[INFO] Valid agents filtered result: {len(valid_agents)}/{len(qualified_agents)}")
            
            # Cache result
            if not hasattr(self, '_discover_cache'):
                self._discover_cache = {}
            self._discover_cache[cache_key] = (valid_agents, current_time)
            
            return valid_agents

        except Exception as e:
            print(f"[ERROR] Service discovery failed: {e}")
            return []  # No simulation fallback



    async def _refresh_cache_if_needed(self, force_refresh: bool = False):
        """Refresh cache if needed"""
        if force_refresh or time.time() - self._last_cache_update > self._cache_ttl:
            # Smart caching strategy: if force refresh and cache is empty, perform full scan
            # Otherwise use incremental update to ensure newly registered services are discovered
            force_full_scan = force_refresh and len(self._agent_cache) == 0
            await self._refresh_agent_cache(force_full_scan=force_full_scan)

    async def _refresh_agent_cache(self, force_full_scan: bool = False):
        """Refresh agent cache from on-chain events"""
        try:
            print("[INFO] Refreshing agent cache from on-chain events...")

            # Query registration events using smart scanning strategy
            registered_agents = await self._query_agents_from_registration_events(force_full_scan=force_full_scan)

            # Incremental cache update instead of clearing
            original_cache_size = len(self._agent_cache)
            
            # Update or add newly discovered agents
            for agent in registered_agents:
                self._agent_cache[agent["token_id"]] = agent

            self._last_cache_update = time.time()
            print(f"[INFO] Cache updated: total {len(self._agent_cache)} agents (added {len(registered_agents)} new)")
            
            # Persist agents to local storage
            self._save_agents_to_disk()

        except Exception as e:
            print(f"[ERROR] Cache refresh failed: {e}")

    async def _query_agents_from_registration_events(self, force_full_scan: bool = False) -> List[Dict]:
        """Query all agents from registration events"""
        agents = []

        try:
            print("[INFO] Starting registration event query...")
            
            last_queried_block = getattr(self, '_last_queried_block', self._load_last_block())
            current_block = self.client.w3.eth.block_number

            if force_full_scan or last_queried_block == 0:
                from_block = 0
                print(f"[INFO] Full scan: from_block={from_block}, to_block={current_block}")
            else:
                from_block = last_queried_block
                print(f"[INFO] Incremental query: from_block={from_block}, to_block={current_block}")
            
            batch_size = 5000
            total_blocks = current_block - from_block
            num_batches = (total_blocks + batch_size - 1) // batch_size
            print(f"[INFO] Batch scanning: {total_blocks} blocks total, {num_batches} batches")
            
            all_events = []
            last_successful_block = last_queried_block
            
            # Build batch list
            batches = []
            for batch_num in range(num_batches):
                batch_from = from_block + batch_num * batch_size
                batch_to = min(from_block + (batch_num + 1) * batch_size - 1, current_block)
                batches.append((batch_num, batch_from, batch_to))
            
            # Concurrent query all batches (2 concurrent), but process results in order to ensure progress safety
            semaphore = asyncio.Semaphore(2)
            
            async def fetch_batch(batch_num, batch_from, batch_to):
                async with semaphore:
                    try:
                        # Put synchronous blocking calls into thread pool to avoid blocking event loop
                        loop = asyncio.get_event_loop()
                        events = await loop.run_in_executor(
                            None, 
                            self.client.get_registration_events, 
                            batch_from, 
                            batch_to
                        )
                        # Delay 200ms after each batch query to avoid rate limiting
                        await asyncio.sleep(0.2)
                        return (batch_num, True, events, None)
                    except Exception as e:
                        return (batch_num, False, None, e)
            
            # Initiate all requests
            results = await asyncio.gather(
                *[fetch_batch(num, f, t) for num, f, t in batches],
                return_exceptions=False
            )
            
            # Process results in batch order (ensure progress from front to back)
            results.sort(key=lambda x: x[0])
            for batch_num, success, events, error in results:
                batch_from = from_block + batch_num * batch_size
                batch_to = min(from_block + (batch_num + 1) * batch_size - 1, current_block)
                
                if not success:
                    # Stop immediately on failure, don't save progress, retry this batch and later next time
                    print(f"   [WARN] Batch {batch_num + 1} scan failed, retry next time: {type(error).__name__}")
                    break
                
                # Only accumulate events and advance progress if batch succeeds
                print(f"   [Batch {batch_num + 1}/{num_batches}] Blocks {batch_from}-{batch_to}: {len(events)} events")
                all_events.extend(events)
                last_successful_block = batch_to

            print(f"[INFO] Total obtained {len(all_events)} registration events")
            
            # Only persist progress if there's new advancement
            if last_successful_block > last_queried_block:
                self._last_queried_block = last_successful_block
                self._save_last_block(last_successful_block)

            # Asynchronous concurrent event parsing
            if all_events:
                print(f"[INFO] Concurrent event parsing (2 concurrent, prevent RPC rate limiting)...")
                semaphore = asyncio.Semaphore(2)
                
                async def parse_with_limit(event):
                    async with semaphore:
                        result = await self._parse_registration_event(event)
                        # Add small delay to avoid request accumulation
                        await asyncio.sleep(0.1)
                        return result
                
                results = await asyncio.gather(
                    *[parse_with_limit(e) for e in all_events],
                    return_exceptions=True
                )
                
                for result in results:
                    if not isinstance(result, Exception) and result:
                        agents.append(result)
                
                print(f"[INFO] Parsing completed: {len(agents)} valid agents")

        except Exception as e:
            print(f"[ERROR] Registration event query failed: {e}")
            raise

        return agents

    async def _parse_registration_event(self, event: EventData) -> Optional[Dict]:
        """Parse registration event"""
        try:
            token_id = event.args.agentId
            owner = event.args.owner
            token_uri = event.args.tokenURI

            # Get current owner (may have been transferred)
            loop = asyncio.get_event_loop()
            current_owner = await loop.run_in_executor(
                None, 
                self.client.get_agent_owner, 
                token_id
            )

            # Parse metadata
            metadata = await self._parse_token_uri(token_uri)

            # Critical fix: ensure endpoint information has reasonable default values
            # Priority: service_endpoint > port > endpoints > default 8000
            endpoint = metadata.get("service_endpoint", "")
            if not endpoint:
                # Try to get port from nested metadata (new agent registration format)
                nested_metadata = metadata.get("metadata", {})
                port = nested_metadata.get("port")
                
                if not port:
                    # Try to get port from top-level metadata (compatible with other formats)
                    port = metadata.get("port")
                
                if port:
                    # Build endpoint from port
                    endpoint = f"http://localhost:{port}"
                    agent_id = metadata.get("agent_id", "") or nested_metadata.get("agent_id", "")
                    print(f"[INFO] Agent {token_id} ({agent_id}) endpoint from port: {endpoint}")
                else:
                    # Try to get from endpoints field
                    endpoints = metadata.get("endpoints", {})
                    if endpoints:
                        endpoint = next(iter(endpoints.values()), "")
                    
                    # Finally use default
                    if not endpoint:
                        endpoint = "http://localhost:8000"
                        agent_id = metadata.get("agent_id", "") or nested_metadata.get("agent_id", "")
                        print(f"[INFO] Agent {token_id} ({agent_id}) using default endpoint: {endpoint}")

            return {
                "token_id": token_id,
                "owner": current_owner,
                "original_owner": owner,
                "token_uri": token_uri,
                "capabilities": metadata.get("capabilities", []),
                "endpoint": endpoint,
                "metadata": metadata,
                "registration_block": event.blockNumber,
                "transaction_hash": event.transactionHash.hex(),
                "on_chain_registered": True,
                "source": "chain"
            }

        except Exception as e:
            print(f"[WARN] Event parsing failed: {e}")
            return None

    async def _parse_token_uri(self, token_uri: str) -> Dict[str, Any]:
        """Parse metadata from Token URI"""
        if not token_uri:
            return {}

        try:
            # If it's a data URI
            if token_uri.startswith('data:'):
                import base64
                # Extract base64 part
                if 'base64,' in token_uri:
                    base64_data = token_uri.split('base64,')[1]
                    json_str = base64.b64decode(base64_data).decode('utf-8')
                    return json.loads(json_str)

            # If it's an HTTP URL - actually fetch content
            elif token_uri.startswith('http'):
                import requests
                try:
                    # Use executor to execute network requests in thread, not blocking event loop
                    loop = asyncio.get_event_loop()
                    
                    # First try with shorter timeout for quick attempt
                    try:
                        response = await loop.run_in_executor(
                            None,
                            lambda: requests.get(token_uri, timeout=2)
                        )
                    except Exception as first_try_error:
                        # If failed, quick retry once
                        response = await loop.run_in_executor(
                            None,
                            lambda: requests.get(token_uri, timeout=2)
                        )
                    
                    response.raise_for_status()
                    return response.json()
                except Exception as e:
                    # Change to DEBUG level to avoid flooding
                    print(f"[DEBUG] Metadata fetch failed (using default): {type(e).__name__}")
                    return {}

            # Assume it's direct JSON string
            else:
                # Try direct JSON parsing
                try:
                    return json.loads(token_uri)
                except json.JSONDecodeError:
                    # If direct parsing fails, try removing possible quote escaping
                    # In some cases JSON strings may be additionally escaped
                    if token_uri.startswith('"') and token_uri.endswith('"'):
                        unescaped = token_uri[1:-1].replace('\\"', '"')
                        try:
                            return json.loads(unescaped)
                        except json.JSONDecodeError:
                            pass
                    
                    # If still fails, try base64 decoding
                    try:
                        import base64
                        decoded = base64.b64decode(token_uri).decode('utf-8')
                        return json.loads(decoded)
                    except Exception:
                        pass
                    
                    # Last attempt: if it looks like JSON but format is problematic, try to fix
                    if '{' in token_uri and '}' in token_uri:
                        # Try to extract JSON part
                        start = token_uri.find('{')
                        end = token_uri.rfind('}') + 1
                        if start >= 0 and end > start:
                            json_part = token_uri[start:end]
                            try:
                                return json.loads(json_part)
                            except:
                                pass
                    
                    raise json.JSONDecodeError(f"Unable to parse Token URI: {token_uri[:100]}...", token_uri, 0)

        except Exception as e:
            print(f"[WARN] Token URI parsing exception: {e}")
            return {}

    def _agent_has_capability(self, agent: Dict, capability: str) -> bool:
        """Check if agent has specified capability"""
        capabilities = agent.get("capabilities", [])
        return capability in capabilities

    async def _enrich_agents_reputation(self, agents: List[Dict]) -> List[Dict]:
        """Enrich reputation data for agent list"""
        # Limit concurrent reputation queries to 2, consistent with batch queries, to avoid RPC rate limiting
        semaphore = asyncio.Semaphore(2)
        
        async def query_with_limit(agent):
            async with semaphore:
                result = await self._enrich_single_agent_reputation(agent)
                # Small delay to avoid request accumulation
                await asyncio.sleep(0.1)
                return result
        
        tasks = [query_with_limit(agent) for agent in agents]
        return await asyncio.gather(*tasks)

    async def _enrich_single_agent_reputation(self, agent: Dict) -> Dict:
        """Enrich reputation data for single agent"""
        try:
            reputation_data = await self.get_chain_reputation(agent["token_id"])
            if reputation_data:
                agent.update({
                    "reputation_score": reputation_data["score"],
                    "chain_reputation": reputation_data
                })
            else:
                # New agent default score
                agent["reputation_score"] = 0.5

        except Exception as e:
            print(f"[WARN] Failed to get reputation for agent {agent['token_id']}: {e}")
            agent["reputation_score"] = 0.5

        return agent

    async def get_chain_reputation(self, agent_token_id: int) -> Optional[Dict]:
        """Get on-chain reputation data"""
        try:
            # Put synchronous RPC calls into thread pool to avoid blocking event loop
            loop = asyncio.get_event_loop()
            count, average_score = await loop.run_in_executor(
                None,
                self.client.get_reputation_summary,
                agent_token_id
            )

            if count > 0:
                reputation_score = average_score / 100.0  # Convert to 0-1 range

                return {
                    "agent_token_id": agent_token_id,
                    "source": "chain",
                    "score": Decimal(str(reputation_score)),  # Convert to Decimal type
                    "feedback_count": count,
                    "average_score": average_score,
                    "chain_data": {
                        "token_id": agent_token_id,
                        "total_feedback": count,
                        "average_rating": average_score,
                    }
                }
            else:
                # No feedback data
                return None

        except Exception as e:
            print(f"On-chain reputation query failed: {e}")
            return None

    async def submit_reputation_feedback(
            self,
            target_agent_id: int,
            score: int,
            feedback_data: Dict,
            auth_data: Dict  # Authorization credentials provided by service provider
    ) -> Optional[str]:
        """Submit reputation feedback using pre-authorized credentials"""
        if not self.has_private_key:
            return None

        try:
            # Use authorization data provided by service provider
            feedback_uri = feedback_data.get("feedback_uri", "")
            
            # Check if authorization data contains necessary fields
            if not auth_data or "feedback_auth_bytes" not in auth_data:
                print("[ERROR] Invalid authorization data, missing feedback_auth_bytes")
                return None
            
            # Get authorization byte data
            feedback_auth_bytes = auth_data["feedback_auth_bytes"]
            
            # If feedback_auth_bytes is hex string, need to convert to bytes
            if isinstance(feedback_auth_bytes, str):
                try:
                    feedback_auth_bytes = bytes.fromhex(feedback_auth_bytes)
                except ValueError as e:
                    print(f"[ERROR] Authorization data format error: {e}")
                    return None
            
            # Call client's give_feedback method, passing authorization data
            tx_hash = self.client.give_feedback(
                agent_id=target_agent_id,
                score=score,
                feedback_uri=feedback_uri,
                feedback_auth=feedback_auth_bytes,
                wait_receipt=True
            )
            
            # Check if transaction was successful
            if tx_hash and not tx_hash.startswith("error_"):
                # Important: verify transaction actually executed successfully (status=1), not just submitted
                loop = asyncio.get_event_loop()
                receipt = await loop.run_in_executor(
                    None,
                    self.client.w3.eth.get_transaction_receipt,
                    tx_hash
                )
                
                if receipt and receipt.status == 1:
                    print(f"✅ Reputation feedback transaction executed successfully: {tx_hash}")
                    return tx_hash
                else:
                    status_msg = f"status={receipt.status}" if receipt else "receipt=None"
                    print(f"❌ Reputation feedback transaction execution failed: {status_msg}")
                    return None
            else:
                print(f"❌ Failed to submit reputation feedback: {tx_hash}")
                return None

        except Exception as e:
            print(f"❌ Exception submitting reputation feedback: {e}")
            return None



    def _prepare_feedback_auth(self, agent_id: int, score: int, feedback_data: Dict) -> bytes:
        """Prepare feedback verification data"""
        # Prepare feedbackAuth according to ERC-8004 specification
        # This should contain necessary signature and verification data
        auth_data = {
            "agent_id": agent_id,
            "score": score,
            "timestamp": int(time.time()),
            "client_address": self.client.w3.eth.default_account,
            "chain_id": self.client.w3.eth.chain_id,
        }

        # Should actually contain signature, returning empty bytes as placeholder
        return b''

    async def get_agent_validation_status(self, agent_token_id: int) -> Optional[Dict]:
        """Get agent validation status"""
        try:
            validation_hashes = self.client.get_agent_validations(agent_token_id)

            return {
                "agent_token_id": agent_token_id,
                "validation_hashes": validation_hashes,
                "validation_count": len(validation_hashes),
                "last_checked": time.time()
            }

        except Exception as e:
            print(f"Failed to get validation status: {e}")
            return None

    async def health_check(self) -> Dict[str, Any]:
        """Blockchain connection health check"""
        try:
            block_number = self.client.w3.eth.block_number
            is_connected = self.client.is_connected()

            return {
                "connected": is_connected,
                "block_number": block_number,
                "has_private_key": self.has_private_key,
                "cache_size": len(self._agent_cache),
                "last_cache_update": self._last_cache_update,
                "network": self.client.network
            }

        except Exception as e:
            return {
                "connected": False,
                "error": str(e)
            }

    async def get_agent_by_token_id(self, token_id: int) -> Optional[Dict]:
        """Get agent information by Token ID"""
        await self._refresh_cache_if_needed()
        return self._agent_cache.get(token_id)

    async def get_agents_by_owner(self, owner_address: str) -> List[Dict]:
        """Get all agents owned by specified address"""
        await self._refresh_cache_if_needed()

        return [
            agent for agent in self._agent_cache.values()
            if agent.get("owner", "").lower() == owner_address.lower()
        ]