"""Política de seleção de modelos: versionada, com hash, e só mudada por pessoas.

O pacote traz a versão 0. Cada mudança feita no painel grava uma versão nova em
`ai_policy_versions`; as anteriores nunca são alteradas. O agente seletor lê a
política e não tem como mudá-la.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.core.canonical import canonical_hash
from app.llm.models import normalize_openrouter_model
from app.llm.stage_requirements import STAGE_REQUIREMENTS

SCHEMA = "politica-ia-1"
STATES = ("descoberto", "em_avaliacao", "homologado", "restrito", "suspenso", "descontinuado")
TRANSITIONS = {
    "descoberto": {"em_avaliacao", "suspenso"},
    "em_avaliacao": {"homologado", "restrito", "suspenso", "descontinuado"},
    "homologado": {"restrito", "suspenso", "descontinuado", "em_avaliacao"},
    "restrito": {"homologado", "suspenso", "descontinuado", "em_avaliacao"},
    "suspenso": {"em_avaliacao", "descontinuado"},
    "descontinuado": {"em_avaliacao"},
}
CHAT_STAGES = tuple(name for name, need in STAGE_REQUIREMENTS.items() if not need.configured)
WEIGHTS = ("quality", "cost", "latency", "risk", "uncertainty")

_INHERITED = (
    "Herdado da configuração em uso antes desta política. "
    "Ainda sem benchmark próprio com o modelo real."
)
_ECONOMIC = ["extractor", "conciliator", "organizer"]


def _inherited(stages: List[str]) -> Dict[str, Any]:
    return {"state": "homologado", "stages": stages, "basis": "herdada", "note": _INHERITED}


DEFAULT_POLICY: Dict[str, Any] = {
    "schema": SCHEMA,
    "models": {
        "openai/gpt-4.1-mini": _inherited(_ECONOMIC),
        "google/gemini-2.5-flash": _inherited(_ECONOMIC),
        "anthropic/claude-sonnet-4": _inherited(list(CHAT_STAGES)),
        "openai/gpt-4.1": _inherited(list(CHAT_STAGES)),
        "google/gemini-2.5-pro": _inherited(list(CHAT_STAGES)),
        "deepseek/deepseek-chat-v3.1": {"state": "em_avaliacao", "stages": [], "basis": "", "note": ""},
        "qwen/qwen3-235b-a22b": {"state": "em_avaliacao", "stages": [], "basis": "", "note": ""},
        "meta-llama/llama-3.3-70b-instruct": {"state": "em_avaliacao", "stages": [], "basis": "", "note": ""},
        "mistralai/mistral-large-2411": {"state": "em_avaliacao", "stages": [], "basis": "", "note": ""},
    },
    "weights": {
        "extractor": {"quality": 1.0, "cost": 0.10, "latency": 0.05, "risk": 1.5, "uncertainty": 0.5},
        "conciliator": {"quality": 0.6, "cost": 0.40, "latency": 0.15, "risk": 0.8, "uncertainty": 0.3},
        "organizer": {"quality": 0.7, "cost": 0.30, "latency": 0.10, "risk": 0.8, "uncertainty": 0.3},
        "judge": {"quality": 1.0, "cost": 0.05, "latency": 0.02, "risk": 1.5, "uncertainty": 0.5},
        "reviewer": {"quality": 1.0, "cost": 0.08, "latency": 0.02, "risk": 1.2, "uncertainty": 0.5},
        "appeal": {"quality": 1.0, "cost": 0.08, "latency": 0.02, "risk": 1.2, "uncertainty": 0.5},
    },
    # Exigido do benchmark próprio (limite inferior de Wilson) quando a amostra
    # alcança `min_sample`. Abaixo disso, vale a homologação e fica registrado.
    "min_quality": {
        "extractor": 0.75, "conciliator": 0.70, "organizer": 0.70,
        "judge": 0.75, "reviewer": 0.75, "appeal": 0.75,
    },
    "max_critical_rate": 0.05,
    "min_sample": 20,
    "evidence_max_age_days": 180,
    "budget_usd": 5.0,
    "max_latency_ms": None,
    "fallback": {"max_alternates": 2},
    "escalation": {"enabled": True, "max_escalations": 1, "max_seconds": 120, "max_cost_usd": 1.0},
    "selector": {
        # "off", "complex" (só casos de complexidade alta ou muito alta) ou "always".
        "mode": "complex",
        "tolerance": 0.10,
        "alternate": "openai/gpt-4.1-mini",
    },
    "catalog": {"refresh_hours": 24, "max_age_hours": 168},
}


class PolicyError(ValueError):
    """Mudança de política recusada, com o motivo em português."""


@dataclass(frozen=True)
class Policy:
    payload: Dict[str, Any]
    version: int = 0

    @property
    def sha256(self) -> str:
        return canonical_hash(self.payload)

    def state(self, model_id: str) -> str:
        return (self.payload["models"].get(model_id) or {}).get("state", "descoberto")

    def allows(self, model_id: str, stage: str) -> Optional[str]:
        """Motivo da recusa, ou None quando o modelo pode ser usado na etapa."""
        entry = self.payload["models"].get(model_id) or {}
        state = entry.get("state", "descoberto")
        if state not in ("homologado", "restrito"):
            return f"estado {state}"
        if stage not in entry.get("stages", []):
            return "não homologado para a etapa"
        if state == "restrito" and STAGE_REQUIREMENTS[stage].critical:
            return "estado restrito não atende etapa crítica"
        return None

    def reference(self) -> Dict[str, Any]:
        return {"version": self.version, "sha256": self.sha256, "schema": self.payload["schema"]}


def default_policy() -> Policy:
    return Policy(copy.deepcopy(DEFAULT_POLICY), 0)


def _number(value: Any, name: str, low: float, high: float, optional: bool = False) -> None:
    if value is None and optional:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise PolicyError(f"{name} precisa estar entre {low} e {high}")


def validate(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Confere a política inteira. Nada fora do esquema é aceito."""
    if set(payload) != set(DEFAULT_POLICY) or payload.get("schema") != SCHEMA:
        raise PolicyError("Campos da política incompatíveis com o esquema")
    for name in ("fallback", "escalation", "selector", "catalog"):
        if not isinstance(payload[name], dict) or set(payload[name]) != set(DEFAULT_POLICY[name]):
            raise PolicyError(f"Campos de {name} incompatíveis com o esquema")
    for model_id, entry in payload["models"].items():
        if "/" not in model_id or normalize_openrouter_model(model_id) != model_id:
            raise PolicyError(f"Identificador de modelo inválido: {model_id}")
        if entry.get("state") not in STATES:
            raise PolicyError(f"Estado inválido em {model_id}")
        unknown = set(entry.get("stages") or []) - set(CHAT_STAGES)
        if unknown:
            raise PolicyError(f"Etapa desconhecida em {model_id}: {', '.join(sorted(unknown))}")
        if entry["state"] in ("homologado", "restrito") and not entry.get("stages"):
            raise PolicyError(f"Informe para quais etapas {model_id} está liberado")
    if set(payload["weights"]) != set(CHAT_STAGES) or set(payload["min_quality"]) != set(CHAT_STAGES):
        raise PolicyError("Pesos e requisitos mínimos precisam cobrir todas as etapas")
    for stage, weights in payload["weights"].items():
        if set(weights) != set(WEIGHTS):
            raise PolicyError(f"Pesos incompletos em {stage}")
        for name, value in weights.items():
            _number(value, f"Peso {name} de {stage}", 0, 10)
        if weights["quality"] <= 0:
            raise PolicyError(f"O peso da qualidade em {stage} precisa ser maior que zero")
    for stage, value in payload["min_quality"].items():
        _number(value, f"Qualidade mínima de {stage}", 0.5, 1)
    _number(payload["max_critical_rate"], "Taxa máxima de erro crítico", 0, 0.2)
    _number(payload["min_sample"], "Amostra mínima", 10, 10_000)
    _number(payload["evidence_max_age_days"], "Validade do benchmark", 1, 730)
    _number(payload["budget_usd"], "Orçamento por procedimento", 0.01, 1_000, optional=True)
    _number(payload["max_latency_ms"], "Latência máxima", 100, 600_000, optional=True)
    _number(payload["fallback"].get("max_alternates"), "Alternativas por etapa", 0, 5)
    escalation = payload["escalation"]
    if not isinstance(escalation.get("enabled"), bool):
        raise PolicyError("Escalonamento precisa estar ligado ou desligado")
    _number(escalation.get("max_escalations"), "Escalonamentos", 0, 3)
    _number(escalation.get("max_seconds"), "Tempo de escalonamento", 10, 600)
    _number(escalation.get("max_cost_usd"), "Custo de escalonamento", 0, 100)
    selector = payload["selector"]
    if selector.get("mode") not in ("off", "complex", "always"):
        raise PolicyError("Modo do agente seletor inválido")
    _number(selector.get("tolerance"), "Tolerância do agente seletor", 0, 0.5)
    alternate = selector.get("alternate")
    if alternate and (payload["models"].get(alternate) or {}).get("state") not in ("homologado", "restrito"):
        raise PolicyError("O modelo alternativo do agente seletor precisa estar homologado")
    _number(payload["catalog"].get("refresh_hours"), "Atualização do catálogo", 1, 720)
    _number(payload["catalog"].get("max_age_hours"), "Validade do catálogo", 1, 2_160)
    return payload


def with_model_state(
    policy: Policy,
    model_id: str,
    state: str,
    stages: List[str],
    basis: str,
    note: str,
) -> Dict[str, Any]:
    """Nova política com o estado de um modelo alterado. Só transições previstas."""
    slug = normalize_openrouter_model(model_id)
    if ":" in slug or slug.startswith(("openrouter/", "~")):
        raise PolicyError("Variantes gratuitas, apelidos e roteadores automáticos não podem ser homologados")
    current = policy.state(slug)
    if state != current and state not in TRANSITIONS[current]:
        raise PolicyError(f"Um modelo {current} não pode passar direto para {state}")
    payload = copy.deepcopy(policy.payload)
    payload["models"][slug] = {"state": state, "stages": sorted(set(stages)), "basis": basis, "note": note}
    return validate(payload)
