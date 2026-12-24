"""Registro de provedores, allowlist e geração estruturada com fallback explícito."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, List, Optional, Type

from pydantic import BaseModel

from app.llm.errors import (
    LLMPolicyError,
    LLMUnavailable,
)
from app.llm.fake_provider import FakeProvider
from app.llm.models import normalize_openrouter_model
from app.llm.openai_provider import OpenAIProvider
from app.llm.openrouter_provider import OpenRouterProvider
from app.llm.schemas import ExecutionPolicy, FallbackPolicy, LLMProvider, StructuredGenerationResult

_OVERRIDE: Optional[LLMProvider] = None


def set_provider_override(provider: Optional[LLMProvider]) -> None:
    """Injeta um provedor de contrato (testes). None restaura o registro real."""
    global _OVERRIDE
    _OVERRIDE = provider


def get_provider_override() -> Optional[LLMProvider]:
    return _OVERRIDE


def _settings():
    from app.core.config import get_settings

    return get_settings()


def allowed_providers() -> list:
    return list(_settings().llm_allowed_providers)


def allowed_models() -> list:
    return list(_settings().llm_allowed_models)


def provider_allowed(name: str) -> bool:
    allowed = allowed_providers()
    if not allowed:
        return name in {"openai", "openrouter", "fake"}
    return name in allowed


def model_allowed(model: str) -> bool:
    allowed = allowed_models()
    if not allowed:
        return True
    return model in allowed


def build_provider(name: str) -> LLMProvider:
    if _OVERRIDE is not None:
        return _OVERRIDE
    settings = _settings()
    if name == "fake":
        return FakeProvider()
    if name == "openai":
        return OpenAIProvider(
            api_key=settings.openai_api_key,
            timeout_seconds=settings.llm_request_timeout_seconds,
        )
    if name == "openrouter":
        return OpenRouterProvider(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            timeout_seconds=settings.llm_request_timeout_seconds,
            http_referer=settings.public_base_url,
            app_title="Valinor",
            privacy=settings.llm_privacy,
        )
    raise LLMPolicyError(f"provider não suportado: {name}")


def _locked_block(model_policy: Optional[dict], agent: str) -> Optional[dict]:
    if not isinstance(model_policy, dict):
        return None
    block = model_policy.get(agent)
    if not isinstance(block, dict):
        nested = model_policy.get("model_policy")
        if isinstance(nested, dict):
            block = nested.get(agent)
    return block if isinstance(block, dict) else None


def _locked_pair(model_policy: Optional[dict], agent: str):
    block = _locked_block(model_policy, agent)
    if block is None:
        return None
    if block.get("unavailable"):
        # Na trava não havia modelo que atendesse à política nesta etapa.
        raise LLMPolicyError("etapa sem modelo admissível no manifesto")
    provider = block.get("provider")
    model = block.get("model")
    if not provider or not model:
        return None
    return str(provider), str(model)


def execution_policy_for(agent: str, model_policy: Optional[dict] = None) -> ExecutionPolicy:
    settings = _settings()
    locked = _locked_pair(model_policy, agent)
    if locked:
        provider, model = locked
    else:
        provider, model = settings.agent_pair(agent)
    if provider == "openrouter":
        model = normalize_openrouter_model(model)
    fallback = None
    explicit = settings.llm_explicit_fallback
    if explicit:
        fallback = FallbackPolicy(
            provider=explicit["provider"],
            model=explicit["model"],
            reason=explicit.get("reason") or "configured_fallback",
        )
    alternates = None
    block = _locked_block(model_policy, agent) if locked else None
    if block is not None and "alternates" in block:
        # O que valia na trava é o que vale: mudar LLM_FALLBACK_* depois não
        # altera um caso já iniciado.
        alternates = tuple(
            FallbackPolicy(item["provider"], item["model"], "alternativa autorizada no manifesto")
            for item in block["alternates"]
        )
        fallback = None
    return ExecutionPolicy(
        provider=provider,
        model=model,
        timeout_seconds=settings.llm_request_timeout_seconds,
        max_retries=settings.llm_max_retries,
        fallback=fallback,
        agent=agent,
        alternates=alternates,
    )


def generate_structured(
    task: str,
    system_prompt: str,
    user_payload: Dict[str, Any],
    response_model: Type[BaseModel],
    execution_policy: Optional[ExecutionPolicy] = None,
) -> StructuredGenerationResult:
    policy = execution_policy or execution_policy_for(task)
    if not provider_allowed(policy.provider):
        raise LLMPolicyError("provider não permitido")
    if not model_allowed(policy.model):
        raise LLMPolicyError("modelo não permitido")

    failures: List[Dict[str, str]] = []
    steps = [None, *policy.chain]
    for position, step in enumerate(steps):
        attempt = policy if step is None else replace(
            policy, provider=step.provider, model=step.model, fallback=None, alternates=()
        )
        if step is not None:
            if not provider_allowed(attempt.provider):
                raise LLMPolicyError("provider de fallback não permitido")
            if not model_allowed(attempt.model):
                raise LLMPolicyError("modelo de fallback não permitido")
        try:
            result = build_provider(attempt.provider).generate_structured(
                task=task,
                system_prompt=system_prompt,
                user_payload=user_payload,
                response_model=response_model,
                execution_policy=attempt,
            )
        except Exception as exc:
            # Só há outra tentativa se a política a declarou explicitamente.
            failures.append({"model": attempt.model, "error": type(exc).__name__})
            if position == len(steps) - 1:
                raise
            continue
        if step is not None:
            result.fallback_used = True
            result.fallback_reason = step.reason
            result.requested_provider = policy.provider
            result.requested_model = policy.model
        result.failures = failures
        return result
    raise LLMUnavailable("provider unavailable")  # pragma: no cover


def generate_embedding(text: str, model: Optional[str] = None) -> list:
    policy = execution_policy_for("embedding")
    provider = build_provider(policy.provider)
    return provider.generate_embedding(text, model or policy.model)
