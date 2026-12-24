"""Contratos da camada LLM."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple, Type

from pydantic import BaseModel


@dataclass(frozen=True)
class FallbackPolicy:
    provider: str
    model: str
    reason: str


@dataclass(frozen=True)
class ExecutionPolicy:
    provider: str
    model: str
    timeout_seconds: float = 60.0
    max_retries: int = 2
    fallback: Optional[FallbackPolicy] = None
    agent: str = ""
    # Alternativas congeladas no manifesto, em ordem. `None` em casos travados
    # antes da política de seleção: neles vale só o `fallback` configurado.
    alternates: Optional[Tuple[FallbackPolicy, ...]] = None

    @property
    def chain(self) -> Tuple[FallbackPolicy, ...]:
        if self.alternates is not None:
            return self.alternates
        return (self.fallback,) if self.fallback else ()


@dataclass
class StructuredGenerationResult:
    parsed_output: BaseModel
    requested_provider: str
    requested_model: str
    effective_provider: str
    effective_model: str
    provider_response_id: Optional[str] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    latency_ms: Optional[float] = None
    attempts: int = 1
    fallback_used: bool = False
    fallback_reason: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    raw_json: Optional[Dict[str, Any]] = None
    # Custo cobrado e quem hospedou o modelo, quando a OpenRouter informa.
    cost_usd: Optional[float] = None
    inference_provider: Optional[str] = None
    failures: List[Dict[str, str]] = field(default_factory=list)


class LLMProvider:
    name: str

    def generate_structured(
        self,
        task: str,
        system_prompt: str,
        user_payload: Dict[str, Any],
        response_model: Type[BaseModel],
        execution_policy: ExecutionPolicy,
    ) -> StructuredGenerationResult:
        raise NotImplementedError

    def generate_embedding(self, text: str, model: str) -> list:
        raise NotImplementedError
