"""Agent decorators and helper tools."""

from __future__ import annotations

import inspect
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from synapse_insure.bridge.config_loader import AgentConfig, ConfigLoader
from synapse_insure.orchestrator.runtime import AgentOrchestrator, AgentOrchestratorConfig
from synapse_insure.orchestrator.runtime.descriptor_builder import DescriptorBuilder


@dataclass
class TrustlessRuntime:
    """Encapsulates runtime context after bootstrapping through trustless_service decorator."""

    agent: Any
    agent_service: AgentOrchestrator
    config: AgentConfig
    descriptor_path: Path


def trustless_service(config_file: str) -> Callable[[type], type]:
    """Class decorator: Provides unified configuration loading and runtime building assistance for Agent."""

    config_path = Path(config_file)

    def decorator(cls: type) -> type:
        cls._trustless_config_path = config_path

        @classmethod
        def load_service_config(cls) -> AgentConfig:
            return ConfigLoader.load(cls._trustless_config_path)

        @classmethod
        def build_descriptor(
            cls,
            agent_config: AgentConfig,
            target_dir: Path,
            override_port: Optional[int] = None,
        ) -> Path:
            target_dir.mkdir(parents=True, exist_ok=True)
            port = override_port if override_port is not None else agent_config.port
            descriptor_path = target_dir / f"{agent_config.agent_id}.json"
            DescriptorBuilder.build_and_save(
                agent_config,
                descriptor_path,
                override_port=port,
                override_private_key_file=agent_config.private_key_file or None,
            )
            return descriptor_path

        @classmethod
        def register_capabilities(
            cls,
            agent_instance: Any,
            agent_service: AgentOrchestrator,
            agent_config: AgentConfig,
        ) -> None:
            for capability_uri in agent_config.capabilities:
                handler = _resolve_capability_handler(agent_instance, capability_uri)
                if handler is None:
                    continue
                agent_service.capabilities.register_local_handler(
                    capability_uri,
                    _wrap_capability_handler(handler),
                )

        @classmethod
        def bootstrap_runtime(
            cls,
            *,
            agent_config: Optional[AgentConfig] = None,
            descriptor_dir: Optional[Path] = None,
            override_port: Optional[int] = None,
            private_key: Optional[str] = None,
            network: Optional[str] = None,
            storage_path: Optional[Path] = None,
            initial_balance: Optional[Decimal] = None,
        ) -> TrustlessRuntime:
            config = agent_config or cls.load_service_config()
            if override_port is not None and override_port != config.port:
                config = replace(config, port=override_port)

            descriptor_root = descriptor_dir or Path("descriptors")
            descriptor_path = cls.build_descriptor(config, descriptor_root, override_port=config.port)

            init_kwargs: Dict[str, Any] = {}
            signature = inspect.signature(cls.__init__)

            if "private_key" in signature.parameters:
                init_kwargs["private_key"] = private_key
            if "network" in signature.parameters:
                init_kwargs["network"] = network or config.metadata.get("network", "sepolia")
            if "storage_path" in signature.parameters and storage_path is not None:
                init_kwargs["storage_path"] = storage_path
            if "initial_balance" in signature.parameters and initial_balance is not None:
                init_kwargs["initial_balance"] = initial_balance

            agent_instance = cls(**init_kwargs)
            agent_service = AgentOrchestrator(AgentOrchestratorConfig(descriptor_path, config.port))

            cls.register_capabilities(agent_instance, agent_service, config)
            setattr(agent_instance, "agent_service", agent_service)

            return TrustlessRuntime(
                agent=agent_instance,
                agent_service=agent_service,
                config=config,
                descriptor_path=descriptor_path,
            )

        cls.load_service_config = load_service_config  # type: ignore[attr-defined]
        cls.build_descriptor = build_descriptor  # type: ignore[attr-defined]
        cls.register_capabilities = register_capabilities  # type: ignore[attr-defined]
        cls.bootstrap_runtime = bootstrap_runtime  # type: ignore[attr-defined]

        return cls

    return decorator


def capability() -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Lightweight capability marker decorator, currently only used for readability."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        setattr(func, "_is_capability", True)
        return func

    return decorator


def _resolve_capability_handler(agent_instance: Any, capability_uri: str) -> Optional[Callable[..., Any]]:
    capability_name = capability_uri.split("://", 1)[-1]
    for candidate in _derive_method_names(capability_name):
        if hasattr(agent_instance, candidate):
            return getattr(agent_instance, candidate)
    return None


def _wrap_capability_handler(method: Callable[..., Any]) -> Callable[[Dict[str, Any], Optional[str]], Any]:
    async def handler(parameters: Dict[str, Any], caller: Optional[str] = None) -> Any:
        try:
            result = method(parameters)
            if inspect.isawaitable(result):
                result = await result
            return result
        except Exception as exc:  # pragma: no cover - only logging
            return {"success": False, "error": f"Capability execution failed: {exc}"}

    return handler


def _derive_method_names(capability_name: str) -> list[str]:
    parts = capability_name.replace("-", "_").split("/")
    candidates = ["_".join(parts)]
    if len(parts) > 1:
        last = parts[-1]
        if "_" in last:
            noun, action = last.split("_", 1)
            candidates.append(f"{action}_{noun}")
        candidates.append(parts[-1])
        candidates.append(f"handle_{last}")
        candidates.append(f"handle_{last}_request")
    return candidates