import json
from pathlib import Path
from typing import Dict, List, Optional
from synapse_insure.orchestrator.entities.descriptors import AgentDescriptor, CryptographicIdentity
from synapse_insure.orchestrator.entities.primitives import AgentID, CapabilityURI


class DescriptorManager:
    """A2A descriptor manager - Handles JSON file generation and parsing"""

    def __init__(self, descriptors_dir: Path = None):
        # Set descriptor directory path
        if descriptors_dir is None:
            current_dir = Path(__file__).parent
            self.descriptors_dir = current_dir.parent.parent / "descriptors"
        else:
            self.descriptors_dir = Path(descriptors_dir)

        print(f"🔍 Descriptor manager: directory path {self.descriptors_dir.absolute()}")
        print(f"🔍 Directory exists: {self.descriptors_dir.exists()}")

        # Ensure directory exists
        self.descriptors_dir.mkdir(parents=True, exist_ok=True)

        # Debug: list files in directory
        json_files = list(self.descriptors_dir.glob("*.json"))
        print(f"🔍 Found {len(json_files)} JSON files: {[f.name for f in json_files]}")

    def save_agent_descriptor(self, descriptor: AgentDescriptor) -> Path:
        """Save agent descriptor to JSON file"""
        file_path = self.descriptors_dir / f"{descriptor.agent_id}.json"

        descriptor_data = {
            "@context": "https://a2a-protocol.org/context/v1",
            "id": str(descriptor.agent_id),
            "type": "Agent",
            "identity": {
                "address": descriptor.identity.address,
                "publicKey": descriptor.identity.public_key,
                "verificationMethod": descriptor.identity.verification_method
            },
            "capabilities": [str(cap) for cap in descriptor.capabilities],
            "endpoints": {str(k): v for k, v in descriptor.endpoints.items()},
            "metadata": descriptor.metadata
        }

        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(descriptor_data, f, indent=2, ensure_ascii=False)

        print(f"💾 Descriptor saved: {file_path}")
        return file_path

    def load_agent_descriptor(self, agent_id: str) -> Optional[AgentDescriptor]:
        """Load agent descriptor from JSON file"""
        file_path = self.descriptors_dir / f"{agent_id}.json"

        print(f"🔍 Loading descriptor: {file_path}")
        print(f"🔍 File exists: {file_path.exists()}")

        if not file_path.exists():
            return None

        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            print(f"✅ Successfully loaded agent descriptor: {agent_id}")

            # Create AgentDescriptor instance from JSON data
            return AgentDescriptor(
                agent_id=AgentID(data["id"]),
                identity=CryptographicIdentity(
                    address=data["identity"]["address"],
                    public_key=data["identity"]["publicKey"],
                    verification_method=data["identity"]["verificationMethod"]
                ),
                capabilities=set(CapabilityURI(uri) for uri in data["capabilities"]),
                endpoints={CapabilityURI(k): v for k, v in data["endpoints"].items()},
                metadata=data.get("metadata", {})
            )

        except Exception as e:
            print(f"❌ Failed to load descriptor {agent_id}: {e}")
            return None

    def load_all_agents(self) -> Dict[AgentID, AgentDescriptor]:
        """Load all available agent descriptors"""
        agents = {}
        json_files = list(self.descriptors_dir.glob("*.json"))
        print(f"🔍 Scanning {len(json_files)} JSON files for agents")

        for json_file in json_files:
            agent_id = json_file.stem
            print(f"🔍 Processing {agent_id} - {json_file.name}")

            descriptor = self.load_agent_descriptor(agent_id)
            if descriptor:
                agents[AgentID(agent_id)] = descriptor
                print(f"✅ Added {agent_id} to agent list")
            else:
                print(f"❌ Failed to load {agent_id}")

        print(f"🔍 Total loaded {len(agents)} agents")
        return agents

    def discover_available_agents(self) -> List[str]:
        """Discover available agent descriptor files"""
        return [f.stem for f in self.descriptors_dir.glob("*.json")]