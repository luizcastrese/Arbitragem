"""Escolha dos modelos de cada etapa: filtros, estimativas, otimização e, em
casos complexos, a recomendação de um agente de IA.

Quem decide é o otimizador determinístico. O agente só recomenda dentro das
opções que já passaram em todas as restrições, e a recomendação cai se custar
mais que a tolerância da política. O registro completo vai para o manifesto.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.llm.catalog import CatalogModel, ModelCatalog, load_catalog, snapshot_catalog
from app.llm.complexity import neutral
from app.llm.models import model_vendor, normalize_openrouter_model
from app.llm.optimizer import Option, Solution, solve
from app.llm.policy import Policy, default_policy
from app.llm.stage_requirements import STAGE_REQUIREMENTS, StageRequirement, requirement_list
from app.llm.stats import beta_posterior, wilson

SHORTLIST_SIZE = 6
VERSION = "selecao-1"
INDEPENDENCE = tuple(
    (need.agent, other) for need in requirement_list() for other in need.independent_from
)
# Força, em pseudo-observações, do que não é benchmark próprio. O índice geral
# diz pouco sobre leitura de contratos em português; a nota do snapshot, menos.
LIVE_STRENGTH = 8.0
SNAPSHOT_STRENGTH = 2.0
RISK_PRIOR = (0.10, 5.0)
MIN_OBSERVED = 5


class SelectionInfeasible(ValueError):
    """Nenhuma alocação cumpre a política. Nada é relaxado para caber."""


@dataclass
class RankedCandidate:
    model: CatalogModel
    score: float
    reason: str
    metrics: Dict[str, Any] = field(default_factory=dict)
    cost: int = 0

    def as_public(self) -> Dict[str, Any]:
        return {
            "id": self.model.id,
            "vendor": self.model.vendor,
            "source": self.model.source,
            "score": round(self.score, 4),
            "reason": self.reason,
            **self.metrics,
        }


@dataclass
class StageAssignment:
    agent: str
    provider: str
    model: str
    reason: str
    benchmark: str
    score: Optional[float] = None
    source: str = "optimizer"
    pinned: bool = False
    expected_cost_usd: Optional[float] = None
    prices: Optional[Dict[str, Optional[float]]] = None
    alternates: List[Dict[str, Any]] = field(default_factory=list)
    unavailable: bool = False

    def as_policy(self) -> Dict[str, Any]:
        payload = {
            "provider": self.provider,
            "model": self.model,
            "reason": self.reason,
            "benchmark": self.benchmark,
            "source": self.source,
            "pinned": self.pinned,
            "alternates": self.alternates,
            "expected_cost_usd": self.expected_cost_usd,
            "prices": self.prices,
        }
        if self.score is not None:
            payload["score"] = self.score
        if self.unavailable:
            payload["unavailable"] = True
        return payload


@dataclass
class SelectionResult:
    assignments: Dict[str, StageAssignment] = field(default_factory=dict)
    shortlists: Dict[str, List[RankedCandidate]] = field(default_factory=dict)
    method: str = "optimizer"
    catalog_source: str = "snapshot"
    notes: str = ""
    selector_execution: Optional[Dict[str, Any]] = None
    record: Dict[str, Any] = field(default_factory=dict)
    context: Optional["Context"] = None

    def as_policy_overlay(self) -> Dict[str, Any]:
        return {agent: item.as_policy() for agent, item in self.assignments.items()}

    def as_record(self) -> Dict[str, Any]:
        return {
            **self.record,
            "method": self.method,
            "catalog_source": self.catalog_source,
            "notes": self.notes,
            "assignments": {
                agent: item.as_policy() for agent, item in self.assignments.items()
            },
            "shortlists": {
                agent: [row.as_public() for row in rows[:SHORTLIST_SIZE]]
                for agent, rows in self.shortlists.items()
            },
            "selector_execution": self.selector_execution,
        }


@dataclass
class Context:
    """O que vale para uma seleção inteira."""

    catalog: ModelCatalog
    policy: Policy
    complexity: Dict[str, Any]
    evidence: Dict[str, Dict[str, Dict[str, Any]]] = field(default_factory=dict)
    observed: Dict[str, Dict[str, Dict[str, Any]]] = field(default_factory=dict)
    pins: Dict[str, str] = field(default_factory=dict)
    candidates: Dict[str, List[RankedCandidate]] = field(default_factory=dict)
    discarded: Dict[str, Dict[str, str]] = field(default_factory=dict)
    indexes: Dict[str, Optional[str]] = field(default_factory=dict)
    limitations: List[str] = field(default_factory=list)
    unavailable: List[str] = field(default_factory=list)

    @property
    def budget(self) -> Optional[int]:
        value = self.policy.payload["budget_usd"]
        return None if value is None else round(value * 1e6)


# --- estimativas ------------------------------------------------------------


def expected_tokens(need: StageRequirement, complexity: Dict[str, Any]) -> Tuple[int, int]:
    document = int(complexity.get("document_tokens") or 0)
    # Casos mais difíceis geram respostas mais longas.
    output = round(need.output_tokens * (1 + 0.15 * int(complexity.get("rank") or 0)))
    return need.input_base + round(need.input_share * document), output


def expected_cost(model: CatalogModel, need: StageRequirement, complexity: Dict[str, Any]) -> Optional[float]:
    """USD por chamada, ou None quando falta preço de entrada ou de saída."""
    if model.prompt_price is None or (model.completion_price is None and need.output_tokens):
        return None
    tokens_in, tokens_out = expected_tokens(need, complexity)
    return (
        tokens_in * model.prompt_price + tokens_out * (model.completion_price or 0.0)
    ) / 1e6 + (model.request_price or 0.0)


def _norm(value: Optional[float], values: Sequence[float], missing: float) -> float:
    if value is None or not values:
        return missing
    low, high = min(values), max(values)
    return 0.0 if high <= low else (value - low) / (high - low)


def _pinned_provider(agent: str) -> str:
    from app.core.config import get_settings

    return get_settings().agent_pair(agent)[0]


def discard_reason(model: CatalogModel, need: StageRequirement, ctx: Context, pinned: bool = False) -> Optional[str]:
    """Primeira restrição que o modelo descumpre na etapa. Pino do operador
    dispensa a homologação, porque é escolha expressa; não dispensa o resto."""
    from app.llm.registry import model_allowed

    if not pinned and (refusal := ctx.policy.allows(model.id, need.agent)):
        return refusal
    if ctx.catalog.source != "snapshot" and model.source == "snapshot":
        return "ausente do catálogo ao vivo"
    if not model_allowed(model.id):
        return "fora de LLM_ALLOWED_MODELS"
    if model.embedding:
        return "modelo de embedding"
    if need.structured_output and not model.structured:
        return "sem saída estruturada"
    if model.input_modalities and "text" not in model.input_modalities:
        return "não recebe texto"
    tokens_in, tokens_out = expected_tokens(need, ctx.complexity)
    if model.context_length < max(need.min_context, tokens_in + tokens_out):
        return "contexto insuficiente"
    if model.max_output and model.max_output < tokens_out:
        return "limite de saída insuficiente"
    evidence = ctx.evidence.get(need.agent, {}).get(model.id)
    if evidence and evidence["n"] >= ctx.policy.payload["min_sample"]:
        if refusal := evidence_gap(evidence, need.agent, ctx.policy):
            return refusal
    limit = ctx.policy.payload["max_latency_ms"]
    latency = _latency(ctx, need.agent, model.id)
    if limit and latency and latency > limit:
        return "latência acima do limite"
    if ctx.budget is not None and ctx.catalog.source != "snapshot" and \
            expected_cost(model, need, ctx.complexity) is None:
        return "preço desconhecido impede conferir o orçamento"
    return None


def evidence_gap(evidence: Dict[str, Any], stage: str, policy: Policy) -> Optional[str]:
    """O que falta ao benchmark próprio para sustentar o uso na etapa."""
    n = evidence["n"]
    if n < policy.payload["min_sample"]:
        return "amostra insuficiente"
    if evidence["critical"] / n > policy.payload["max_critical_rate"]:
        return "taxa de erro crítico acima do limite"
    if wilson(evidence["correct"], n)[0] < policy.payload["min_quality"][stage]:
        return "qualidade demonstrada abaixo do mínimo"
    return None


def _latency(ctx: Context, stage: str, model_id: str) -> Optional[float]:
    seen = (ctx.observed.get(stage, {}).get(model_id) or {}).get("latency_ms") or {}
    return seen.get("p50") if (seen.get("n") or 0) >= MIN_OBSERVED else None


def _common_index(models: Sequence[CatalogModel], need: StageRequirement) -> Optional[str]:
    """Um índice só por etapa, com cobertura de ao menos dois terços."""
    for name in need.indexes:
        if models and sum(1 for m in models if name in m.indexes) * 3 >= len(models) * 2:
            return name
    return None


def score_candidates(need: StageRequirement, models: Sequence[CatalogModel], ctx: Context) -> List[RankedCandidate]:
    if not models:
        return []
    weights = ctx.policy.payload["weights"][need.agent]
    rank = int(ctx.complexity.get("rank") or 0)
    # Complexidade desloca peso do custo para a qualidade; nunca o contrário.
    quality_weight = weights["quality"] * (1 + 0.1 * rank)
    cost_weight = weights["cost"] / (1 + 0.25 * rank)

    index = _common_index(models, need)
    ctx.indexes[need.agent] = index
    if index:
        scores = {m.id: m.indexes.get(index) for m in models}
        strength = LIVE_STRENGTH
    else:
        # Notas do snapshot só se comparam entre si.
        legacy = all(m.source == "snapshot" for m in models)
        scores = {m.id: m.intelligence if legacy else None for m in models}
        strength = SNAPSHOT_STRENGTH
    costs = {m.id: expected_cost(m, need, ctx.complexity) for m in models}
    partial = any(value is None for value in costs.values())
    # Sem preço de saída (snapshot), compara só a entrada e avisa.
    comparable = {m.id: m.prompt_price for m in models} if partial else costs
    known_costs = [value for value in comparable.values() if value is not None]
    latencies = {m.id: _latency(ctx, need.agent, m.id) for m in models}
    known_latencies = [value for value in latencies.values() if value is not None]

    ranked = []
    for model in models:
        # Índice de 0 a 100 na própria escala. Esticar a faixa dos candidatos
        # faria de dois pontos de diferença uma grande vantagem.
        index_score = scores[model.id]
        prior = 0.5 if index_score is None else 0.3 + 0.006 * min(100.0, max(0.0, index_score))
        evidence = ctx.evidence.get(need.agent, {}).get(model.id) or {"n": 0, "correct": 0, "minor": 0, "critical": 0}
        quality, spread = beta_posterior(
            prior, strength if scores[model.id] is not None else SNAPSHOT_STRENGTH,
            evidence["correct"], evidence["minor"])
        risk, _ = beta_posterior(*RISK_PRIOR, evidence["critical"], evidence["n"] - evidence["critical"])
        cost = _norm(comparable[model.id], known_costs, 1.0)
        latency = _norm(latencies[model.id], known_latencies, 0.5)
        score = (
            quality_weight * quality - cost_weight * cost - weights["latency"] * latency
            - weights["risk"] * risk - weights["uncertainty"] * spread
        )
        n = evidence["n"]
        basis = f"benchmark próprio com {n} casos" if n else (
            f"{index}={scores[model.id]:g} (Artificial Analysis)" if index and scores[model.id] is not None
            else "sem benchmark próprio nem índice oficial")
        ranked.append(RankedCandidate(
            model=model, score=score, cost=round((costs[model.id] or 0) * 1e6),
            reason=f"{basis}; qualidade estimada {quality:.2f} ± {spread:.2f}",
            metrics={
                "quality": round(quality, 4), "uncertainty": round(spread, 4), "risk": round(risk, 4),
                "cost_normalized": round(cost, 4), "latency_normalized": round(latency, 4),
                "expected_cost_usd": round(costs[model.id], 6) if costs[model.id] is not None else None,
                "observed_latency_ms": latencies[model.id],
                "external_index": index, "external_score": scores[model.id] if index else None,
                "own_benchmark": dict(evidence, interval=list(wilson(evidence["correct"], n))) if n else None,
                "prices": _prices(model),
            }))
    ranked.sort(key=lambda item: (-item.score, item.model.id))
    return ranked


def _prices(model: Optional[CatalogModel]) -> Optional[Dict[str, Optional[float]]]:
    if model is None:
        return None
    return {"prompt": model.prompt_price, "completion": model.completion_price, "request": model.request_price}


# --- alocação ---------------------------------------------------------------


def _operator_pins() -> Dict[str, str]:
    import os

    pins = {}
    for need in requirement_list():
        raw = os.getenv(f"{need.agent.upper()}_MODEL")
        if raw and raw.strip() and not need.configured:
            pins[need.agent] = normalize_openrouter_model(raw.strip())
    return pins


def _prepare(ctx: Context) -> None:
    """Filtra e pontua os candidatos de cada etapa."""
    for need in requirement_list():
        if need.configured:
            continue
        pin = ctx.pins.get(need.agent)
        kept, dropped = [], {}
        for model in ctx.catalog.models:
            if pin and model.id != pin:
                continue
            reason = discard_reason(model, need, ctx, pinned=bool(pin))
            if reason is None:
                kept.append(model)
            else:
                dropped[model.id] = reason
        if pin and pin not in {m.id for m in kept} | set(dropped):
            dropped[pin] = "modelo fixado pelo operador não consta do catálogo"
        ctx.discarded[need.agent] = dropped
        ctx.candidates[need.agent] = score_candidates(need, kept, ctx)


def _options(ctx: Context, fixed: Dict[str, str]) -> Dict[str, List[Option]]:
    options = {}
    for stage, rows in ctx.candidates.items():
        if stage in ctx.unavailable or _pinned_provider(stage) != "openrouter":
            continue
        options[stage] = [
            Option(r.model.id, r.model.vendor, r.score, r.cost) for r in rows
            if stage not in fixed or r.model.id == fixed[stage]
        ]
    return options


def _allocate(ctx: Context) -> Solution:
    """Ótimo sob as restrições. Só o recurso pode ficar sem modelo, e apenas por
    falta de família independente ou de homologação, nunca por orçamento."""
    unlimited = solve(_options(ctx, {}), INDEPENDENCE)
    if unlimited is None:
        for need in requirement_list():
            if not need.essential and not need.configured and need.agent not in ctx.unavailable:
                ctx.unavailable.append(need.agent)
                ctx.limitations.append(
                    f"Etapa {need.agent} sem modelo homologado de família independente; fica indisponível")
        unlimited = solve(_options(ctx, {}), INDEPENDENCE)
    if unlimited is None:
        empty = [stage for stage, rows in _options(ctx, {}).items() if not rows]
        detail = f"sem modelo admissível para: {', '.join(empty)}" if empty else \
            "julgador e revisor só têm modelos admissíveis da mesma família"
        raise SelectionInfeasible(f"Seleção de modelos inviável: {detail}")
    solution = solve(_options(ctx, {}), INDEPENDENCE, ctx.budget)
    if solution is None:
        raise SelectionInfeasible(
            f"Seleção de modelos inviável: nenhuma alocação cabe no orçamento de US$ {ctx.budget / 1e6:.2f} "
            f"por procedimento")
    return solution


def _configured_assignment(agent: str, reason: str) -> StageAssignment:
    from app.core.config import get_settings

    provider, model = get_settings().agent_pair(agent)
    return StageAssignment(agent, provider, model, reason, STAGE_REQUIREMENTS[agent].primary_benchmark,
                           source="configuration")


def _alternates(ctx: Context, picks: Dict[str, str]) -> Dict[str, List[Dict[str, Any]]]:
    """Alternativas por etapa. Nenhuma pode aproximar a família de uma etapa
    da família do titular ou das alternativas de outra ligada a ela."""
    linked: Dict[str, set] = {}
    for a, b in INDEPENDENCE:
        linked.setdefault(a, set()).add(b)
        linked.setdefault(b, set()).add(a)
    used = {stage: {model_vendor(model)} for stage, model in picks.items()}
    limit = ctx.policy.payload["fallback"]["max_alternates"]
    result: Dict[str, List[Dict[str, Any]]] = {}
    for stage in sorted(picks, key=list(STAGE_REQUIREMENTS).index):
        chosen: List[Dict[str, Any]] = []
        # A alternativa do operador passa pela mesma reserva de famílias: a
        # primeira etapa ligada que a recebe impede as outras de usá-la.
        reserved = {vendor for other in linked.get(stage, ()) for vendor in used.get(other, set())}
        if extra := _operator_fallback(ctx, stage, picks[stage], reserved):
            chosen.append(extra)
            used[stage].add(model_vendor(extra["model"]))
        if stage in ctx.pins:
            result[stage] = chosen
            continue
        for row in ctx.candidates[stage]:
            if len(chosen) >= limit:
                break
            if row.model.id == picks[stage] or row.model.id in {item["model"] for item in chosen}:
                continue
            if any(row.model.vendor in used.get(other, set()) for other in linked.get(stage, ())):
                continue
            chosen.append({
                "provider": "openrouter", "model": row.model.id, "score": round(row.score, 4),
                "prices": _prices(row.model)})
            used[stage].add(row.model.vendor)
        result[stage] = chosen
    return result


def _operator_fallback(ctx: Context, stage: str, main: str, reserved: set) -> Optional[Dict[str, Any]]:
    """`LLM_FALLBACK_*` entra como alternativa só onde respeita as restrições."""
    from app.core.config import get_settings

    explicit = get_settings().llm_explicit_fallback
    if not explicit or explicit["provider"] != "openrouter" or explicit["model"] == main:
        return None
    model = ctx.catalog.by_id(explicit["model"])
    if model is None or discard_reason(model, STAGE_REQUIREMENTS[stage], ctx, pinned=True):
        return None
    if model.vendor in reserved:
        return None
    return {"provider": "openrouter", "model": model.id, "prices": _prices(model)}


def _build(ctx: Context, solution: Solution, recommended: Dict[str, str]) -> SelectionResult:
    """Monta o resultado e o registro que vai ao manifesto."""
    alternates = _alternates(ctx, solution.picks)
    assignments: Dict[str, StageAssignment] = {}
    for need in requirement_list():
        stage = need.agent
        if stage in solution.picks:
            row = next(r for r in ctx.candidates[stage] if r.model.id == solution.picks[stage])
            pinned = stage in ctx.pins
            assignments[stage] = StageAssignment(
                agent=stage, provider="openrouter", model=row.model.id,
                reason=(f"modelo fixado pelo operador via variável de ambiente; {row.reason}"
                        if pinned else row.reason),
                benchmark=need.primary_benchmark, score=round(row.score, 4),
                source="operator_pin" if pinned else
                "selector_agent" if recommended.get(stage) == row.model.id else "optimizer",
                pinned=pinned, expected_cost_usd=row.metrics["expected_cost_usd"],
                prices=_prices(row.model), alternates=alternates[stage])
        elif stage in ctx.unavailable:
            assignments[stage] = _configured_assignment(stage, "sem modelo admissível nesta trava")
            assignments[stage].unavailable = True
            assignments[stage].source = "unavailable"
        else:
            assignments[stage] = _configured_assignment(
                stage, need.summary if need.configured else "provedor configurado fora da OpenRouter")
    shortlists = {
        stage: rows[:SHORTLIST_SIZE] for stage, rows in ctx.candidates.items()
    }
    embedding = ctx.catalog.by_id(assignments["embedding"].model)
    if embedding:
        shortlists["embedding"] = [RankedCandidate(embedding, 1.0, "modelo configurado")]
    costs = [a.expected_cost_usd for s, a in assignments.items() if s in solution.picks]
    limitations = list(ctx.limitations)
    if ctx.catalog.source == "snapshot":
        limitations.append("Catálogo de contingência: sem preço de saída, o orçamento não pôde ser conferido")
    if ctx.catalog.stale:
        limitations.append("Catálogo vencido: a OpenRouter não respondeu à atualização")
    unproven = sorted({
        s for s, m in solution.picks.items()
        if (ctx.evidence.get(s, {}).get(m) or {"n": 0})["n"] < ctx.policy.payload["min_sample"]})
    if unproven:
        limitations.append("Sem benchmark próprio suficiente para: " + ", ".join(unproven))
    reasons = {}
    for stage, dropped in ctx.discarded.items():
        known = {m: r for m, r in dropped.items() if m in ctx.policy.payload["models"] or m in ctx.pins.values()}
        others = Counter(r for m, r in dropped.items() if m not in known)
        reasons[stage] = {"models": known, "others": dict(others)}
    record = {
        "version": VERSION,
        "policy": ctx.policy.reference(),
        "catalog": {
            "sha256": ctx.catalog.sha256, "source": ctx.catalog.source,
            "fetched_at": ctx.catalog.fetched_at, "stale": ctx.catalog.stale,
            "models": len(ctx.catalog.models), "benchmarks": ctx.catalog.benchmarks_meta},
        "complexity": ctx.complexity,
        "weights": ctx.policy.payload["weights"],
        "constraints": {
            "independence": [list(pair) for pair in INDEPENDENCE],
            "budget_usd": ctx.policy.payload["budget_usd"],
            "min_quality": ctx.policy.payload["min_quality"],
            "max_critical_rate": ctx.policy.payload["max_critical_rate"],
            "min_sample": ctx.policy.payload["min_sample"],
            "max_latency_ms": ctx.policy.payload["max_latency_ms"]},
        "escalation": ctx.policy.payload["escalation"],
        "external_indexes": ctx.indexes,
        "discarded": reasons,
        "optimizer": {"score": round(solution.score, 6), "picks": solution.picks},
        "recommended": recommended,
        "expected_cost_usd": round(sum(costs), 6) if costs and None not in costs else None,
        "limitations": limitations,
    }
    return SelectionResult(
        assignments=assignments, shortlists=shortlists, method="optimizer",
        catalog_source=ctx.catalog.source, notes="alocação determinística sob as restrições da política",
        record=record, context=ctx)


def build_context(catalog: ModelCatalog, pins: Optional[Dict[str, str]] = None,
                  policy: Optional[Policy] = None, complexity: Optional[Dict[str, Any]] = None,
                  evidence=None, observed=None) -> Context:
    ctx = Context(
        catalog=catalog, policy=policy or default_policy(), complexity=complexity or neutral(),
        evidence=evidence or {}, observed=observed or {},
        pins=_operator_pins() if pins is None else pins)
    _prepare(ctx)
    return ctx


def pick_from_rank(catalog: ModelCatalog, pins: Optional[Dict[str, str]] = None, **inputs) -> SelectionResult:
    """Alocação só com o otimizador."""
    ctx = build_context(catalog, pins, **inputs)
    return _build(ctx, _allocate(ctx), {})


def apply_recommendation(base: SelectionResult, proposed: Dict[str, Any]) -> SelectionResult:
    """Aplica as recomendações do agente que cabem nas restrições.

    Cada uma é fixada e o restante é otimizado de novo. Fica se houver solução
    e se a perda total sobre o ótimo não passar da tolerância.
    """
    ctx = base.context
    assert ctx is not None
    best = _allocate(ctx)
    tolerance = ctx.policy.payload["selector"]["tolerance"]
    fixed: Dict[str, str] = {}
    refused: Dict[str, str] = {}
    solution = best
    for stage, raw in proposed.items():
        slug = normalize_openrouter_model(str((raw.get("model") if isinstance(raw, dict) else raw) or ""))
        if stage not in ctx.candidates or stage in ctx.pins:
            refused[stage] = "etapa fixada ou desconhecida"
            continue
        if slug not in {row.model.id for row in ctx.candidates[stage]}:
            refused[stage] = "modelo fora das opções admissíveis"
            continue
        attempt = solve(_options(ctx, {**fixed, stage: slug}), INDEPENDENCE, ctx.budget)
        if attempt is None:
            refused[stage] = "viola independência ou orçamento"
        elif best.score - attempt.score > tolerance:
            refused[stage] = "perda acima da tolerância em relação ao ótimo"
        else:
            fixed[stage], solution = slug, attempt
    result = _build(ctx, solution, fixed)
    result.record["optimizer"] = {"score": round(best.score, 6), "picks": best.picks}
    result.record["refused_recommendations"] = refused
    for stage in fixed:
        raw = proposed[stage]
        if isinstance(raw, dict) and raw.get("reason"):
            result.assignments[stage].reason = str(raw["reason"])[:500]
    result.method = "selector_agent"
    result.notes = "recomendação do agente seletor, conferida pelo otimizador"
    return result


def validate_selection(proposed: Dict[str, Any], catalog: ModelCatalog,
                       shortlists: Optional[Dict[str, List[RankedCandidate]]] = None,
                       pins: Optional[Dict[str, str]] = None, **inputs) -> SelectionResult:
    return apply_recommendation(pick_from_rank(catalog, pins, **inputs), proposed)


def select_stage_models(catalog: Optional[ModelCatalog] = None, case: Optional[Dict[str, Any]] = None,
                        **inputs) -> SelectionResult:
    """Ponto único usado na trava do manifesto."""
    from app.core.config import get_settings

    settings = get_settings()
    if not inputs:
        from app.llm.store import selection_inputs

        inputs = selection_inputs()
    if "complexity" not in inputs:
        from app.llm.complexity import assess

        inputs["complexity"] = assess(case) if case else neutral()
    if catalog is None:
        catalog = load_catalog() if settings.llm_enabled else snapshot_catalog()

    if not settings.model_selector_enabled:
        return _from_configuration(catalog, inputs)
    ranked = pick_from_rank(catalog, **inputs)
    mode = ranked.context.policy.payload["selector"]["mode"]
    if not settings.llm_enabled or mode == "off":
        return ranked
    if mode == "complex" and int(ranked.context.complexity.get("rank") or 0) < 3:
        ranked.notes = "caso rotineiro: o otimizador decidiu sem consultar o agente seletor"
        return ranked

    from app.agents.selector import select_models as selector_agent

    return selector_agent(ranked)


def _from_configuration(catalog: ModelCatalog, inputs: Dict[str, Any]) -> SelectionResult:
    """MODEL_SELECTOR_ENABLED=false: valem os modelos configurados, sem ranking."""
    from app.core.config import get_settings

    policy = inputs.get("policy") or default_policy()
    fallback = get_settings().llm_explicit_fallback
    assignments = {}
    for need in requirement_list():
        item = _configured_assignment(need.agent, "seletor desligado; modelo da configuração")
        item.prices = _prices(catalog.by_id(item.model))
        # Uma alternativa da mesma família do titular ligado anularia a revisão.
        if fallback and not need.configured and not any(
            need.agent in pair and model_vendor(fallback["model"]) == model_vendor(
                get_settings().agent_pair(pair[0] if pair[1] == need.agent else pair[1])[1])
            for pair in INDEPENDENCE
        ):
            item.alternates = [{"provider": fallback["provider"], "model": fallback["model"], "prices": None}]
        assignments[need.agent] = item
    return SelectionResult(
        assignments=assignments, method="disabled", catalog_source=catalog.source,
        notes="seletor desligado; modelos da configuração",
        record={"version": VERSION, "policy": policy.reference(), "complexity": inputs["complexity"],
                "escalation": policy.payload["escalation"],
                "limitations": ["Seletor desligado: sem otimização nem conferência de homologação"]})
