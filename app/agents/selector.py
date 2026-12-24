"""Agente que recomenda os modelos de cada etapa.

Não é um agente do procedimento: não lê documentos nem opina sobre o caso.
Recebe contagens de complexidade e as opções que já cumprem a política, e
devolve recomendações. O otimizador confere cada uma. O modelo do próprio
seletor vem da configuração do operador, nunca de uma escolha dele.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any, Dict, List

from pydantic import BaseModel, Field

from app.agents.execution import fallback_execution, openai_execution
from app.core.canonical import canonical_hash
from app.core.llm import call_openai_structured
from app.core.prompt_registry import register_prompt
from app.llm.selection import SelectionResult, apply_recommendation
from app.llm.stage_requirements import requirement_list


class StageChoice(BaseModel):
    agent: str
    model: str
    reason: str = Field(min_length=1, max_length=500)


class SelectorOutput(BaseModel):
    choices: List[StageChoice]
    notes: str = ""


SYSTEM_PROMPT = """
Você recomenda modelos de linguagem para as etapas de um procedimento de
resolução de disputas. Você não conhece o caso, não opina sobre ele e não faz
contas financeiras.

Você recebe a complexidade medida (contagens) e, por etapa, a necessidade e as
opções admissíveis com qualidade estimada, incerteza, risco, custo e latência.

Regras obrigatórias:
- Recomende no máximo UM modelo por etapa, sempre um id das opções daquela etapa.
- Só recomende quando houver motivo para divergir da alocação atual, informada
  em "current". Se ela já atende, devolva choices vazio.
- As etapas listadas em independent_from precisam de vendors diferentes.
- Um índice externo geral pesa menos que o benchmark próprio. Não trate
  diferenças menores que a incerteza como superioridade.
- Valores nulos são desconhecidos. Não os estime.
- Não invente ids, notas ou desenvolvedores.
- Justifique em uma frase, citando os indicadores que pesaram.
- Responda em português do Brasil.
"""

PROMPT = register_prompt("selector", "2.0.0", SYSTEM_PROMPT)

# Mesmas opções, mesma complexidade e mesmo prompt: a recomendação é reaproveitada.
_CACHE_SIZE = 64
_cache: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_cache_lock = threading.Lock()


def _payload(ranked: SelectionResult) -> Dict[str, Any]:
    ctx = ranked.context
    return {
        "complexity": {
            key: ctx.complexity.get(key) for key in ("level", "points", "indicators", "document_tokens")
        },
        "stages": [
            {
                "agent": need.agent,
                "need": need.summary,
                "independent_from": list(need.independent_from),
                "current": ranked.assignments[need.agent].model,
                "options": [item.as_public() for item in ranked.shortlists.get(need.agent) or []],
            }
            for need in requirement_list()
            if not need.configured and need.agent not in ctx.pins and need.agent not in ctx.unavailable
        ],
    }


def _selector_models(ranked: SelectionResult) -> List[str]:
    from app.core.config import get_settings

    chain = [get_settings().selector_model, ranked.context.policy.payload["selector"].get("alternate")]
    return [
        model for index, model in enumerate(chain)
        if model and model not in chain[:index]
        and ranked.context.policy.state(model) in ("homologado", "restrito")
    ]


def select_models(ranked: SelectionResult) -> SelectionResult:
    payload = _payload(ranked)
    key = canonical_hash({"payload": payload, "prompt": PROMPT.sha256})
    with _cache_lock:
        cached = _cache.get(key)
    if cached is not None:
        selection = apply_recommendation(ranked, cached["proposed"])
        selection.selector_execution = {**cached["execution"], "reused": True}
        return selection

    error = "sem modelo seletor admissível"
    result = None
    for model in _selector_models(ranked):
        try:
            result = call_openai_structured(
                system_prompt=PROMPT.text,
                user_payload=payload,
                response_model=SelectorOutput,
                agent="selector",
                model=model,
            )
            break
        except Exception as exc:
            error = type(exc).__name__
    if result is None:
        ranked.notes = f"agente seletor indisponível ({error}); vale a alocação do otimizador"
        ranked.selector_execution = fallback_execution(PROMPT, error)
        return ranked

    proposed = {
        item["agent"]: {"model": item["model"], "reason": item.get("reason") or ""}
        for item in result.data.get("choices") or []
        if isinstance(item, dict) and item.get("agent") and item.get("model")
    }
    execution = openai_execution(PROMPT, result)
    with _cache_lock:
        _cache[key] = {"proposed": proposed, "execution": execution}
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    selection = apply_recommendation(ranked, proposed)
    selection.selector_execution = execution
    return selection
